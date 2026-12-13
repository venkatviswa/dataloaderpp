"""The import service (INT-009): a CSV becomes two immutable artifacts.

The file is copied into the workspace's scratch folder, so the parse reads a copy that
cannot change under it, and the workspace database never reads outside its own folder.
The source bytes and the parsed table are stored as ``RAW_RESTRICTED`` artifacts, the
table's parent being the source. ``state.sqlite`` keeps the options, checksum and counts,
never the file name, a column name or a value (ENC-06). Log events carry IDs and counts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.imports import CsvImport, CsvOptions, ImportRecord, ImportStore
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN, parse_csv

STEP_VERSION: Final = "csv_import/1"
_LOGGER = logging.getLogger("dataloaderpp.imports")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _schema_hash(columns: tuple[str, ...]) -> str:
    """Checksum of the column list; the names themselves are never stored."""
    return hashlib.sha256(json.dumps(list(columns)).encode("utf-8")).hexdigest()


class ImportService:
    """Import CSV files into a workspace of the active client."""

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
                shutil.copyfile(source_path, copy)
                content = copy.read_bytes()
                parsed = parse_csv(con, copy, table_path, options)
                table_bytes = table_path.read_bytes()
            finally:
                copy.unlink(missing_ok=True)
                table_path.unlink(missing_ok=True)
        dataset_id = new_id("ds")
        source = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": dataset_id,
                "classification": Classification.RAW_RESTRICTED,
                "sha256": hashlib.sha256(content).hexdigest(),
                "schema_hash": _schema_hash(parsed.columns),
                "row_count": parsed.rows,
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
                "schema_hash": _schema_hash((LINEAGE_COLUMN, *parsed.columns)),
                "row_count": parsed.rows,
                "parent_id": source.id,
                "step_version": STEP_VERSION,
                "created_at": self._now(),
            },
        )
        self._workspaces.add_artifact(workspace.id, source, content, active_client=active_client)
        self._workspaces.add_artifact(workspace.id, table, table_bytes, active_client=active_client)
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
            dataset_id=dataset_id,
            source=source,
            table=table,
            rows=parsed.rows,
            columns=parsed.columns,
            rejected=parsed.rejected,
        )
