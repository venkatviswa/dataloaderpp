"""Errors of the sign-in transport and the delegated `sf` CLI (INT-021; CON-08, CON-10).

Messages are written here, never copied from `sf` or Salesforce, whose text can hold a
username, a host or a token.
"""

from __future__ import annotations

from typing import ClassVar, Final

from dataloaderpp.core.errors import DataLoaderError

SF_LOGIN_HINT: Final = "sf org login web --alias <alias>"


class SfCliNotFoundError(DataLoaderError):
    code: ClassVar[str] = "sf_cli_not_found"

    def __init__(self) -> None:
        super().__init__(
            "The Salesforce CLI (sf) was not found on this computer's PATH. Install it from "
            "Salesforce, sign in with it, then try again."
        )


class SfCliVersionError(DataLoaderError):
    code: ClassVar[str] = "sf_cli_version"

    def __init__(self, floor: str, found: str | None) -> None:
        seen = f"version {found}" if found else "a version DataLoader++ couldn't read"
        super().__init__(
            f"The Salesforce CLI here is {seen}; DataLoader++ needs {floor} or later. "
            "Update it with: sf update"
        )


class SfCliNoSignInError(DataLoaderError):
    code: ClassVar[str] = "sf_cli_no_sign_in"

    def __init__(self) -> None:
        super().__init__(
            "The Salesforce CLI has no sign-in for that alias or username. Sign in there "
            f"first, for example with: {SF_LOGIN_HINT}"
        )


class SfCliSignInExpiredError(DataLoaderError):
    code: ClassVar[str] = "sf_cli_sign_in_expired"

    def __init__(self) -> None:
        super().__init__(
            "The Salesforce CLI's sign-in for that org has expired or was revoked. Sign in "
            f"again with: {SF_LOGIN_HINT}"
        )


class ConnectedAppBlockedError(DataLoaderError):
    """CON-10: the org blocks the connected app; say what the admin can do, never offer a
    way around it."""

    code: ClassVar[str] = "connected_app_blocked"

    def __init__(self) -> None:
        super().__init__(
            "Salesforce refused the sign-in because this org blocks the connected app it "
            "uses. Since September 2025 most users can't use a connected app that isn't "
            "installed in the org. Ask the org's admin to install the app, or to give you "
            'the "Approve Uninstalled Connected Apps" or "Use Any API Client" permission. '
            "A browser sign-in through the client's own External Client App is the other "
            "way in."
        )


class SfCliFailedError(DataLoaderError):
    code: ClassVar[str] = "sf_cli_failed"


class SalesforceHostError(DataLoaderError):
    code: ClassVar[str] = "salesforce_host_refused"

    def __init__(self) -> None:
        super().__init__(
            "The sign-in pointed to an address that isn't a Salesforce instance on one of "
            "Salesforce's own domains, so DataLoader++ did not connect to it."
        )


class SalesforceReplyError(DataLoaderError):
    code: ClassVar[str] = "salesforce_reply_invalid"


class SalesforceAuthError(DataLoaderError):
    code: ClassVar[str] = "salesforce_auth_failed"

    def __init__(self) -> None:
        super().__init__(
            "Salesforce refused the session even after a fresh token. Sign in again, for "
            f"example with: {SF_LOGIN_HINT}"
        )


class SalesforceUnreachableError(DataLoaderError):
    code: ClassVar[str] = "salesforce_unreachable"
