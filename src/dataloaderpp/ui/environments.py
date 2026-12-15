"""The Environment Manager presenter (INT-013, mockup 02): the dock's only link to the registry.

Every rule the dock shows lives here, so it is tested without Qt (GUI-01): the client, org
family and environment tree, the ancestor-aware filter (ENV-03), which context actions a
node offers (ENV-04), the details panel (ENV-06, ENV-07), the one-production rule before a
save (ENV-02), archive (ENV-10) and the source and target breadcrumbs (ENV-08).

In 0.2.0 nothing signs in, so every environment is Not configured and the sign-in actions
are disabled with a reason. State, production and archive are always words with a symbol,
never color alone (GUI-05). Names are shown, never logged.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Final, Protocol

from dataloaderpp.core.registry import (
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RegistryArchivedError,
    name_key,
)

UNASSIGNED: Final = "Unassigned"
SIGN_IN_LATER: Final = "Arrives with sign-in in 0.3.0."
ARCHIVED_REASON: Final = "Archived: kept for history, nothing new can start."
NOT_SET: Final = "Not set"


class NodeKind(StrEnum):
    CLIENT = "client"
    FAMILY = "family"
    ENVIRONMENT = "environment"
    UNASSIGNED = "unassigned"


class ConnectionState(StrEnum):
    """ENV-06: the seven connection states a leaf can show."""

    NOT_CONFIGURED = "not_configured"
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    VERIFIED = "verified"
    EXPIRED = "expired"
    IDENTITY_MISMATCH = "identity_mismatch"
    UNAVAILABLE = "unavailable"


_STATE_TEXT: Final = {
    ConnectionState.NOT_CONFIGURED: ("—", "Not configured"),
    ConnectionState.DISCONNECTED: ("○", "Disconnected"),
    ConnectionState.CONNECTING: ("◌", "Connecting"),
    ConnectionState.VERIFIED: ("✓", "Verified"),
    ConnectionState.EXPIRED: ("⚠", "Expired"),
    ConnectionState.IDENTITY_MISMATCH: ("⚠", "Identity mismatch"),
    ConnectionState.UNAVAILABLE: ("✕", "Unavailable"),
}

_TYPE_TEXT: Final = {
    ExpectedType.PRODUCTION: "Production",
    ExpectedType.SANDBOX: "Sandbox",
    ExpectedType.DEVELOPER: "Developer",
    ExpectedType.SCRATCH: "Scratch",
}

#: The declared types in the order the add and edit dialogs list them.
TYPE_CHOICES: Final[tuple[tuple[ExpectedType, str], ...]] = tuple(_TYPE_TEXT.items())
WRITES_CHOICES: Final[tuple[tuple[AccessPolicy, str], ...]] = (
    (AccessPolicy.READ_WRITE, "Allowed"),
    (AccessPolicy.READ_ONLY, "Read-only"),
)


def state_text(state: ConnectionState) -> str:
    """A state as a symbol and words, for the tree and the details panel (GUI-05)."""
    symbol, words = _STATE_TEXT[state]
    return f"{symbol} {words}"


def type_text(expected_type: ExpectedType) -> str:
    return _TYPE_TEXT[expected_type]


@dataclass(frozen=True, slots=True)
class EnvNode:
    """One row of the tree. ``node_id`` is None only for Unassigned."""

    kind: NodeKind
    node_id: str | None
    label: str
    detail: str
    state: str = ""
    marker: str = ""
    archived: bool = False
    children: tuple[EnvNode, ...] = field(default=())

    @property
    def text(self) -> str:
        """What a screen reader says: label, detail, marker and state, as words only."""
        parts = [self.label, self.detail]
        if self.marker:
            parts.append(self.marker.removeprefix("■ "))
        if self.state:
            words = self.state.split(" ", 1)[1] if " " in self.state else self.state
            parts.append(words if not self.archived else "Archived")
        return ", ".join(part for part in parts if part)


def node_matches(node: EnvNode, text: str) -> bool:
    """Whether a node's own name holds the filter text, compared the way names are."""
    wanted = name_key(text)
    return not wanted or wanted in name_key(node.label)


