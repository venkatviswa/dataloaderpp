"""INT-133: DropOffService traces a table, or a job's table, back to its import from the
records the workspace keeps, and adds the load stage once the job has ended."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.drop_off import DropOffService
from dataloaderpp.application.drop_off.service import (
    NO_RECORD_NOTE,
    NOT_ENDED_NOTE,
    RETRY_NOTE,
)
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.core.drop_off import DropReason, Stage
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.models import Artifact, Classification
from dataloaderpp.core.transforms import DeduplicateExact
from dataloaderpp.core.validation_runs import (
    CLEAN_STEP,
    EXCLUDED_BY_USER,
    ExcludedRows,
    LookupMode,
    ValidationManifest,
)
from dataloaderpp.core.workspace import ArtifactNotFoundError
from tests.unit.test_collections_run import committed, failed
from tests.unit.test_reconcile_service import FIVE, Setup

SEVEN = (
    b"Name,Phone\nAnn,555-0100\nBob,555-0101\nAnn,555-0100\nCy,555-0102\n"
    b"Di,555-0103\nEd,555-0104\nFay,555-0105\n"
)


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Setup]:
    monkeypatch.setattr(plan_setup, "CSV", SEVEN)
    made = Setup(tmp_path)
    yield made
    made.close()


@pytest.fixture
def five(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Setup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Setup(tmp_path)
    yield made
    made.close()


def _service(setup: Setup) -> DropOffService:
    return DropOffService(
        setup.workspaces,
        setup.files,
        jobs=setup.jobs,
        plans=setup.plans,
        reconciler=setup.reconciler,
    )


def test_an_imported_table_has_one_import_stage(setup: Setup) -> None:
    trace = _service(setup).for_table(
        setup.workspace.id, setup.table.id, active_client=setup.client.id
    )
    assert [s.stage for s in trace.stages] == [Stage.IMPORT]
    assert (trace.rows_start, trace.rows_end) == (7, 7)
    assert trace.accounted
    assert trace.notes == ()


def test_malformed_lines_skipped_at_import_are_a_drop(setup: Setup) -> None:
    source = setup.tmp_path / "bad.csv"
    source.write_bytes(b"Name,Phone\nAnn,555-0100\nBob,555-0101,extra\nCy,555-0102\n")
    table = (
        ImportService(setup.workspaces, setup.files, now=setup.clock)
        .import_csv(
            setup.workspace.id,
            source,
            CsvOptions(skip_malformed=True),
            active_client=setup.client.id,
        )
        .table
    )
    trace = _service(setup).for_table(setup.workspace.id, table.id, active_client=setup.client.id)
    stage = trace.stages[0]
    assert (stage.rows_in, stage.rows_out) == (3, 2)
    assert [(d.reason, d.rows) for d in stage.drops] == [(DropReason.MALFORMED, 1)]
    assert trace.accounted


def test_transforms_add_up_into_one_prepare_stage(setup: Setup) -> None:
    transforms = TransformService(setup.workspaces, setup.files, now=setup.clock)
    once = transforms.apply(
        setup.workspace.id, setup.table.id, DeduplicateExact(), active_client=setup.client.id
    )
    twice = transforms.apply(
        setup.workspace.id, once.table.id, DeduplicateExact(), active_client=setup.client.id
    )
    trace = _service(setup).for_table(
        setup.workspace.id, twice.table.id, active_client=setup.client.id
    )
    assert [s.stage for s in trace.stages] == [Stage.IMPORT, Stage.PREPARE]
    prepare = trace.stages[1]
    assert (prepare.rows_in, prepare.rows_out) == (7, 6)
    assert [(d.reason, d.rows) for d in prepare.drops] == [(DropReason.DEDUPLICATED, 1)]
    assert trace.accounted


def test_an_ended_job_adds_a_load_stage(five: Setup) -> None:
    job_id = five.collections_job(
        (committed(1), committed(2)), (failed(3), committed(4)), (committed(5),)
    )
    trace = _service(five).for_job(five.workspace.id, job_id, active_client=five.client.id)
    assert trace.job_id == job_id
    assert [s.stage for s in trace.stages] == [Stage.IMPORT, Stage.LOAD]
    load = trace.stages[1]
    assert (load.rows_in, load.rows_out) == (5, 4)
    assert [d.reason for d in load.drops] == [DropReason.FAILED]
    assert load.drops[0].code is not None
    assert trace.accounted


def test_a_job_that_has_not_ended_has_no_load_stage(setup: Setup) -> None:
    job_id = setup.start(JobApi.REST_COLLECTIONS)
    trace = _service(setup).for_job(setup.workspace.id, job_id, active_client=setup.client.id)
    assert [s.stage for s in trace.stages] == [Stage.IMPORT]
    assert trace.notes == (NOT_ENDED_NOTE,)


def test_an_unknown_table_is_refused(setup: Setup) -> None:
    with pytest.raises(ArtifactNotFoundError):
        _service(setup).for_table(
            setup.workspace.id, "art_" + "0" * 32, active_client=setup.client.id
        )


def test_the_log_holds_ids_and_counts_only(setup: Setup, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="dataloaderpp.drop_off")
    _service(setup).for_table(setup.workspace.id, setup.table.id, active_client=setup.client.id)
    text = caplog.text
    assert "drop_off.traced" in text
    for value in ("Ann", "555-0100", "Phone"):
        assert value not in text


# A walk over records a fake store holds: validation keep, recipe without a record, retry.

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
SHA = "c" * 64


def _art(n: int, step: str, rows: int, parent: int | None) -> Artifact:
    return Artifact(
        id=f"art_{n:032x}",
        dataset_id="ds_" + "d" * 32,
        classification=Classification.DERIVED_RESTRICTED,
        sha256=SHA,
        schema_hash=SHA,
        row_count=rows,
        parent_id=None if parent is None else f"art_{parent:032x}",
        step_version=step,
        created_at=NOW,
    )


class FakeWorkspaces:
    def __init__(self, artifacts: list[Artifact]) -> None:
        self.artifacts = artifacts

    def get(self, workspace_id: str, *, active_client: str | None) -> object:
        return SimpleNamespace(id=workspace_id, folder="ws")

    def list_artifacts(self, workspace_id: str, *, active_client: str | None) -> list[Artifact]:
        return self.artifacts


class FakeStore:
    def __init__(self, manifests: dict[str, str]) -> None:
        self.manifests = manifests

    def list_imports(self, folder: str) -> list[object]:
        return []

    def list_xlsx_imports(self, folder: str) -> list[object]:
        return []

    def list_parquet_imports(self, folder: str) -> list[object]:
        return []

    def list_transforms(self, folder: str) -> list[object]:
        return []

    def list_recipe_runs(self, folder: str) -> list[object]:
        return []

    def load_manifest(self, folder: str, artifact_id: str) -> str | None:
        return self.manifests.get(artifact_id)


def _manifest(clean: Artifact, source: Artifact) -> str:
    return ValidationManifest(
        artifact_id=clean.id,
        source_artifact_id=source.id,
        source_sha256=SHA,
        step=CLEAN_STEP,
        run_id="run_" + "e" * 32,
        mapping_id="contacts",
        mapping_version=1,
        mapping_sha256=SHA,
        lookups=LookupMode.OFFLINE,
        rows=6,
        rows_left_out=4,
        left_out=(
            ExcludedRows(reason="bad_email", lineage=(2, 5, 9)),
            ExcludedRows(reason=EXCLUDED_BY_USER, lineage=(7,)),
        ),
        created_at=NOW,
    ).model_dump_json()


def test_a_kept_table_gives_blocked_and_excluded_drops() -> None:
    retry = _art(1, "retry/1", 10, 99)
    clean = _art(2, CLEAN_STEP, 6, 1)
    service = DropOffService(
        FakeWorkspaces([retry, clean]),  # type: ignore[arg-type]
        FakeStore({clean.id: _manifest(clean, retry)}),  # type: ignore[arg-type]
    )
    trace = service.for_table("ws_" + "f" * 32, clean.id, active_client=None)
    assert [s.stage for s in trace.stages] == [Stage.VALIDATE]
    found = {(d.reason, d.code, d.rows) for d in trace.stages[0].drops}
    assert found == {(DropReason.BLOCKED, "bad_email", 3), (DropReason.EXCLUDED, None, 1)}
    assert trace.notes == (RETRY_NOTE,)
    assert trace.accounted


def test_a_step_with_no_record_counts_as_unexplained() -> None:
    retry = _art(1, "retry/1", 10, None)
    recipe = _art(2, "recipe/1", 8, 1)
    service = DropOffService(
        FakeWorkspaces([retry, recipe]),  # type: ignore[arg-type]
        FakeStore({}),  # type: ignore[arg-type]
    )
    trace = service.for_table("ws_" + "f" * 32, recipe.id, active_client=None)
    assert trace.stages[0].unexplained == 2
    assert NO_RECORD_NOTE in trace.notes
    assert not trace.accounted
