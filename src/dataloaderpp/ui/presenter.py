"""The shell presenter (INT-012, GUI-01): the desktop shell's only link to the services.

Every rule the shell shows lives here or in the services, never in a widget, so it is
tested without Qt. Recents and workspace names come from ``registry.sqlite`` for the
active client only (STO-08); preferences go through the INT-008 store, with the STO-04
order (a ``DLPP_*`` variable beats the file).
"""

from __future__ import annotations

import base64
import binascii
import builtins
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final, Protocol

from dataloaderpp.application.workspaces import CreatedWorkspace, OpenedWorkspace
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.preferences import Preferences, Theme, resolve_setting
from dataloaderpp.core.registry import Client, RecentEntry, RecentKind
from dataloaderpp.core.workspace import (
    Retention,
    Workspace,
    WorkspaceScopeError,
    WorkspaceWarning,
)

UNASSIGNED: Final = "Unassigned"
_MAX_BLOB: Final = 16_384
_RETENTION: Final = {Retention.KEEP: "Keep files", Retention.DELETE_ON_CLOSE: "Delete on close"}


class RegistryPort(Protocol):
    def list_clients(self, *, include_archived: bool = False) -> list[Client]: ...
    def get_client(self, client_id: str) -> Client: ...
    def list_recents(self, client_id: str | None) -> list[RecentEntry]: ...
    def clear_recents(self, client_id: str | None) -> int: ...
    def clear_all_recents(self) -> int: ...
    def remember_recents(self) -> bool: ...
    def set_remember_recents(self, *, enabled: bool) -> None: ...


class WorkspacePort(Protocol):
    def create(self, client_id: str | None, display_name: str) -> CreatedWorkspace: ...
    def get(self, workspace_id: str, *, active_client: str | None) -> Workspace: ...
    def list(self, client_id: str | None, *, include_archived: bool = False) -> list[Workspace]: ...
    def open(self, workspace_id: str, *, active_client: str | None) -> OpenedWorkspace: ...
    def close(self, workspace_id: str, *, active_client: str | None) -> int: ...
    def assign(self, workspace_id: str, client_id: str) -> Workspace: ...
    def list_artifacts(
        self, workspace_id: str, *, active_client: str | None
    ) -> builtins.list[Artifact]: ...


class LoadedPreferencesLike(Protocol):
    @property
    def preferences(self) -> Preferences: ...


class PreferencesPort(Protocol):
    def load(self) -> LoadedPreferencesLike: ...
    def save(self, preferences: Preferences) -> None: ...
    def reset(self) -> bool: ...


class DiskState(StrEnum):
    NOT_CHECKED = "not_checked"
    NOT_CONFIRMED = "not_confirmed"
    CONFIRMED = "confirmed"


_DISK_TEXT: Final = {
    DiskState.NOT_CHECKED: "Disk encryption: not checked yet",
    DiskState.NOT_CONFIRMED: "Warning: disk encryption not detected",
    DiskState.CONFIRMED: "Disk encryption detected",
}


def disk_text(state: DiskState) -> str:
    """The status-bar words for the disk check (ENC-01, DEC-04): text, never color alone."""
    return _DISK_TEXT[state]


@dataclass(frozen=True, slots=True)
class ClientChoice:
    client_id: str | None
    label: str


@dataclass(frozen=True, slots=True)
class WorkspaceRow:
    workspace_id: str
    name: str
    opened: str
    datasets: int
    state: str


@dataclass(frozen=True, slots=True)
class WorkspaceDetails:
    workspace_id: str
    name: str
    client: str
    datasets: int
    retention: str
    opened: str


def _when(moment: datetime) -> str:
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


