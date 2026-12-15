"""Org identity, binding history and the verification rules (INT-021; CON-04, CON-07,
ENV-12, SPEC §5.1.1).

A sign-in proves which org and user it reached (``OrgIdentity``). ``check_identity``
compares that with what the environment leaf expects and with its binding history; a
mismatch blocks before anything is written. Binding rows are immutable: a changed org
needs an explicit rebind (INT-023), which adds a new version and keeps the old one.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Protocol
from urllib.parse import urlsplit

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import new_id
from dataloaderpp.core.registry import Environment, EnvironmentId, ExpectedType

_ID_BODY: Final = re.compile(r"[0-9A-Za-z]{15}(?:[0-9A-Za-z]{3})?")
_CHECKSUM_LETTERS: Final = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"
_API_VERSION: Final = re.compile(r"[0-9]{2,3}\.0")
_HOST_LABEL: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_PRINTABLE: Final = re.compile(r"[ -~]{1,80}")
DEVELOPER_EDITION: Final = "Developer Edition"
#: Delegated sign-ins use this for the binding's ``auth_method`` (SPEC §5.1.1).
INSTANCE_URL_MAX: Final = 300


def _canonical(value: object, prefix: str, kind: str) -> str:
    """A 15 or 18 character Salesforce ID in its 18 character form."""
    if not isinstance(value, str) or not _ID_BODY.fullmatch(value) or not value.startswith(prefix):
        msg = f"A {kind} is a 15 or 18 character Salesforce ID starting with {prefix}."
        raise ValueError(msg)
    base = value[:15]
    suffix = ""
    for start in range(0, 15, 5):
        chunk = base[start : start + 5]
        bits = sum(1 << i for i, char in enumerate(chunk) if "A" <= char <= "Z")
        suffix += _CHECKSUM_LETTERS[bits]
    if len(value) == 18 and value[15:] != suffix:
        msg = f"That {kind} has the wrong checksum in its last three characters."
        raise ValueError(msg)
    return base + suffix


def canonical_org_id(value: object) -> str:
    """The 18 character form of a ``00D`` org ID, so 15 and 18 character forms compare."""
    return _canonical(value, "00D", "org ID")


def canonical_user_id(value: object) -> str:
    """The 18 character form of a ``005`` user ID."""
    return _canonical(value, "005", "user ID")


def _instance_url(value: str) -> str:
    """An ``https`` URL with a host and nothing else; the transport checks the domain."""
    parts = urlsplit(value)
    host = parts.hostname or ""
    labels = host.split(".")
    if (
        len(value) > INSTANCE_URL_MAX
        or parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or parts.port is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or len(labels) < 2
        or not all(_HOST_LABEL.fullmatch(label) for label in labels)
    ):
        msg = "An instance URL is https:// and a host name only."
        raise ValueError(msg)
    return f"https://{host}"


def _api_version(value: str) -> str:
    if not _API_VERSION.fullmatch(value):
        msg = "An API version looks like 62.0."
        raise ValueError(msg)
    return value


def _printable(value: str) -> str:
    if not _PRINTABLE.fullmatch(value):
        msg = "An organization type is 1 to 80 plain characters."
        raise ValueError(msg)
    return value


OrgId = Annotated[str, AfterValidator(canonical_org_id)]
UserId = Annotated[str, AfterValidator(canonical_user_id)]
InstanceUrl = Annotated[str, AfterValidator(_instance_url)]
ApiVersionText = Annotated[str, AfterValidator(_api_version)]
BindingId = Annotated[str, Field(pattern=r"^binding_[0-9a-f]{32}$")]
ProfileRef = Annotated[str, Field(pattern=r"^profile_[0-9a-f]{32}$")]


def new_binding_id() -> str:
    return new_id("binding")


class VerifiedType(StrEnum):
    """What the org turned out to be, from its own Organization record (CON-04)."""

    PRODUCTION = "production"
    SANDBOX = "sandbox"
    DEVELOPER = "developer"
    SCRATCH = "scratch"


class AuthMethod(StrEnum):
    """How a binding's sign-in was made (SPEC §5.1.1); there is no password value."""

    SF_CLI_DELEGATED = "sf_cli_delegated"
    ECA_PKCE = "eca_pkce"