def filter_nodes(nodes: Sequence[EnvNode], text: str) -> list[EnvNode]:
    """ENV-03: keep a node that matches with everything under it, and the parents of every
    match. The dock's filter model applies the same rule to the Qt tree."""
    if not name_key(text):
        return list(nodes)
    kept: list[EnvNode] = []
    for node in nodes:
        if node_matches(node, text):
            kept.append(node)
            continue
        children = filter_nodes(node.children, text)
        if children:
            kept.append(replace(node, children=tuple(children)))
    return kept


@dataclass(frozen=True, slots=True)
class ActionState:
    key: str
    label: str
    enabled: bool
    reason: str = ""


@dataclass(frozen=True, slots=True)
class NodeDetails:
    title: str
    breadcrumb: str
    rows: tuple[tuple[str, str], ...]
    profiles: str
    buttons: tuple[ActionState, ...]


class EnvironmentRegistryPort(Protocol):
    """The registry service, as the Environment Manager uses it."""

    def list_clients(self, *, include_archived: bool = False) -> list[Client]: ...
    def get_client(self, client_id: str) -> Client: ...
    def create_client(self, display_name: str) -> Client: ...
    def rename_client(self, client_id: str, display_name: str) -> Client: ...
    def archive_client(self, client_id: str) -> Client: ...
    def list_families(
        self, client_id: str, *, include_archived: bool = False
    ) -> list[OrgFamily]: ...
    def get_family(self, family_id: str) -> OrgFamily: ...
    def create_family(self, client_id: str, display_name: str) -> OrgFamily: ...
    def rename_family(self, family_id: str, display_name: str) -> OrgFamily: ...
    def archive_family(self, family_id: str) -> OrgFamily: ...
    def list_environments(
        self, family_id: str, *, include_archived: bool = False
    ) -> list[Environment]: ...
    def get_environment(self, environment_id: str) -> Environment: ...
    def create_environment(
        self,
        family_id: str,
        alias: str,
        expected_type: ExpectedType,
        *,
        access_policy: AccessPolicy | None = None,
    ) -> Environment: ...
    def rename_environment(self, environment_id: str, alias: str) -> Environment: ...
    def edit_environment(
        self,
        environment_id: str,
        *,
        alias: str,
        expected_type: ExpectedType,
        access_policy: AccessPolicy,
    ) -> Environment: ...
    def archive_environment(self, environment_id: str) -> Environment: ...
    def expanded_nodes(self) -> frozenset[str]: ...
    def set_expanded_nodes(self, node_ids: Iterable[str]) -> None: ...


# Actions, in menu order (ENV-04). Keys are what the dock passes back.
_ENVIRONMENT_ACTIONS: Final[tuple[tuple[str, str, bool], ...]] = (
    ("connect", "Connect…", False),
    ("disconnect", "Disconnect", False),
    ("test", "Test connection", False),
    ("refresh", "Refresh metadata", False),
    ("view_org", "View org details", False),
    ("set_source", "Set as source", True),
    ("set_target", "Set as target", True),
    ("query_editor", "Open query editor", False),
    ("scoped_workspace", "Open scoped workspace", False),
    ("rename", "Rename…", True),
    ("edit", "Edit…", True),
    ("archive", "Archive…", True),
)
_DETAIL_BUTTONS: Final = (
    "connect",
    "test",
    "set_source",
    "set_target",
    "scoped_workspace",
    "archive",
)
_CHILD_ACTION: Final = {
    NodeKind.CLIENT: ("add_family", "Add org family…"),
    NodeKind.FAMILY: ("add_environment", "Add environment…"),
}


