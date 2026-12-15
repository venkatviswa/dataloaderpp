"""Connect, verify, switch and rebind, without Qt (INT-023, mockup 04; GUI-01).

``ConnectionBook`` is the window's memory of each environment leaf this session: its
connection state (ENV-06), the last checks a sign-in or Test connection made (CON-04), and
whether its org changed so a rebind is needed (ENV-12). Nothing here signs in by itself; a
state changes only when the person connects, tests, rebinds or disconnects. After a restart a
leaf with a saved sign-in shows Disconnected until it is used again.

``ConnectPresenter`` holds what the Connect and Rebind dialogs say and do. Every failure is
turned into words and a state here; the words are the error's own, which never carry a
token, username or host. There is no password or token field anywhere (CON-13).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final, Protocol

from dataloaderpp.application.environments import ConnectionTest, SignInOutcome
from dataloaderpp.application.plans import TargetPlan
from dataloaderpp.core.bindings import (
    DEFAULT_LOOPBACK_PORT,
    BindingNotConfirmedError,
    BrowserPrompt,
    Confirm,
    DuplicateOrgBindingError,
    EnvironmentBinding,
    OrgBindingMismatchError,
    OrgIdentity,
    OrgTypeMismatchError,
    ProfileUserMismatchError,
    RebindNotNeededError,
    VerificationCheck,
    canonical_org_id,
)
from dataloaderpp.core.connections import (
    LOGIN_URLS,
    ConnectionProfile,
    LoginHost,
    ProfileNotSignedInError,
    SignInMethod,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.registry import Environment, ExpectedType
from dataloaderpp.core.signin import (
    BrowserSignInExpiredError,
    ConnectedAppBlockedError,
    SalesforceAuthError,
    SfCliSignInExpiredError,
)
from dataloaderpp.ui.environments import ConnectionState, check_rows, state_text

#: Login hosts as the Connect dialog shows them.
_HOSTS: Final = {
    ExpectedType.PRODUCTION: LoginHost.PRODUCTION,
    ExpectedType.DEVELOPER: LoginHost.PRODUCTION,
    ExpectedType.SANDBOX: LoginHost.SANDBOX,
    ExpectedType.SCRATCH: LoginHost.SANDBOX,
}
CANCELLED: Final = "Connecting was cancelled. No sign-in was kept."
#: What the Connect dialog offers to copy when an org blocks the app (CON-10, mockup 04).
ADMIN_NOTE: Final = (
    "Please allow the DataLoader++ External Client App for my user in this org. It signs "
    "in through the browser (OAuth with PKCE), asks for the api and refresh_token scopes, "
    "and its callback address is http://127.0.0.1:1717/callback."
)
NO_PROFILE: Final = "This environment has no sign-in yet. Connect it first."
UNREACHABLE: Final = "Couldn't reach Salesforce. Check the network and try again."
LEGEND: Final = tuple(state_text(state) for state in ConnectionState)


class Method(StrEnum):
    """How the Connect dialog signs in, in the order it lists them (mockup 04)."""

    BROWSER = "browser"
    SF_CLI = "sf_cli"
    JWT = "jwt"


@dataclass(frozen=True, slots=True)
class MethodChoice:
    method: Method
    title: str
    hint: str
    enabled: bool


METHODS: Final = (
    MethodChoice(
        Method.BROWSER,
        "Browser sign-in (recommended)",
        "Opens your browser. DataLoader++ never sees your password.",
        enabled=True,
    ),
    MethodChoice(
        Method.SF_CLI,
        "Use my sf CLI sign-in",
        "Uses a sign-in the Salesforce CLI already has, by its alias or username.",
        enabled=True,
    ),
    MethodChoice(
        Method.JWT,
        "Certificate (JWT) for automation",
        "V1: not in 0.3.0.",
        enabled=False,
    ),
)


class ConnectionsPort(Protocol):
    """What the window needs from the sign-in and plan services (INT-023)."""

    def profiles(self, environment_id: str) -> list[ConnectionProfile]: ...
    def binding(self, environment_id: str) -> EnvironmentBinding | None: ...
    def login_browser(
        self,
        environment_id: str,
        consumer_key: str,
        my_domain: str | None,
        prompt: BrowserPrompt,
        confirm: Confirm,
    ) -> SignInOutcome: ...
    def login_sf_cli(self, environment_id: str, alias: str, confirm: Confirm) -> SignInOutcome: ...
    def test(self, profile_id: str) -> ConnectionTest: ...
    def rebind(self, profile_id: str, confirm: Confirm) -> SignInOutcome: ...
    def disconnect(self, profile_id: str) -> None: ...
    def archive_profile(self, profile_id: str) -> None: ...
    def plans_for_target(self, client_id: str, environment_id: str) -> list[TargetPlan]: ...


@dataclass(frozen=True, slots=True)
class LeafState:
    """What this session knows about one leaf's connection."""

    state: ConnectionState
    message: str = ""
    org_id: str | None = None
    verified_type: str | None = None
    api_version: str | None = None
    checks: tuple[VerificationCheck, ...] = ()
    rebind_needed: bool = False
    blocked_app: bool = False