def verified_type_of(
    *, is_sandbox: bool, organization_type: str, trial_expiration: str | None
) -> VerifiedType:
    """The org's type from ``IsSandbox``, ``OrganizationType`` and ``TrialExpirationDate``.

    A scratch org is a sandbox with a trial end date; a Developer Edition org says so in
    ``OrganizationType``. Host names and profile labels are never used.
    """
    if is_sandbox:
        return VerifiedType.SCRATCH if trial_expiration else VerifiedType.SANDBOX
    if organization_type == DEVELOPER_EDITION:
        return VerifiedType.DEVELOPER
    return VerifiedType.PRODUCTION


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class OrgIdentity(_Frozen):
    """What one live session proved: the org, the user and the org's type."""

    org_id: OrgId
    user_id: UserId
    verified_type: VerifiedType
    organization_type: Annotated[str, AfterValidator(_printable)]
    api_version: ApiVersionText
    instance_url: InstanceUrl


class EnvironmentBinding(_Frozen):
    """One immutable version of an environment leaf's binding to a verified org."""

    id: BindingId
    environment_id: EnvironmentId
    profile_id: ProfileRef
    version: Annotated[int, Field(ge=1)]
    org_id: OrgId
    verified_type: VerifiedType
    auth_method: AuthMethod
    api_version: ApiVersionText
    instance_url: InstanceUrl
    verified_at: AwareDatetime


# Errors. Messages name types and Salesforce IDs the user is shown anyway, never a token,
# username or host.


class OrgTypeMismatchError(DataLoaderError):
    code: ClassVar[str] = "org_type_mismatch"

    def __init__(self, expected: ExpectedType, found: VerifiedType) -> None:
        super().__init__(
            f"This environment is set up as {expected.value}, but the org is a "
            f"{found.value} org, so it was not used and nothing was changed. Sign in to the "
            "right org, or create an environment of the right type for this one."
        )


class OrgBindingMismatchError(DataLoaderError):
    code: ClassVar[str] = "org_binding_mismatch"

    def __init__(self, bound: str, found: str) -> None:
        super().__init__(
            f"This environment is bound to org {bound}, but the sign-in reached org {found}. "
            "Nothing was changed. If the sandbox was refreshed or recreated, rebind the "
            "environment in the Environment Manager first."
        )


class ProfileUserMismatchError(DataLoaderError):
    code: ClassVar[str] = "profile_user_mismatch"

    def __init__(self) -> None:
        super().__init__(
            "This connection profile signed in as a different Salesforce user than when it "
            "was verified, so it was not used and nothing was changed. Sign in as the same "
            "user, or create a new profile for this user."
        )


class DuplicateOrgBindingError(DataLoaderError):
    code: ClassVar[str] = "duplicate_org_binding"

    def __init__(self, others: Sequence[str]) -> None:
        super().__init__(
            "This org is already bound to another environment ("
            + ", ".join(others)
            + "). One org can be bound to one environment only; archive or rebind the other "
            "environment first. Nothing was changed."
        )


class BindingNotConfirmedError(DataLoaderError):
    code: ClassVar[str] = "binding_not_confirmed"


class SignInMethodNotBuiltError(DataLoaderError):
    code: ClassVar[str] = "sign_in_method_not_built"


class EnvironmentNotBoundError(DataLoaderError):
    """A read needs an environment that has been bound to its org by a confirmed sign-in."""

    code: ClassVar[str] = "environment_not_bound"


def check_identity(
    leaf: Environment,
    identity: OrgIdentity,
    *,
    binding: EnvironmentBinding | None,
    profile_user_id: str | None,
    other_leaves: Sequence[str],
) -> None:
    """Raise if ``identity`` may not be used for ``leaf`` (CON-04, CON-07, ENV-12)."""
    if identity.verified_type.value != leaf.expected_type.value:
        raise OrgTypeMismatchError(leaf.expected_type, identity.verified_type)
    if binding is not None and binding.org_id != identity.org_id:
        raise OrgBindingMismatchError(binding.org_id, identity.org_id)
    if profile_user_id is not None and canonical_user_id(profile_user_id) != identity.user_id:
        raise ProfileUserMismatchError
    if binding is None and other_leaves:
        raise DuplicateOrgBindingError(other_leaves)


#: Asked before a first binding is written; True means the user confirmed the org shown.
Confirm = Callable[[OrgIdentity], bool]


class OrgSession(Protocol):
    """A live, signed-in session to one org."""

    def identity(self) -> OrgIdentity: ...


class SessionOpener(Protocol):
    """Opens sessions; one method per sign-in method."""

    def open_sf_cli(self, target: str) -> OrgSession: ...


class BindingRepository(Protocol):
    def add_binding(self, binding: EnvironmentBinding) -> None: ...
    def latest_binding(self, environment_id: str) -> EnvironmentBinding | None: ...
    def list_bindings(self, environment_id: str) -> list[EnvironmentBinding]: ...
    def leaves_bound_to(self, org_id: str) -> list[str]: ...
