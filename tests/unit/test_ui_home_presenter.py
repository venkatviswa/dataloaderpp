"""INT-057: Home's rows, the Continue working card and Quick offline import, through the
shell presenter over the real offline services in a throwaway data folder (GUI-01)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import openpyxl
import polars as pl
import pytest

from dataloaderpp.bootstrap import OfflineServices, build_cli_services, offline_services
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.ui.home_view import (
    QuickImportFileError,
    QuickImportReadError,
    Step,
    StepState,
)
from dataloaderpp.ui.presenter import ShellPresenter

CSV = "Name;Phone;City\nNorthwind Traders;555-0100;Seattle\nContoso;555-0101;Austin\n"


class Mappings:
    """The saved-mapping count is the only part of Map that Home reads; the rest is the
    real mapping service."""

    def __init__(self, real: object, count: int = 0) -> None:
        self.real = real
        self.count = count

    def mappings(self, workspace_id: str, *, active_client: str | None) -> list[object]:
        return [object()] * self.count

    def columns(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> tuple[str, ...]:
        return self.real.columns(  # type: ignore[attr-defined, no-any-return]
            workspace_id, artifact_id, active_client=active_client
        )


@dataclass
class Home:
    shell: ShellPresenter
    services: OfflineServices
    tables: Mappings
    folder: Path
    env: dict[str, str]


@pytest.fixture
def home(tmp_path: Path) -> Iterator[Home]:
    env = {**os.environ, "DLPP_DATA_DIR": str(tmp_path / "data")}
    env.pop("DLPP_APPEARANCE_THEME", None)
    store = build_cli_services(env).preferences
    with offline_services(env) as services:
        acme = services.registry.create_client("Acme Synthetic")
        tables = Mappings(services.mappings)
        shell = ShellPresenter(
            services.registry,
            services.workspaces,
            store,
            loaded=store.load().preferences,
            environ=env,
            tables=tables,
            imports=services.imports,
        )
        shell.select_client(acme.id)
        folder = tmp_path / "files"
        folder.mkdir()
        yield Home(shell, services, tables, folder, env)
        shell.shutdown()


def write_csv(home: Home, name: str = "Accounts Q4.csv") -> Path:
    path = home.folder / name
    path.write_text(CSV, encoding="utf-8")
    return path


def test_quick_import_of_a_csv_makes_and_opens_a_workspace(home: Home) -> None:
    result = home.shell.quick_import(write_csv(home))
    assert result.rows == 2
    row = result.row
    assert row.name == "Accounts Q4"
    assert row.state == "Open"
    assert home.shell.open_workspace_id == row.workspace_id
    assert row.datasets == 2  # the stored source and its table
    # The delimiter is guessed, as `dlpp import` does: three columns, not one.
    table = next(
        a
        for a in home.services.workspaces.list_artifacts(
            row.workspace_id, active_client=home.shell.active_client
        )
        if a.step_version == "csv_import/1"
    )
    columns = home.services.mappings.columns(
        row.workspace_id, table.id, active_client=home.shell.active_client
    )
    assert columns == ("Name", "Phone", "City")
    assert row.progress is not None
    assert row.progress.current is Step.PROFILE


def test_quick_import_of_a_workbook_reads_its_first_sheet(home: Home) -> None:
    path = home.folder / "Contacts.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Last name", "Email"])
    sheet.append(["Rivera", "rivera@example.com"])
    book.save(path)
    row = home.shell.quick_import(path).row
    assert row.name == "Contacts"
    assert row.datasets == 2


def test_quick_import_of_a_parquet_file(home: Home) -> None:
    path = home.folder / "Leads.parquet"
    pl.DataFrame({"Company": ["Fabrikam"], "Score": [7]}).write_parquet(path)
    row = home.shell.quick_import(path).row
    assert row.name == "Leads"
    assert row.datasets == 2


def test_quick_import_goes_to_unassigned_without_a_client(home: Home) -> None:
    home.shell.select_client(None)
    row = home.shell.quick_import(write_csv(home)).row
    assert [r.name for r in home.shell.unassigned()] == ["Accounts Q4"]
    assert home.shell.open_workspace_scope is None
    assert home.shell.open_workspace_id == row.workspace_id


def test_a_refused_file_leaves_no_workspace(home: Home) -> None:
    path = home.folder / "Empty.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(DataLoaderError):
        home.shell.quick_import(path)
    listed = home.services.workspaces.list(home.shell.active_client)
    assert listed == []
    assert home.shell.open_workspace_id is None


@pytest.mark.parametrize("name", ["Broken.parquet", "Broken.xlsx", "Gone.csv"])
def test_a_file_that_cannot_be_read_gives_a_dataloader_message(home: Home, name: str) -> None:
    path = home.folder / name
    if not name.startswith("Gone"):
        path.write_bytes(b"not really that kind of file")
    with pytest.raises(DataLoaderError) as caught:
        home.shell.quick_import(path)
    assert str(home.folder) not in str(caught.value)
    assert home.services.workspaces.list(home.shell.active_client) == []
    assert home.shell.open_workspace_id is None


def test_an_os_error_is_named_without_its_path(home: Home) -> None:
    def broken(*_args: object, **_kwargs: object) -> object:
        raise PermissionError(13, "Permission denied", str(home.folder / "secret.parquet"))

    home.shell._imports = type("Broken", (), {"import_parquet": staticmethod(broken)})()  # type: ignore[assignment]
    with pytest.raises(QuickImportReadError) as caught:
        home.shell.quick_import(home.folder / "secret.parquet")
    assert "secret" not in str(caught.value)
    assert home.services.workspaces.list(home.shell.active_client) == []


def test_other_kinds_of_file_are_refused_before_anything_is_made(home: Home) -> None:
    path = home.folder / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(QuickImportFileError):
        home.shell.quick_import(path)
    assert home.services.workspaces.list(home.shell.active_client, include_archived=True) == []


def test_quick_import_needs_the_import_service(home: Home) -> None:
    bare = ShellPresenter(
        home.services.registry,
        home.services.workspaces,
        build_cli_services(home.env).preferences,
        loaded=home.shell.preferences,
        environ=home.env,
    )
    assert bare.can_quick_import is False
    assert home.shell.can_quick_import is True


def test_rows_carry_their_progress(home: Home) -> None:
    row = home.shell.quick_import(write_csv(home)).row
    table = next(
        a
        for a in home.services.workspaces.list_artifacts(
            row.workspace_id, active_client=home.shell.active_client
        )
        if a.step_version == "csv_import/1"
    )
    home.services.profiles.profile(
        row.workspace_id, table.id, ProfileOptions(), active_client=home.shell.active_client
    )
    home.tables.count = 1
    (recent,) = home.shell.recents()
    assert recent.progress is not None
    assert recent.progress.states[:5] == (
        StepState.DONE,
        StepState.DONE,
        StepState.SKIPPED,
        StepState.SKIPPED,
        StepState.DONE,
    )
    assert recent.progress.current is Step.VALIDATE


def test_continue_card_shows_the_open_workspace(home: Home) -> None:
    assert home.shell.continue_card() is None
    first = home.shell.quick_import(write_csv(home)).row
    home.shell.create_workspace("Not opened")
    card = home.shell.continue_card()
    assert card is not None
    assert card.workspace_id == first.workspace_id
    assert card.name == "Accounts Q4"
    assert card.client == "Acme Synthetic"
    assert card.table_line == "Imported table · 2 rows · 3 columns"
    assert card.progress.resume_label == "Resume Profile"


def test_continue_card_falls_back_to_the_newest_recent(home: Home) -> None:
    home.shell.quick_import(write_csv(home))
    home.shell.shutdown()  # closes the open workspace; its recent entry stays
    card = home.shell.continue_card()
    assert card is not None
    assert card.name == "Accounts Q4"


def test_details_show_progress_and_the_newest_table(home: Home) -> None:
    row = home.shell.quick_import(write_csv(home)).row
    details = home.shell.details(row.workspace_id)
    assert details.progress == "1 of 7 steps done · next: Profile"
    assert details.table == "Imported table · 2 rows · 3 columns"
    empty = home.shell.create_workspace("Empty one")
    details = home.shell.details(empty.workspace_id)
    assert details.progress == "0 of 7 steps done · next: Import"
    assert details.table == "No tables yet"
