"""Delegated sign-in through the Salesforce CLI (INT-021; CON-08, CON-10).

`sf` runs as a subprocess with fixed arguments, no shell and no input. Identity comes from
``sf org display --json`` and the access token from ``sf org auth show-access-token
--json`` (both confirmed in the INT-003 live run). The token is kept in memory for the
session only and asked for again when Salesforce answers 401. DataLoader++ never reads
the CLI's own files and never sets ``SF_TEMP_SHOW_SECRETS``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import ssl
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from pydantic import TypeAdapter, ValidationError

from dataloaderpp.connectors.salesforce.auth.identity import read_identity
from dataloaderpp.connectors.salesforce.transport import ConnectionFactory, SalesforceHttp
from dataloaderpp.core.bindings import OrgIdentity, canonical_org_id
from dataloaderpp.core.connections import SfTarget
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.redaction import MIN_SECRET_LENGTH, Redactor
from dataloaderpp.core.signin import (
    ConnectedAppBlockedError,
    SalesforceReplyError,
    SfCliFailedError,
    SfCliNoSignInError,
    SfCliNotFoundError,
    SfCliSignInExpiredError,
    SfCliVersionError,
)

SF_VERSION_FLOOR: Final = (2, 136, 8)
TIMEOUT_SECONDS: Final = 60.0
MAX_OUTPUT_CHARS: Final = 1024 * 1024
_VERSION: Final = re.compile(r"@salesforce/cli/(\d+)\.(\d+)\.(\d+)")
_TOKEN: Final = re.compile(r"[!-~]{20,4096}")
_USERNAME: Final = re.compile(r"[^\s@]{1,64}@[^\s@]{1,200}")
_ERROR_NAME: Final = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")
_REMOVED_VARIABLES: Final = frozenset({"SF_TEMP_SHOW_SECRETS"})
_ADDED_VARIABLES: Final = {
    "SF_DISABLE_TELEMETRY": "true",
    "SF_SKIP_NEW_VERSION_CHECK": "true",
    "SF_AUTOUPDATE_DISABLE": "true",
}
_NO_SIGN_IN_NAMES: Final = frozenset(
    {"NamedOrgNotFoundError", "NamedOrgNotFound", "NoOrgFound", "NoAuthInfoFound"}
)
_NO_SIGN_IN_WORDS: Final = re.compile(
    r"no authorization information found|no org configuration found", re.IGNORECASE
)
#: CON-10: Salesforce documents the cause, not one error code, so words from its notice are
#: matched. A real refusal should be captured when one happens (INT-003 carried this).
BLOCKED_WORDS: Final = re.compile(
    r"uninstalled|not installed|must be installed|app[ _-]?blocked|blocked by (?:your )?admin|"
    r"approve uninstalled connected apps|use any api client|api access control",
    re.IGNORECASE,
)
_EXPIRED_WORDS: Final = re.compile(
    r"expired|invalid_grant|revoked|inactive user|refresh token", re.IGNORECASE
)
_TARGET: Final = TypeAdapter(SfTarget)

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def _checked_target(target: str) -> str:
    try:
        return _TARGET.validate_python(target)
    except ValidationError:
        msg = "An sf alias or username is letters, digits and ._@+- and doesn't start with -."
        raise ValueError(msg) from None


@dataclass(frozen=True, slots=True)
class SfOrgDisplay:
    """The non-secret part of ``sf org display --json``."""

    org_id: str
    instance_url: str
    username: str

    def __repr__(self) -> str:
        return f"SfOrgDisplay(org_id={self.org_id!r})"


def _refusal(payload: Mapping[str, Any]) -> DataLoaderError:
    """A plain error for `sf`'s JSON refusal; its own text is matched, never repeated."""
    name = payload.get("name")
    message = payload.get("message")
    text = f"{name} {message}"
    if name in _NO_SIGN_IN_NAMES or _NO_SIGN_IN_WORDS.search(text):
        return SfCliNoSignInError()
    if BLOCKED_WORDS.search(text):
        return ConnectedAppBlockedError()
    if _EXPIRED_WORDS.search(text):
        return SfCliSignInExpiredError()
    shown = name if isinstance(name, str) and _ERROR_NAME.fullmatch(name) else "unknown"
    return SfCliFailedError(f"The Salesforce CLI refused the request (its error: {shown}).")


def _unreadable() -> SfCliFailedError:
    return SfCliFailedError("The Salesforce CLI's answer couldn't be read.")


