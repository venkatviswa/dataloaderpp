"""Sign-in and org verification (INT-021; CON-04, CON-07, CON-08, ENV-12, SPEC §5.1.1).

A sign-in only counts once the org and user it reached have been read back from Salesforce
and checked against the environment leaf: its expected type, its binding history, the
profile's verified user, and every other active leaf's binding. A first binding is written
only after the user confirms the org shown; a mismatch changes nothing. Checks that need no
sign-in (an archived leaf, a name already taken, a method not built yet) run first.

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
    Confirm,
    EnvironmentBinding,
    EnvironmentNotBoundError,
    OrgIdentity,
    OrgSession,
    SessionOpener,
    SignInMethodNotBuiltError,
    VerifiedType,
    check_identity,
    new_binding_id,
)
from dataloaderpp.core.connections import (
    ConnectionProfile,
    ProfileRepository,
    SignInMethod,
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

#: The name a profile gets when `dlpp login` is not given one.
DEFAULT_SF_CLI_NAME: Final = "Salesforce CLI"
_LOGGER = logging.getLogger("dataloaderpp.signin")


def _utc_now() -> datetime:
    return datetime.now(UTC)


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


@dataclass(frozen=True, slots=True)
class ConnectedSession:
    """A live session whose org and user were checked against the leaf's binding (INT-032)."""

    session: OrgSession
    identity: OrgIdentity
    binding: EnvironmentBinding
    outcome: SignInOutcome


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
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._registry = registry
        self._profiles = profiles
        self._bindings = bindings
        self._connections = connections
        self._opener = opener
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
        auth = AuthMethod.SF_CLI_DELEGATED
        if profile.method is SignInMethod.PKCE:
            auth = AuthMethod.ECA_PKCE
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
        key = name_key(profile.display_name)
        for other in self._profiles.list_profiles(leaf.id, include_archived=False):
            if name_key(other.display_name) == key:
                msg = "Another active connection profile of this environment already has this name."
                raise RegistryConflictError(msg)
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
        if not profile.active:
            msg = "This connection profile is archived. Sign in with dlpp login first."
            raise NoConnectionProfileError(msg)
        if profile.method is not SignInMethod.SF_CLI or profile.sf_target is None:
            msg = "Browser sign-in arrives in a later version; verify an sf CLI profile instead."
            raise SignInMethodNotBuiltError(msg)
        leaf, _, _ = self._connections.active_leaf(profile.environment_id)
        found = self._opener.open_sf_cli(profile.sf_target).identity()
        binding = self._check(leaf, found, profile)
        if binding is None:
            self._confirmed(found, confirm)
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
        )

    def connect(self, profile_id: str) -> ConnectedSession:
        """Open a session for reads, checked as ``verify`` checks it, and hand it over.

        Reads never bind: an environment with no binding yet is refused before any session
        opens, so a read can't be the first sign-in to an org. Nothing is written.
        """
        profile = self._connections.get_profile(profile_id)
        if not profile.active:
            msg = "This connection profile is archived. Sign in with dlpp login first."
            raise NoConnectionProfileError(msg)
        if profile.method is not SignInMethod.SF_CLI or profile.sf_target is None:
            msg = "Browser sign-in arrives in a later version; use an sf CLI profile instead."
            raise SignInMethodNotBuiltError(msg)
        leaf, _, _ = self._connections.active_leaf(profile.environment_id)
        if self._bindings.latest_binding(leaf.id) is None:
            msg = (
                "This environment is not bound to an org yet. Sign in with dlpp login and "
                "confirm the org first."
            )
            raise EnvironmentNotBoundError(msg)
        session = self._opener.open_sf_cli(profile.sf_target)
        found = session.identity()
        binding = self._check(leaf, found, profile)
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
        )
        return ConnectedSession(session=session, identity=found, binding=binding, outcome=outcome)


__all__ = [
    "DEFAULT_SF_CLI_NAME",
    "ConnectedSession",
    "EnvironmentNotBoundError",
    "NoConnectionProfileError",
    "SignInOutcome",
    "SignInService",
]
