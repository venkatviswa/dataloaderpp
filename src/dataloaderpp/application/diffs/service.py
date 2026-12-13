"""DiffService (INT-050, CLI-02): compare two tables of one workspace.

Both tables are read through the workspace service, so their checksums are checked. The
diff is computed on copies in the workspace's ``tmp/`` and nothing is stored. The log line
carries IDs and counts, never a column name or value (ENC-06).
"""

from __future__ import annotations

import logging
from typing import Final

from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.diffs import DiffNotATableError, DiffStore, TableDiff
from dataloaderpp.core.models import Artifact, new_id
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.workspace import Workspace
from dataloaderpp.engines.diff import diff_tables

_LOGGER: Final = logging.getLogger("dataloaderpp.diffs")


class DiffService:
    """Compare tables in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: DiffStore,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._logger = logger if logger is not None else _LOGGER

    def _table(self, workspace: Workspace, artifact_id: str, active_client: str | None) -> Artifact:
        found = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == artifact_id
            ),
            None,
        )
        if found is None or not is_table(found.step_version):
            raise DiffNotATableError
        return found

    def compare(
        self,
        workspace_id: str,
        first_id: str,
        second_id: str,
        *,
        active_client: str | None,
    ) -> TableDiff:
        """Compare table ``first_id`` with table ``second_id``; store nothing."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        first = self._table(workspace, first_id, active_client)
        second = self._table(workspace, second_id, active_client)
        contents = [
            self._workspaces.read_artifact(workspace.id, table.id, active_client=active_client)
            for table in (first, second)
        ]
        token = new_id("diff")
        with self._store.database(workspace.folder):
            scratch = self._store.scratch(workspace.folder)
            paths = [scratch / f"{token}-{i}.parquet" for i in range(2)]
            try:
                for path, content in zip(paths, contents, strict=True):
                    path.write_bytes(content)
                diff = diff_tables(paths[0], paths[1])
            finally:
                for path in paths:
                    path.unlink(missing_ok=True)
        log_event(
            self._logger,
            logging.INFO,
            "diff.compared",
            workspace_id=workspace.id,
            first_artifact_id=first.id,
            second_artifact_id=second.id,
            rows_matched=diff.rows_matched,
            rows_added=diff.rows_added,
            rows_removed=diff.rows_removed,
            columns_added=len(diff.columns_added),
            columns_removed=len(diff.columns_removed),
            columns_retyped=len(diff.columns_retyped),
            cells_changed=diff.cells_changed_total,
        )
        return diff
