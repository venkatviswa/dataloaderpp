"""INT-009: ImportService stores a CSV as two immutable artifacts (EXP-01, §5.2)."""

import hashlib
import io
import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import import_service
from dataloaderpp.core.imports import CsvMalformedError, CsvOptions, ImportRecord
from dataloaderpp.core.models import Classification
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceNotFoundError, WorkspaceScopeError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore

CSV = b'Id,Name\n001,"Ann"\n002,\n'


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
        self.tmp = tmp_path
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.store = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.store, Volume(), now=clock
        )
        self.imports = ImportService(self.workspaces, self.store, now=clock, logger=logger)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace

    def source(self, content: bytes = CSV, name: str = "accounts.csv") -> Path:
        path = self.tmp / name
        path.write_bytes(content)
        return path


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def _tmp_files(setup: Setup) -> list[Path]:
    return [p for p in (Path(setup.workspace.folder) / "tmp").rglob("*") if p.is_file()]


def test_import_stores_source_and_table(setup: Setup) -> None:
    result = setup.imports.import_csv(
        setup.workspace.id, setup.source(), CsvOptions(), active_client=setup.client.id
    )
    assert result.rows == 2
    assert result.columns == ("Id", "Name")
    assert result.rejected == ()
    artifacts = {
        a.id: a
        for a in setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    }
    source, table = artifacts[result.source.id], artifacts[result.table.id]
    assert source.classification is table.classification is Classification.RAW_RESTRICTED
    assert source.sha256 == hashlib.sha256(CSV).hexdigest()
    assert table.parent_id == source.id
    assert source.dataset_id == table.dataset_id == result.dataset_id
    assert source.row_count == table.row_count == 2
    raw = setup.workspaces.read_artifact(
        setup.workspace.id, source.id, active_client=setup.client.id
    )
    assert raw == CSV
    parquet = setup.workspaces.read_artifact(
        setup.workspace.id, table.id, active_client=setup.client.id
    )
    frame = pl.read_parquet(io.BytesIO(parquet))
    assert frame[LINEAGE_COLUMN].to_list() == [1, 2]
    assert frame["Id"].to_list() == ["001", "002"]
    assert frame["Name"].to_list() == ["Ann", None]
    assert _tmp_files(setup) == []


def test_cp1252_keeps_the_original_bytes_as_the_source(setup: Setup) -> None:
    content = "Name\n\u201cAnn\u201d \u20ac5\n".encode("cp1252")
    result = setup.imports.import_csv(
        setup.workspace.id,
        setup.source(content),
        CsvOptions(encoding="cp1252"),
        active_client=setup.client.id,
    )
    raw = setup.workspaces.read_artifact(
        setup.workspace.id, result.source.id, active_client=setup.client.id
    )
    assert raw == content
    assert result.source.sha256 == hashlib.sha256(content).hexdigest()
    parquet = setup.workspaces.read_artifact(
        setup.workspace.id, result.table.id, active_client=setup.client.id
    )
    assert pl.read_parquet(io.BytesIO(parquet))["Name"].to_list() == ["\u201cAnn\u201d \u20ac5"]
    assert setup.store.list_imports(setup.workspace.folder)[0].encoding == "cp1252"
    assert _tmp_files(setup) == []


def test_import_record_is_kept(setup: Setup) -> None:
    options = CsvOptions(delimiter=";", encoding="latin-1")
    result = setup.imports.import_csv(
        setup.workspace.id,
        setup.source("A;B\n1;2\n".encode("latin-1")),
        options,
        active_client=setup.client.id,
    )
    records = setup.store.list_imports(setup.workspace.folder)
    assert records == [
        ImportRecord(
            source_artifact_id=result.source.id,
            table_artifact_id=result.table.id,
            source_sha256=result.source.sha256,
            encoding="latin-1",
            delimiter=";",
            quote='"',
            header=True,
            skip_malformed=False,
            column_count=2,
            rejected_count=0,
            step_version=result.table.step_version,
            created_at=records[0].created_at,
        )
    ]


def test_malformed_file_stores_nothing(setup: Setup) -> None:
    with pytest.raises(CsvMalformedError):
        setup.imports.import_csv(
            setup.workspace.id,
            setup.source(b"A,B\n1,2,3\n"),
            CsvOptions(),
            active_client=setup.client.id,
        )
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []
    assert setup.store.list_imports(setup.workspace.folder) == []
    assert _tmp_files(setup) == []


def test_skip_malformed_records_rejected_count(setup: Setup) -> None:
    result = setup.imports.import_csv(
        setup.workspace.id,
        setup.source(b"A,B\n1,2,3\n4,5\n"),
        CsvOptions(skip_malformed=True),
        active_client=setup.client.id,
    )
    assert result.rows == 1
    assert [r.line for r in result.rejected] == [2]
    assert setup.store.list_imports(setup.workspace.folder)[0].rejected_count == 1


