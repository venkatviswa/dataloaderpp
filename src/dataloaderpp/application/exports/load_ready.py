"""The load-ready CSV (INT-149): Validate's ready rows as the exact Bulk 2.0 CSV our own load
would send, for people who load with another tool.

The rows are the ones Validate keeps as clean (blocked rows and rows set aside are left
out, never written with a guess), stored as a table first so the file has a parent in the
workspace. The file has Salesforce field names as headers, the mapping and its transforms
applied, UTF-8 and commas, and ``#N/A`` where the mapping clears a field on an update or
upsert. A manifest goes beside it as ``<name>.manifest.json``, with the rows left out and
why, and a note on the Data Loader settings to use. Nothing is sent to Salesforce.

A strict privacy workspace lets the file out only for an approved masked table (or its
clean or retry rows) whose mapping passes the strict checks a load runs, with the refusal a
load gets. ``state.sqlite`` and the log get IDs, counts and checksums; never the path,
which can name a client (STO-09), and never a value.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.validation import ValidationRun, ValidationService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.exports import (
    ExportExistsError,
    ExportFolderMissingError,
    ExportFormat,
    ExportRecord,
    ExportStore,
    ExportWarning,
    LoadReadyManifest,
    LoadReadyNothingError,
)
from dataloaderpp.core.load_settings import LoadSettings
from dataloaderpp.core.mapping import Mapping as FieldMapping
from dataloaderpp.core.mapping import mapping_sha256
from dataloaderpp.core.models import new_id
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.validation_runs import ValidationNothingToKeepError
from dataloaderpp.engines.serialization import write_bulk_csv

MANIFEST_SUFFIX: Final = ".manifest.json"
LOAD_READY_SUFFIX: Final = ".load-ready.csv"
_LOGGER: Final = logging.getLogger("dataloaderpp.exports")
#: The file is one CSV: no split by record count or size.
_ONE_FILE: Final = LoadSettings(insert_nulls=True)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def manifest_path_for(target: Path) -> Path:
    """``contacts.csv`` gets ``contacts.manifest.json`` beside it."""
    return target.with_suffix(MANIFEST_SUFFIX)


class LoadReadyRelease(Protocol):
    """The strict privacy checks a file out of the workspace runs (INT-143, INT-151)."""

    def check_export(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> bool: ...

    def check_mapping(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping: FieldMapping,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class LoadReadyRun:
    path: Path
    manifest_path: Path
    manifest: LoadReadyManifest


class LoadReadyService:
    """Write a validation run's ready rows as a load-ready CSV."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        validation: ValidationService,
        mappings: MappingService,
        store: ExportStore,
        *,
        release: LoadReadyRelease | None = None,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._validation = validation
        self._mappings = mappings
        self._store = store
        self._release = release
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def ready_rows(self, run: ValidationRun) -> int:
        """How many rows the file would hold: not blocked and not set aside."""
        summary = run.summary
        return max(summary.rows - summary.rows_blocked - summary.rows_excluded, 0)

    def write(
        self,
        run: ValidationRun,
        describe: ObjectDescribe,
        path: str,
        *,
        active_client: str | None,
        overwrite: bool = False,
    ) -> LoadReadyRun:
        """Keep the run's clean rows and write them as the load-ready CSV, with its
        manifest. Refused with nothing written when no row is ready, when a file of that
        name is there (unless ``overwrite``), or when a strict workspace's checks fail."""
        workspace = self._workspaces.get(run.workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        target = Path(path).absolute()
        manifest_path = manifest_path_for(target)
        if not target.parent.is_dir():
            raise ExportFolderMissingError
        if not overwrite and (target.exists() or manifest_path.exists()):
            raise ExportExistsError
        if self._release is not None:
            self._release.check_export(workspace.id, run.table.id, active_client=active_client)
        if self.ready_rows(run) == 0:
            raise LoadReadyNothingError
        try:
            kept = self._validation.keep_clean(run, active_client=active_client)
        except ValidationNothingToKeepError:
            raise LoadReadyNothingError from None
        clean = kept.table
        if self._release is not None:
            self._release.check_export(workspace.id, clean.id, active_client=active_client)
            self._release.check_mapping(
                workspace.id, clean.id, run.mapping, describe, active_client=active_client
            )
        owners = self._mappings.tables_for(workspace.id, run.mapping, active_client=active_client)
        export_id = new_id("exp")
        partial = target.with_name(f".{target.name}.dlpp-partial")
        try:
            with self._store.database(workspace.folder):
                table_path = self._workspaces.artifact_path(
                    workspace.id, clean.id, active_client=active_client
                )
                written = write_bulk_csv(
                    table_path, run.mapping, describe, _ONE_FILE, partial, owners
                )
            manifest = parse_contract(
                LoadReadyManifest,
                {
                    "export_id": export_id,
                    "source_artifact_id": run.table.id,
                    "source_sha256": run.table.sha256,
                    "artifact_id": clean.id,
                    "artifact_sha256": clean.sha256,
                    "run_id": run.run_id,
                    "object": run.mapping.object,
                    "operation": run.mapping.operation,
                    "external_id_field": run.mapping.external_id_field,
                    "mapping_id": run.mapping.mapping_id,
                    "mapping_version": run.summary.mapping_version,
                    "mapping_sha256": mapping_sha256(run.mapping),
                    "lookups": run.summary.lookups,
                    "file_sha256": written.sha256,
                    "rows": written.rows,
                    "rows_left_out": kept.manifest.rows_left_out,
                    "left_out": kept.manifest.left_out,
                    "headers": list(written.headers),
                    "warnings": self._warnings(workspace.id, clean.id, active_client),
                    "created_at": self._now(),
                },
            )
            self._write_manifest(manifest_path, manifest)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        self._record(workspace.folder, manifest)
        log_event(
            self._logger,
            logging.INFO,
            "export.load_ready.written",
            workspace_id=workspace.id,
            artifact_id=clean.id,
            source_artifact_id=run.table.id,
            run_id=run.run_id,
            export_id=export_id,
            rows=manifest.rows,
            rows_left_out=manifest.rows_left_out,
            column_count=len(manifest.headers),
        )
        return LoadReadyRun(path=target, manifest_path=manifest_path, manifest=manifest)

    def _warnings(
        self, workspace_id: str, artifact_id: str, active_client: str | None
    ) -> tuple[ExportWarning, ...]:
        """``unmasked`` unless the strict checks passed the table as masked."""
        if self._release is not None and self._release.check_export(
            workspace_id, artifact_id, active_client=active_client
        ):
            return ()
        return (ExportWarning.UNMASKED,)

    @staticmethod
    def _write_manifest(manifest_path: Path, manifest: LoadReadyManifest) -> None:
        partial = manifest_path.with_name(f".{manifest_path.name}.dlpp-partial")
        try:
            partial.write_text(
                manifest.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8"
            )
            partial.replace(manifest_path)
        finally:
            partial.unlink(missing_ok=True)

    def _record(self, folder: str, manifest: LoadReadyManifest) -> None:
        self._store.record_export(
            folder,
            parse_contract(
                ExportRecord,
                {
                    "export_id": manifest.export_id,
                    "artifact_id": manifest.artifact_id,
                    "artifact_sha256": manifest.artifact_sha256,
                    "format": ExportFormat.CSV,
                    "rows": manifest.rows,
                    "column_count": len(manifest.headers),
                    "columns_excluded": 0,
                    "file_sha256": manifest.file_sha256,
                    "created_at": manifest.created_at,
                },
            ),
        )


__all__ = [
    "LOAD_READY_SUFFIX",
    "LoadReadyRelease",
    "LoadReadyRun",
    "LoadReadyService",
    "manifest_path_for",
]
