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
from collections.abc import Callable, Mapping, Sized
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.workspaces import CreatedWorkspace, OpenedWorkspace
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.imports import (
    CsvOptions,
    DelimiterGuess,
    Encoding,
    ImportCancelledError,
    XlsxOptions,
)
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.preferences import Encoding as FileEncoding
from dataloaderpp.core.preferences import Preferences, ResolvedSetting, Theme, resolve_setting
from dataloaderpp.core.registry import Client, RecentEntry, RecentKind
from dataloaderpp.core.workspace import (
    Retention,
    Workspace,
    WorkspaceScopeError,
    WorkspaceWarning,
)
from dataloaderpp.ui.home_view import (
    QUICK_IMPORT_SUFFIXES,
    ContinueCard,
    NoOpenWorkspaceError,
    Progress,
    QuickImportFileError,
    QuickImportReadError,
    newest_table,
    progress,
    progress_text,
    size_text,
    table_label,
    when_text,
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
    def last_client_key(self) -> str | None: ...
    def remember_client(self, client_id: str | None) -> None: ...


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
    def archive(self, workspace_id: str, *, active_client: str | None) -> Workspace: ...


class TablesPort(Protocol):
    """Saved mappings and table columns, for Home's progress and table line (INT-057)."""

    def mappings(self, workspace_id: str, *, active_client: str | None) -> Sized: ...
    def columns(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> tuple[str, ...]: ...


class ImportedLike(Protocol):
    @property
    def rows(self) -> int: ...


class ImportsPort(Protocol):
    """The import service, for Quick offline import (INT-057); ``cancel`` is asked between
    the import's steps (INT-121)."""

    def import_csv(
        self,
        workspace_id: str,
        source_path: Path,
        options: CsvOptions,
        *,
        active_client: str | None,
        cancel: Callable[[], bool] | None = None,
    ) -> ImportedLike: ...
    def import_xlsx(
        self,
        workspace_id: str,
        source_path: Path,
        options: XlsxOptions,
        *,
        active_client: str | None,
        cancel: Callable[[], bool] | None = None,
    ) -> ImportedLike: ...
    def import_parquet(
        self,
        workspace_id: str,
        source_path: Path,
        *,
        active_client: str | None,
        cancel: Callable[[], bool] | None = None,
    ) -> ImportedLike: ...
    @staticmethod
    def guess_delimiter(source_path: Path, *, encoding: Encoding, quote: str) -> DelimiterGuess: ...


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
    #: Where the workspace stands in the six steps (INT-057).
    progress: Progress | None = None


@dataclass(frozen=True, slots=True)
class WorkspaceDetails:
    workspace_id: str
    name: str
    client: str
    datasets: int
    retention: str
    opened: str
    #: How many steps are done and which is next (INT-057).
    progress: str = ""
    #: The newest table's kind, rows and columns (INT-057).
    table: str = ""
    #: The steps themselves, for where opening it goes (INT-109).
    steps: Progress | None = None
    #: Whether it is the open workspace (INT-109).
    is_open: bool = False


@dataclass(frozen=True, slots=True)
class QuickImportResult:
    row: WorkspaceRow
    rows: int


@dataclass(frozen=True, slots=True)
class ImportTarget:
    """The workspace an import goes into, fixed when the read starts (INT-121): the person
    may open another workspace while the worker reads."""

    workspace_id: str
    scope: str | None
    name: str


@dataclass(frozen=True, slots=True)
class ImportRead:
    """A quick import read on the worker: the new workspace and its rows, not yet open."""

    workspace_id: str
    rows: int


def _local_now() -> datetime:
    return datetime.now(UTC).astimezone()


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
        tables: TablesPort | None = None,
        imports: ImportsPort | None = None,
        now: Callable[[], datetime] = _local_now,
    ) -> None:
        self._registry = registry
        self._tables = tables
        self._imports = imports
        self._now = now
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
        # INT-115: the next start opens on this client.
        self._registry.remember_client(client_id)

    def start_client(self) -> str | None:
        """The client to start on (INT-115): the one picked last while it is still active,
        else the first by name."""
        choices = self.clients()
        key = self._registry.last_client_key()
        if key is not None:
            picked = key or None
            if any(choice.client_id == picked for choice in choices):
                return picked
        return choices[0].client_id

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

    def _when(self, moment: datetime) -> str:
        return when_text(moment, self._now())

    def _mapping_count(self, workspace_id: str, scope: str | None) -> int:
        if self._tables is None:
            return 0
        try:
            return len(self._tables.mappings(workspace_id, active_client=scope))
        except DataLoaderError, OSError:
            return 0

    def _strict(self, workspace: Workspace) -> bool:
        """Strict privacy is on for the workspace or its client (STO-04, INT-144)."""
        if workspace.strict_privacy:
            return True
        if workspace.client_id is None:
            return False
        try:
            return self._registry.get_client(workspace.client_id).strict_privacy
        except DataLoaderError:
            return False

    def _progress(
        self, workspace: Workspace, scope: str | None, artifacts: list[Artifact]
    ) -> Progress:
        return progress(
            (a.step_version for a in artifacts),
            mappings=self._mapping_count(workspace.id, scope),
            strict=self._strict(workspace),
        )

    def _table_line(self, workspace_id: str, scope: str | None, artifacts: list[Artifact]) -> str:
        table = newest_table(artifacts)
        if table is None:
            return "No tables yet"
        columns: int | None = None
        if self._tables is not None:
            try:
                columns = len(self._tables.columns(workspace_id, table.id, active_client=scope))
            except DataLoaderError, OSError:
                columns = None
        label = table_label(table.step_version) or "Table"
        return size_text(label, table.row_count, columns)

    def _row(self, workspace: Workspace, scope: str | None) -> WorkspaceRow:
        opened = self._last_opened(workspace.id, scope)
        artifacts = self._workspaces.list_artifacts(workspace.id, active_client=scope)
        return WorkspaceRow(
            workspace_id=workspace.id,
            name=workspace.display_name,
            opened="" if opened is None else self._when(opened),
            datasets=len(artifacts),
            state="Open" if workspace.id == self.open_workspace_id else "Closed",
            progress=self._progress(workspace, scope, artifacts),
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
        artifacts = self._workspaces.list_artifacts(workspace.id, active_client=scope)
        steps = self._progress(workspace, scope, artifacts)
        return WorkspaceDetails(
            workspace_id=workspace.id,
            name=workspace.display_name,
            client=self._label(workspace.client_id),
            datasets=len(artifacts),
            retention=_RETENTION[workspace.retention],
            opened="Never" if opened is None else self._when(opened),
            progress=progress_text(steps),
            table=self._table_line(workspace.id, scope, artifacts),
            steps=steps,
            is_open=workspace.id == self.open_workspace_id,
        )

    def continue_card(self) -> ContinueCard | None:
        """Home's Continue working card: the open workspace, else the newest recent one."""
        workspace_id = self.open_workspace_id
        if workspace_id is None:
            recents = self.recents()
            if not recents:
                return None
            workspace_id = recents[0].workspace_id
        try:
            workspace, scope = self._scope(workspace_id)
        except DataLoaderError:
            return None
        artifacts = self._workspaces.list_artifacts(workspace.id, active_client=scope)
        return ContinueCard(
            workspace_id=workspace.id,
            name=workspace.display_name,
            client=self._label(workspace.client_id),
            table_line=self._table_line(workspace.id, scope, artifacts),
            progress=self._progress(workspace, scope, artifacts),
        )

    # Quick offline import (INT-057)

    @property
    def can_quick_import(self) -> bool:
        return self._imports is not None

    def quick_import(
        self,
        path: Path,
        *,
        encoding: FileEncoding | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> QuickImportResult:
        """Make a workspace named after the file in the active client (Unassigned when
        none), import the file into it the way `dlpp import` does, and open it."""
        return self.finish_quick_import(
            self.read_quick_import(path, encoding=encoding, cancel=cancel)
        )

    def read_quick_import(
        self,
        path: Path,
        *,
        encoding: FileEncoding | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> ImportRead:
        """The part of a quick import that reads the file, safe on the worker (INT-121): a
        new workspace with the file as its table, not yet open. A refused or cancelled file
        leaves no workspace behind: the new one is archived.

        A CSV is read as UTF-8 unless ``encoding`` says otherwise (INT-085). A CSV that
        isn't UTF-8 is refused with ``CsvEncodingError`` before any workspace is made, so
        the window can ask for its encoding and try again."""
        options = self._read_options(path, encoding)
        if cancel is not None and cancel():
            raise ImportCancelledError
        created = self._workspaces.create(self._active, path.stem.strip() or "Imported file")
        workspace_id = created.workspace.id
        scope = self._active
        try:
            rows = self._import_file(workspace_id, scope, path, options, cancel)
        except DataLoaderError:
            self._workspaces.archive(workspace_id, active_client=scope)
            raise
        return ImportRead(workspace_id=workspace_id, rows=rows)

    def finish_quick_import(self, read: ImportRead) -> QuickImportResult:
        """Open the workspace a quick import made, on the window's thread (INT-121)."""
        return QuickImportResult(row=self.open_workspace(read.workspace_id), rows=read.rows)

    def import_into_open(self, path: Path, *, encoding: FileEncoding | None = None) -> int:
        """Import a file as a new table of the open workspace, read as quick import reads
        it (INT-093), and return its row count. A refused file adds nothing."""
        return self.read_into(self.import_target(), path, encoding=encoding)

    def import_target(self) -> ImportTarget:
        """The open workspace, for an import that reads on the worker (INT-121)."""
        if self._open is None:
            raise NoOpenWorkspaceError
        workspace_id, scope = self._open
        return ImportTarget(workspace_id, scope, self._open_name or "")

    def read_into(
        self,
        target: ImportTarget,
        path: Path,
        *,
        encoding: FileEncoding | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> int:
        """Import a file as a new table of ``target``, safe on the worker (INT-121). A
        refused or cancelled file adds nothing."""
        options = self._read_options(path, encoding)
        return self._import_file(target.workspace_id, target.scope, path, options, cancel)

    def _read_options(self, path: Path, encoding: FileEncoding | None) -> CsvOptions | None:
        """Check the file's kind and, for a CSV, guess its delimiter in ``encoding`` (UTF-8
        unless given). A CSV that isn't in that encoding raises ``CsvEncodingError``."""
        imports = self._imports
        suffix = path.suffix.lower()
        if imports is None or suffix not in QUICK_IMPORT_SUFFIXES:
            raise QuickImportFileError
        if suffix != ".csv":
            return None
        # The contract checks the encoding, as `dlpp import --encoding` does.
        read_as = CsvOptions.model_validate({"encoding": (encoding or FileEncoding.UTF8).value})
        try:
            guess = imports.guess_delimiter(path, encoding=read_as.encoding, quote=read_as.quote)
        except (OSError, ValueError) as error:
            raise QuickImportReadError from error
        return CsvOptions(encoding=read_as.encoding, delimiter=guess.delimiter)

    def _import_file(
        self,
        workspace_id: str,
        scope: str | None,
        path: Path,
        options: CsvOptions | None,
        cancel: Callable[[], bool] | None = None,
    ) -> int:
        imports = self._imports
        if imports is None:
            raise QuickImportFileError
        try:
            if options is not None:
                imported = imports.import_csv(
                    workspace_id, path, options, active_client=scope, cancel=cancel
                )
            elif path.suffix.lower() == ".xlsx":
                imported = imports.import_xlsx(
                    workspace_id, path, XlsxOptions(), active_client=scope, cancel=cancel
                )
            else:
                imported = imports.import_parquet(
                    workspace_id, path, active_client=scope, cancel=cancel
                )
        except DataLoaderError:
            raise
        except (OSError, ValueError) as error:
            # A window shows a DataLoader++ message; the OS error may name the path.
            raise QuickImportReadError from error
        return imported.rows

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

    def setting(self, key: str) -> ResolvedSetting:
        """A setting's value and where it came from, as the Settings page shows it (STO-04)."""
        return resolve_setting(key, option=None, environ=self._environ, preferences=self._prefs)

    def set_setting(self, key: str, value: object) -> ResolvedSetting:
        """Save one setting to ``preferences.toml`` and say where its value now comes from."""
        self._save(self._prefs.with_setting(key, value))
        return self.setting(key)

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