def test_another_clients_workspace_is_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Globex")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.imports.import_csv(
            setup.workspace.id, setup.source(), CsvOptions(), active_client=other.id
        )


def test_archived_workspace_is_refused(setup: Setup) -> None:
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.imports.import_csv(
            setup.workspace.id, setup.source(), CsvOptions(), active_client=setup.client.id
        )


def test_logs_carry_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.imports")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        result = s.imports.import_csv(
            s.workspace.id, s.source(), CsvOptions(), active_client=s.client.id
        )
    finally:
        s.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    imported = [e for e in events if e.get("event") == "import.csv_imported"]
    assert imported
    assert imported[0]["fields"]["table_artifact_id"] == result.table.id
    assert imported[0]["fields"]["rows"] == 2
    text = stream.getvalue()
    for word in ("accounts.csv", "Ann", "Name", str(tmp_path)):
        assert word not in text


def test_state_file_has_imports_table(setup: Setup) -> None:
    setup.imports.import_csv(
        setup.workspace.id, setup.source(), CsvOptions(), active_client=setup.client.id
    )
    path = Path(setup.workspace.folder) / STATE_FILE
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM imports").fetchone() == (1,)


def test_bootstrap_builds_the_service(tmp_path: Path) -> None:
    with import_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert isinstance(service, ImportService)


# INT-010: XLSX import


def _workbook(setup: Setup, name: str = "accounts.xlsx") -> Path:
    from tests.unit._xlsx import workbook

    return workbook(
        setup.tmp / name,
        [("Hidden", [["H"], ["h"]]), ("Accounts", [["Id", "Name"], ["001", "Ann"], ["002", None]])],
        hidden=["Hidden"],
    )


def test_xlsx_import_stores_source_and_table(setup: Setup) -> None:
    from dataloaderpp.core.imports import SheetInfo, XlsxOptions

    path = _workbook(setup)
    result = setup.imports.import_xlsx(
        setup.workspace.id, path, XlsxOptions(), active_client=setup.client.id
    )
    assert result.rows == 2
    assert result.columns == ("Id", "Name")
    assert result.sheet == SheetInfo(number=2, name="Accounts", visible=True)
    artifacts = {
        a.id: a
        for a in setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    }
    source, table = artifacts[result.source.id], artifacts[result.table.id]
    assert source.classification is Classification.RAW_RESTRICTED
    assert table.classification is Classification.RAW_RESTRICTED
    assert table.parent_id == source.id
    assert table.step_version == "xlsx_import/1"
    assert source.dataset_id == table.dataset_id == result.dataset_id
    stored = setup.workspaces.read_artifact(
        setup.workspace.id, source.id, active_client=setup.client.id
    )
    assert (
        hashlib.sha256(stored).hexdigest()
        == source.sha256
        == hashlib.sha256(path.read_bytes()).hexdigest()
    )
    table_bytes = setup.workspaces.read_artifact(
        setup.workspace.id, table.id, active_client=setup.client.id
    )
    frame = pl.read_parquet(io.BytesIO(table_bytes))
    assert frame.columns == [LINEAGE_COLUMN, "Id", "Name"]
    assert frame["Name"].to_list() == ["Ann", None]
    assert _tmp_files(setup) == []


def test_xlsx_import_record_is_kept(setup: Setup) -> None:
    from dataloaderpp.core.imports import XlsxImportRecord, XlsxOptions

    result = setup.imports.import_xlsx(
        setup.workspace.id,
        _workbook(setup),
        XlsxOptions(sheet_number=2, header=False),
        active_client=setup.client.id,
    )
    (record,) = setup.store.list_xlsx_imports(setup.workspace.folder)
    assert isinstance(record, XlsxImportRecord)
    assert record.table_artifact_id == result.table.id
    assert record.source_artifact_id == result.source.id
    assert record.source_sha256 == result.source.sha256
    assert record.sheet_number == 2
    assert record.header is False
    assert record.column_count == 2
    assert record.step_version == "xlsx_import/1"
    assert result.rows == 3


def test_xlsx_refusal_stores_nothing(setup: Setup) -> None:
    from dataloaderpp.core.imports import XlsxOptions, XlsxSheetNotFoundError

    with pytest.raises(XlsxSheetNotFoundError):
        setup.imports.import_xlsx(
            setup.workspace.id,
            _workbook(setup),
            XlsxOptions(sheet_number=9),
            active_client=setup.client.id,
        )
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []
    assert setup.store.list_xlsx_imports(setup.workspace.folder) == []
    assert _tmp_files(setup) == []


def test_xlsx_scope_and_archive_refused(setup: Setup) -> None:
    from dataloaderpp.core.imports import XlsxOptions

    other = setup.registry.create_client("Globex")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.imports.import_xlsx(
            setup.workspace.id, _workbook(setup), XlsxOptions(), active_client=other.id
        )
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.imports.import_xlsx(
            setup.workspace.id, _workbook(setup), XlsxOptions(), active_client=setup.client.id
        )


