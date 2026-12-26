"""The workspace service (INT-007): the rules over the workspace ports.

Every call that touches a workspace names the active client (``None`` for Unassigned). A
workspace of any other scope is refused as if it did not exist (ENV-09). Opening checks
the folder's ``state.sqlite`` against the index (STO-06), empties ``tmp/`` (STO-07),
records a recent (STO-08) and returns the ENC-01 warning when the volume is not confirmed
encrypted. Log events carry IDs, kinds and counts only, never a name or a path.

A strict privacy workspace (its own setting or its client's, INT-143) is refused unless its
volume is confirmed encrypted; unknown counts as not (ENC-01, INT-147). It is sealed the
first time it is used strict, so its stored files are encrypted with a key in the OS
keyring and its DuckDB database stays in memory (DEC-04). Sealing is never undone: turning
strict privacy off later keeps the files encrypted and still readable with the key.
"""

from __future__ import annotations

import builtins
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RecentKind, RegistryArchivedError, RegistryStatus
from dataloaderpp.core.workspace import (
    Retention,
    StagedArtifact,
    StrictStorage,
    StrictVolumeError,
    VolumeProbe,
    VolumeStatus,
    Workspace,
    WorkspaceIndex,
    WorkspaceLocation,
    WorkspaceMismatchError,
    WorkspaceScopeError,
    WorkspaceState,
    WorkspaceStore,
    WorkspaceWarning,
    new_workspace_id,
)

_LOGGER = logging.getLogger("dataloaderpp.workspace")
_STATE_VERSION = 1


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class CreatedWorkspace:
    workspace: Workspace
    warnings: tuple[WorkspaceWarning, ...]


@dataclass(frozen=True, slots=True)
class OpenedWorkspace:
    workspace: Workspace
    warnings: tuple[WorkspaceWarning, ...]
    recovered: int