def failure_state(error: BaseException) -> ConnectionState:
    """The state a failed sign-in or test leaves a leaf in (ENV-06)."""
    if isinstance(
        error,
        OrgBindingMismatchError
        | OrgTypeMismatchError
        | ProfileUserMismatchError
        | DuplicateOrgBindingError,
    ):
        return ConnectionState.IDENTITY_MISMATCH
    if isinstance(
        error,
        BrowserSignInExpiredError
        | SfCliSignInExpiredError
        | ProfileNotSignedInError
        | SalesforceAuthError,
    ):
        return ConnectionState.EXPIRED
    return ConnectionState.UNAVAILABLE


def failure_text(error: BaseException) -> str:
    """Plain words for a failure: a DataLoader++ error says its own message; anything else
    is a network or system failure and never quotes what it carried."""
    if isinstance(error, DataLoaderError):
        return str(error)
    return UNREACHABLE


def same_org(typed: str, org_id: str) -> bool:
    """Whether ``typed`` is ``org_id`` in its 15 or 18 character form."""
    try:
        return canonical_org_id(typed.strip()) == org_id
    except ValueError:
        return False


#: The words under the org ID box while the person types it back (INT-023 fix, Dec 15).
ORG_MATCHES: Final = "✓ This matches the org above."
ORG_CHECKSUM: Final = (
    "The last three characters don't fit the first fifteen. Check capital I against "
    "lowercase l and 1, and the letter O against 0, or copy the ID above."
)
ORG_SHAPE: Final = "An org ID starts with 00D and has 15 or 18 letters and digits."
ORG_OTHER: Final = "That is a valid org ID, but not the org this sign-in reached."


def org_match(typed: str, org_id: str) -> tuple[bool, str]:
    """Whether ``typed`` is ``org_id``, and the words that say so or say what is wrong."""
    text = typed.strip()
    if not text:
        return False, ""
    try:
        typed_id = canonical_org_id(text)
    except ValueError as error:
        return False, ORG_CHECKSUM if "checksum" in str(error) else ORG_SHAPE
    if typed_id == org_id:
        return True, ORG_MATCHES
    return False, ORG_OTHER


