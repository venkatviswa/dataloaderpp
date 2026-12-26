"""Client estate registry contracts (INT-006, ENV-01, ENV-02, ENV-05, ENV-10, §5.1.1, STO-08).

A client owns org families; a family groups environments. Every record has a stable ID
that never changes on rename (ENV-05). Archive sets a status and a time and keeps the
record (ENV-10). Names are user-chosen and often a client's real name, so they are never
logged and never quoted in an error. A name that the redactor would change is refused,
which keeps a pasted token out of the registry (STO-01).

``RegistryRepository`` is the port the application layer uses; only
``infrastructure/registry`` implements it (STO-05).
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Final, Protocol, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import ID_PATTERN, new_id
from dataloaderpp.core.redaction import Redactor

NAME_MAX: Final = 80
PATH_MAX: Final = 4096

ClientId = Annotated[str, Field(pattern=r"^client_[0-9a-f]{32}$")]
FamilyId = Annotated[str, Field(pattern=r"^family_[0-9a-f]{32}$")]
EnvironmentId = Annotated[str, Field(pattern=r"^env_[0-9a-f]{32}$")]
RecentId = Annotated[str, Field(pattern=r"^recent_[0-9a-f]{32}$")]
#: The tree nodes whose expanded state is kept (INT-013, ENV-03): clients and org families.
TreeNodeId = Annotated[str, Field(pattern=r"^(client|family)_[0-9a-f]{32}$")]
EntityRef = Annotated[str, Field(pattern=ID_PATTERN)]


def new_client_id() -> str:
    return new_id("client")


def new_family_id() -> str:
    return new_id("family")


def new_environment_id() -> str:
    return new_id("env")


def new_recent_id() -> str:
    return new_id("recent")


def _has_control(text: str) -> bool:
    return any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in text)


def _clean_name(value: object) -> object:
    if not isinstance(value, str):
        return value  # the str type check refuses it
    cleaned = " ".join(value.split())
    if _has_control(cleaned):
        msg = "A name cannot hold control or formatting characters."
        raise ValueError(msg)
    if Redactor().scrub(cleaned) != cleaned:
        msg = "A name cannot look like a secret."
        raise ValueError(msg)
    return cleaned


DisplayName = Annotated[
    str,
    BeforeValidator(_clean_name),
    Field(min_length=1, max_length=NAME_MAX),
]


def name_key(name: str) -> str:
    """The comparison key for sibling names: spaces collapsed, case folded."""
    return " ".join(name.split()).casefold()


def _check_path(value: str) -> str:
    if _has_control(value):
        msg = "A path cannot hold control characters."
        raise ValueError(msg)
    return value


SourcePath = Annotated[str, Field(min_length=1, max_length=PATH_MAX), AfterValidator(_check_path)]


class RegistryStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ExpectedType(StrEnum):
    """What the user expects the org to be; only verification proves it (ENV-02)."""

    PRODUCTION = "production"
    SANDBOX = "sandbox"
    DEVELOPER = "developer"
    SCRATCH = "scratch"


class AccessPolicy(StrEnum):
    READ_ONLY = "read_only"
    READ_WRITE = "read_write"


class RecentKind(StrEnum):
    WORKSPACE = "workspace"
    ARTIFACT = "artifact"
    SOURCE_FILE = "source_file"


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class _Archivable(_Record):
    status: RegistryStatus = RegistryStatus.ACTIVE
    created_at: AwareDatetime
    archived_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _archive_time_matches_status(self) -> Self:
        archived = self.status is RegistryStatus.ARCHIVED
        if archived != (self.archived_at is not None):
            msg = "An archived record has an archive time and an active one has none."
            raise ValueError(msg)
        return self

    @property
    def active(self) -> bool:
        return self.status is RegistryStatus.ACTIVE


class Client(_Archivable):
    id: ClientId
    display_name: DisplayName
    #: Strict privacy mode (REL-03, INT-143): connected writes take only an approved masked
    #: table, and only to a verified sandbox or scratch org.
    strict_privacy: bool = False


class OrgFamily(_Archivable):
    id: FamilyId
    client_id: ClientId
    display_name: DisplayName


class Environment(_Archivable):
    id: EnvironmentId
    org_family_id: FamilyId
    alias: DisplayName
    expected_type: ExpectedType
    access_policy: AccessPolicy
    #: INT-148: someone chose the access policy (created with one, changed it, or pressed
    #: Keep read-only). False on environments saved before, so a production left read-only
    #: by the old default can be told apart from one kept read-only on purpose.
    access_chosen: bool = False


class RecentEntry(_Record):
    """A recently opened workspace, artifact or outside source file, scoped to one client
    or to Unassigned (``client_id`` None). Only a source file keeps a path (STO-08)."""

    id: RecentId
    client_id: ClientId | None
    kind: RecentKind
    ref_id: EntityRef | None = None
    source_path: SourcePath | None = None
    opened_at: AwareDatetime

    @model_validator(mode="after")
    def _one_reference(self) -> Self:
        if self.kind is RecentKind.SOURCE_FILE:
            ok = self.source_path is not None and self.ref_id is None
        else:
            ok = self.ref_id is not None and self.source_path is None
        if not ok:
            msg = "A source file keeps a path only; anything else keeps an ID only."
            raise ValueError(msg)
        return self

    @property
    def ref_key(self) -> str:
        """What makes two entries in one scope the same item."""
        if self.kind is RecentKind.SOURCE_FILE:
            return str(self.source_path)
        return str(self.ref_id)


class TreeState(_Record):
    """The Environment Manager's expanded clients and org families, IDs only (ENV-03)."""

    expanded: frozenset[TreeNodeId] = frozenset()