class ShellPresenter:
    """What the shell shows and does, over injected services (GUI-01, GUI-02)."""

    def __init__(
        self,
        registry: RegistryPort,
        workspaces: WorkspacePort,
        preferences: PreferencesPort,
        *,
        loaded: Preferences,
        environ: Mapping[str, str],
    ) -> None:
        self._registry = registry
        self._workspaces = workspaces
        self._store = preferences
        self._prefs = loaded
        self._environ = dict(environ)
        self._active: str | None = None
        self._location: tuple[str | None, str | None] = (None, None)
        self._open: tuple[str, str | None] | None = None
        self._open_name: str | None = None
        self._disk = DiskState.NOT_CHECKED

    @property
    def registry(self) -> RegistryPort:
        """The registry the shell was given; the Environment Manager uses it too (INT-013)."""
        return self._registry

    # Clients and context

    def clients(self) -> list[ClientChoice]:
        choices = [ClientChoice(c.id, c.display_name) for c in self._registry.list_clients()]
        return [*choices, ClientChoice(None, UNASSIGNED)]

    @property
    def active_client(self) -> str | None:
        return self._active

    def select_client(self, client_id: str | None) -> None:
        if client_id is not None:
            self._registry.get_client(client_id)
        if client_id != self._active:
            self._location = (None, None)
        self._active = client_id

    def set_location(self, family: str | None, environment: str | None) -> None:
        """What the Environment Manager has selected under the active client (ENV-08: it
        changes the breadcrumb only, never a job, mapping or workspace)."""
        self._location = (family, environment)

    def _label(self, client_id: str | None) -> str:
        return (
            UNASSIGNED if client_id is None else self._registry.get_client(client_id).display_name
        )

    def active_label(self) -> str:
        return self._label(self._active)

    def breadcrumb(self) -> str:
        if self._active is None:
            return f"{UNASSIGNED} / Offline workspaces"
        family, environment = self._location
        return (
            f"{self.active_label()} / {family or 'No org selected'} / "
            f"{environment or 'No environment'}"
        )

    # Workspaces

    @property
    def open_workspace_id(self) -> str | None:
        return None if self._open is None else self._open[0]

    @property
    def open_workspace_scope(self) -> str | None:
        """The client the open workspace belongs to (``None`` for Unassigned)."""
        return None if self._open is None else self._open[1]

    @property
    def open_workspace_name(self) -> str | None:
        return None if self._open is None else self._open_name

    @property
    def disk_state(self) -> DiskState:
        return self._disk

    def _scope(self, workspace_id: str) -> tuple[Workspace, str | None]:
        """The workspace and the scope it lives in: the active client, or Unassigned."""
        try:
            return self._workspaces.get(workspace_id, active_client=self._active), self._active
        except WorkspaceScopeError:
            if self._active is None:
                raise
        return self._workspaces.get(workspace_id, active_client=None), None

    def _last_opened(self, workspace_id: str, scope: str | None) -> datetime | None:
        times = [
            entry.opened_at
            for entry in self._registry.list_recents(scope)
            if entry.kind is RecentKind.WORKSPACE and entry.ref_id == workspace_id
        ]
        return max(times, default=None)

    def _row(self, workspace: Workspace, scope: str | None) -> WorkspaceRow:
        opened = self._last_opened(workspace.id, scope)
        return WorkspaceRow(
            workspace_id=workspace.id,
            name=workspace.display_name,
            opened="" if opened is None else _when(opened),
            datasets=len(self._workspaces.list_artifacts(workspace.id, active_client=scope)),
            state="Open" if workspace.id == self.open_workspace_id else "Closed",
        )

    def recents(self) -> list[WorkspaceRow]:
        """The active client's recent workspaces, newest first, each once."""
        rows: list[WorkspaceRow] = []
        seen: set[str] = set()
        entries = sorted(
            self._registry.list_recents(self._active), key=lambda e: e.opened_at, reverse=True
        )
        for entry in entries:
            if entry.kind is not RecentKind.WORKSPACE or entry.ref_id is None:
                continue
            if entry.ref_id in seen:
                continue
            seen.add(entry.ref_id)
            try:
                workspace = self._workspaces.get(entry.ref_id, active_client=self._active)
            except DataLoaderError:
                continue
            if workspace.active:
                rows.append(self._row(workspace, self._active))
        return rows

    def unassigned(self) -> list[WorkspaceRow]:
        return [self._row(w, None) for w in self._workspaces.list(None)]

    def details(self, workspace_id: str) -> WorkspaceDetails:
        workspace, scope = self._scope(workspace_id)
        opened = self._last_opened(workspace.id, scope)
        return WorkspaceDetails(
            workspace_id=workspace.id,
            name=workspace.display_name,
            client=self._label(workspace.client_id),
            datasets=len(self._workspaces.list_artifacts(workspace.id, active_client=scope)),
            retention=_RETENTION[workspace.retention],
            opened="Never" if opened is None else _when(opened),
        )

    def create_workspace(self, name: str) -> WorkspaceRow:
        created = self._workspaces.create(self._active, name)
        return self._row(created.workspace, self._active)

    def _close_open(self) -> None:
        if self._open is not None:
            workspace_id, scope = self._open
            self._open = None
            self._workspaces.close(workspace_id, active_client=scope)

    def open_workspace(self, workspace_id: str) -> WorkspaceRow:
        """Open a workspace (closing the one open before) and note the disk check."""
        workspace, scope = self._scope(workspace_id)
        self._close_open()
        opened = self._workspaces.open(workspace.id, active_client=scope)
        self._open = (workspace.id, scope)
        self._open_name = opened.workspace.display_name
        not_confirmed = WorkspaceWarning.VOLUME_NOT_CONFIRMED in opened.warnings
        self._disk = DiskState.NOT_CONFIRMED if not_confirmed else DiskState.CONFIRMED
        return self._row(opened.workspace, scope)

    def assign(self, workspace_id: str, client_id: str) -> None:
        if self.open_workspace_id == workspace_id:
            self._close_open()
        self._workspaces.assign(workspace_id, client_id)

    def shutdown(self) -> None:
        self._close_open()

    # Recents settings (STO-08)

    def remember_recents(self) -> bool:
        return self._registry.remember_recents()

    def set_remember_recents(self, *, enabled: bool) -> None:
        self._registry.set_remember_recents(enabled=enabled)

    def clear_recents(self) -> int:
        return self._registry.clear_recents(self._active)

    def clear_all_recents(self) -> int:
        return self._registry.clear_all_recents()

    # Preferences (STO-02, STO-04)

    @property
    def preferences(self) -> Preferences:
        return self._prefs

    @property
    def theme(self) -> Theme:
        value = resolve_setting(
            "appearance.theme", option=None, environ=self._environ, preferences=self._prefs
        ).value
        return Theme(value)

    @property
    def theme_from_environment(self) -> bool:
        return bool(self._environ.get("DLPP_APPEARANCE_THEME"))

    def _save(self, preferences: Preferences) -> None:
        self._store.save(preferences)
        self._prefs = preferences

    def set_theme(self, theme: Theme) -> Theme:
        self._save(self._prefs.with_setting("appearance.theme", theme.value))
        return self.theme

    def window_state(self) -> tuple[bytes | None, bytes | None]:
        window = self._prefs.window
        return _decode(window.geometry), _decode(window.state)

    def save_window(self, geometry: bytes, state: bytes) -> None:
        """Save the window's size and layout as Base64; a blob too big for the schema is
        skipped rather than failing the close."""
        encoded = [base64.b64encode(blob).decode("ascii") for blob in (geometry, state)]
        if any(len(text) > _MAX_BLOB for text in encoded):
            return
        updated = self._prefs.with_setting("window.geometry", encoded[0]).with_setting(
            "window.state", encoded[1]
        )
        self._save(updated)

    def reset_preferences(self) -> bool:
        """Delete ``preferences.toml`` and nothing else (STO-02)."""
        removed = self._store.reset()
        self._prefs = Preferences()
        return removed


def _decode(text: str | None) -> bytes | None:
    if not text:
        return None
    try:
        return base64.b64decode(text, validate=True)
    except binascii.Error, ValueError:
        return None