class ConnectionBook:
    """Each leaf's connection this session, over the connections port."""

    def __init__(self, port: ConnectionsPort) -> None:
        self._port = port
        self._leaves: dict[str, LeafState] = {}

    @property
    def port(self) -> ConnectionsPort:
        return self._port

    def _saved(self, environment_id: str) -> LeafState:
        """The state from what is saved: no profile, or a profile not used this session."""
        try:
            profiles = self._port.profiles(environment_id)
            binding = self._port.binding(environment_id)
        except DataLoaderError, OSError:
            return LeafState(ConnectionState.NOT_CONFIGURED)
        if not profiles:
            return LeafState(ConnectionState.NOT_CONFIGURED)
        if binding is None:
            return LeafState(ConnectionState.DISCONNECTED)
        return LeafState(
            ConnectionState.DISCONNECTED,
            org_id=binding.org_id,
            verified_type=binding.verified_type.value,
            api_version=binding.api_version,
        )

    def leaf(self, environment_id: str) -> LeafState:
        known = self._leaves.get(environment_id)
        return known if known is not None else self._saved(environment_id)

    def state(self, environment_id: str) -> ConnectionState:
        return self.leaf(environment_id).state

    def verified(self) -> list[str]:
        """Leaves verified this session, in the order they were connected or tested."""
        return [env for env, leaf in self._leaves.items() if leaf.state is ConnectionState.VERIFIED]

    def needs_rebind(self) -> list[str]:
        """Leaves whose org changed this session, in the order they were found."""
        return [env for env, leaf in self._leaves.items() if leaf.rebind_needed]

    def profiles(self, environment_id: str) -> list[ConnectionProfile]:
        try:
            return self._port.profiles(environment_id)
        except DataLoaderError, OSError:
            return []

    def profile_text(self, environment_id: str) -> str:
        """The leaf's sign-in profiles for the details panel (ENV-07)."""
        profiles = self.profiles(environment_id)
        if not profiles:
            return "No sign-in profiles yet. Connect to add one."
        lines = []
        for profile in profiles:
            method = "browser" if profile.method is SignInMethod.PKCE else "sf CLI"
            saved = (
                "signed in"
                if profile.method is SignInMethod.SF_CLI or profile.secret_ref is not None
                else "sign-in removed"
            )
            lines.append(f"{profile.display_name} ({method}, {saved})")
        return "\n".join(lines)

    # Changes; each comes from something the person did.

    def connecting(self, environment_id: str) -> None:
        self._leaves[environment_id] = replace(
            self.leaf(environment_id), state=ConnectionState.CONNECTING, message=""
        )

    def connected(self, outcome: SignInOutcome, *, api_version: str | None = None) -> None:
        self._leaves[outcome.environment_id] = LeafState(
            ConnectionState.VERIFIED,
            message=f"Verified: {outcome.verified_type.value} org {outcome.org_id}.",
            org_id=outcome.org_id,
            verified_type=outcome.verified_type.value,
            api_version=api_version or self._api_version(outcome.environment_id),
        )

    def _api_version(self, environment_id: str) -> str | None:
        try:
            binding = self._port.binding(environment_id)
        except DataLoaderError, OSError:
            return None
        return None if binding is None else binding.api_version

    def tested(self, test: ConnectionTest) -> None:
        if test.passed:
            message = "Test passed: every check matches."
            state = ConnectionState.VERIFIED
        elif test.rebind_needed:
            message = (
                f"This environment now reports org {test.org_id}, not the org it is bound "
                "to. If the sandbox was refreshed, review and rebind it."
            )
            state = ConnectionState.IDENTITY_MISMATCH
        else:
            message = "Test failed: a check doesn't match, so this sign-in won't be used."
            state = ConnectionState.IDENTITY_MISMATCH
        self._leaves[test.environment_id] = LeafState(
            state,
            message=message,
            org_id=test.org_id,
            verified_type=test.verified_type.value,
            api_version=self._api_version(test.environment_id),
            checks=test.checks,
            rebind_needed=test.rebind_needed,
        )

    def failed(self, environment_id: str, error: BaseException) -> None:
        before = self.leaf(environment_id)
        if isinstance(error, BindingNotConfirmedError | RebindNotNeededError):
            # The person said no, or there was nothing to change: what is saved stands.
            base = (
                self._saved(environment_id)
                if before.state is ConnectionState.CONNECTING
                else before
            )
            self._leaves[environment_id] = replace(
                base,
                message=failure_text(error),
                rebind_needed=base.rebind_needed and not isinstance(error, RebindNotNeededError),
            )
            return
        state = failure_state(error)
        if not self.profiles(environment_id):
            state = ConnectionState.NOT_CONFIGURED
        self._leaves[environment_id] = replace(
            before,
            state=state,
            message=failure_text(error),
            rebind_needed=before.rebind_needed or isinstance(error, OrgBindingMismatchError),
            blocked_app=isinstance(error, ConnectedAppBlockedError),
        )

    def cancelled(self, environment_id: str) -> None:
        self._leaves.pop(environment_id, None)
        self._leaves[environment_id] = replace(self._saved(environment_id), message=CANCELLED)

    def disconnected(self, environment_id: str) -> None:
        self._leaves[environment_id] = replace(
            self._saved(environment_id), message="Disconnected. The saved sign-in was removed."
        )

    def rebound(self, outcome: SignInOutcome) -> None:
        self.connected(outcome)
        leaf = self._leaves[outcome.environment_id]
        self._leaves[outcome.environment_id] = replace(
            leaf,
            message=(
                f"Rebound to org {outcome.org_id} (binding version {outcome.binding_version}). "
                "Plans made for the old org stay blocked; make and approve them again."
            ),
        )

    def unreachable(self, environment_id: str) -> None:
        """A connect for a read that couldn't reach Salesforce (the Query page)."""
        self._leaves[environment_id] = replace(
            self.leaf(environment_id), state=ConnectionState.UNAVAILABLE, message=UNREACHABLE
        )