class RegistryConflictError(DataLoaderError):
    """A change would break a registry rule (sibling names, one production per family)."""

    code = "registry_conflict"


class RegistryNotFoundError(DataLoaderError):
    code = "registry_not_found"

    def __init__(self, kind: str) -> None:
        self.kind = kind
        super().__init__(f"No such {kind} in the registry.")


class RegistryArchivedError(DataLoaderError):
    code = "registry_archived"

    def __init__(self, kind: str) -> None:
        self.kind = kind
        super().__init__(f"This {kind} is archived, so nothing new can be added or changed.")


class RegistryVersionError(DataLoaderError):
    code = "registry_version"

    def __init__(self, found: int, supported: int) -> None:
        self.found = found
        self.supported = supported
        super().__init__(
            f"registry.sqlite is at schema version {found}, newer than this version of "
            f"DataLoader++ supports ({supported}). It was not changed."
        )


class RegistryRepository(Protocol):
    """The registry store. Each method is one transaction."""

    def add_client(self, client: Client) -> None: ...
    def update_client(self, client: Client) -> None: ...
    def get_client(self, client_id: str) -> Client: ...
    def list_clients(self, *, include_archived: bool) -> list[Client]: ...

    def add_family(self, family: OrgFamily) -> None: ...
    def update_family(self, family: OrgFamily) -> None: ...
    def get_family(self, family_id: str) -> OrgFamily: ...
    def list_families(self, client_id: str, *, include_archived: bool) -> list[OrgFamily]: ...

    def add_environment(self, environment: Environment) -> None: ...
    def update_environment(self, environment: Environment) -> None: ...
    def get_environment(self, environment_id: str) -> Environment: ...
    def list_environments(self, family_id: str, *, include_archived: bool) -> list[Environment]: ...

    def put_recent(self, entry: RecentEntry, *, keep: int) -> None: ...
    def list_recents(self, client_id: str | None) -> list[RecentEntry]: ...
    def clear_recents(self, client_id: str | None) -> int: ...
    def clear_all_recents(self) -> int: ...
    def remember_recents(self) -> bool: ...
    def set_remember_recents(self, *, enabled: bool) -> None: ...
    def last_client(self) -> str | None: ...
    def set_last_client(self, key: str) -> None: ...

    def expanded_nodes(self) -> frozenset[str]: ...
    def set_expanded_nodes(self, node_ids: Iterable[str]) -> None: ...


__all__ = [
    "NAME_MAX",
    "AccessPolicy",
    "Client",
    "ClientId",
    "Environment",
    "EnvironmentId",
    "ExpectedType",
    "FamilyId",
    "OrgFamily",
    "RecentEntry",
    "RecentKind",
    "RegistryArchivedError",
    "RegistryConflictError",
    "RegistryNotFoundError",
    "RegistryRepository",
    "RegistryStatus",
    "RegistryVersionError",
    "TreeNodeId",
    "TreeState",
    "name_key",
    "new_client_id",
    "new_environment_id",
    "new_family_id",
    "new_recent_id",
]
