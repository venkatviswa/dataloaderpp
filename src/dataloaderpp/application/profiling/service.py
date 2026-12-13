"""The profile service (INT-011): profile a parsed table and keep the result.

Only a table made by the CSV import step or by a transform (INT-015) can be profiled. Its bytes are read through the
workspace service, which checks the checksum, copied into the workspace ``tmp/`` and
profiled in the workspace's locked DuckDB. The profile is stored as a
``DERIVED_RESTRICTED`` JSON artifact whose parent is the table. It may hold record values
when asked, so it never goes into ``state.sqlite`` or a log line (ENC-06).
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.profiling import (
    DatasetProfile,
    ProfileNotATableError,
    ProfileOptions,
    ProfileStore,
)
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.engines.profiling import profile_table

STEP_VERSION: Final = "profile/1"
_SCHEMA_HASH: Final = hashlib.sha256(STEP_VERSION.encode("utf-8")).hexdigest()
_LOGGER = logging.getLogger("dataloaderpp.profiling")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class ProfileResult:
    profile: DatasetProfile
    artifact: Artifact


class ProfileService:
    """Profile table artifacts in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ProfileStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def profile(
        self,
        workspace_id: str,
        artifact_id: str,
        options: ProfileOptions,
        *,
        active_client: str | None,
    ) -> ProfileResult:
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
            raise ProfileNotATableError
        content = self._workspaces.read_artifact(
            workspace.id, table.id, active_client=active_client
        )
        with self._store.database(workspace.folder) as con:
            path = self._store.scratch(workspace.folder) / f"{new_id('prof')}.parquet"
            try:
                path.write_bytes(content)
                profile = profile_table(con, path, options)
            finally:
                path.unlink(missing_ok=True)
        payload = profile.model_dump_json().encode("utf-8")
        artifact = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": table.dataset_id,
                "classification": Classification.DERIVED_RESTRICTED,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "schema_hash": _SCHEMA_HASH,
                "row_count": profile.rows,
                "parent_id": table.id,
                "step_version": STEP_VERSION,
                "created_at": self._now(),
            },
        )
        self._workspaces.add_artifact(workspace.id, artifact, payload, active_client=active_client)
        log_event(
            self._logger,
            logging.INFO,
            "profile.created",
            workspace_id=workspace.id,
            table_artifact_id=table.id,
            profile_artifact_id=artifact.id,
            rows=profile.rows,
            columns=len(profile.columns),
            sampled=profile.method.kind == "sampled",
            include_values=options.include_values,
        )
        return ProfileResult(profile=profile, artifact=artifact)