@dataclass(frozen=True, slots=True)
class BlockedPlanRow:
    """One plan a rebind leaves blocked, as the Rebind dialog lists it."""

    plan_id: str
    text: str


def confirm_text(identity: OrgIdentity, crumb: str) -> str:
    """What the person reads before a first binding: the org the sign-in reached."""
    return (
        f"The sign-in reached {identity.verified_type.value} org {identity.org_id} "
        f"({identity.organization_type}). {crumb} is not bound to an org yet. Type the org "
        "ID to bind it; every later sign-in must reach this same org."
    )


def bind_explanation(crumb: str) -> str:
    """Why the person types the org ID back before a first binding (ENV-11)."""
    return (
        f"{crumb} isn't bound to an org yet. Type or paste the org ID above to bind it; "
        "every later sign-in must reach this same org, or it is refused."
    )


def org_facts(identity: OrgIdentity) -> tuple[tuple[str, str], ...]:
    """What the sign-in proved, as short facts: the type, the edition and the host."""
    host = identity.instance_url.removeprefix("https://").rstrip("/")
    return (
        ("Type", identity.verified_type.value.capitalize()),
        ("Edition", identity.organization_type),
        ("Instance", host),
    )


def rebind_text(crumb: str, org_id: str | None) -> str:
    """What the Rebind dialog says first (ENV-12)."""
    found = f"org {org_id}" if org_id else "a different org"
    return (
        f"{crumb} now reports {found}, not the org it is bound to. A sandbox refresh does "
        "this. Rebinding adds a new binding version; saved plans for the old org stay "
        "blocked until you make and approve them again."
    )


def connect_title(crumb: str) -> str:
    return f"Connect {crumb}"


def declared_line(environment: Environment) -> str:
    """The declared type and login host the Connect dialog shows (mockup 04)."""
    host = LOGIN_URLS[_HOSTS[environment.expected_type]].removeprefix("https://")
    kind = environment.expected_type.value.capitalize()
    return f"Declared type: {kind}. Login host: {host}"


