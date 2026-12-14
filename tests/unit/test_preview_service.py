"""INT-014: PreviewService lists a workspace's tables and opens one for the grid (EXP-02)."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.preview import PreviewService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import offline_services
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.preview import GridQuery, TableKind
from dataloaderpp.core.profiling import ProfileNotATableError, ProfileOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceNotFoundError, WorkspaceScopeError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Id,Amount,Name\n001,10,Ann\n002,20,Bob\n003,,Ann\n"


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.store, now=clock)
        files = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(self.store, self.registry, files, Volume(), now=clock)
        self.imports = ImportService(self.workspaces, files, now=clock)
        self.profiles = ProfileService(self.workspaces, files, now=clock)
        self.previews = PreviewService(self.workspaces, logger=logger)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.csv = self.imports.import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )
        parquet = tmp_path / "contacts.parquet"
        pl.DataFrame({"Email": ["a@example.test", "b@example.test"]}).write_parquet(parquet)
        self.parquet = self.imports.import_parquet(
            self.workspace.id, parquet, active_client=self.client.id
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.store.close()


def test_tables_are_listed_newest_first_with_kind_and_rows(setup: Setup) -> None:
    tables = setup.previews.tables(setup.workspace.id, active_client=setup.client.id)
    assert [t.artifact_id for t in tables] == [setup.parquet.table.id, setup.csv.table.id]
    assert [t.kind for t in tables] == [TableKind.IMPORTED, TableKind.IMPORTED]
    assert [t.rows for t in tables] == [2, 3]
    assert tables[0].created_at > tables[1].created_at


def test_sources_and_profiles_are_not_tables(setup: Setup) -> None:
    setup.profiles.profile(
        setup.workspace.id, setup.csv.table.id, ProfileOptions(), active_client=setup.client.id
    )
    ids = {
        t.artifact_id
        for t in setup.previews.tables(setup.workspace.id, active_client=setup.client.id)
    }
    assert ids == {setup.parquet.table.id, setup.csv.table.id}


def test_every_import_step_is_a_table() -> None:
    for step in ("csv_import/1", "xlsx_import/1", "parquet_import/1", "transform/trim/1"):
        assert is_table(step)
    assert not is_table("profile/1")
    assert not is_table(None)


def test_an_imported_parquet_table_can_be_profiled(setup: Setup) -> None:
    result = setup.profiles.profile(
        setup.workspace.id, setup.parquet.table.id, ProfileOptions(), active_client=setup.client.id
    )
    assert result.profile.rows == 2


def test_open_pages_the_table_and_finds_its_latest_profile(setup: Setup) -> None:
    opened = setup.previews.open(
        setup.workspace.id, setup.csv.table.id, active_client=setup.client.id
    )
    assert opened.columns == ("Id", "Amount", "Name")
    assert opened.rows == 3
    assert opened.profile is None
    assert opened.page(GridQuery()).rows[2] == ("003", None, "Ann")
    setup.profiles.profile(
        setup.workspace.id, setup.csv.table.id, ProfileOptions(), active_client=setup.client.id
    )
    profiled = setup.previews.open(
        setup.workspace.id, setup.csv.table.id, active_client=setup.client.id
    )
    assert profiled.profile is not None
    assert profiled.profile.rows == 3
    assert profiled.formats("Name").values == 3


def test_open_refuses_what_is_not_a_table(setup: Setup) -> None:
    with pytest.raises(ProfileNotATableError):
        setup.previews.open(setup.workspace.id, setup.csv.source.id, active_client=setup.client.id)


def test_another_clients_workspace_is_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Globex")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.previews.tables(setup.workspace.id, active_client=other.id)


def test_logs_carry_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.previews")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        s.previews.open(s.workspace.id, s.csv.table.id, active_client=s.client.id).page(
            GridQuery(search="Ann")
        )
    finally:
        s.store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    opened = [e for e in events if e.get("event") == "preview.opened"]
    assert opened
    assert opened[0]["fields"]["rows"] == 3
    assert opened[0]["fields"]["columns"] == 3
    for word in ("Ann", "Amount", "accounts.csv", str(tmp_path)):
        assert word not in stream.getvalue()


def test_bootstrap_builds_the_preview_service(tmp_path: Path) -> None:
    with offline_services({"DLPP_DATA_DIR": str(tmp_path)}) as services:
        assert isinstance(services.previews, PreviewService)
