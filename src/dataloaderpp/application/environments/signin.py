"""Sign-in and org verification (INT-021, INT-022; CON-01, CON-03, CON-04, CON-07, CON-08,
ENV-12, SPEC §5.1.1).

A sign-in only counts once the org and user it reached have been read back from Salesforce
and checked against the environment leaf: its expected type, its binding history, the
profile's verified user, and every other active leaf's binding. A first binding is written
only after the user confirms the org shown; a mismatch changes nothing. Checks that need no
sign-in (an archived leaf, a name already taken, a method not built yet) run first.

A browser sign-in's refresh token reaches the keyring only after every check and the
confirmation pass. Whenever it is not kept, it is revoked, best effort. A rotated refresh
token replaces the saved one only after the org and user checks pass again.

Log events carry registry IDs and kinds only, never an org ID, user ID, username, alias or
token (§5.4, SEC-03).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.application.environments.connections import (
    DEFAULT_HOSTS,
    ConnectionProfileService,
)
from dataloaderpp.core.bindings import (
    AuthMethod,
    BindingNotConfirmedError,
    BindingRepository,
    BrowserPrompt,
    Confirm,
    DuplicateOrgBindingError,
    EnvironmentBinding,
    EnvironmentNotBoundError,
    OrgIdentity,
    OrgSession,
    OrgTypeMismatchError,
    PkceOpener,
    PkceSession,
    RebindNotNeededError,
    SessionOpener,
    SignInMethodNotBuiltError,
    VerificationCheck,
    VerifiedType,
    check_identity,
    new_binding_id,
    verification_checks,
)
from dataloaderpp.core.connections import (
    ConnectionProfile,
    LoginHost,
    ProfileRepository,
    SignInMethod,
    check_consumer_key,
    new_profile_id,
)
from dataloaderpp.core.errors import DataLoaderError, parse_contract
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import (
    Environment,
    RegistryConflictError,
    RegistryRepository,
    RegistryStatus,
    name_key,
)
from dataloaderpp.core.signin import NoConsumerKeyError

#: The name a profile gets when `dlpp login` is not given one.
DEFAULT_SF_CLI_NAME: Final = "Salesforce CLI"
#: The name a browser sign-in profile gets when `dlpp login --method pkce` is not given one.
DEFAULT_PKCE_NAME: Final = "Browser sign-in"
_LOGGER = logging.getLogger("dataloaderpp.signin")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _auth_method(profile: ConnectionProfile) -> AuthMethod:
    if profile.method is SignInMethod.PKCE:
        return AuthMethod.ECA_PKCE
    return AuthMethod.SF_CLI_DELEGATED


class NoConnectionProfileError(DataLoaderError):
    """`dlpp verify` named an environment with no single active profile to use."""

    code = "no_connection_profile"


@dataclass(frozen=True, slots=True)
class SignInOutcome:
    """What a verified sign-in proved; IDs and the type only."""

    profile_id: str
    environment_id: str
    org_id: str
    verified_type: VerifiedType
    new_binding: bool
    binding_version: int
    method: SignInMethod = SignInMethod.SF_CLI
    profile_name: str = ""


@dataclass(frozen=True, slots=True)
class ConnectedSession:
    """A live session whose org and user were checked against the leaf's binding (INT-032)."""

    session: OrgSession
    identity: OrgIdentity
    binding: EnvironmentBinding
    outcome: SignInOutcome


@dataclass(frozen=True, slots=True)
class ConnectionTest:
    """What Test connection found (CON-04, mockup 04): the checks, and whether the org
    changed since the leaf was bound (a sandbox refresh needs a rebind, ENV-12)."""

    profile_id: str
    environment_id: str
    org_id: str
    verified_type: VerifiedType
    api_version: str
    checks: tuple[VerificationCheck, ...]
    passed: bool
    rebind_needed: bool


