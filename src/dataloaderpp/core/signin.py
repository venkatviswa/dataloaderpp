"""Errors of the sign-in transport, the delegated `sf` CLI and browser sign-in (INT-021,
INT-022; CON-01, CON-08, CON-10).

Messages are written here, never copied from `sf` or Salesforce, whose text can hold a
username, a host or a token. The one exception is a browser sign-in's refusal, whose
``error`` code and description are shown as Salesforce gave them (INT-003), and only when
they are plain words.
"""

from __future__ import annotations

import re
from typing import ClassVar, Final

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.redaction import Redactor

SF_LOGIN_HINT: Final = "sf org login web --alias <alias>"
PKCE_LOGIN_HINT: Final = "dlpp login <client> <family> <environment> --method pkce"
_ERROR_CODE: Final = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
_DESCRIPTION: Final = re.compile(r"[A-Za-z0-9 ,.'()_-]{1,200}")
_LOOKS_LIKE_ADDRESS: Final = re.compile(r"\.[a-z]{2,}\b|\bhttps?\b|\bwww\b", re.IGNORECASE)


def plain_error_code(value: object) -> str | None:
    """Salesforce's ``error`` code when it is a plain word, else None."""
    if isinstance(value, str) and _ERROR_CODE.fullmatch(value):
        return value
    return None


def plain_description(value: object) -> str | None:
    """Salesforce's ``error_description`` when it is plain words with nothing that looks
    like an address, a host or a secret, else None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if (
        not _DESCRIPTION.fullmatch(text)
        or _LOOKS_LIKE_ADDRESS.search(text)
        or Redactor().scrub(text) != text
    ):
        return None
    return text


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

    def __init__(self, *, external_client_app: bool = False) -> None:
        if external_client_app:
            super().__init__(
                "Salesforce refused the sign-in because this org blocks or hasn't installed "
                "the External Client App this profile names. Ask the org's admin to install "
                "the app and allow your user to use it; DataLoader++ won't try another app "
                "to get around the org's policy."
            )
            return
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


class SalesforceReplyTooLargeError(SalesforceReplyError):
    """A streamed download passed the ceiling its caller set (INT-122)."""

    code: ClassVar[str] = "salesforce_reply_too_large"


class SalesforceAuthError(DataLoaderError):
    code: ClassVar[str] = "salesforce_auth_failed"

    def __init__(self) -> None:
        super().__init__(
            "Salesforce refused the session even after a fresh token. Sign in again, for "
            f"example with: {SF_LOGIN_HINT}"
        )


class SalesforceUnreachableError(DataLoaderError):
    code: ClassVar[str] = "salesforce_unreachable"


class SignInRefusedError(DataLoaderError):
    """Salesforce refused a browser sign-in (INT-022, CON-01). Its ``error`` code and
    description are shown only when they are plain words."""

    code: ClassVar[str] = "signin_refused"

    def __init__(self, error: object = None, description: object = None, *, hint: str = "") -> None:
        shown = plain_error_code(error)
        said = plain_description(description)
        text = "Salesforce refused the browser sign-in"
        text += f" (its error: {shown})" if shown else ""
        text += f": {said}." if said else "."
        super().__init__(f"{text} {hint}".strip())


class SignInRedirectError(DataLoaderError):
    """The redirect back from the browser failed a check, so it was not used (CON-01)."""

    code: ClassVar[str] = "signin_redirect_invalid"


class SignInNoRedirectError(DataLoaderError):
    """No redirect reached DataLoader++ (INT-003: a browser may upgrade the loopback to
    https, which nothing answers)."""

    code: ClassVar[str] = "signin_no_redirect"

    def __init__(self) -> None:
        super().__init__(
            "The sign-in never came back to DataLoader++. If the browser ended on an "
            "https://127.0.0.1 address it couldn't open, the browser changed http to https: "
            "sign in again and, when that page appears, change the start of the address to "
            "http://127.0.0.1 and press Enter, or paste the whole address when asked."
        )


class LoopbackPortBusyError(DataLoaderError):
    code: ClassVar[str] = "signin_port_busy"

    def __init__(self, port: int) -> None:
        super().__init__(
            f"Port {port} on this computer is already in use, so the browser sign-in can't "
            "listen for its redirect. Close the program using it, or use --port with a "
            "port the External Client App's callback URL names."
        )


class NoConsumerKeyError(DataLoaderError):
    code: ClassVar[str] = "signin_no_consumer_key"

    def __init__(self) -> None:
        super().__init__(
            "This browser sign-in profile names no External Client App consumer key. Sign "
            f"in again with: {PKCE_LOGIN_HINT} --consumer-key-file <file>"
        )


class BrowserSignInExpiredError(DataLoaderError):
    code: ClassVar[str] = "signin_expired"

    def __init__(self) -> None:
        super().__init__(
            "The saved browser sign-in has expired or was revoked. Sign in again with: "
            f"{PKCE_LOGIN_HINT}"
        )
