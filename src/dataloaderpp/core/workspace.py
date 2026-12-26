"""Workspace contracts (INT-007, ENV-09, STO-06, STO-07, STO-09, ENC-01).

A workspace belongs to one client, or to Unassigned for offline work, and lives in its own
folder. The default folder is named by UUID only, so a path in a log or a backup reveals
no client (STO-09). The registry's workspace index says where each workspace lives; the
folder's own ``state.sqlite`` repeats its workspace ID and client, and opening refuses a
folder that disagrees (STO-06). Record data lives only inside the folder.

``WorkspaceIndex`` (registry side), ``WorkspaceStore`` (folders and files) and
``VolumeProbe`` (ENC-01) and ``WorkspaceKeys`` (ENC-05, INT-147) are ports; only ``infrastructure`` implements them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Annotated, Final, Protocol

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Artifact, new_id
from dataloaderpp.core.registry import (
    PATH_MAX,
    ClientId,
    DisplayName,
    SourcePath,
    _Archivable,
)

WorkspaceId = Annotated[str, Field(pattern=r"^ws_[0-9a-f]{32}$")]

_STATE_VERSION_MIN: Final = 1


def new_workspace_id() -> str:
    return new_id("ws")


def folder_part(entity_id: str) -> str:
    """The UUID hex of an ID, used as a folder name (STO-09)."""
    return entity_id.rsplit("_", 1)[1]


def _absolute(value: str) -> str:
    if not (PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()):
        msg = "A workspace folder must be an absolute path."
        raise ValueError(msg)
    return value


WorkspaceFolder = Annotated[SourcePath, Field(max_length=PATH_MAX), AfterValidator(_absolute)]


class WorkspaceLocation(StrEnum):
    DEFAULT = "default"
    CUSTOM = "custom"


class Retention(StrEnum):
    """What happens to artifacts and spill files when the workspace closes (§18.2)."""

    KEEP = "keep"
    DELETE_ON_CLOSE = "delete_on_close"


class VolumeStatus(StrEnum):
    ENCRYPTED = "encrypted"
    NOT_ENCRYPTED = "not_encrypted"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class StrictStorage:
    """Board 44, the Settings page's Privacy and storage card: the data folder's disk and
    the active client's strict workspaces, sealed or waiting to seal on next use."""

    volume: VolumeStatus
    sealed: int
    waiting: int


class WorkspaceWarning(StrEnum):
    """A warning the user sees; the service returns it and the client words it."""

    VOLUME_NOT_CONFIRMED = "volume_not_confirmed_encrypted"
    CUSTOM_LOCATION_VISIBLE = "custom_location_visible"


class Workspace(_Archivable):
    id: WorkspaceId
    client_id: ClientId | None
    display_name: DisplayName
    location: WorkspaceLocation
    folder: WorkspaceFolder
    retention: Retention = Retention.KEEP
    #: Strict privacy mode for this workspace (REL-03, INT-143); the client's own setting
    #: also counts, and the stricter of the two wins (STO-04).
    strict_privacy: bool = False


class WorkspaceState(BaseModel):
    """What a workspace's ``state.sqlite`` says about itself."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    workspace_id: WorkspaceId
    client_id: ClientId | None
    schema_version: int = Field(ge=_STATE_VERSION_MIN)


# Errors. None quotes a name, a path or an ID.

_NOT_FOUND: Final = "No such workspace for the active client."


class WorkspaceNotFoundError(DataLoaderError):
    code = "workspace_not_found"

    def __init__(self) -> None:
        super().__init__(_NOT_FOUND)


class WorkspaceScopeError(DataLoaderError):
    """The workspace belongs to another client (or to Unassigned). Worded like not found,
    so the refusal does not confirm that the workspace exists (ENV-09)."""

    code = "workspace_scope"

    def __init__(self) -> None:
        super().__init__(_NOT_FOUND)


class WorkspaceEnvironmentMismatchError(DataLoaderError):
    """A connected read would put one client's org data in another client's workspace, or
    in an Unassigned one (ENV-09, 0.4.0 review)."""

    code = "workspace_environment_mismatch"

    def __init__(self) -> None:
        super().__init__(
            "That environment does not belong to this workspace's client. Assign an "
            "Unassigned workspace to the client first. Nothing was read."
        )


def check_environment_scope(workspace_client_id: str | None, environment_client_id: str) -> None:
    """Refuse a connected read into a workspace unless the environment is its client's;
    an Unassigned workspace is assigned first (ENV-09)."""
    if workspace_client_id is None or workspace_client_id != environment_client_id:
        raise WorkspaceEnvironmentMismatchError


class WorkspaceMismatchError(DataLoaderError):
    code = "workspace_mismatch"

    def __init__(self) -> None:
        super().__init__(
            "The workspace folder does not match the registry (another workspace or client). "
            "Nothing was opened."
        )


class WorkspaceVersionError(DataLoaderError):
    code = "workspace_version"

    def __init__(self, found: int, supported: int) -> None:
        self.found = found
        self.supported = supported
        super().__init__(
            f"This workspace is at schema version {found}, newer than this version of "
            f"DataLoader++ supports ({supported}). It was not changed."
        )


class ArtifactNotFoundError(DataLoaderError):
    code = "artifact_not_found"

    def __init__(self) -> None:
        super().__init__("No such artifact in this workspace.")


class ArtifactExistsError(DataLoaderError):
    code = "artifact_exists"

    def __init__(self) -> None:
        super().__init__("This artifact is already stored; artifacts are written once.")


class ArtifactIntegrityError(DataLoaderError):
    code = "artifact_integrity"

    def __init__(self) -> None:
        super().__init__("The artifact's content does not match its checksum.")


class ArtifactStagingError(DataLoaderError):
    code = "artifact_staging"

    def __init__(self) -> None:
        super().__init__("A staged artifact file must be in the workspace's tmp folder.")


class StrictVolumeError(DataLoaderError):
    """ENC-01 (INT-147): a strict privacy workspace is used only on a volume the operating
    system confirms is encrypted. Unknown counts as not encrypted."""

    code = "strict_volume_not_encrypted"

    def __init__(self, client: str | None = None) -> None:
        # Board 44: when the client has strict privacy on, turning it off for the workspace
        # changes nothing, so the way out names the client. Turning it off never undoes
        # the encryption: a sealed workspace's files stay encrypted and still open here.
        if client is None:
            way_out = (
                "turn strict privacy off for this workspace. "
                "Its files stay encrypted and still open on this computer."
            )
        else:
            way_out = (
                f"turn strict privacy off for client {client}. "
                "That turns it off for all of its workspaces."
            )
        super().__init__(
            "Strict privacy needs the disk this workspace is on to be encrypted with "
            "BitLocker or FileVault, and DataLoader++ couldn't confirm that it is. "
            f"Turn disk encryption on, or {way_out}"
        )
        self.client = client


class WorkspaceKeyMissingError(DataLoaderError):
    """ENC-05 (INT-147): the key for a strict workspace's stored files isn't in the system
    keychain. Without it those files can't be opened; there is no other copy."""

    code = "workspace_key_missing"

    def __init__(self) -> None:
        super().__init__(
            "This workspace's encryption key isn't in your system keychain, so its stored "
            "files can't be opened. There is no other copy of the key."
        )