class ConnectPresenter:
    """What the Connect and Rebind dialogs do for one leaf, over the book's port."""

    def __init__(self, book: ConnectionBook, client_of: Callable[[str], str | None]) -> None:
        self._book = book
        self._client_of = client_of

    @property
    def book(self) -> ConnectionBook:
        return self._book

    def problem(self, method: Method, *, alias: str, consumer_key: str) -> str | None:
        """Why Connect and verify can't start yet, or None."""
        if method is Method.JWT:
            return "Certificate sign-in arrives in V1."
        if method is Method.SF_CLI and not alias.strip():
            return "Type the sf alias or username to use."
        if method is Method.BROWSER and not consumer_key.strip():
            return "Paste the External Client App's consumer key from your Salesforce admin."
        return None

    def connect(
        self,
        environment_id: str,
        method: Method,
        *,
        alias: str = "",
        consumer_key: str = "",
        my_domain: str = "",
        prompt: BrowserPrompt,
        confirm: Confirm,
    ) -> SignInOutcome:
        """Sign in (on the worker thread). A first binding asks ``confirm``."""
        port = self._book.port
        if method is Method.SF_CLI:
            return port.login_sf_cli(environment_id, alias.strip(), confirm)
        if method is Method.BROWSER:
            domain = my_domain.strip() or None
            return port.login_browser(environment_id, consumer_key.strip(), domain, prompt, confirm)
        msg = "Certificate sign-in arrives in V1."
        raise DataLoaderError(msg)

    def _profile(self, environment_id: str) -> ConnectionProfile:
        profiles = self._book.profiles(environment_id)
        if not profiles:
            raise DataLoaderError(NO_PROFILE)
        return profiles[0]

    def profile_choices(self, environment_id: str) -> list[tuple[str, str]]:
        return [(p.id, p.display_name) for p in self._book.profiles(environment_id)]

    def test(self, environment_id: str, profile_id: str | None = None) -> ConnectionTest:
        chosen = profile_id or self._profile(environment_id).id
        return self._book.port.test(chosen)

    def disconnect(self, environment_id: str) -> int:
        """Disconnect every profile of the leaf; how many there were."""
        profiles = self._book.profiles(environment_id)
        for profile in profiles:
            self._book.port.disconnect(profile.id)
        return len(profiles)

    def blocked_plans(self, environment_id: str) -> list[BlockedPlanRow]:
        """The saved plans the leaf's current binding doesn't match (ENV-12)."""
        client_id = self._client_of(environment_id)
        if client_id is None:
            return []
        binding = self._book.port.binding(environment_id)
        rows = []
        for found in self._book.port.plans_for_target(client_id, environment_id):
            plan = found.plan
            if binding is not None and plan.target_binding_id == binding.id:
                continue
            approved = "approved" if found.approved else "not approved"
            rows.append(
                BlockedPlanRow(
                    plan.id,
                    f"{found.workspace_name}: {plan.operation.value} plan {plan.id[-8:]} "
                    f"({approved})",
                )
            )
        return rows

    def rebind(self, profile_id: str, confirm: Confirm) -> SignInOutcome:
        return self._book.port.rebind(profile_id, confirm)

    def discard(self, profile_id: str) -> None:
        """Remove a sign-in that finished after the person cancelled (its token is revoked)."""
        self._book.port.archive_profile(profile_id)


# The Connect dialog's steps and technical details (INT-061, the Dec 15 visual standard)


class StepState(StrEnum):
    """Where one sign-in step stands."""

    WAITING = "waiting"
    ACTIVE = "active"
    DONE = "done"
    STOPPED = "stopped"


@dataclass(frozen=True, slots=True)
class SignInStep:
    key: str
    text: str


