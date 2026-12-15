"""Connection profile contracts (INT-020, CON-02, CON-03, CON-07, CON-13, ENV-07).

A connection profile says how DataLoader++ signs in to one environment leaf: the method,
the sign-in host and, for the ``sf`` CLI, which alias or username to ask the CLI for. A
leaf may have several profiles for different people or integration users (ENV-07).

A profile never holds a secret. Browser sign-in keeps its refresh token in the OS keyring;
the profile keeps only a ``KeyringRef``, built from the client and profile IDs so it never
holds free text, and named under its client so clients never share a keyring namespace
(CON-03, ENV-09). The ``sf`` CLI keeps its own credentials, and the access token it hands
over stays in memory only (CON-08), so an ``sf_cli`` profile has no reference at all.
There is no password or security token anywhere, by design (CON-13, AC-36).

``SecretStore`` and ``ProfileRepository`` are the ports; ``infrastructure`` implements them.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Final, Protocol, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from dataloaderpp.core.bindings import UserId
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import new_id
from dataloaderpp.core.redaction import Redactor
from dataloaderpp.core.registry import (
    AccessPolicy,
    ClientId,
    DisplayName,
    EnvironmentId,
    FamilyId,
    _Archivable,
)

KEYRING_SERVICE_PREFIX: Final = "dataloaderpp/"
SF_TARGET_MAX: Final = 255
HOST_MAX: Final = 253

ProfileId = Annotated[str, Field(pattern=r"^profile_[0-9a-f]{32}$")]

_CLIENT_ID = re.compile(r"client_[0-9a-f]{32}")
_PROFILE_ID = re.compile(r"profile_[0-9a-f]{32}")
_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
_MY_DOMAIN = re.compile(rf"(?:{_LABEL}\.)+my\.salesforce\.com")
_SF_TARGET = re.compile(r"[A-Za-z0-9._@+][A-Za-z0-9._@+-]{0,254}")
_CONSUMER_KEY = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]{19,255}")


def new_profile_id() -> str:
    return new_id("profile")


class SignInMethod(StrEnum):
    """How a profile signs in (DEC-05: ECA PKCE first, ``sf`` CLI as the fallback)."""

    SF_CLI = "sf_cli"
    PKCE = "pkce"


class LoginHost(StrEnum):
    """Where sign-in starts (CON-02). My Domain names its own host."""

    PRODUCTION = "production"
    SANDBOX = "sandbox"
    MY_DOMAIN = "my_domain"


LOGIN_URLS: Final[dict[LoginHost, str]] = {
    LoginHost.PRODUCTION: "https://login.salesforce.com",
    LoginHost.SANDBOX: "https://test.salesforce.com",
}


def _lower(value: object) -> object:
    return value.lower() if isinstance(value, str) else value


def _check_host(value: str) -> str:
    if len(value) > HOST_MAX or not _MY_DOMAIN.fullmatch(value):
        msg = "A My Domain host is a name ending in .my.salesforce.com, with no scheme or path."
        raise ValueError(msg)
    return value


def _check_sf_target(value: object) -> object:
    if not isinstance(value, str):
        return value
    if not _SF_TARGET.fullmatch(value) or Redactor().scrub(value) != value:
        msg = "An sf alias or username uses letters, digits and ._@+- only."
        raise ValueError(msg)
    return value


def _check_consumer_key(value: object) -> object:
    if isinstance(value, str) and not _CONSUMER_KEY.fullmatch(value):
        msg = (
            "A consumer key is the External Client App's key from Salesforce: 20 to 256 "
            "letters, digits, dots, underscores or hyphens, not starting with a hyphen."
        )
        raise ValueError(msg)
    return value


def check_consumer_key(value: object) -> str:
    """``value`` if it is a well-formed consumer key; ValueError otherwise. The key itself
    is never repeated in the message."""
    if not isinstance(value, str):
        msg = "A consumer key is the External Client App's key from Salesforce."
        raise ValueError(msg)
    _check_consumer_key(value)
    return value


#: An External Client App's consumer key (INT-022, CON-01). A public PKCE client has no
#: secret, so the key alone opens nothing; it is still never logged or printed.
ConsumerKey = Annotated[str, BeforeValidator(_check_consumer_key)]

MyDomainHost = Annotated[str, BeforeValidator(_lower), Field(min_length=1, max_length=HOST_MAX)]
SfTarget = Annotated[
    str, BeforeValidator(_check_sf_target), Field(min_length=1, max_length=SF_TARGET_MAX)
]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class KeyringRef(_Frozen):
    """Where a profile's refresh token lives in the OS keyring. Holds no secret."""

    service: Annotated[str, Field(pattern=r"^dataloaderpp/client_[0-9a-f]{32}$")]
    account: Annotated[str, Field(pattern=r"^profile_[0-9a-f]{32}/refresh_token$")]

    @property
    def client_id(self) -> str:
        return self.service.removeprefix(KEYRING_SERVICE_PREFIX)

    @property
    def profile_id(self) -> str:
        return self.account.split("/", 1)[0]