class DataKeyRef(BaseModel):
    """Where a strict workspace's data key lives in the OS keyring (INT-147). Holds no
    secret."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    service: Annotated[str, Field(pattern=r"^dataloaderpp-data/ws_[0-9a-f]{32}$")]
    account: Annotated[str, Field(pattern=r"^data-key-v1$")]


DATA_KEY_SERVICE_PREFIX: Final = "dataloaderpp-data/"
DATA_KEY_ACCOUNT: Final = "data-key-v1"


def data_key_ref(workspace_id: str) -> DataKeyRef:
    return DataKeyRef(service=f"{DATA_KEY_SERVICE_PREFIX}{workspace_id}", account=DATA_KEY_ACCOUNT)


@dataclass(frozen=True, slots=True)
class StagedArtifact:
    """An artifact whose file is written, in the workspace ``tmp/`` folder, but not stored
    yet (INT-052). ``WorkspaceStore.commit`` checks it, moves it into ``artifacts/`` and
    records it in one transaction with the records that name it."""

    artifact: Artifact
    path: Path


# Ports


class WorkspaceIndex(Protocol):
    """The registry's workspace index (STO-06). Each method is one transaction."""

    def add_workspace(self, workspace: Workspace) -> None: ...
    def update_workspace(self, workspace: Workspace) -> None: ...
    def assign_workspace(self, workspace: Workspace) -> None: ...
    def get_workspace(self, workspace_id: str) -> Workspace: ...
    def list_workspaces(
        self, client_id: str | None, *, include_archived: bool
    ) -> list[Workspace]: ...


class WorkspaceStore(Protocol):
    """Workspace folders, their ``state.sqlite`` and their artifacts."""

    def default_folder(self, client_id: str | None, workspace_id: str) -> str: ...
    def create(self, folder: str, state: WorkspaceState) -> None: ...
    def read_state(self, folder: str) -> WorkspaceState: ...
    def recover(self, folder: str) -> int: ...
    def put_artifact(
        self, folder: str, artifact: Artifact, content: bytes, records: Sequence[object] = ()
    ) -> None: ...
    def commit(
        self, folder: str, staged: Sequence[StagedArtifact], records: Sequence[object] = ()
    ) -> None: ...
    def artifact_path(self, folder: str, artifact_id: str) -> Path: ...
    def list_artifacts(self, folder: str) -> list[Artifact]: ...
    def read_artifact(self, folder: str, artifact_id: str) -> bytes: ...
    def purge(self, folder: str) -> int: ...
    def reassign(self, folder: str, client_id: str | None, new_folder: str | None) -> None: ...
    def sealed(self, folder: str) -> bool: ...
    def seal(self, folder: str) -> int: ...
    def close_opened(self, folder: str) -> int: ...


class WorkspaceKeys(Protocol):
    """ENC-05 (INT-147): one data key per strict workspace, in the OS keyring."""

    def create(self, workspace_id: str) -> None: ...
    def key(self, workspace_id: str) -> bytes: ...


class VolumeProbe(Protocol):
    """ENC-01: is this folder on an OS-encrypted volume?"""

    def check(self, folder: Path) -> VolumeStatus: ...
