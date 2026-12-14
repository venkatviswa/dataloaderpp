"""The import service (INT-009, INT-010, INT-051): a CSV, one sheet of a workbook or a
Parquet file becomes two immutable artifacts.

The file is copied into the workspace's scratch folder, so the parse reads a copy that
cannot change under it, and the workspace database never reads outside its own folder.
The source bytes and the parsed table are stored as ``RAW_RESTRICTED`` artifacts, the
table's parent being the source. ``state.sqlite`` keeps the options, checksum and counts,
never the file name, a column name or a value (ENC-06). Log events carry IDs and counts.
A CSV's delimiter can be guessed first from its opening lines; the guess stores nothing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.imports import (
    CsvImport,
    CsvOptions,
    DelimiterGuess,
    Encoding,
    ImportRecord,
    ImportStore,
    ParquetImport,
    ParquetImportRecord,
    SheetInfo,
    XlsxImport,
    XlsxImportRecord,
    XlsxOptions,
)
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN, parse_csv
from dataloaderpp.engines.delimiter_guess import guess_delimiter
from dataloaderpp.engines.parquet_import import parse_parquet
from dataloaderpp.engines.xlsx_import import parse_xlsx, read_sheets

STEP_VERSION: Final = "csv_import/1"
XLSX_STEP_VERSION: Final = "xlsx_import/1"
PARQUET_STEP_VERSION: Final = "parquet_import/1"
_LOGGER = logging.getLogger("dataloaderpp.imports")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _schema_hash(columns: tuple[str, ...]) -> str:
    """Checksum of the column list; the names themselves are never stored."""
    return hashlib.sha256(json.dumps(list(columns)).encode("utf-8")).hexdigest()


class ImportService:
    """Import CSV, XLSX and Parquet files into a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ImportStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def import_csv(
        self,
        workspace_id: str,
        source_path: Path,
        options: CsvOptions,
        *,
        active_client: str | None,
    ) -> CsvImport:
        """Parse ``source_path`` with ``options`` and store it in the workspace. A file with
        malformed lines is refused and nothing is stored, unless ``skip_malformed`` is on."""
        return self._import_csv(
            workspace_id,
            lambda copy: shutil.copyfile(source_path, copy),
            options,
            active_client=active_client,
        )

    def import_csv_stream(
        self,
        workspace_id: str,
        chunks: Iterable[bytes],
        options: CsvOptions,
        *,
        active_client: str | None,
    ) -> CsvImport:
        """Like ``import_csv``, for CSV bytes that arrive in pieces, such as query result
        pages (INT-039). The pieces go straight into the scratch copy; if the iterator
        raises, the copy is deleted and nothing is stored."""

        def fill(copy: Path) -> None:
            with copy.open("wb") as handle:
                for chunk in chunks:
                    handle.write(chunk)

        return self._import_csv(workspace_id, fill, options, active_client=active_client)

    def _import_csv(
        self,
        workspace_id: str,
        fill: Callable[[Path], object],
        options: CsvOptions,
        *,
        active_client: str | None,
    ) -> CsvImport:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        folder = workspace.folder
        token = new_id("imp")
        with self._store.database(folder) as con:
            scratch = self._store.scratch(folder)
            copy = scratch / f"{token}.csv"
            table_path = scratch / f"{token}.parquet"
            try:
                fill(copy)
                content = copy.read_bytes()
                parsed = parse_csv(con, copy, table_path, options)
                table_bytes = table_path.read_bytes()
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
        source, table = self._store_pair(
            workspace.id,
            content,
            table_bytes,
            parsed.columns,
            parsed.rows,
            STEP_VERSION,
            active_client=active_client,
        )
        self._store.record_import(
            folder,
            parse_contract(
                ImportRecord,
                {
                    "source_artifact_id": source.id,
                    "table_artifact_id": table.id,
                    "source_sha256": source.sha256,
                    "encoding": options.encoding,
                    "delimiter": options.delimiter,
                    "quote": options.quote,
                    "header": options.header,
                    "skip_malformed": options.skip_malformed,
                    "column_count": len(parsed.columns),
                    "rejected_count": len(parsed.rejected),
                    "step_version": STEP_VERSION,
                    "created_at": self._now(),
                },
            ),
        )
        log_event(
            self._logger,
            logging.INFO,
            "import.csv_imported",
            workspace_id=workspace.id,
            source_artifact_id=source.id,
            table_artifact_id=table.id,
            rows=parsed.rows,
            columns=len(parsed.columns),
            rejected=len(parsed.rejected),
        )
        return CsvImport(
            dataset_id=source.dataset_id,
            source=source,
            table=table,
            rows=parsed.rows,
            columns=parsed.columns,
            rejected=parsed.rejected,
        )

    def _store_pair(
        self,
        workspace_id: str,
        content: bytes,
        table_bytes: bytes,
        columns: tuple[str, ...],
        rows: int,
        step_version: str,
        *,
        active_client: str | None,
    ) -> tuple[Artifact, Artifact]:
        """Store the source bytes and the parsed table as two artifacts of one dataset."""
        dataset_id = new_id("ds")
        source = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": dataset_id,
                "classification": Classification.RAW_RESTRICTED,
                "sha256": hashlib.sha256(content).hexdigest(),
                "schema_hash": _schema_hash(columns),
                "row_count": rows,
                "created_at": self._now(),
            },
        )
        table = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": dataset_id,
                "classification": Classification.RAW_RESTRICTED,
                "sha256": hashlib.sha256(table_bytes).hexdigest(),
                "schema_hash": _schema_hash((LINEAGE_COLUMN, *columns)),
                "row_count": rows,
                "parent_id": source.id,
                "step_version": step_version,
                "created_at": self._now(),
            },
        )
        self._workspaces.add_artifact(workspace_id, source, content, active_client=active_client)
        self._workspaces.add_artifact(workspace_id, table, table_bytes, active_client=active_client)
        return source, table

    @staticmethod
    def list_sheets(source_path: Path) -> tuple[SheetInfo, ...]:
        """The workbook's sheets, read in place; nothing is stored and no workspace is
        needed."""
        return read_sheets(source_path)

    def import_xlsx(
        self,
        workspace_id: str,
        source_path: Path,
        options: XlsxOptions,
        *,
        active_client: str | None,
    ) -> XlsxImport:
        """Read one sheet of the workbook at ``source_path`` and store it in the workspace.
        A refused workbook stores nothing."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        folder = workspace.folder
        token = new_id("imp")
        with self._store.database(folder):
            scratch = self._store.scratch(folder)
            copy = scratch / f"{token}.xlsx"
            table_path = scratch / f"{token}.parquet"
            try:
                shutil.copyfile(source_path, copy)
                content = copy.read_bytes()
                parsed = parse_xlsx(copy, table_path, options)
                table_bytes = table_path.read_bytes()
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
        source, table = self._store_pair(
            workspace.id,
            content,
            table_bytes,
            parsed.columns,
            parsed.rows,
            XLSX_STEP_VERSION,
            active_client=active_client,
        )
        self._store.record_xlsx_import(
            folder,
            parse_contract(
                XlsxImportRecord,
                {
                    "source_artifact_id": source.id,
                    "table_artifact_id": table.id,
                    "source_sha256": source.sha256,
                    "sheet_number": parsed.sheet.number,
                    "header": options.header,
                    "column_count": len(parsed.columns),
                    "step_version": XLSX_STEP_VERSION,
                    "created_at": self._now(),
                },
            ),
        )
        log_event(
            self._logger,
            logging.INFO,
            "import.xlsx_imported",
            workspace_id=workspace.id,
            source_artifact_id=source.id,
            table_artifact_id=table.id,
            sheet_number=parsed.sheet.number,
            rows=parsed.rows,
            columns=len(parsed.columns),
        )
        return XlsxImport(
            dataset_id=source.dataset_id,
            source=source,
            table=table,
            sheet=parsed.sheet,
            rows=parsed.rows,
            columns=parsed.columns,
        )

    @staticmethod
    def guess_delimiter(source_path: Path, *, encoding: Encoding, quote: str) -> DelimiterGuess:
        """Guess the CSV delimiter from the file's first lines, read in place; nothing is
        stored and no workspace is needed. The import screen shows the guess to confirm or
        change; the CLI uses it unless ``--delimiter`` is given."""
        return guess_delimiter(source_path, encoding=encoding, quote=quote)

    def import_parquet(
        self, workspace_id: str, source_path: Path, *, active_client: str | None
    ) -> ParquetImport:
        """Read the Parquet file at ``source_path`` with every value as text and store it in
        the workspace. A refused file stores nothing."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        folder = workspace.folder
        token = new_id("imp")
        with self._store.database(folder) as con:
            scratch = self._store.scratch(folder)
            copy = scratch / f"{token}.source.parquet"
            table_path = scratch / f"{token}.parquet"
            try:
                shutil.copyfile(source_path, copy)
                content = copy.read_bytes()
                parsed = parse_parquet(con, copy, table_path)
                table_bytes = table_path.read_bytes()
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
        source, table = self._store_pair(
            workspace.id,
            content,
            table_bytes,
            parsed.columns,
            parsed.rows,
            PARQUET_STEP_VERSION,
            active_client=active_client,
        )
        self._store.record_parquet_import(
            folder,
            parse_contract(
                ParquetImportRecord,
                {
                    "source_artifact_id": source.id,
                    "table_artifact_id": table.id,
                    "source_sha256": source.sha256,
                    "column_count": len(parsed.columns),
                    "step_version": PARQUET_STEP_VERSION,
                    "created_at": self._now(),
                },
            ),
        )
        log_event(
            self._logger,
            logging.INFO,
            "import.parquet_imported",
            workspace_id=workspace.id,
            source_artifact_id=source.id,
            table_artifact_id=table.id,
            rows=parsed.rows,
            columns=len(parsed.columns),
        )
        return ParquetImport(
            dataset_id=source.dataset_id,
            source=source,
            table=table,
            rows=parsed.rows,
            columns=parsed.columns,
        )