def keyring_ref(client_id: str, profile_id: str) -> KeyringRef:
    """The one keyring place for a profile's refresh token, in its client's namespace."""
    if not _CLIENT_ID.fullmatch(client_id):
        msg = "A keyring reference needs a client ID."
        raise ValueError(msg)
    if not _PROFILE_ID.fullmatch(profile_id):
        msg = "A keyring reference needs a profile ID."
        raise ValueError(msg)
    return KeyringRef(
        service=f"{KEYRING_SERVICE_PREFIX}{client_id}", account=f"{profile_id}/refresh_token"
    )


class ConnectionProfile(_Archivable):
    """A named way to sign in to one environment leaf (ENV-07)."""

    id: ProfileId
    environment_id: EnvironmentId
    display_name: DisplayName
    method: SignInMethod
    login_host: LoginHost
    my_domain: MyDomainHost | None = None
    sf_target: SfTarget | None = None
    secret_ref: KeyringRef | None = None
    #: The Salesforce user the first verified sign-in reached (INT-021, CON-04); a later
    #: sign-in as anyone else is refused.
    verified_user_id: UserId | None = None
    #: The External Client App a browser sign-in uses (INT-022); PKCE profiles only.
    consumer_key: ConsumerKey | None = None

    @model_validator(mode="after")
    def _rules(self) -> Self:
        if (self.login_host is LoginHost.MY_DOMAIN) != (self.my_domain is not None):
            msg = "A My Domain profile names its host, and no other profile does."
            raise ValueError(msg)
        if self.my_domain is not None:
            _check_host(self.my_domain)
        if self.method is SignInMethod.SF_CLI:
            if self.sf_target is None:
                msg = "An sf CLI profile names the sf alias or username to use."
                raise ValueError(msg)
            if self.secret_ref is not None:
                msg = "An sf CLI profile keeps nothing in the keyring."
                raise ValueError(msg)
        elif self.sf_target is not None:
            msg = "Only an sf CLI profile names an sf alias or username."
            raise ValueError(msg)
        if self.consumer_key is not None and self.method is not SignInMethod.PKCE:
            msg = "Only a browser sign-in profile names an External Client App's consumer key."
            raise ValueError(msg)
        if self.secret_ref is not None and self.secret_ref.profile_id != self.id:
            msg = "A profile's keyring reference names that profile."
            raise ValueError(msg)
        return self

    @property
    def login_url(self) -> str:
        if self.login_host is LoginHost.MY_DOMAIN:
            return f"https://{self.my_domain}"
        return LOGIN_URLS[self.login_host]


class ConnectionContext(_Frozen):
    """The fixed context one operation pins, by ID (CON-07). Switching the UI's selection
    never changes a context that an operation already holds."""

    client_id: ClientId
    family_id: FamilyId
    environment_id: EnvironmentId
    profile_id: ProfileId
    method: SignInMethod
    access_policy: AccessPolicy

    @property
    def read_only(self) -> bool:
        return self.access_policy is AccessPolicy.READ_ONLY


class SecureStoreUnavailableError(DataLoaderError):
    """No secure credential store, so nothing was saved or read (CON-03)."""

    code = "secure_store_unavailable"

    def __init__(self) -> None:
        super().__init__(
            "No secure credential store is available on this computer, so nothing was "
            "saved or read. DataLoader++ never keeps sign-in secrets in a plain file. "
            "Unlock or set up the system keychain and try again."
        )


class ProfileSecretError(DataLoaderError):
    """A secret for a profile that keeps none, or a reference outside its client."""

    code = "profile_secret"


class ProfileNotSignedInError(DataLoaderError):
    code = "profile_not_signed_in"

    def __init__(self) -> None:
        super().__init__("This profile has no saved sign-in. Sign in again.")


class SecretStore(Protocol):
    """The OS keyring, behind a port. Every method raises ``SecureStoreUnavailableError``
    when no secure backend is available."""

    def put(self, ref: KeyringRef, value: str) -> None: ...
    def get(self, ref: KeyringRef) -> str | None: ...
    def delete(self, ref: KeyringRef) -> bool: ...


class ProfileRepository(Protocol):
    """Connection profiles in the registry. Each method is one transaction."""

    def add_profile(self, profile: ConnectionProfile) -> None: ...
    def update_profile(self, profile: ConnectionProfile) -> None: ...
    def get_profile(self, profile_id: str) -> ConnectionProfile: ...
    def list_profiles(
        self, environment_id: str, *, include_archived: bool
    ) -> list[ConnectionProfile]: ...


__all__ = [
    "LOGIN_URLS",
    "ConnectionContext",
    "ConnectionProfile",
    "ConsumerKey",
    "KeyringRef",
    "LoginHost",
    "ProfileId",
    "ProfileNotSignedInError",
    "ProfileRepository",
    "ProfileSecretError",
    "SecretStore",
    "SecureStoreUnavailableError",
    "SignInMethod",
    "check_consumer_key",
    "keyring_ref",
    "new_profile_id",
]
