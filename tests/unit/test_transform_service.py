"""INT-015: TransformService stores each run as a new artifact with lineage (PREP-01 to 05,
§7.2). INT-017: exact duplicates are counted, stored and logged."""

import hashlib
import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import transform_service
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Classification
from dataloaderpp.core.profiling import ProfileNotATableError, ProfileOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.transforms import (
    Operation,
    TransformBlockedError,
    TransformNotATableError,
    TransformSkipNotAuthorizedError,
)
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceNotFoundError, WorkspaceScopeError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Id,Amount,Name\n001, 10 ,Ann\n002,x,Bob\n003,,Ann\n"
ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)
CAST = ADAPTER.validate_python(
    {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"}
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.files = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.files, Volume(), now=clock
        )
        self.transforms = TransformService(self.workspaces, self.files, now=clock, logger=logger)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, self.files, now=clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )

    def read(self, artifact_id: str) -> pl.DataFrame:
        content = self.workspaces.read_artifact(
            self.workspace.id, artifact_id, active_client=self.client.id
        )
        return pl.read_parquet(io.BytesIO(content))


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def test_run_stores_a_new_table_and_a_quarantine(setup: Setup) -> None:
    table = setup.imported.table
    result = setup.transforms.apply(
        setup.workspace.id, table.id, CAST, active_client=setup.client.id
    )
    output = result.table
    assert output.parent_id == table.id
    assert output.dataset_id == table.dataset_id
    assert output.classification is Classification.DERIVED_RESTRICTED
    assert output.step_version == "transform/cast/1"
    assert output.row_count == 2
    frame = setup.read(output.id)
    assert frame.columns == [LINEAGE_COLUMN, "Id", "Amount", "Name"]
    assert frame["Amount"].to_list() == [10, None]
    assert result.quarantine is not None
    assert result.quarantine.parent_id == output.id
    assert result.quarantine.step_version == "quarantine/cast/1"
    assert result.quarantine.row_count == 1
    assert setup.read(result.quarantine.id)[LINEAGE_COLUMN].to_list() == [2]
    assert result.result.rows_quarantined == 1
    original = setup.read(table.id)
    assert original["Amount"].to_list() == [" 10 ", "x", None]


def test_record_kept_in_state(setup: Setup) -> None:
    result = setup.transforms.apply(
        setup.workspace.id, setup.imported.table.id, CAST, active_client=setup.client.id
    )
    records = setup.files.list_transforms(setup.workspace.folder)
    assert len(records) == 1
    record = records[0]
    assert record.output_artifact_id == result.table.id
    assert record.input_artifact_id == setup.imported.table.id
    assert record.quarantine_artifact_id == result.quarantine.id  # type: ignore[union-attr]
    assert record.operation == "cast"
    assert record.operation_version == 1
    assert record.on_error == "quarantine"
    expected = hashlib.sha256(CAST.model_dump_json().encode("utf-8")).hexdigest()
    assert record.operation_sha256 == expected
    assert (record.rows_in, record.rows_out, record.rows_quarantined) == (3, 2, 1)


def test_no_quarantine_artifact_when_nothing_failed(setup: Setup) -> None:
    trim = ADAPTER.validate_python({"op": "trim", "columns": ["Amount"]})
    result = setup.transforms.apply(
        setup.workspace.id, setup.imported.table.id, trim, active_client=setup.client.id
    )
    assert result.quarantine is None
    assert setup.read(result.table.id)["Amount"].to_list() == ["10", "x", None]


def test_chained_runs_and_profile_of_a_transformed_table(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    try:
        first = setup.transforms.apply(
            setup.workspace.id, setup.imported.table.id, CAST, active_client=setup.client.id
        )
        rename = ADAPTER.validate_python({"op": "rename", "mapping": {"Amount": "Total"}})
        second = setup.transforms.apply(
            setup.workspace.id, first.table.id, rename, active_client=setup.client.id
        )
        assert second.table.parent_id == first.table.id
        profiles = ProfileService(setup.workspaces, setup.files)
        profile = profiles.profile(
            setup.workspace.id, second.table.id, ProfileOptions(), active_client=setup.client.id
        )
        assert [c.name for c in profile.profile.columns] == ["Id", "Total", "Name"]
        with pytest.raises(ProfileNotATableError):
            profiles.profile(
                setup.workspace.id,
                first.quarantine.id,  # type: ignore[union-attr]
                ProfileOptions(),
                active_client=setup.client.id,
            )
    finally:
        setup.registry_store.close()


def test_block_writes_nothing(setup: Setup) -> None:
    block = ADAPTER.validate_python({"op": "cast", "columns": ["Amount"], "to": "integer"})
    before = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(TransformBlockedError):
        setup.transforms.apply(
            setup.workspace.id, setup.imported.table.id, block, active_client=setup.client.id
        )
    after = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert after == before
    assert setup.files.list_transforms(setup.workspace.folder) == []
    assert list(setup.files.scratch(setup.workspace.folder).iterdir()) == []


def test_skip_needs_authorization(setup: Setup) -> None:
    skip = ADAPTER.validate_python(
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "skip"}
    )
    with pytest.raises(TransformSkipNotAuthorizedError):
        setup.transforms.apply(
            setup.workspace.id, setup.imported.table.id, skip, active_client=setup.client.id
        )
    result = setup.transforms.apply(
        setup.workspace.id,
        setup.imported.table.id,
        skip,
        active_client=setup.client.id,
        authorize_skip=True,
    )
    assert result.result.rows_skipped == 1
    assert result.quarantine is None


