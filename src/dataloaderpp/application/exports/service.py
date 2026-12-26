"""The export service (INT-019, PREP-09, SQL-09).

The table is read through the workspace service, which checks its checksum, and copied into
the workspace's ``tmp/`` while the workspace lock is held; the engine writes the file where
the user chose. A manifest goes beside it as ``<file>.manifest.json``. ``state.sqlite`` and
the log get IDs, the format and counts; never the path, which can name a client (STO-09),
and never a value. An export carries the ``unmasked`` warning unless the table is an approved
masked table. In a strict privacy workspace only such a table (or Validate's clean rows or a
retry table cut from one) can be exported; anything else is refused before a file is
written (INT-151, SPEC SQL-09, NBK-02).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.exports import (
    ExportExistsError,
    ExportFormat,
    ExportManifest,
    ExportNotATableError,
    ExportRecord,
    ExportStore,
    ExportWarning,
)
from dataloaderpp.core.models import new_id
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.soql import QuerySource
from dataloaderpp.engines.export import export_table

MANIFEST_SUFFIX: Final = ".manifest.json"
_LOGGER = logging.getLogger("dataloaderpp.exports")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class ExportRun:
    path: Path
    manifest_path: Path
    manifest: ExportManifest

    @property
    def warnings(self) -> tuple[ExportWarning, ...]:
        return self.manifest.warnings


class ExportRelease(Protocol):
    """The strict privacy check (``StrictReleaseService.check_export``)."""

    def check_export(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> bool: ...


class ExportService:
    """Export tables from a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ExportStore,
        *,
        release: ExportRelease | None = None,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._release = release
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def export(
        self,
        workspace_id: str,
        artifact_id: str,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
        overwrite: bool = False,
        source: QuerySource | None = None,
    ) -> ExportRun:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        table = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == artifact_id
            ),
            None,
        )
        if table is None or not is_table(table.step_version):
            raise ExportNotATableError
        # INT-151: refused here, before any file, in a strict workspace; True when masked.
        masked = self._release is not None and self._release.check_export(
            workspace.id, table.id, active_client=active_client
        )
        target = Path(path).absolute()
        manifest_path = target.with_name(f"{target.name}{MANIFEST_SUFFIX}")
        if manifest_path.exists() and not overwrite:
            raise ExportExistsError
        export_id = new_id("exp")
        with self._store.database(workspace.folder):
            table_path = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            result = export_table(table_path, target, fmt, overwrite=overwrite)
        manifest = parse_contract(
            ExportManifest,
            {
                "export_id": export_id,
                "artifact_id": table.id,
                "artifact_sha256": table.sha256,
                "classification": table.classification,
                "format": fmt,
                "file_sha256": result.sha256,
                "rows": result.rows,
                "columns": result.columns,
                "columns_excluded": result.columns_excluded,
                "created_at": self._now(),
                "source": source,
                "warnings": () if masked else (ExportWarning.UNMASKED,),
            },
        )
        partial = manifest_path.with_name(f".{manifest_path.name}.dlpp-partial")
        try:
            partial.write_text(
                manifest.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8"
            )
            partial.replace(manifest_path)
        finally:
            partial.unlink(missing_ok=True)
        self._store.record_export(
            workspace.folder,
            parse_contract(
                ExportRecord,
                {
                    "export_id": export_id,
                    "artifact_id": table.id,
                    "artifact_sha256": table.sha256,
                    "format": fmt,
                    "rows": result.rows,
                    "column_count": len(result.columns),
                    "columns_excluded": result.columns_excluded,
                    "file_sha256": result.sha256,
                    "created_at": manifest.created_at,
                },
            ),
        )
        log_event(
            self._logger,
            logging.INFO,
            "export.written",
            workspace_id=workspace.id,
            artifact_id=table.id,
            export_id=export_id,
            format=Safe(fmt.value),
            rows=result.rows,
            column_count=len(result.columns),
            columns_excluded=result.columns_excluded,
        )
        return ExportRun(path=target, manifest_path=manifest_path, manifest=manifest)
