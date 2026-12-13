"""INT-009: after CSV imports, state.sqlite holds no value, column name or file name (ENC-06)."""

import sqlite3
from contextlib import closing
from pathlib import Path

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import RECORD_VALUES

COLUMN_NAMES = ("CanaryColumnSsn", "CanaryColumnSalary")
FILE_NAME = "canary-file-name-payroll.csv"


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def test_state_holds_no_planted_text(tmp_path: Path) -> None:
    header = ",".join(COLUMN_NAMES)
    rows = "\n".join(f'"{value}","{value}"' for value in RECORD_VALUES)
    source = tmp_path / FILE_NAME
    source.write_text(f"{header}\n{rows}\n", encoding="utf-8")
    store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    try:
        registry = RegistryService(store)
        files = FileWorkspaceStore(tmp_path / "data")
        workspaces = WorkspaceService(store, registry, files, _Volume())
        client = registry.create_client("Acme")
        workspace = workspaces.create(client.id, "Q4").workspace
        imports = ImportService(workspaces, files)
        imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
        imports.import_csv(
            workspace.id, source, CsvOptions(skip_malformed=True), active_client=client.id
        )
    finally:
        store.close()
    state = Path(workspace.folder) / STATE_FILE
    with closing(sqlite3.connect(state)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, *COLUMN_NAMES, FILE_NAME, "canary-file-name"):
        assert planted not in dump
    assert state.read_bytes().find(COLUMN_NAMES[0].encode()) == -1


SHEET_NAME = "CanarySheetPayroll"
BOOK_NAME = "canary-book-name-payroll.xlsx"


def test_state_holds_no_planted_text_after_xlsx_imports(tmp_path: Path) -> None:
    """INT-010: no sheet name, column name, value or file name in state.sqlite."""
    from dataloaderpp.core.imports import XlsxOptions
    from tests.unit._xlsx import workbook

    book = workbook(
        tmp_path / BOOK_NAME,
        [(SHEET_NAME, [list(COLUMN_NAMES), *([value, value] for value in RECORD_VALUES)])],
    )
    store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    try:
        registry = RegistryService(store)
        files = FileWorkspaceStore(tmp_path / "data")
        workspaces = WorkspaceService(store, registry, files, _Volume())
        client = registry.create_client("Acme")
        workspace = workspaces.create(client.id, "Q4").workspace
        imports = ImportService(workspaces, files)
        imports.import_xlsx(workspace.id, book, XlsxOptions(), active_client=client.id)
        imports.import_xlsx(
            workspace.id, book, XlsxOptions(sheet_name=SHEET_NAME), active_client=client.id
        )
    finally:
        store.close()
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, *COLUMN_NAMES, SHEET_NAME, BOOK_NAME):
        assert planted not in dump, planted


PARQUET_NAME = "canary-parquet-name-payroll.parquet"


def test_state_holds_no_planted_text_after_parquet_and_guessed_imports(tmp_path: Path) -> None:
    """INT-051: no column name, value or file name in state.sqlite after a Parquet import and
    a CSV import with a guessed delimiter."""
    import polars as pl

    parquet = tmp_path / PARQUET_NAME
    pl.DataFrame({name: list(RECORD_VALUES) for name in COLUMN_NAMES}).write_parquet(parquet)
    piped = tmp_path / FILE_NAME
    rows = "\n".join(f"{value}|{value}" for value in RECORD_VALUES if "|" not in value)
    piped.write_text("|".join(COLUMN_NAMES) + "\n" + rows + "\n", encoding="utf-8")
    store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    try:
        registry = RegistryService(store)
        files = FileWorkspaceStore(tmp_path / "data")
        workspaces = WorkspaceService(store, registry, files, _Volume())
        client = registry.create_client("Acme")
        workspace = workspaces.create(client.id, "Q4").workspace
        imports = ImportService(workspaces, files)
        imports.import_parquet(workspace.id, parquet, active_client=client.id)
        guess = ImportService.guess_delimiter(piped, encoding="utf-8", quote='"')
        imports.import_csv(
            workspace.id,
            piped,
            CsvOptions(delimiter=guess.delimiter, skip_malformed=True),
            active_client=client.id,
        )
    finally:
        store.close()
    assert guess.delimiter == "|"
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, *COLUMN_NAMES, PARQUET_NAME, FILE_NAME):
        assert planted not in dump, planted