class WorkspaceService:
    """Create, list, open, close and archive workspaces; store and read artifacts."""

    def __init__(
        self,
        index: WorkspaceIndex,
        registry: RegistryService,
        store: WorkspaceStore,
        volume: VolumeProbe,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._index = index
        self._registry = registry
        self._store = store
        self._volume = volume
        self._now = now
        self._logger = logger if logger is not None else _LOGGER
        self._volumes: dict[str, VolumeStatus] = {}

    def _log(self, event: str, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"workspace.{event}", **fields)

    def _check_client(self, client_id: str | None) -> None:
        if client_id is not None and not self._registry.get_client(client_id).active:
            raise RegistryArchivedError("client")

    def _scoped(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._index.get_workspace(workspace_id)
        if workspace.client_id != active_client:
            raise WorkspaceScopeError
        return workspace

    def _active(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._scoped(workspace_id, active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def _volume_status(self, folder: str) -> VolumeStatus:
        """ENC-01, asked once per folder while this service lives."""
        if folder not in self._volumes:
            self._volumes[folder] = self._volume.check(Path(folder))
        return self._volumes[folder]

    def _strict(self, workspace: Workspace) -> bool:
        if workspace.strict_privacy:
            return True
        if workspace.client_id is None:
            return False
        return self._registry.get_client(workspace.client_id).strict_privacy

    def _strict_client(self, workspace: Workspace) -> str | None:
        """The client's name when strict privacy comes from the client, so the refusal
        names where it can be turned off (board 44)."""
        if workspace.client_id is None:
            return None
        client = self._registry.get_client(workspace.client_id)
        return client.display_name if client.strict_privacy else None

    def _guard(self, workspace: Workspace) -> None:
        """A strict workspace: refuse an unconfirmed volume, then seal it if it isn't."""
        if not self._strict(workspace):
            return
        if self._volume_status(workspace.folder) is not VolumeStatus.ENCRYPTED:
            raise StrictVolumeError(self._strict_client(workspace))
        if not self._store.sealed(workspace.folder):
            sealed = self._store.seal(workspace.folder)
            self._log("sealed", workspace_id=workspace.id, files=sealed)

    def create(
        self,
        client_id: str | None,
        display_name: str,
        *,
        folder: str | None = None,
        retention: Retention = Retention.KEEP,
    ) -> CreatedWorkspace:
        """Create a workspace for a client or for Unassigned. A chosen folder warns that
        its name is visible to the operating system and backups (STO-09)."""
        self._check_client(client_id)
        workspace_id = new_workspace_id()
        location = WorkspaceLocation.DEFAULT if folder is None else WorkspaceLocation.CUSTOM
        target = folder or self._store.default_folder(client_id, workspace_id)
        workspace = parse_contract(
            Workspace,
            {
                "id": workspace_id,
                "client_id": client_id,
                "display_name": display_name,
                "location": location,
                "folder": str(Path(target).absolute()),
                "retention": retention,
                "created_at": self._now(),
            },
        )
        self._index.add_workspace(workspace)
        self._store.create(
            workspace.folder,
            WorkspaceState(
                workspace_id=workspace.id, client_id=client_id, schema_version=_STATE_VERSION
            ),
        )
        if self._strict(workspace):  # the client is strict: seal before any data goes in
            self._store.seal(workspace.folder)
        warnings = (
            (WorkspaceWarning.CUSTOM_LOCATION_VISIBLE,)
            if location is WorkspaceLocation.CUSTOM
            else ()
        )
        self._log(
            "created",
            workspace_id=workspace.id,
            client_id=client_id,
            location=location.value,
            retention=retention.value,
        )
        return CreatedWorkspace(workspace, warnings)

    def get(self, workspace_id: str, *, active_client: str | None) -> Workspace:
        """One workspace of the active client (or of Unassigned)."""
        return self._scoped(workspace_id, active_client)

    def strict(self, workspace_id: str, *, active_client: str | None) -> bool:
        """Is strict privacy on for this workspace, by its own setting or its client's?"""
        return self._strict(self.get(workspace_id, active_client=active_client))

    def storage(
        self, data_folder: Path, active_client: str | None, *, again: bool = False
    ) -> StrictStorage:
        """Board 44: the data folder's disk and the active client's strict workspaces.
        ``again`` asks the operating system afresh (Check again)."""
        folder = str(data_folder)
        if again:
            self._volumes.pop(folder, None)
        sealed = waiting = 0
        for workspace in self.list(active_client):
            if not self._strict(workspace):
                continue
            if self._store.sealed(workspace.folder):
                sealed += 1
            else:
                waiting += 1
        return StrictStorage(self._volume_status(folder), sealed, waiting)

    def list(self, client_id: str | None, *, include_archived: bool = False) -> list[Workspace]:
        """Workspaces of the active client only (or of Unassigned)."""
        return self._index.list_workspaces(client_id, include_archived=include_archived)

    def open(self, workspace_id: str, *, active_client: str | None) -> OpenedWorkspace:
        workspace = self._active(workspace_id, active_client)
        state = self._store.read_state(workspace.folder)
        if state.workspace_id != workspace.id or state.client_id != workspace.client_id:
            raise WorkspaceMismatchError
        self._guard(workspace)
        recovered = self._store.recover(workspace.folder)
        status = self._volume_status(workspace.folder)
        warnings = (
            () if status is VolumeStatus.ENCRYPTED else (WorkspaceWarning.VOLUME_NOT_CONFIRMED,)
        )
        self._registry.record_recent(active_client, RecentKind.WORKSPACE, ref_id=workspace.id)
        self._log(
            "opened",
            workspace_id=workspace.id,
            client_id=active_client,
            recovered=recovered,
            volume=status.value,
        )
        return OpenedWorkspace(workspace, warnings, recovered)

    def add_artifact(
        self,
        workspace_id: str,
        artifact: Artifact,
        content: bytes,
        *,
        active_client: str | None,
        records: Sequence[object] = (),
    ) -> None:
        """Store small ``content`` held in memory, with any records that name it, in one
        commit. Large files are staged and stored with ``add_artifacts``."""
        workspace = self._active(workspace_id, active_client)
        self._guard(workspace)
        self._store.put_artifact(workspace.folder, artifact, content, records)
        self._log(
            "artifact_added",
            workspace_id=workspace.id,
            artifact_id=artifact.id,
            size_bytes=len(content),
        )

    def add_artifacts(
        self,
        workspace_id: str,
        staged: Sequence[StagedArtifact],
        records: Sequence[object] = (),
        *,
        active_client: str | None,
    ) -> None:
        """Store files staged in the workspace ``tmp/`` folder as artifacts, together with
        the records that name them, in one commit (INT-052): all of them or none."""
        workspace = self._active(workspace_id, active_client)
        self._guard(workspace)
        sizes = [item.path.stat().st_size for item in staged]
        self._store.commit(workspace.folder, staged, records)
        for item, size in zip(staged, sizes, strict=True):
            self._log(
                "artifact_added",
                workspace_id=workspace.id,
                artifact_id=item.artifact.id,
                size_bytes=size,
            )

    def artifact_path(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> Path:
        """The checked, read-only file of an artifact, for engines that read it in place
        (INT-052). Never write to it."""
        workspace = self._scoped(workspace_id, active_client)
        self._guard(workspace)
        return self._store.artifact_path(workspace.folder, artifact_id)

    def list_artifacts(
        self, workspace_id: str, *, active_client: str | None
    ) -> builtins.list[Artifact]:
        workspace = self._scoped(workspace_id, active_client)
        return self._store.list_artifacts(workspace.folder)

    def read_artifact(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> bytes:
        workspace = self._scoped(workspace_id, active_client)
        self._guard(workspace)
        return self._store.read_artifact(workspace.folder, artifact_id)

    def close(self, workspace_id: str, *, active_client: str | None) -> int:
        """Close the workspace. With delete-on-close, remove its artifacts and spill files
        and return how many artifacts went; otherwise keep everything and return 0."""
        workspace = self._scoped(workspace_id, active_client)
        removed = (
            self._store.purge(workspace.folder)
            if workspace.retention is Retention.DELETE_ON_CLOSE
            else 0
        )
        self._store.close_opened(workspace.folder)
        self._log("closed", workspace_id=workspace.id, removed=removed)
        return removed

    def assign(self, workspace_id: str, client_id: str) -> Workspace:
        """Give an Unassigned workspace to a client (ENV-09). A workspace in the default
        location moves under the client's folder; a chosen folder stays where it is. A
        workspace that already has a client is refused as if it did not exist."""
        workspace = self._active(workspace_id, None)
        self._check_client(client_id)
        state = self._store.read_state(workspace.folder)
        if state.workspace_id != workspace.id or state.client_id is not None:
            raise WorkspaceMismatchError
        new_folder = (
            self._store.default_folder(client_id, workspace.id)
            if workspace.location is WorkspaceLocation.DEFAULT
            else None
        )
        assigned = parse_contract(
            Workspace,
            workspace.model_dump()
            | {"client_id": client_id, "folder": new_folder or workspace.folder},
        )
        self._store.reassign(workspace.folder, client_id, new_folder)
        try:
            self._index.assign_workspace(assigned)
        except BaseException:
            self._store.reassign(assigned.folder, None, workspace.folder if new_folder else None)
            raise
        self._log("assigned", workspace_id=workspace.id, client_id=client_id)
        return assigned

    def archive(self, workspace_id: str, *, active_client: str | None) -> Workspace:
        """Archive keeps the folder and its files; the workspace leaves the list."""
        workspace = self._active(workspace_id, active_client)
        archived = parse_contract(
            Workspace,
            workspace.model_dump()
            | {"status": RegistryStatus.ARCHIVED, "archived_at": self._now()},
        )
        self._index.update_workspace(archived)
        self._log("archived", workspace_id=workspace.id)
        return archived

    def set_strict_privacy(
        self, workspace_id: str, *, on: bool, active_client: str | None
    ) -> Workspace:
        """Turn the workspace's strict privacy mode on or off (REL-03, INT-143). The
        client's own setting still counts while it is on. Turning it on needs a volume
        confirmed encrypted and seals the workspace (INT-147); off leaves it sealed."""
        workspace = self._active(workspace_id, active_client)
        changed = parse_contract(Workspace, workspace.model_dump() | {"strict_privacy": on})
        if on:
            self._guard(changed)
        self._index.update_workspace(changed)
        self._log("strict_privacy_set", workspace_id=workspace.id, on=on)
        return changed