def _count(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {plural or word + 's'}"


class EnvironmentPresenter:
    """What the Environment Manager shows and does, over the registry service."""

    def __init__(self, registry: EnvironmentRegistryPort) -> None:
        self._registry = registry
        self._show_archived = False
        self._source: str | None = None
        self._target: str | None = None

    @property
    def registry(self) -> EnvironmentRegistryPort:
        return self._registry

    @property
    def show_archived(self) -> bool:
        return self._show_archived

    def set_show_archived(self, value: bool) -> None:
        self._show_archived = value

    # The tree

    def tree(self) -> list[EnvNode]:
        nodes = [
            self._client_node(client)
            for client in sorted(
                self._registry.list_clients(include_archived=self._show_archived),
                key=lambda c: name_key(c.display_name),
            )
        ]
        return [*nodes, EnvNode(NodeKind.UNASSIGNED, None, UNASSIGNED, "offline workspaces")]

    def _client_node(self, client: Client) -> EnvNode:
        families = self._registry.list_families(client.id, include_archived=self._show_archived)
        children = tuple(
            self._family_node(family, inherited=not client.active)
            for family in sorted(families, key=lambda f: name_key(f.display_name))
        )
        archived = not client.active
        return EnvNode(
            NodeKind.CLIENT,
            client.id,
            client.display_name,
            "client · archived" if archived else "client",
            archived=archived,
            children=children,
        )

    def _family_node(self, family: OrgFamily, *, inherited: bool) -> EnvNode:
        archived = inherited or not family.active
        environments = self._registry.list_environments(
            family.id, include_archived=self._show_archived
        )
        children = tuple(
            self._environment_node(env, inherited=archived)
            for env in sorted(environments, key=lambda e: name_key(e.alias))
        )
        detail = "org · archived" if archived else f"org · {_count(len(children), 'environment')}"
        return EnvNode(
            NodeKind.FAMILY,
            family.id,
            family.display_name,
            detail,
            archived=archived,
            children=children,
        )

    def _environment_node(self, env: Environment, *, inherited: bool) -> EnvNode:
        archived = inherited or not env.active
        return EnvNode(
            NodeKind.ENVIRONMENT,
            env.id,
            env.alias,
            type_text(env.expected_type),
            state="Archived" if archived else state_text(ConnectionState.NOT_CONFIGURED),
            marker=_production_marker(env),
            archived=archived,
        )

    # Looking things up

    def _environment_chain(self, environment_id: str) -> tuple[Client, OrgFamily, Environment]:
        env = self._registry.get_environment(environment_id)
        family = self._registry.get_family(env.org_family_id)
        return self._registry.get_client(family.client_id), family, env

    def _family_chain(self, family_id: str) -> tuple[Client, OrgFamily]:
        family = self._registry.get_family(family_id)
        return self._registry.get_client(family.client_id), family

    def _is_archived(self, kind: NodeKind, node_id: str) -> bool:
        if kind is NodeKind.CLIENT:
            return not self._registry.get_client(node_id).active
        if kind is NodeKind.FAMILY:
            client, family = self._family_chain(node_id)
            return not (client.active and family.active)
        client, family, env = self._environment_chain(node_id)
        return not (client.active and family.active and env.active)

    def client_of(self, kind: NodeKind, node_id: str | None) -> str | None:
        if node_id is None or kind is NodeKind.UNASSIGNED:
            return None
        if kind is NodeKind.CLIENT:
            return node_id
        if kind is NodeKind.FAMILY:
            return self._registry.get_family(node_id).client_id
        return self._environment_chain(node_id)[0].id

    def location(self, kind: NodeKind, node_id: str | None) -> tuple[str | None, str | None]:
        """The org family and environment the shell's breadcrumb shows for a selection."""
        if node_id is None or kind in {NodeKind.CLIENT, NodeKind.UNASSIGNED}:
            return None, None
        if kind is NodeKind.FAMILY:
            return self._registry.get_family(node_id).display_name, None
        _, family, env = self._environment_chain(node_id)
        return family.display_name, env.alias

    def is_production(self, environment_id: str) -> bool:
        """Whether the environment is saved as production (the Query page says so, INT-025)."""
        return self._registry.get_environment(environment_id).expected_type is (
            ExpectedType.PRODUCTION
        )

    def breadcrumb(self, kind: NodeKind, node_id: str | None) -> str:
        if node_id is None or kind is NodeKind.UNASSIGNED:
            return UNASSIGNED
        if kind is NodeKind.CLIENT:
            return self._registry.get_client(node_id).display_name
        if kind is NodeKind.FAMILY:
            client, family = self._family_chain(node_id)
            return f"{client.display_name} / {family.display_name}"
        client, family, env = self._environment_chain(node_id)
        return f"{client.display_name} / {family.display_name} / {env.alias}"

    # Context actions (ENV-04)

    def actions(self, kind: NodeKind, node_id: str | None) -> list[ActionState]:
        if node_id is None or kind is NodeKind.UNASSIGNED:
            return []
        archived = self._is_archived(kind, node_id)
        if kind is NodeKind.ENVIRONMENT:
            specs = list(_ENVIRONMENT_ACTIONS)
        else:
            child_key, child_label = _CHILD_ACTION[kind]
            specs = [(child_key, child_label, True), ("rename", "Rename…", True)]
            specs.append(("archive", "Archive…", True))
        result: list[ActionState] = []
        for key, label, works_offline in specs:
            if archived:
                result.append(ActionState(key, label, enabled=False, reason=ARCHIVED_REASON))
            elif works_offline:
                result.append(ActionState(key, label, enabled=True))
            else:
                result.append(ActionState(key, label, enabled=False, reason=SIGN_IN_LATER))
        return result

    # Details panel (ENV-06, ENV-07)

    def details(self, kind: NodeKind, node_id: str | None) -> NodeDetails:
        if node_id is None or kind is NodeKind.UNASSIGNED:
            return NodeDetails(
                UNASSIGNED, UNASSIGNED, (("Holds", "Offline workspaces with no client"),), "", ()
            )
        actions = self.actions(kind, node_id)
        status = "Archived" if self._is_archived(kind, node_id) else "Active"
        if kind is NodeKind.CLIENT:
            client = self._registry.get_client(node_id)
            families = self._registry.list_families(client.id)
            count = sum(len(self._registry.list_environments(f.id)) for f in families)
            rows: tuple[tuple[str, str], ...] = (
                ("Org families", str(len(families))),
                ("Environments", str(count)),
                ("Status", status),
            )
            return NodeDetails(client.display_name, client.display_name, rows, "", tuple(actions))
        if kind is NodeKind.FAMILY:
            client, family = self._family_chain(node_id)
            members = self._registry.list_environments(family.id)
            production = next(
                (e.alias for e in members if e.expected_type is ExpectedType.PRODUCTION),
                "None yet",
            )
            rows = (
                ("Environments", str(len(members))),
                ("Production", production),
                ("Status", status),
            )
            return NodeDetails(
                family.display_name,
                f"{client.display_name} / {family.display_name}",
                rows,
                "",
                tuple(actions),
            )
        client, family, env = self._environment_chain(node_id)
        state = "Archived" if status == "Archived" else state_text(ConnectionState.NOT_CONFIGURED)
        rows = (
            ("Declared type", f"{type_text(env.expected_type)} (your label, not proof)"),
            ("Verified type", "Not verified"),
            ("Org ID", "Not verified"),
            ("State", state),
            ("API version", "Set when connected"),
            ("Writes", _writes_text(env)),
            ("Environment ID", f"{env.id[:8]}… (stable, renaming is safe)"),
        )
        by_key = {a.key: a for a in actions}
        return NodeDetails(
            env.alias,
            f"{client.display_name} / {family.display_name} / {env.alias}",
            rows,
            "No sign-in profiles yet. Sign-in arrives in 0.3.0.",
            tuple(by_key[key] for key in _DETAIL_BUTTONS),
        )

    # Adding, editing and archiving (ENV-01, ENV-02, ENV-10)

    def production_conflict(
        self,
        family_id: str,
        expected_type: ExpectedType,
        *,
        environment_id: str | None = None,
    ) -> str | None:
        """Why a production environment cannot go in this family, or None (ENV-02)."""
        if expected_type is not ExpectedType.PRODUCTION:
            return None
        family = self._registry.get_family(family_id)
        for env in self._registry.list_environments(family_id):
            if env.expected_type is ExpectedType.PRODUCTION and env.id != environment_id:
                return (
                    f"{family.display_name} already has a production environment "
                    f"({env.alias}). An org family can have only one. Pick Sandbox, or "
                    f"archive {env.alias} first."
                )
        return None

    def add_client(self, name: str) -> Client:
        return self._registry.create_client(name)

    def add_family(self, client_id: str, name: str) -> OrgFamily:
        return self._registry.create_family(client_id, name)

    def add_environment(
        self, family_id: str, name: str, expected_type: ExpectedType
    ) -> Environment:
        return self._registry.create_environment(family_id, name, expected_type)

    def environment(self, environment_id: str) -> Environment:
        return self._registry.get_environment(environment_id)

    def family_of(self, environment_id: str) -> str:
        return self._registry.get_environment(environment_id).org_family_id

    def name_of(self, kind: NodeKind, node_id: str) -> str:
        if kind is NodeKind.CLIENT:
            return self._registry.get_client(node_id).display_name
        if kind is NodeKind.FAMILY:
            return self._registry.get_family(node_id).display_name
        return self._registry.get_environment(node_id).alias

    def rename(self, kind: NodeKind, node_id: str | None, name: str) -> None:
        if node_id is None or kind is NodeKind.UNASSIGNED:
            msg = "Unassigned is not a name you can change."
            raise ValueError(msg)
        if kind is NodeKind.CLIENT:
            self._registry.rename_client(node_id, name)
        elif kind is NodeKind.FAMILY:
            self._registry.rename_family(node_id, name)
        else:
            self._registry.rename_environment(node_id, name)

    def edit_environment(
        self,
        environment_id: str,
        name: str,
        expected_type: ExpectedType,
        access_policy: AccessPolicy,
    ) -> Environment:
        return self._registry.edit_environment(
            environment_id, alias=name, expected_type=expected_type, access_policy=access_policy
        )

    def archive_text(self, kind: NodeKind, node_id: str) -> str:
        tail = (
            "Jobs, plans and audit links stay for history. New operations are blocked. "
            "Nothing is deleted."
        )
        name = self.name_of(kind, node_id)
        if kind is NodeKind.ENVIRONMENT:
            return f"Archive {name}? {tail}"
        if kind is NodeKind.FAMILY:
            count = len(self._registry.list_environments(node_id))
            return f"Archive {name}? Its {_count(count, 'environment')} go with it. {tail}"
        families = self._registry.list_families(node_id)
        return f"Archive {name}? Its {_count(len(families), 'org family', 'org families')} go with it. {tail}"

    def archive(self, kind: NodeKind, node_id: str) -> None:
        if kind is NodeKind.CLIENT:
            self._registry.archive_client(node_id)
        elif kind is NodeKind.FAMILY:
            self._registry.archive_family(node_id)
        else:
            self._registry.archive_environment(node_id)
        self._drop_archived_picks()

    # Source and target (ENV-08)

    def _pick(self, environment_id: str) -> str:
        if self._is_archived(NodeKind.ENVIRONMENT, environment_id):
            raise RegistryArchivedError("environment")
        return environment_id

    def set_source(self, environment_id: str) -> None:
        self._source = self._pick(environment_id)

    def set_target(self, environment_id: str) -> None:
        self._target = self._pick(environment_id)

    def _drop_archived_picks(self) -> None:
        if self._source and self._is_archived(NodeKind.ENVIRONMENT, self._source):
            self._source = None
        if self._target and self._is_archived(NodeKind.ENVIRONMENT, self._target):
            self._target = None

    def _pick_text(self, environment_id: str | None) -> str:
        if environment_id is None:
            return NOT_SET
        crumb = self.breadcrumb(NodeKind.ENVIRONMENT, environment_id)
        return f"{crumb} · org ID not verified"

    def source_text(self) -> str:
        return self._pick_text(self._source)

    def target_text(self) -> str:
        return self._pick_text(self._target)

    # Expanded nodes (ENV-03, ENV-05)

    def expanded(self) -> frozenset[str]:
        return self._registry.expanded_nodes()

    def save_expanded(self, node_ids: Iterable[str]) -> None:
        self._registry.set_expanded_nodes(node_ids)


def _production_marker(env: Environment) -> str:
    if env.expected_type is not ExpectedType.PRODUCTION:
        return ""
    if env.access_policy is AccessPolicy.READ_ONLY:
        return "■ Production · read-only"
    return "■ Production · writes allowed"


def _writes_text(env: Environment) -> str:
    if env.access_policy is AccessPolicy.READ_WRITE:
        return "Allowed"
    if env.expected_type is ExpectedType.PRODUCTION:
        return "Read-only (production default)"
    return "Read-only"