class SignInService:
    """`dlpp login` and `dlpp verify` over the registry and a session opener."""

    def __init__(
        self,
        registry: RegistryRepository,
        profiles: ProfileRepository,
        bindings: BindingRepository,
        connections: ConnectionProfileService,
        opener: SessionOpener,
        *,
        pkce: PkceOpener | None = None,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._registry = registry
        self._profiles = profiles
        self._bindings = bindings
        self._connections = connections
        self._opener = opener
        self._pkce = pkce
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"signin.{event}", **fields)

    def _check(
        self, leaf: Environment, found: OrgIdentity, profile: ConnectionProfile | None
    ) -> EnvironmentBinding | None:
        binding = self._bindings.latest_binding(leaf.id)
        others = [e for e in self._bindings.leaves_bound_to(found.org_id) if e != leaf.id]
        check_identity(
            leaf,
            found,
            binding=binding,
            profile_user_id=None if profile is None else profile.verified_user_id,
            other_leaves=others,
        )
        return binding

    def _confirmed(self, found: OrgIdentity, confirm: Confirm) -> None:
        if not confirm(found):
            msg = "The org was not confirmed, so it was not bound and nothing was changed."
            raise BindingNotConfirmedError(msg)

    def _first_binding(
        self, leaf: Environment, profile: ConnectionProfile, found: OrgIdentity
    ) -> EnvironmentBinding:
        auth = _auth_method(profile)
        binding = EnvironmentBinding(
            id=new_binding_id(),
            environment_id=leaf.id,
            profile_id=profile.id,
            version=1,
            org_id=found.org_id,
            verified_type=found.verified_type,
            auth_method=auth,
            api_version=found.api_version,
            instance_url=found.instance_url,
            verified_at=self._now(),
        )
        self._bindings.add_binding(binding)
        self._log(
            "bound",
            environment_id=leaf.id,
            profile_id=profile.id,
            binding_id=binding.id,
            version=binding.version,
            verified_type=found.verified_type.value,
        )
        return binding

    def _name_free(self, leaf: Environment, display_name: str) -> None:
        key = name_key(display_name)
        for other in self._profiles.list_profiles(leaf.id, include_archived=False):
            if name_key(other.display_name) == key:
                msg = "Another active connection profile of this environment already has this name."
                raise RegistryConflictError(msg)

    def _pkce_opener(self) -> PkceOpener:
        if self._pkce is None:
            msg = "Browser sign-in isn't available in this build; use --method sf-cli instead."
            raise SignInMethodNotBuiltError(msg)
        return self._pkce

    def _revoke(self, profile: ConnectionProfile, session: PkceSession) -> None:
        try:
            token = session.refresh_token
        except Exception:  # noqa: BLE001 - nothing to revoke if it can't be read
            return
        self._pkce_opener().revoke(profile.login_url, token)
        self._log("refresh_revoked", environment_id=profile.environment_id)

    def _discard(self, profile: ConnectionProfile) -> None:
        """Undo a profile written during a sign-in that then failed: keyring entry gone,
        row archived (ENV-10 keeps rows)."""
        current = self._profiles.get_profile(profile.id)
        if current.active:
            self._connections.archive_profile(profile.id)

    def _open(self, profile: ConnectionProfile) -> tuple[OrgSession, str | None]:
        """A session for a saved profile, and the refresh token it resumed from (browser
        sign-in only)."""
        if profile.method is SignInMethod.SF_CLI and profile.sf_target is not None:
            return self._opener.open_sf_cli(profile.sf_target), None
        if profile.method is not SignInMethod.PKCE:
            msg = "That sign-in method arrives in a later version."
            raise SignInMethodNotBuiltError(msg)
        pkce = self._pkce_opener()
        if profile.consumer_key is None:
            raise NoConsumerKeyError
        saved = self._connections.read_secret(profile.id)
        return pkce.resume(profile.login_url, profile.consumer_key, saved), saved

    def _keep_rotated(
        self, profile: ConnectionProfile, session: OrgSession, saved: str | None
    ) -> None:
        if saved is None:
            return
        rotated = session.refresh_token  # type: ignore[attr-defined]  # a PkceSession
        if isinstance(rotated, str) and rotated != saved:
            self._connections.store_secret(profile.id, rotated)
            self._log("refresh_rotated", profile_id=profile.id)
        keep = getattr(session, "keep_rotations", None)
        if callable(keep):
            keep(lambda token: self._save_rotated(profile, token))

    def _save_rotated(self, profile: ConnectionProfile, token: str) -> None:
        """Save a refresh token rotated mid-session (review, Dec 22). A keyring that
        refuses doesn't stop the work in hand; the next launch asks to sign in again. A
        profile disconnected or archived since the session opened stays that way."""
        try:
            current = self._connections.get_profile(profile.id)
            if not current.active or current.secret_ref is None:
                self._log("refresh_rotation_dropped", profile_id=profile.id)
                return
            self._connections.store_secret(profile.id, token)
        except DataLoaderError:
            self._log("refresh_rotation_not_saved", profile_id=profile.id)
            return
        self._log("refresh_rotated", profile_id=profile.id)

    def _preflight(self, profile: ConnectionProfile) -> None:
        if not profile.active:
            msg = "This connection profile is archived. Sign in with dlpp login first."
            raise NoConnectionProfileError(msg)
        if profile.method is SignInMethod.PKCE:
            self._pkce_opener()
            if profile.consumer_key is None:
                raise NoConsumerKeyError
        elif profile.method is not SignInMethod.SF_CLI or profile.sf_target is None:
            msg = "That sign-in method arrives in a later version."
            raise SignInMethodNotBuiltError(msg)

    def login_pkce(
        self,
        environment_id: str,
        consumer_key: str,
        prompt: BrowserPrompt,
        *,
        confirm: Confirm,
        display_name: str | None = None,
        my_domain: str | None = None,
    ) -> SignInOutcome:
        """Sign in in the browser with an External Client App (PKCE), verify the org and
        user, then save a profile and keep the refresh token in the keyring (CON-01, CON-03).

        Nothing is written, and the refresh token is revoked, if a check or the
        confirmation fails or the keyring refuses.
        """
        leaf, _, _ = self._connections.active_leaf(environment_id)
        pkce = self._pkce_opener()
        key = check_consumer_key(consumer_key)
        name = DEFAULT_PKCE_NAME if display_name is None else display_name
        host = DEFAULT_HOSTS[leaf.expected_type] if my_domain is None else LoginHost.MY_DOMAIN
        profile = parse_contract(
            ConnectionProfile,
            {
                "id": new_profile_id(),
                "environment_id": leaf.id,
                "display_name": name,
                "method": SignInMethod.PKCE,
                "login_host": host,
                "my_domain": None if my_domain is None else my_domain.strip().lower(),
                "consumer_key": key,
                "created_at": self._now(),
            },
        )
        self._name_free(leaf, profile.display_name)
        session = pkce.sign_in(profile.login_url, key, prompt)
        written = False
        try:
            found = session.identity()
            binding = self._check(leaf, found, None)
            if binding is None:
                self._confirmed(found, confirm)
            profile = profile.model_copy(update={"verified_user_id": found.user_id})
            self._profiles.add_profile(profile)
            written = True
            self._connections.store_secret(profile.id, session.refresh_token)
            self._log("profile_verified", environment_id=leaf.id, profile_id=profile.id)
            new = binding is None
            if binding is None:
                binding = self._first_binding(leaf, profile, found)
        except BaseException:
            if written:
                self._discard(profile)
            self._revoke(profile, session)
            raise
        return SignInOutcome(
            profile_id=profile.id,
            environment_id=leaf.id,
            org_id=found.org_id,
            verified_type=found.verified_type,
            new_binding=new,
            binding_version=binding.version,
            method=profile.method,
            profile_name=profile.display_name,
        )

    def login_sf_cli(
        self,
        environment_id: str,
        target: str,
        *,
        display_name: str | None = None,
        confirm: Confirm,
    ) -> SignInOutcome:
        """Sign in through `sf`, verify the org and user, then save a profile for them.

        A leaf with no binding yet is bound to the org after ``confirm`` agrees. Nothing is
        written if the sign-in, a check or the confirmation fails.
        """
        leaf, _, _ = self._connections.active_leaf(environment_id)
        name = DEFAULT_SF_CLI_NAME if display_name is None else display_name
        profile = parse_contract(
            ConnectionProfile,
            {
                "id": new_profile_id(),
                "environment_id": leaf.id,
                "display_name": name,
                "method": SignInMethod.SF_CLI,
                "login_host": DEFAULT_HOSTS[leaf.expected_type],
                "sf_target": target,
                "created_at": self._now(),
            },
        )
        self._name_free(leaf, profile.display_name)
        assert profile.sf_target is not None  # noqa: S101 - an sf CLI profile always has one
        found = self._opener.open_sf_cli(profile.sf_target).identity()
        binding = self._check(leaf, found, None)
        if binding is None:
            self._confirmed(found, confirm)
        profile = profile.model_copy(update={"verified_user_id": found.user_id})
        self._profiles.add_profile(profile)
        self._log("profile_verified", environment_id=leaf.id, profile_id=profile.id)
        if binding is None:
            try:
                binding = self._first_binding(leaf, profile, found)
            except BaseException:
                archived = profile.model_copy(
                    update={"status": RegistryStatus.ARCHIVED, "archived_at": self._now()}
                )
                self._profiles.update_profile(archived)
                raise
            new = True
        else:
            new = False
        return SignInOutcome(
            profile_id=profile.id,
            environment_id=leaf.id,
            org_id=found.org_id,
            verified_type=found.verified_type,
            new_binding=new,
            binding_version=binding.version,
            method=profile.method,
            profile_name=profile.display_name,
        )

    def profile_for(self, environment_id: str) -> str:
        """The one active profile of a leaf, for `dlpp verify CLIENT FAMILY ALIAS`."""
        profiles = self._profiles.list_profiles(environment_id, include_archived=False)
        if not profiles:
            msg = "This environment has no connection profile yet. Sign in with dlpp login first."
            raise NoConnectionProfileError(msg)
        if len(profiles) > 1:
            msg = (
                "This environment has more than one connection profile. Name the profile ID; "
                "dlpp connection list shows them."
            )
            raise NoConnectionProfileError(msg)
        return profiles[0].id

    def verify(self, profile_id: str, *, confirm: Confirm) -> SignInOutcome:
        """Sign in with a saved profile and check the org and user again (CON-04)."""
        profile = self._connections.get_profile(profile_id)
        self._preflight(profile)
        leaf, _, _ = self._connections.active_leaf(profile.environment_id)
        session, saved = self._open(profile)
        found = session.identity()
        binding = self._check(leaf, found, profile)
        if binding is None:
            self._confirmed(found, confirm)
        self._keep_rotated(profile, session, saved)
        if profile.verified_user_id is None:
            profile = profile.model_copy(update={"verified_user_id": found.user_id})
            self._profiles.update_profile(profile)
        new = binding is None
        if binding is None:
            binding = self._first_binding(leaf, profile, found)
        self._log("verified", environment_id=leaf.id, profile_id=profile.id, new_binding=new)
        return SignInOutcome(
            profile_id=profile.id,
            environment_id=leaf.id,
            org_id=found.org_id,
            verified_type=found.verified_type,
            new_binding=new,
            binding_version=binding.version,
            method=profile.method,
            profile_name=profile.display_name,
        )

    def inspect(self, profile_id: str) -> ConnectionTest:
        """Test connection: sign in with a saved profile and compare the org, type, user
        and API version with the leaf, without raising on a mismatch (CON-04).

        Nothing is written, except a rotated refresh token once every check passes.
        """
        profile = self._connections.get_profile(profile_id)
        self._preflight(profile)
        leaf, _, _ = self._connections.active_leaf(profile.environment_id)
        binding = self._bindings.latest_binding(leaf.id)
        session, saved = self._open(profile)
        found = session.identity()
        checks = verification_checks(
            leaf, found, binding=binding, profile_user_id=profile.verified_user_id
        )
        passed = binding is not None and all(c.result.value != "mismatch" for c in checks)
        if passed:
            self._keep_rotated(profile, session, saved)
        rebind = binding is not None and binding.org_id != found.org_id
        self._log("tested", environment_id=leaf.id, profile_id=profile.id, passed=passed)
        return ConnectionTest(
            profile_id=profile.id,
            environment_id=leaf.id,
            org_id=found.org_id,
            verified_type=found.verified_type,
            api_version=found.api_version,
            checks=checks,
            passed=passed,
            rebind_needed=rebind,
        )

    def rebind(self, profile_id: str, *, confirm: Confirm) -> SignInOutcome:
        """Bind the leaf to the org its sandbox now reports, after a refresh (ENV-12).

        Refuses an org of the wrong type, the org it is already bound to, and an org bound
        to another leaf. The new org must be confirmed. A new binding version is added and
        the old one kept; the pinned API version stays. A refresh gives users new IDs, so
        the profile's verified user becomes the one this sign-in reached. Saved plans stay
        blocked: their hash binds the old binding.
        """
        profile = self._connections.get_profile(profile_id)
        self._preflight(profile)
        leaf, _, _ = self._connections.active_leaf(profile.environment_id)
        old = self._bindings.latest_binding(leaf.id)
        if old is None:
            msg = (
                "This environment is not bound to an org yet, so there is nothing to rebind. "
                "Connect it instead."
            )
            raise EnvironmentNotBoundError(msg)
        session, saved = self._open(profile)
        found = session.identity()
        if found.verified_type.value != leaf.expected_type.value:
            raise OrgTypeMismatchError(leaf.expected_type, found.verified_type)
        if found.org_id == old.org_id:
            raise RebindNotNeededError
        others = [e for e in self._bindings.leaves_bound_to(found.org_id) if e != leaf.id]
        if others:
            raise DuplicateOrgBindingError(others)
        self._confirmed(found, confirm)
        self._keep_rotated(profile, session, saved)
        self._profiles.update_profile(
            profile.model_copy(update={"verified_user_id": found.user_id})
        )
        binding = EnvironmentBinding(
            id=new_binding_id(),
            environment_id=leaf.id,
            profile_id=profile.id,
            version=old.version + 1,
            org_id=found.org_id,
            verified_type=found.verified_type,
            auth_method=_auth_method(profile),
            api_version=old.api_version,
            instance_url=found.instance_url,
            verified_at=self._now(),
        )
        self._bindings.add_binding(binding)
        self._log(
            "rebound",
            environment_id=leaf.id,
            profile_id=profile.id,
            binding_id=binding.id,
            version=binding.version,
        )
        return SignInOutcome(
            profile_id=profile.id,
            environment_id=leaf.id,
            org_id=found.org_id,
            verified_type=found.verified_type,
            new_binding=True,
            binding_version=binding.version,
            method=profile.method,
            profile_name=profile.display_name,
        )

    def _revoke_saved(self, profile: ConnectionProfile) -> None:
        """Revoke a browser sign-in's saved refresh token at Salesforce, best effort, so a
        disconnect doesn't leave it valid there (backlog item from INT-022)."""
        if profile.method is not SignInMethod.PKCE or profile.secret_ref is None:
            return
        if self._pkce is None:
            return
        try:
            token = self._connections.read_secret(profile.id)
        except DataLoaderError:
            return
        self._pkce.revoke(profile.login_url, token)
        self._log("refresh_revoked", environment_id=profile.environment_id)

    def disconnect(self, profile_id: str) -> ConnectionProfile:
        """Revoke a browser sign-in at Salesforce (best effort), then delete it from the
        keyring (ENV-10: only by this explicit action). The profile stays."""
        profile = self._connections.get_profile(profile_id)
        if profile.active:
            self._revoke_saved(profile)
        return self._connections.disconnect(profile_id)

    def archive_profile(self, profile_id: str) -> ConnectionProfile:
        """``disconnect``, then archive the profile row (ENV-10 keeps it)."""
        profile = self._connections.get_profile(profile_id)
        if profile.active:
            self._revoke_saved(profile)
        return self._connections.archive_profile(profile_id)

    def profiles(self, environment_id: str) -> list[ConnectionProfile]:
        """The leaf's active connection profiles (ENV-07)."""
        return self._connections.list_profiles(environment_id)

    def binding(self, environment_id: str) -> EnvironmentBinding | None:
        """The leaf's current binding, if it has one."""
        return self._bindings.latest_binding(environment_id)

    def connect(self, profile_id: str) -> ConnectedSession:
        """Open a session for reads, checked as ``verify`` checks it, and hand it over.

        Reads never bind: an environment with no binding yet is refused before any session
        opens, so a read can't be the first sign-in to an org. Nothing is written.
        """
        profile = self._connections.get_profile(profile_id)
        self._preflight(profile)
        leaf, _, _ = self._connections.active_leaf(profile.environment_id)
        if self._bindings.latest_binding(leaf.id) is None:
            msg = (
                "This environment is not bound to an org yet. Sign in with dlpp login and "
                "confirm the org first."
            )
            raise EnvironmentNotBoundError(msg)
        session, saved = self._open(profile)
        found = session.identity()
        binding = self._check(leaf, found, profile)
        self._keep_rotated(profile, session, saved)
        if binding is None:  # pragma: no cover - checked above; kept for the type checker
            raise EnvironmentNotBoundError("This environment is not bound to an org yet.")
        self._log("connected", environment_id=leaf.id, profile_id=profile.id)
        outcome = SignInOutcome(
            profile_id=profile.id,
            environment_id=leaf.id,
            org_id=found.org_id,
            verified_type=found.verified_type,
            new_binding=False,
            binding_version=binding.version,
            method=profile.method,
            profile_name=profile.display_name,
        )
        return ConnectedSession(session=session, identity=found, binding=binding, outcome=outcome)


__all__ = [
    "DEFAULT_PKCE_NAME",
    "DEFAULT_SF_CLI_NAME",
    "ConnectedSession",
    "ConnectionTest",
    "EnvironmentNotBoundError",
    "NoConnectionProfileError",
    "SignInOutcome",
    "SignInService",
]
