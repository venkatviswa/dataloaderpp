"""The preview service (INT-014): list a workspace's tables and open one for the grid.

A table is read through the workspace service, which checks the active client and the
artifact's checksum, and held in memory as text. The newest stored profile of that table
(INT-011) comes with it, for the column headers and the profile panel. Nothing is written,
and log lines carry IDs and counts only (§13).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from dataloaderpp.application.profiling import STEP_VERSION as PROFILE_STEP
from dataloaderpp.application.transforms import RECIPE_PREFIX, STEP_PREFIX, is_table
from dataloaderpp.application.transforms.service import IMPORT_STEPS, MASK_PREFIX, RETRY_PREFIX
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.preview import ColumnFormats, GridPage, GridQuery, TableChoice, TableKind
from dataloaderpp.core.profiling import DatasetProfile, ProfileNotATableError
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.validation_runs import CLEAN_STEP, ISSUES_STEP
from dataloaderpp.engines.preview import TableFrame, column_formats, load_table, page

_LOGGER = logging.getLogger("dataloaderpp.preview")


def _kind(step: str) -> TableKind:
    if step in IMPORT_STEPS:
        return TableKind.IMPORTED
    if step.startswith(RECIPE_PREFIX):
        return TableKind.RECIPE
    if step.startswith(RETRY_PREFIX):
        return TableKind.RETRY
    if step.startswith(STEP_PREFIX):
        return TableKind.TRANSFORMED
    if step == CLEAN_STEP:
        return TableKind.CLEAN
    if step == ISSUES_STEP:
        return TableKind.ISSUES
    if step.startswith(MASK_PREFIX):
        return TableKind.MASKED
    raise ProfileNotATableError


@dataclass(frozen=True, slots=True)
class TablePreview:
    """One open table: its columns, its row count, its newest profile and its pages."""

    artifact_id: str
    profile: DatasetProfile | None
    table: TableFrame

    @property
    def columns(self) -> tuple[str, ...]:
        return self.table.columns

    @property
    def rows(self) -> int:
        return self.table.rows

    def page(self, query: GridQuery) -> GridPage:
        return page(self.table, query)

    def formats(self, column: str, *, limit: int = 5) -> ColumnFormats:
        return column_formats(self.table, column, limit=limit)


def preview_table(
    artifact_id: str, content: bytes | Path, profile: DatasetProfile | None
) -> TablePreview:
    """Hold a table for paging, read from its Parquet bytes or its file."""
    return TablePreview(artifact_id=artifact_id, profile=profile, table=load_table(content))


class PreviewService:
    """Tables of a workspace of the active client, for the Data page."""

    def __init__(
        self, workspaces: WorkspaceService, *, logger: logging.Logger | None = None
    ) -> None:
        self._workspaces = workspaces
        self._logger = logger if logger is not None else _LOGGER

    def _artifacts(self, workspace_id: str, active_client: str | None) -> list[Artifact]:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        return self._workspaces.list_artifacts(workspace.id, active_client=active_client)

    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        """The workspace's tables, newest first."""
        tables = [
            a for a in self._artifacts(workspace_id, active_client) if is_table(a.step_version)
        ]
        tables.sort(key=lambda a: (a.created_at, a.id), reverse=True)
        return tuple(
            TableChoice(
                artifact_id=a.id,
                kind=_kind(a.step_version or ""),
                rows=a.row_count,
                created_at=a.created_at,
            )
            for a in tables
        )

    def open(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> TablePreview:
        """Read a table and its newest profile into memory."""
        artifacts = self._artifacts(workspace_id, active_client)
        table = next((a for a in artifacts if a.id == artifact_id), None)
        if table is None or not is_table(table.step_version):
            raise ProfileNotATableError
        content = self._workspaces.artifact_path(
            workspace_id, table.id, active_client=active_client
        )
        profiles = sorted(
            (a for a in artifacts if a.step_version == PROFILE_STEP and a.parent_id == table.id),
            key=lambda a: (a.created_at, a.id),
        )
        profile = None
        if profiles:
            stored = self._workspaces.read_artifact(
                workspace_id, profiles[-1].id, active_client=active_client
            )
            profile = DatasetProfile.model_validate_json(stored)
        preview = preview_table(table.id, content, profile)
        log_event(
            self._logger,
            logging.INFO,
            "preview.opened",
            workspace_id=workspace_id,
            table_artifact_id=table.id,
            profile_artifact_id=profiles[-1].id if profiles else None,
            rows=preview.rows,
            columns=len(preview.columns),
        )
        return preview