def test_xlsx_logs_carry_ids_and_counts_only(tmp_path: Path) -> None:
    from dataloaderpp.core.imports import XlsxOptions

    stream = io.StringIO()
    logger = logging.getLogger("test.imports.xlsx")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        result = s.imports.import_xlsx(
            s.workspace.id, _workbook(s), XlsxOptions(), active_client=s.client.id
        )
    finally:
        s.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    imported = [e for e in events if e.get("event") == "import.xlsx_imported"]
    assert imported
    fields = imported[0]["fields"]
    assert fields["table_artifact_id"] == result.table.id
    assert fields["rows"] == 2
    assert fields["sheet_number"] == 2
    text = stream.getvalue()
    for word in ("accounts.xlsx", "Accounts", "Ann", "Name", str(tmp_path)):
        assert word not in text


def test_list_sheets(setup: Setup) -> None:
    from dataloaderpp.core.imports import SheetInfo

    assert setup.imports.list_sheets(_workbook(setup)) == (
        SheetInfo(number=1, name="Hidden", visible=False),
        SheetInfo(number=2, name="Accounts", visible=True),
    )


# INT-051: delimiter guess and Parquet import


def _parquet(setup: Setup, name: str = "accounts.parquet") -> Path:
    path = setup.tmp / name
    pl.DataFrame(
        {"Id": ["001", "002"], "Name": ["Ann", None], "Active": [True, False]}
    ).write_parquet(path)
    return path


def test_guess_delimiter_reads_the_users_file(setup: Setup) -> None:
    from dataloaderpp.core.imports import DelimiterGuess

    path = setup.source(b"Id|Name\n001|Ann\n")
    assert ImportService.guess_delimiter(path, encoding="utf-8", quote='"') == DelimiterGuess(
        delimiter="|", consistent=True, records_checked=2
    )
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []


def test_parquet_import_stores_source_and_table(setup: Setup) -> None:
    path = _parquet(setup)
    result = setup.imports.import_parquet(setup.workspace.id, path, active_client=setup.client.id)
    assert result.rows == 2
    assert result.columns == ("Id", "Name", "Active")
    artifacts = {
        a.id: a
        for a in setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    }
    source, table = artifacts[result.source.id], artifacts[result.table.id]
    assert source.classification is Classification.RAW_RESTRICTED
    assert table.classification is Classification.RAW_RESTRICTED
    assert table.parent_id == source.id
    assert table.step_version == "parquet_import/1"
    assert source.dataset_id == table.dataset_id == result.dataset_id
    stored = setup.workspaces.read_artifact(
        setup.workspace.id, source.id, active_client=setup.client.id
    )
    assert hashlib.sha256(stored).hexdigest() == hashlib.sha256(path.read_bytes()).hexdigest()
    frame = pl.read_parquet(
        io.BytesIO(
            setup.workspaces.read_artifact(
                setup.workspace.id, table.id, active_client=setup.client.id
            )
        )
    )
    assert frame.columns == [LINEAGE_COLUMN, "Id", "Name", "Active"]
    assert frame["Active"].to_list() == ["TRUE", "FALSE"]
    assert _tmp_files(setup) == []


def test_parquet_import_record_is_kept(setup: Setup) -> None:
    from dataloaderpp.core.imports import ParquetImportRecord

    result = setup.imports.import_parquet(
        setup.workspace.id, _parquet(setup), active_client=setup.client.id
    )
    (record,) = setup.store.list_parquet_imports(setup.workspace.folder)
    assert isinstance(record, ParquetImportRecord)
    assert record.table_artifact_id == result.table.id
    assert record.source_artifact_id == result.source.id
    assert record.source_sha256 == result.source.sha256
    assert record.column_count == 3
    assert record.step_version == "parquet_import/1"


def test_parquet_refusal_stores_nothing(setup: Setup) -> None:
    from dataloaderpp.core.imports import ParquetInvalidError

    with pytest.raises(ParquetInvalidError):
        setup.imports.import_parquet(
            setup.workspace.id,
            setup.source(b"not parquet", "bad.parquet"),
            active_client=setup.client.id,
        )
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []
    assert setup.store.list_parquet_imports(setup.workspace.folder) == []
    assert _tmp_files(setup) == []


def test_parquet_scope_and_archive_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Globex")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.imports.import_parquet(setup.workspace.id, _parquet(setup), active_client=other.id)
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.imports.import_parquet(
            setup.workspace.id, _parquet(setup), active_client=setup.client.id
        )


def test_parquet_logs_carry_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.imports.parquet")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        result = s.imports.import_parquet(s.workspace.id, _parquet(s), active_client=s.client.id)
    finally:
        s.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    imported = [e for e in events if e.get("event") == "import.parquet_imported"]
    assert imported
    fields = imported[0]["fields"]
    assert fields["table_artifact_id"] == result.table.id
    assert fields["rows"] == 2
    assert fields["columns"] == 3
    text = stream.getvalue()
    for word in ("accounts.parquet", "Ann", "Name", str(tmp_path)):
        assert word not in text