_STEPS: Final = {
    Method.BROWSER: (
        SignInStep("open", "Open the sign-in page in your browser"),
        SignInStep("sign_in", "Sign in to Salesforce"),
        SignInStep("confirm", "Confirm the org"),
        SignInStep("verify", "Verify the org and user"),
    ),
    Method.SF_CLI: (
        SignInStep("read", "Read the sf CLI sign-in"),
        SignInStep("confirm", "Confirm the org"),
        SignInStep("verify", "Verify the org and user"),
    ),
    Method.JWT: (SignInStep("verify", "Verify the org and user"),),
}
_STEP_ICONS: Final = {
    StepState.WAITING: "circle-dashed",
    StepState.ACTIVE: "refresh-cw",
    StepState.DONE: "circle-check",
    StepState.STOPPED: "triangle-alert",
}
#: The scopes the External Client App asks for (CON-10), as the admin note names them.
SCOPES: Final = "api, refresh_token"
CALLBACK: Final = f"http://127.0.0.1:{DEFAULT_LOOPBACK_PORT}/callback"


def sign_in_steps(method: Method) -> tuple[SignInStep, ...]:
    """The steps a sign-in by ``method`` goes through, in order."""
    return _STEPS[method]


def step_icon(state: StepState) -> str:
    """The bundled icon that marks a step in ``state``."""
    return _STEP_ICONS[state]


class StepTrack:
    """The steps of one sign-in and where each stands. It moves only forward, as the
    sign-in reports; the services verify in one go, so the last step completes at once."""

    def __init__(self, method: Method) -> None:
        self._steps = sign_in_steps(method)
        self._states = [StepState.WAITING] * len(self._steps)

    @property
    def steps(self) -> tuple[SignInStep, ...]:
        return self._steps

    @property
    def states(self) -> tuple[StepState, ...]:
        return tuple(self._states)

    def reset(self) -> None:
        self._states = [StepState.WAITING] * len(self._steps)

    def start(self) -> None:
        self.reset()
        self._states[0] = StepState.ACTIVE

    def _reach(self, key: str) -> None:
        keys = [step.key for step in self._steps]
        if key not in keys:
            return
        index = keys.index(key)
        if self._states[index] is not StepState.WAITING:
            return  # never move back
        for before in range(index):
            self._states[before] = StepState.DONE
        self._states[index] = StepState.ACTIVE

    def browser_opened(self) -> None:
        self._reach("sign_in")

    def org_reached(self) -> None:
        self._reach("confirm")

    def confirmed(self) -> None:
        self._reach("verify")

    def stop(self) -> None:
        self._states = [
            StepState.STOPPED if state is StepState.ACTIVE else state for state in self._states
        ]

    def finish(self) -> None:
        self._states = [StepState.DONE] * len(self._steps)


def technical_details(
    method: Method, leaf: LeafState, error_kind: str | None
) -> tuple[tuple[str, str], ...]:
    """What a failed sign-in's Technical details show: the method, the browser's callback
    and scopes, the state and the kind of error. Never a token, key, username or address
    of the org (CON-13)."""
    title = next(choice.title for choice in METHODS if choice.method is method)
    rows: list[tuple[str, str]] = [("Sign-in method", title)]
    if method is Method.BROWSER:
        rows += [("Callback address", CALLBACK), ("Scopes", SCOPES)]
    rows.append(("Connection state", state_text(leaf.state)))
    if error_kind:
        rows.append(("Error", error_kind))
    if leaf.api_version:
        rows.append(("API version", leaf.api_version))
    return tuple(rows)


__all__ = [
    "ADMIN_NOTE",
    "CALLBACK",
    "CANCELLED",
    "LEGEND",
    "METHODS",
    "SCOPES",
    "BlockedPlanRow",
    "ConnectPresenter",
    "ConnectionBook",
    "ConnectionsPort",
    "LeafState",
    "Method",
    "MethodChoice",
    "SignInStep",
    "StepState",
    "StepTrack",
    "bind_explanation",
    "check_rows",
    "confirm_text",
    "connect_title",
    "declared_line",
    "failure_state",
    "failure_text",
    "org_facts",
    "org_match",
    "rebind_text",
    "same_org",
    "sign_in_steps",
    "step_icon",
    "technical_details",
]
