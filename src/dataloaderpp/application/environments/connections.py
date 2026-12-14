"""The connection profile service (INT-020, CON-02, CON-03, CON-07, ENV-07, ENV-09).

Profiles live under an environment leaf in the registry; their secrets live only in the
OS keyring, in the leaf's client's namespace. This service keeps the two in step: a secret
is saved before the profile points at it, the keyring entry goes before a profile is
archived, and a reference whose client is not the profile's is refused. Secrets read or
saved are registered with the redactor so no log line can carry them. Log events carry
IDs and kinds only, never a name, host, alias or secret (§5.4, SEC-03).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.core.connections import (
    ConnectionContext,
    ConnectionProfile,
    KeyringRef,
    LoginHost,
    ProfileNotSignedInError,
    ProfileRepository,
    ProfileSecretError,
    SecretStore,
    SignInMethod,
    keyring_ref,
    new_profile_id,
)
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.redaction import MIN_SECRET_LENGTH, Redactor, log_event
from dataloaderpp.core.registry import (
    Environment,
    ExpectedType,
    RegistryArchivedError,
    RegistryRepository,
    RegistryStatus,
)

#: Where a leaf signs in unless the profile says otherwise. Scratch orgs and sandboxes
#: use test.salesforce.com; production and Developer Edition use login.salesforce.com.
DEFAULT_HOSTS: Final[dict[ExpectedType, LoginHost]] = {
    ExpectedType.PRODUCTION: LoginHost.PRODUCTION,
    ExpectedType.DEVELOPER: LoginHost.PRODUCTION,
    ExpectedType.SANDBOX: LoginHost.SANDBOX,
    ExpectedType.SCRATCH: LoginHost.SANDBOX,
}

_LOGGER = logging.getLogger("dataloaderpp.connections")


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ConnectionProfileService:
    """Create, rename, list, archive and pin connection profiles, and keep their secrets."""

    def __init__(
        self,
        registry: RegistryRepository,
        profiles: ProfileRepository,
        secrets: SecretStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        redactor: Redactor | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._registry = registry
        self._profiles = profiles
        self._secrets = secrets
        self._now = now
        self._redactor = redactor
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"connections.{event}", **fields)

    def _remember(self, secret: str) -> None:
        if self._redactor is not None and len(secret) >= MIN_SECRET_LENGTH:
            self._redactor.register(secret)

    # The leaf and its parents

    def _active_leaf(self, environment_id: str) -> tuple[Environment, str, str]:
        """The leaf, its family ID and its client ID; each must be active."""
        leaf = self._registry.get_environment(environment_id)
        if not leaf.active:
            raise RegistryArchivedError("environment")
        family = self._registry.get_family(leaf.org_family_id)
        if not family.active:
            raise RegistryArchivedError("org family")
        client = self._registry.get_client(family.client_id)
        if not client.active:
            raise RegistryArchivedError("client")
        return leaf, family.id, client.id

    def active_leaf(self, environment_id: str) -> tuple[Environment, str, str]:
        """The leaf, its family ID and its client ID, refusing if any is archived."""
        return self._active_leaf(environment_id)

    def _client_of(self, profile: ConnectionProfile) -> str:
        leaf = self._registry.get_environment(profile.environment_id)
        return self._registry.get_family(leaf.org_family_id).client_id

    def _active_profile(self, profile_id: str) -> ConnectionProfile:
        profile = self._profiles.get_profile(profile_id)
        if not profile.active:
            raise RegistryArchivedError("connection profile")
        return profile

    # Profiles

    def create_profile(
        self,
        environment_id: str,
        display_name: str,
        method: SignInMethod,
        *,
        login_host: LoginHost | None = None,
        my_domain: str | None = None,
        sf_target: str | None = None,
    ) -> ConnectionProfile:
        leaf, _, client_id = self._active_leaf(environment_id)
        host = DEFAULT_HOSTS[leaf.expected_type] if login_host is None else login_host
        profile = parse_contract(
            ConnectionProfile,
            {
                "id": new_profile_id(),
                "environment_id": environment_id,
                "display_name": display_name,
                "method": method,
                "login_host": host,
                "my_domain": my_domain,
                "sf_target": sf_target,
                "created_at": self._now(),
            },
        )
        self._profiles.add_profile(profile)
        self._log(
            "profile_created",
            profile_id=profile.id,
            environment_id=environment_id,
            client_id=client_id,
            method=method.value,
            login_host=host.value,
        )
        return profile

    def get_profile(self, profile_id: str) -> ConnectionProfile:
        return self._profiles.get_profile(profile_id)

    def list_profiles(
        self, environment_id: str, *, include_archived: bool = False
    ) -> list[ConnectionProfile]:
        self._registry.get_environment(environment_id)
        return self._profiles.list_profiles(environment_id, include_archived=include_archived)

    def rename_profile(self, profile_id: str, display_name: str) -> ConnectionProfile:
        profile = self._active_profile(profile_id)
        renamed = parse_contract(
            ConnectionProfile, profile.model_dump() | {"display_name": display_name}
        )
        self._profiles.update_profile(renamed)
        self._log("profile_renamed", profile_id=profile.id)
        return renamed

    def archive_profile(self, profile_id: str) -> ConnectionProfile:
        """Delete the keyring entry, then archive the row (ENV-10 keeps it)."""
        profile = self._disconnect(self._active_profile(profile_id))
        archived = parse_contract(
            ConnectionProfile,
            profile.model_dump() | {"status": RegistryStatus.ARCHIVED, "archived_at": self._now()},
        )
        self._profiles.update_profile(archived)
        self._log("profile_archived", profile_id=profile.id)
        return archived

    # Secrets (CON-03)

    def store_secret(self, profile_id: str, refresh_token: str) -> KeyringRef:
        """Save a browser sign-in's refresh token in the keyring and point the profile at
        it. Nothing is changed if the keyring refuses."""
        profile = self._active_profile(profile_id)
        if profile.method is not SignInMethod.PKCE:
            msg = "Only a browser sign-in profile keeps a refresh token."
            raise ProfileSecretError(msg)
        _, _, client_id = self._active_leaf(profile.environment_id)
        ref = keyring_ref(client_id, profile.id)
        self._remember(refresh_token)
        self._secrets.put(ref, refresh_token)
        self._profiles.update_profile(profile.model_copy(update={"secret_ref": ref}))
        self._log("secret_stored", profile_id=profile.id, client_id=client_id)
        return ref

    def _checked_ref(self, profile: ConnectionProfile) -> KeyringRef | None:
        ref = profile.secret_ref
        if ref is not None and ref != keyring_ref(self._client_of(profile), profile.id):
            msg = "This profile's keyring reference is outside its client, so it was not used."
            raise ProfileSecretError(msg)
        return ref

    def read_secret(self, profile_id: str) -> str:
        """The profile's refresh token from the keyring, registered with the redactor."""
        profile = self._active_profile(profile_id)
        ref = self._checked_ref(profile)
        if ref is None:
            raise ProfileNotSignedInError
        secret = self._secrets.get(ref)
        if secret is None:
            raise ProfileNotSignedInError
        self._remember(secret)
        self._log("secret_read", profile_id=profile.id)
        return secret

    def _disconnect(self, profile: ConnectionProfile) -> ConnectionProfile:
        ref = self._checked_ref(profile)
        if ref is None:
            return profile
        removed = self._secrets.delete(ref)
        cleared = profile.model_copy(update={"secret_ref": None})
        self._profiles.update_profile(cleared)
        self._log("disconnected", profile_id=profile.id, removed=removed)
        return cleared

    def disconnect(self, profile_id: str) -> ConnectionProfile:
        """Delete the saved sign-in from the keyring and clear the profile's reference."""
        return self._disconnect(self._active_profile(profile_id))

    # Operation context (CON-07)

    def pin(self, profile_id: str) -> ConnectionContext:
        """The fixed client, family, leaf and profile an operation runs against."""
        profile = self._active_profile(profile_id)
        leaf, family_id, client_id = self._active_leaf(profile.environment_id)
        return ConnectionContext(
            client_id=client_id,
            family_id=family_id,
            environment_id=leaf.id,
            profile_id=profile.id,
            method=profile.method,
            access_policy=leaf.access_policy,
        )


__all__ = ["DEFAULT_HOSTS", "ConnectionProfileService"]