class SfCli:
    """The `sf` executable on ``PATH``, called with fixed arguments only."""

    def __init__(
        self,
        *,
        runner: Runner = subprocess.run,
        which: Callable[[str], str | None] = shutil.which,
        environ: Mapping[str, str] | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._runner = runner
        self._which = which
        self._environ = os.environ if environ is None else environ
        self._timeout = timeout

    def _env(self) -> dict[str, str]:
        env = {k: v for k, v in self._environ.items() if k not in _REMOVED_VARIABLES}
        return env | _ADDED_VARIABLES

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        found = self._which("sf")
        if found is None:
            raise SfCliNotFoundError
        try:
            return self._runner(
                [found, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=self._timeout,
                env=self._env(),
                shell=False,
                check=False,
            )
        except subprocess.TimeoutExpired:
            msg = f"The Salesforce CLI did not answer within {self._timeout:.0f} seconds."
            raise SfCliFailedError(msg) from None
        except OSError:
            raise SfCliNotFoundError from None

    def _json(self, *args: str) -> Mapping[str, Any]:
        done = self._run(*args)
        try:
            payload = json.loads((done.stdout or "")[:MAX_OUTPUT_CHARS])
        except json.JSONDecodeError, RecursionError:
            raise _unreadable() from None
        if not isinstance(payload, Mapping):
            raise _unreadable()
        if done.returncode != 0 or payload.get("status") not in (0, None):
            raise _refusal(payload)
        result = payload.get("result")
        if not isinstance(result, Mapping):
            raise _unreadable()
        return result

    def check_version(self) -> tuple[int, int, int]:
        """The CLI's version; older than the floor is refused (INT-003: 2.136.8)."""
        done = self._run("--version")
        match = _VERSION.search(done.stdout or "")
        floor = ".".join(map(str, SF_VERSION_FLOOR))
        if match is None:
            raise SfCliVersionError(floor, None)
        found = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if found < SF_VERSION_FLOOR:
            raise SfCliVersionError(floor, ".".join(map(str, found)))
        return found

    def display(self, target: str) -> SfOrgDisplay:
        checked = _checked_target(target)
        result = self._json("org", "display", "--target-org", checked, "--json")
        instance_url, username = result.get("instanceUrl"), result.get("username")
        try:
            org_id = canonical_org_id(result.get("id"))
        except ValueError:
            raise _unreadable() from None
        if not isinstance(instance_url, str) or not isinstance(username, str):
            raise _unreadable()
        if not _USERNAME.fullmatch(username):
            raise _unreadable()
        return SfOrgDisplay(org_id=org_id, instance_url=instance_url, username=username)

    def access_token(self, target: str) -> str:
        """The org's current access token. The one warning `sf` adds is expected."""
        checked = _checked_target(target)
        result = self._json("org", "auth", "show-access-token", "--target-org", checked, "--json")
        token = result.get("accessToken")
        if not isinstance(token, str) or not _TOKEN.fullmatch(token) or "REDACTED" in token:
            raise _unreadable()
        return token


class SfCliTokens:
    """The session's access token, in memory only; refreshed by asking `sf` again."""

    def __init__(
        self,
        cli: SfCli,
        target: str,
        *,
        expected: SfOrgDisplay | None = None,
        redactor: Redactor | None = None,
    ) -> None:
        self._cli = cli
        self._target = _checked_target(target)
        self._expected = expected
        self._redactor = redactor
        self._token: str | None = None

    def __repr__(self) -> str:
        return "SfCliTokens(<hidden>)"

    def _fetch(self) -> str:
        token = self._cli.access_token(self._target)
        if self._redactor is not None and len(token) >= MIN_SECRET_LENGTH:
            self._redactor.register(token)
        self._token = token
        return token

    def current(self) -> str:
        return self._token if self._token is not None else self._fetch()

    def refresh(self) -> str:
        """A fresh token, once the alias is read again and still names the org, user and
        instance the session verified: `sf org login` can repoint it meanwhile (review,
        Dec 22)."""
        if self._expected is not None and self._cli.display(self._target) != self._expected:
            msg = (
                "The Salesforce CLI alias now points at a different org, user or instance, "
                "so its token was not used. Sign in again."
            )
            raise SalesforceReplyError(msg)
        return self._fetch()


class SfCliSession:
    """A live session through `sf`: the HTTPS client and the identity it proves."""

    def __init__(self, display: SfOrgDisplay, http: SalesforceHttp) -> None:
        self._display = display
        self.http = http

    def __repr__(self) -> str:
        return f"SfCliSession(org_id={self._display.org_id!r})"

    def identity(self) -> OrgIdentity:
        return read_identity(
            self.http,
            username=self._display.username,
            expected_org_id=self._display.org_id,
            instance_url=self._display.instance_url,
        )


class SfCliSessionOpener:
    """``SessionOpener`` for delegated `sf` sign-in."""

    def __init__(
        self,
        cli: SfCli,
        *,
        ssl_context: Callable[[], ssl.SSLContext],
        redactor: Redactor | None = None,
        connection_factory: ConnectionFactory | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._cli = cli
        self._ssl_context = ssl_context
        self._redactor = redactor
        self._factory = connection_factory
        self._environ = os.environ if environ is None else environ

    def open_sf_cli(self, target: str) -> SfCliSession:
        self._cli.check_version()
        display = self._cli.display(target)
        tokens = SfCliTokens(self._cli, target, expected=display, redactor=self._redactor)
        http = SalesforceHttp(
            display.instance_url,
            tokens,
            self._ssl_context(),
            connection_factory=self._factory,
            environ=self._environ,
        )
        return SfCliSession(display, http)
