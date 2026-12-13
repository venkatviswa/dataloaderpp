"""INT-050: DiffService compares two tables of one workspace, stores nothing and logs IDs
and counts only (CLI-02, ENC-06)."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.diffs import DiffService
from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import diff_service
from dataloaderpp.core.diffs import ColumnChange, DiffNotATableError
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.transforms import Operation
from dataloaderpp.core.workspace import (
    ArtifactIntegrityError,
    VolumeStatus,
    WorkspaceNotFoundError,
    WorkspaceScopeError,
)
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Id,Name,Region\n001,PlantedAnn,East\n002,PlantedBob,\n"
ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)
UPPER = ADAPTER.validate_python({"op": "change_case", "columns": ["Name"], "case": "upper"})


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
        self.diffs = DiffService(self.workspaces, self.files, logger=logger)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, self.files, now=clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )
        self.upper = (
            TransformService(self.workspaces, self.files, now=clock)
            .apply(self.workspace.id, self.imported.table.id, UPPER, active_client=self.client.id)
            .table
        )
        self.profile = (
            ProfileService(self.workspaces, self.files, now=clock)
            .profile(
                self.workspace.id,
                self.imported.table.id,
                ProfileOptions(),
                active_client=self.client.id,
            )
            .artifact
        )

    def artifacts(self) -> int:
        return len(self.workspaces.list_artifacts(self.workspace.id, active_client=self.client.id))


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    built = Setup(tmp_path)
    try:
        yield built
    finally:
        built.registry_store.close()


def test_compares_two_tables_and_stores_nothing(setup: Setup) -> None:
    before = setup.artifacts()
    diff = setup.diffs.compare(
        setup.workspace.id, setup.imported.table.id, setup.upper.id, active_client=setup.client.id
    )
    assert diff.cells_changed == (ColumnChange(column="Name", cells=2),)
    assert diff.rows_matched == 2
    assert setup.artifacts() == before
    assert list((Path(setup.workspace.folder) / "tmp").iterdir()) == []


def test_a_table_against_itself_is_identical(setup: Setup) -> None:
    table = setup.imported.table.id
    assert setup.diffs.compare(
        setup.workspace.id, table, table, active_client=setup.client.id
    ).identical


def test_non_tables_are_refused(setup: Setup) -> None:
    for first, second in (
        (setup.imported.source.id, setup.upper.id),
        (setup.imported.table.id, setup.profile.id),
        (setup.imported.table.id, "art_" + "0" * 32),
    ):
        with pytest.raises(DiffNotATableError):
            setup.diffs.compare(setup.workspace.id, first, second, active_client=setup.client.id)


def test_another_clients_workspace_is_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Globex")
    with pytest.raises((WorkspaceScopeError, WorkspaceNotFoundError)):
        setup.diffs.compare(
            setup.workspace.id, setup.imported.table.id, setup.upper.id, active_client=other.id
        )


def test_a_changed_artifact_file_is_refused(setup: Setup) -> None:
    path = Path(setup.workspace.folder) / "artifacts" / setup.upper.id
    path.chmod(0o600)
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(ArtifactIntegrityError):
        setup.diffs.compare(
            setup.workspace.id,
            setup.imported.table.id,
            setup.upper.id,
            active_client=setup.client.id,
        )


def test_logs_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.diff.service")
    configure_logging(stream, Redactor(), logger=logger)
    setup = Setup(tmp_path, logger=logger)
    try:
        setup.diffs.compare(
            setup.workspace.id,
            setup.imported.table.id,
            setup.upper.id,
            active_client=setup.client.id,
        )
    finally:
        setup.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    event = next(e for e in events if e["event"] == "diff.compared")
    assert event["fields"] == {
        "workspace_id": setup.workspace.id,
        "first_artifact_id": setup.imported.table.id,
        "second_artifact_id": setup.upper.id,
        "rows_matched": 2,
        "rows_added": 0,
        "rows_removed": 0,
        "columns_added": 0,
        "columns_removed": 0,
        "columns_retyped": 0,
        "cells_changed": 2,
    }
    text = stream.getvalue()
    for planted in ("PlantedAnn", "PLANTEDANN", "Name", "Region", setup.workspace.folder):
        assert planted not in text


def test_bootstrap_wires_the_service(tmp_path: Path) -> None:
    with diff_service({"DLPP_DATA_DIR": str(tmp_path / "data")}) as service:
        assert isinstance(service, DiffService)
