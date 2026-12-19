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
    ImportCancelledError,
    ImportRecord,
    ImportStore,
    ParquetImport,
    ParquetImportRecord,
    SheetInfo,
    XlsxImport,
    XlsxImportRecord,
    XlsxOptions,
)
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.resources import ResourceProbe, guard, import_needs, physical
from dataloaderpp.core.workspace import StagedArtifact
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN, parse_csv
from dataloaderpp.engines.delimiter_guess import guess_delimiter
from dataloaderpp.engines.parquet_import import parse_parquet
from dataloaderpp.engines.xlsx_import import parse_xlsx, read_sheets

STEP_VERSION: Final = "csv_import/1"
XLSX_STEP_VERSION: Final = "xlsx_import/1"
PARQUET_STEP_VERSION: Final = "parquet_import/1"
_LOGGER = logging.getLogger("dataloaderpp.imports")


#: Asked at each step of an import; True means the person cancelled it (INT-121).
type CancelCheck = Callable[[], bool]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _stop_if_cancelled(cancel: CancelCheck | None) -> None:
    """The parse itself can't be interrupted, so an import asks between its steps: after
    the copy, after the parse and just before the commit. A cancelled import stores
    nothing; the caller's ``finally`` removes the scratch files."""
    if cancel is not None and cancel():
        raise ImportCancelledError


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
        resources: ResourceProbe | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._resources = resources
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def import_csv(
        self,
        workspace_id: str,
        source_path: Path,
        options: CsvOptions,
        *,
        active_client: str | None,
        cancel: CancelCheck | None = None,
    ) -> CsvImport:
        """Parse ``source_path`` with ``options`` and store it in the workspace. A file with
        malformed lines is refused and nothing is stored, unless ``skip_malformed`` is on.
        When ``cancel`` turns True before the commit, nothing is stored (INT-121)."""
        return self._import_csv(
            workspace_id,
            lambda copy: shutil.copyfile(source_path, copy),
            options,
            active_client=active_client,
            size=source_path.stat().st_size,
            cancel=cancel,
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

        return self._import_csv(workspace_id, fill, options, active_client=active_client, size=0)

    def _import_csv(
        self,
        workspace_id: str,
        fill: Callable[[Path], object],
        options: CsvOptions,
        *,
        active_client: str | None,
        size: int,
        cancel: CancelCheck | None = None,
    ) -> CsvImport:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        folder = workspace.folder
        transcoded = options.encoding == "cp1252"
        needs = import_needs(size, transcoded=transcoded, physical=physical(self._resources))
        guard(self._resources, needs, Path(folder), "import")
        token = new_id("imp")
        with self._store.database(folder) as con:
            scratch = self._store.scratch(folder)
            copy = scratch / f"{token}.csv"
            table_path = scratch / f"{token}.parquet"
            try:
                fill(copy)
                _stop_if_cancelled(cancel)
                parsed = parse_csv(con, copy, table_path, options)
                _stop_if_cancelled(cancel)
                source, table = self._commit_pair(
                    workspace.id,
                    copy,
                    table_path,
                    parsed.columns,
                    parsed.rows,
                    STEP_VERSION,
                    lambda source, table: parse_contract(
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
                    active_client=active_client,
                    cancel=cancel,
                )
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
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

    def _commit_pair(
        self,
        workspace_id: str,
        copy: Path,
        table_path: Path,
        columns: tuple[str, ...],
        rows: int,
        step_version: str,
        record: Callable[[Artifact, Artifact], object],
        *,
        active_client: str | None,
        cancel: CancelCheck | None = None,
    ) -> tuple[Artifact, Artifact]:
        """Store the source copy and the parsed table, both staged in the scratch folder,
        as two artifacts of one dataset, with the import record, in one commit."""
        dataset_id = new_id("ds")
        source = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": dataset_id,
                "classification": Classification.RAW_RESTRICTED,
                "sha256": sha256_file(copy),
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
                "sha256": sha256_file(table_path),
                "schema_hash": _schema_hash((LINEAGE_COLUMN, *columns)),
                "row_count": rows,
                "parent_id": source.id,
                "step_version": step_version,
                "created_at": self._now(),
            },
        )
        _stop_if_cancelled(cancel)
        self._workspaces.add_artifacts(
            workspace_id,
            (StagedArtifact(source, copy), StagedArtifact(table, table_path)),
            (record(source, table),),
            active_client=active_client,
        )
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
        cancel: CancelCheck | None = None,
    ) -> XlsxImport:
        """Read one sheet of the workbook at ``source_path`` and store it in the workspace.
        A refused or cancelled workbook stores nothing."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        folder = workspace.folder
        needs = import_needs(
            source_path.stat().st_size, transcoded=False, physical=physical(self._resources)
        )
        guard(self._resources, needs, Path(folder), "import")
        token = new_id("imp")
        with self._store.database(folder):
            scratch = self._store.scratch(folder)
            copy = scratch / f"{token}.xlsx"
            table_path = scratch / f"{token}.parquet"
            try:
                shutil.copyfile(source_path, copy)
                _stop_if_cancelled(cancel)
                parsed = parse_xlsx(copy, table_path, options)
                _stop_if_cancelled(cancel)
                source, table = self._commit_pair(
                    workspace.id,
                    copy,
                    table_path,
                    parsed.columns,
                    parsed.rows,
                    XLSX_STEP_VERSION,
                    lambda source, table: parse_contract(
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
                    active_client=active_client,
                    cancel=cancel,
                )
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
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
        self,
        workspace_id: str,
        source_path: Path,
        *,
        active_client: str | None,
        cancel: CancelCheck | None = None,
    ) -> ParquetImport:
        """Read the Parquet file at ``source_path`` with every value as text and store it in
        the workspace. A refused or cancelled file stores nothing."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        folder = workspace.folder
        needs = import_needs(
            source_path.stat().st_size, transcoded=False, physical=physical(self._resources)
        )
        guard(self._resources, needs, Path(folder), "import")
        token = new_id("imp")
        with self._store.database(folder) as con:
            scratch = self._store.scratch(folder)
            copy = scratch / f"{token}.source.parquet"
            table_path = scratch / f"{token}.parquet"
            try:
                shutil.copyfile(source_path, copy)
                _stop_if_cancelled(cancel)
                parsed = parse_parquet(con, copy, table_path)
                _stop_if_cancelled(cancel)
                source, table = self._commit_pair(
                    workspace.id,
                    copy,
                    table_path,
                    parsed.columns,
                    parsed.rows,
                    PARQUET_STEP_VERSION,
                    lambda source, table: parse_contract(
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
                    active_client=active_client,
                    cancel=cancel,
                )
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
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
