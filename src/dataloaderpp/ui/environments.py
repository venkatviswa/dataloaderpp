"""The Environment Manager presenter (INT-013, mockup 02): the dock's only link to the registry.

Every rule the dock shows lives here, so it is tested without Qt (GUI-01): the client, org
family and environment tree, the ancestor-aware filter (ENV-03), which context actions a
node offers (ENV-04), the details panel (ENV-06, ENV-07), the one-production rule before a
save (ENV-02), archive (ENV-10) and the source and target breadcrumbs (ENV-08).

Without a connection book (0.2.0, and the tests that build the dock alone) every environment
is Not configured and the sign-in actions are disabled with a reason. With one (INT-023) the
states, profiles and last checks come from the book, and Connect, Disconnect, Test
connection, View org details and Open query editor work. Selecting a node never signs in. State, production and archive are always words with a symbol,
never color alone (GUI-05). Names are shown, never logged.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Final, Protocol

from dataloaderpp.core.bindings import CheckResult, VerificationCheck
from dataloaderpp.core.connections import SignInMethod
from dataloaderpp.core.registry import (
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RegistryArchivedError,
    name_key,
)

if TYPE_CHECKING:
    from dataloaderpp.ui.connect_view import ConnectionBook

UNASSIGNED: Final = "Unassigned"
SIGN_IN_LATER: Final = "Arrives with sign-in in 0.3.0."
ARCHIVED_REASON: Final = "Archived: kept for history, nothing new can start."
NOT_SET: Final = "Not set"
NO_SIGN_IN: Final = "Connect this environment first."
METADATA_LATER: Final = "Arrives with the Mapping screen (INT-031); dlpp schema pull works now."
WORKSPACE_LATER: Final = "Arrives in a later version."
#: Actions that work once the window has a connection book (INT-023).
_ONLINE_ACTIONS: Final = frozenset({"connect", "disconnect", "test", "view_org", "query_editor"})
_NEEDS_PROFILE: Final = frozenset({"disconnect", "test", "view_org", "query_editor"})
_LATER_REASON: Final = {"refresh": METADATA_LATER, "scoped_workspace": WORKSPACE_LATER}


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


_RESULT_TEXT: Final = {
    CheckResult.MATCH: "✓ Match",
    CheckResult.MISMATCH: "✗ Mismatch",
    CheckResult.INFO: "Info",
}


def check_rows(checks: tuple[VerificationCheck, ...]) -> tuple[tuple[str, str, str, str], ...]:
    """The last verification as table rows: check, expected, found, result (mockup 04);
    the result is words and a symbol, not color (GUI-05)."""
    return tuple((c.name, c.expected, c.found, _RESULT_TEXT[c.result]) for c in checks)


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
class Chip:
    """A small colored label beside the breadcrumb (INT-058): its words and its tone,
    ``info``, ``success``, ``danger`` or ``neutral``. The words carry the meaning; the tone
    only repeats it (GUI-05)."""

    text: str
    tone: str


@dataclass(frozen=True, slots=True)
class ProfileCard:
    """The concept's Active sign-in profile card (INT-058): the profile's name, how it signs
    in, and the leaf's state in words with its tone."""

    name: str
    method: str
    state: str
    tone: str


@dataclass(frozen=True, slots=True)
class NodeDetails:
    title: str
    breadcrumb: str
    rows: tuple[tuple[str, str], ...]
    profiles: str
    buttons: tuple[ActionState, ...]
    #: The last verification: check, expected, found, result (CON-04, mockup 04).
    checks: tuple[tuple[str, str, str, str], ...] = ()
    #: What the last connect, test or rebind said.
    message: str = ""
    #: Whether "+ Add profile" works (it opens Connect).
    can_add_profile: bool = False
    #: The key of the one main button among ``buttons`` (INT-055); the rest go under More.
    main: str | None = None
    #: INT-058: chips beside the breadcrumb, the keys shown as their own buttons beside the
    #: main one, the active sign-in profile and the note under the actions.
    chips: tuple[Chip, ...] = ()
    secondary: tuple[str, ...] = ()
    profile: ProfileCard | None = None
    note: str = ""
    #: INT-108: what pressing the main button does, in one line under it.
    main_hint: str = ""
    #: INT-148, board 45: buttons in the note card (key, label), for a production left
    #: read-only by the old default: Allow writes and Keep read-only.
    note_actions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class AddChoice:
    """One entry of the dock's "+ Add" menu (INT-055): what it adds and under which node."""

    key: str
    label: str
    parent_id: str | None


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
    def keep_access_policy(self, environment_id: str) -> Environment: ...
    def archive_environment(self, environment_id: str) -> Environment: ...
    def expanded_nodes(self) -> frozenset[str]: ...
    def set_expanded_nodes(self, node_ids: Iterable[str]) -> None: ...