def test_source_artifact_and_other_client_refused(setup: Setup) -> None:
    with pytest.raises(TransformNotATableError):
        setup.transforms.apply(
            setup.workspace.id, setup.imported.source.id, CAST, active_client=setup.client.id
        )
    other = setup.registry.create_client("Other")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.transforms.apply(
            setup.workspace.id, setup.imported.table.id, CAST, active_client=other.id
        )


def test_archived_workspace_refused(setup: Setup) -> None:
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.transforms.apply(
            setup.workspace.id, setup.imported.table.id, CAST, active_client=setup.client.id
        )


def test_log_holds_ids_and_counts(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.transform.service")
    configure_logging(stream, Redactor(), logger=logger)
    setup = Setup(tmp_path, logger=logger)
    try:
        result = setup.transforms.apply(
            setup.workspace.id, setup.imported.table.id, CAST, active_client=setup.client.id
        )
    finally:
        setup.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    event = next(e for e in events if e["event"] == "transform.applied")
    assert event["fields"] == {
        "workspace_id": setup.workspace.id,
        "input_artifact_id": setup.imported.table.id,
        "output_artifact_id": result.table.id,
        "quarantine_artifact_id": result.quarantine.id,  # type: ignore[union-attr]
        "operation": "cast",
        "on_error": "quarantine",
        "rows_in": 3,
        "rows_out": 2,
        "rows_quarantined": 1,
        "rows_skipped": 0,
        "rows_filtered": 0,
        "rows_deduplicated": 0,
    }


def test_deduplicate_stores_the_table_the_review_rows_and_the_count(setup: Setup) -> None:
    operation = ADAPTER.validate_python(
        {"op": "deduplicate_exact", "keys": ["Name"], "on_conflict": "keep_survivor"}
    )
    result = setup.transforms.apply(
        setup.workspace.id, setup.imported.table.id, operation, active_client=setup.client.id
    )
    assert result.table.step_version == "transform/deduplicate_exact/1"
    assert setup.read(result.table.id)[LINEAGE_COLUMN].to_list() == [1, 2]
    assert result.quarantine is not None
    assert result.quarantine.step_version == "quarantine/deduplicate_exact/1"
    assert setup.read(result.quarantine.id)[LINEAGE_COLUMN].to_list() == [3]
    (record,) = setup.files.list_transforms(setup.workspace.folder)
    assert record.on_error is None
    assert record.rows_quarantined == 1
    assert record.rows_deduplicated == 0


def test_identical_copies_are_recorded_as_deduplicated(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.transform.dedup")
    configure_logging(stream, Redactor(), logger=logger)
    setup = Setup(tmp_path, logger=logger)
    try:
        trimmed = setup.transforms.apply(
            setup.workspace.id,
            setup.imported.table.id,
            ADAPTER.validate_python({"op": "exclude", "columns": ["Id", "Amount"]}),
            active_client=setup.client.id,
        )
        result = setup.transforms.apply(
            setup.workspace.id,
            trimmed.table.id,
            ADAPTER.validate_python({"op": "deduplicate_exact"}),
            active_client=setup.client.id,
        )
        records = setup.files.list_transforms(setup.workspace.folder)
    finally:
        setup.registry_store.close()
    assert result.result.rows_deduplicated == 1
    assert result.quarantine is None
    assert [r.rows_deduplicated for r in records] == [0, 1]
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    applied = [e for e in events if e["event"] == "transform.applied"]
    assert applied[-1]["fields"]["rows_deduplicated"] == 1
    assert applied[-1]["fields"]["on_error"] is None


def test_bootstrap_wiring(tmp_path: Path) -> None:
    with transform_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert isinstance(service, TransformService)