#: INT-108: one line under the main button saying what pressing it does. Before any sign-in
#: it opens the sign-in; after one, it signs in with the saved sign-in ("Test connection"
#: until INT-108, though it always signed in) and checks the org.
CONNECT_HINT: Final = "Opens the Salesforce sign-in, then checks that it reaches the right org."
SAVED_HINT: Final = "Signs in with the saved sign-in, then checks that it reaches the right org."
RECONNECT_HINT: Final = "Signs in again with the saved sign-in and checks the org once more."

# Actions, in menu order (ENV-04). Keys are what the dock passes back.
_ENVIRONMENT_ACTIONS: Final[tuple[tuple[str, str, bool], ...]] = (
    ("connect", "Connect…", False),
    ("disconnect", "Disconnect", False),
    ("test", "Reconnect", False),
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
#: The actions the details panel shows as their own buttons beside the main one (INT-058).
_SECONDARY_BUTTONS: Final = ("set_source", "set_target")
#: The tone of a leaf's state on the profile card (INT-058).
_STATE_TONES: Final = {
    ConnectionState.VERIFIED: "success",
    ConnectionState.EXPIRED: "danger",
    ConnectionState.IDENTITY_MISMATCH: "danger",
    ConnectionState.UNAVAILABLE: "danger",
}
_DETAIL_BUTTONS: Final = (
    "connect",
    "test",
    "disconnect",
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

    def __init__(
        self, registry: EnvironmentRegistryPort, book: ConnectionBook | None = None
    ) -> None:
        self._registry = registry
        self._book = book
        self._show_archived = False
        self._source: str | None = None
        self._target: str | None = None

    @property
    def registry(self) -> EnvironmentRegistryPort:
        return self._registry

    @property
    def book(self) -> ConnectionBook | None:
        """The window's connection book, or None when nothing can sign in."""
        return self._book

    def _state_text(self, environment_id: str) -> str:
        if self._book is None:
            return state_text(ConnectionState.NOT_CONFIGURED)
        return state_text(self._book.state(environment_id))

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
            state="Archived" if archived else self._state_text(env.id),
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

    # The "+ Add" menu (INT-055)

    def has_clients(self) -> bool:
        """Whether any active client exists (Home and the empty tree offer one if not)."""
        return bool(self._registry.list_clients())

    def add_menu(self, kind: NodeKind, node_id: str | None) -> list[AddChoice]:
        """What "+ Add" offers for the selected node: a client always; an org family in the
        selected client (or the client of the selected family or environment); an
        environment in the selected family (or the family of the selected environment).
        Nothing goes under an archived node."""
        choices = [AddChoice("add_client", "Client…", None)]
        if node_id is None or kind is NodeKind.UNASSIGNED or self._is_archived(kind, node_id):
            return choices
        if kind is NodeKind.CLIENT:
            client = self._registry.get_client(node_id)
            family = None
        elif kind is NodeKind.FAMILY:
            client, family = self._family_chain(node_id)
        else:
            client, family, _env = self._environment_chain(node_id)
        choices.append(AddChoice("add_family", f"Org family in {client.display_name}…", client.id))
        if family is not None:
            choices.append(
                AddChoice("add_environment", f"Environment in {family.display_name}…", family.id)
            )
        return choices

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
        has_profile = (
            self._book is not None
            and kind is NodeKind.ENVIRONMENT
            and not archived
            and bool(self._book.profiles(node_id))
        )
        verified = (
            has_profile
            and self._book is not None
            and (self._book.state(node_id) is ConnectionState.VERIFIED)
        )
        result: list[ActionState] = []
        for key, label, works_offline in specs:
            label = _label_for(key, label, has_profile=has_profile, verified=verified)
            if archived:
                result.append(ActionState(key, label, enabled=False, reason=ARCHIVED_REASON))
            elif works_offline:
                result.append(ActionState(key, label, enabled=True))
            elif self._book is None:
                result.append(ActionState(key, label, enabled=False, reason=SIGN_IN_LATER))
            elif key in _LATER_REASON:
                result.append(ActionState(key, label, enabled=False, reason=_LATER_REASON[key]))
            elif key in _NEEDS_PROFILE and not has_profile:
                result.append(ActionState(key, label, enabled=False, reason=NO_SIGN_IN))
            else:
                result.append(ActionState(key, label, enabled=key in _ONLINE_ACTIONS))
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
            return NodeDetails(
                client.display_name,
                client.display_name,
                rows,
                "",
                tuple(actions),
                main=None if status == "Archived" else "add_family",
            )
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
                main=None if status == "Archived" else "add_environment",
            )
        client, family, env = self._environment_chain(node_id)
        archived = status == "Archived"
        state = "Archived" if archived else self._state_text(env.id)
        verified, org, api = "Not verified", "Not verified", "Set when connected"
        profiles = "No sign-in profiles yet. Sign-in arrives in 0.3.0."
        checks: tuple[tuple[str, str, str, str], ...] = ()
        message = ""
        if self._book is not None:
            leaf = self._book.leaf(env.id)
            if leaf.org_id is not None:
                shown = leaf.state is ConnectionState.VERIFIED
                org = leaf.org_id if shown else f"{leaf.org_id} (bound, not verified this session)"
            if leaf.verified_type is not None:
                verified = leaf.verified_type.capitalize()
            if leaf.api_version is not None:
                api = f"{leaf.api_version} (pinned)"
            profiles = self._book.profile_text(env.id)
            checks = check_rows(leaf.checks)
            message = leaf.message
        rows = (
            ("Verified type", verified),
            ("Declared type", f"{type_text(env.expected_type)} (your label, not proof)"),
            ("Org ID", org),
            ("State", state),
            ("API version", api),
            ("Write access", _writes_text(env)),
            ("Environment ID", f"{env.id[:8]}… (stable, renaming is safe)"),
        )
        by_key = {a.key: a for a in actions}
        keys = (
            _DETAIL_BUTTONS
            if self._book is not None
            else tuple(k for k in _DETAIL_BUTTONS if k != "disconnect")
        )
        return NodeDetails(
            env.alias,
            f"{client.display_name} / {family.display_name} / {env.alias}",
            rows,
            profiles,
            tuple(by_key[key] for key in keys),
            checks=checks,
            message=message,
            can_add_profile=self._book is not None and not archived,
            main=None if archived else self._main_for(env.id),
            chips=self._chips(env, archived=archived),
            secondary=() if archived else _SECONDARY_BUTTONS,
            profile=self._profile_card(env.id),
            note=_note(env),
            main_hint="" if archived else self._hint_for(env.id),
            note_actions=() if archived or not old_read_only(env) else _NOTE_ACTIONS,
        )

    def _chips(self, env: Environment, *, archived: bool) -> tuple[Chip, ...]:
        """The declared type, Read-only on any read-only environment (INT-148), whether this
        session verified the org, and Archived (INT-058)."""
        chips = [Chip(type_text(env.expected_type), "info")]
        if env.access_policy is not AccessPolicy.READ_WRITE:
            chips.append(Chip("Read-only", "danger"))
        verified = self._book is not None and (self._book.state(env.id) is ConnectionState.VERIFIED)
        chips.append(Chip("Verified", "success") if verified else Chip("Not verified", "neutral"))
        if archived:
            chips.append(Chip("Archived", "neutral"))
        return tuple(chips)

    def _profile_card(self, environment_id: str) -> ProfileCard | None:
        """The first sign-in profile and the leaf's state, or None before any sign-in."""
        if self._book is None:
            return None
        profiles = self._book.profiles(environment_id)
        if not profiles:
            return None
        profile = profiles[0]
        method = "Browser sign-in" if profile.method is SignInMethod.PKCE else "Salesforce CLI"
        state = self._book.state(environment_id)
        _symbol, words = _STATE_TEXT[state]
        return ProfileCard(profile.display_name, method, words, _STATE_TONES.get(state, "neutral"))

    def _main_for(self, environment_id: str) -> str:
        """Connect… until the environment has a sign-in profile, then the saved sign-in
        (Connect, or Reconnect once verified this session; INT-108)."""
        if self._book is not None and self._book.profiles(environment_id):
            return "test"
        return "connect"

    def _hint_for(self, environment_id: str) -> str:
        """What the main button does, in one line (INT-108)."""
        if self._book is None or not self._book.profiles(environment_id):
            return CONNECT_HINT
        if self._book.state(environment_id) is ConnectionState.VERIFIED:
            return RECONNECT_HINT
        return SAVED_HINT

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

    def allow_writes(self, environment_id: str) -> Environment:
        """INT-148: Allow writes in the note card; the same change as Writes: Allowed in
        Edit."""
        env = self._registry.get_environment(environment_id)
        return self._registry.edit_environment(
            environment_id,
            alias=env.alias,
            expected_type=env.expected_type,
            access_policy=AccessPolicy.READ_WRITE,
        )

    def keep_read_only(self, environment_id: str) -> Environment:
        """INT-148: Keep read-only in the note card; the line goes, loads stay refused."""
        return self._registry.keep_access_policy(environment_id)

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
        """A source or target with its breadcrumb and verified org ID (ENV-08)."""
        if environment_id is None:
            return NOT_SET
        crumb = self.breadcrumb(NodeKind.ENVIRONMENT, environment_id)
        if self._book is None:
            return f"{crumb} · org ID not verified"
        env = self._registry.get_environment(environment_id)
        kind = type_text(env.expected_type)
        if env.access_policy is AccessPolicy.READ_ONLY:
            kind = f"{kind} · read-only"
        leaf = self._book.leaf(environment_id)
        if leaf.org_id is None:
            return f"{kind} · {crumb} · org ID not verified"
        if leaf.state is ConnectionState.VERIFIED:
            return f"{kind} · {crumb} · org {leaf.org_id} ✓ Verified"
        return f"{kind} · {crumb} · org {leaf.org_id} (not verified this session)"

    @property
    def source(self) -> str | None:
        return self._source

    @property
    def target(self) -> str | None:
        return self._target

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


def _label_for(key: str, label: str, *, has_profile: bool, verified: bool) -> str:
    """INT-108: the saved sign-in reads Connect until this session verified the org and
    Reconnect after; once a profile exists the first sign-in reads New sign-in…, so two
    buttons never both say Connect."""
    if key == "test" and has_profile and not verified:
        return "Connect"
    if key == "connect" and has_profile:
        return "New sign-in…"
    return label


#: INT-148, board 45: what a production left read-only by the old default offers.
_NOTE_ACTIONS: Final = (("allow_writes", "Allow writes"), ("keep_read_only", "Keep read-only"))
OLD_DEFAULT_NOTE: Final = "Production can now be loaded. This one is still read-only."


def old_read_only(env: Environment) -> bool:
    """A production saved read-only before INT-148 by the old default, which nobody has
    chosen since: the note offers Allow writes and Keep read-only."""
    return (
        env.expected_type is ExpectedType.PRODUCTION
        and env.access_policy is AccessPolicy.READ_ONLY
        and not env.access_chosen
    )


def _note(env: Environment) -> str:
    """The line under an environment's actions (INT-058, the concept's note; INT-148)."""
    if old_read_only(env):
        return OLD_DEFAULT_NOTE
    production = env.expected_type is ExpectedType.PRODUCTION
    if env.access_policy is AccessPolicy.READ_ONLY:
        return "This environment is read-only, so every load to it is refused."
    if production:
        return "Loads to production need I understand this is a production load at approval."
    return ""


def _writes_text(env: Environment) -> str:
    if env.access_policy is AccessPolicy.READ_WRITE:
        return "Allowed"
    if old_read_only(env):
        return "Read-only (set by the old default)"
    return "Read-only"
