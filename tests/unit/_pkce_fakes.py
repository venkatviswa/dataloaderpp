"""Fakes for the browser sign-in tests (INT-022): a fake browser that follows the sign-in
URL to the loopback, a fake prompt, a token endpoint answer and a fake PKCE opener. Every
ID, key and token here is made up."""

from __future__ import annotations

import http.client
import threading
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field

from dataloaderpp.core.bindings import BrowserPrompt, OrgIdentity
from tests.unit._signin_fakes import INSTANCE_URL, ORG_15, ORG_ID, USER_ID, identity

CONSUMER_KEY = "3MVG9SyntheticConsumerKey.0123456789_abcdefABCDEF"  # nosecret: public client id
REFRESH_TOKEN = "5Aep861SyntheticRefreshTokenValue.0123456789abcdef"  # nosecret: synthetic
ROTATED_REFRESH = "5Aep861SyntheticRotatedRefreshValue.fedcba987654"  # nosecret: synthetic
PKCE_ACCESS = f"{ORG_15}!AQ0AQSyntheticPkceAccessToken.0123456789abcdef"  # nosecret: synthetic
PKCE_FRESH = f"{ORG_15}!AQ0AQSyntheticPkceFreshToken.fedcba9876543210"  # nosecret: synthetic
AUTH_CODE = "aPrx.SyntheticAuthorizationCode.0123456789"  # nosecret: synthetic
LOGIN_URL = "https://login.salesforce.com"
IDENTITY_URL = f"https://login.salesforce.com/id/{ORG_ID}/{USER_ID}"


def grant_payload(**changes: object) -> dict[str, object]:
    """A token endpoint answer shaped like the INT-003 live run's."""
    payload: dict[str, object] = {
        "access_token": PKCE_ACCESS,
        "refresh_token": REFRESH_TOKEN,
        "signature": "c3ludGhldGljLXNpZ25hdHVyZQ==",
        "scope": "refresh_token api",
        "instance_url": INSTANCE_URL,
        "id": IDENTITY_URL,
        "token_type": "Bearer",
        "issued_at": "1765756800000",
    }
    payload.update(changes)
    return {k: v for k, v in payload.items() if v is not None}


def query_of(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}


def deliver(url: str, *, code: str = AUTH_CODE, **extra: str) -> tuple[int, bytes]:
    """Play the browser after sign-in: GET the redirect the sign-in URL names, on the
    loopback, with the state it carried. Returns the page's status and body."""
    query = query_of(url)
    redirect = urllib.parse.urlsplit(query["redirect_uri"])
    params = {"state": query["state"], **({"code": code} if code else {}), **extra}
    connection = http.client.HTTPConnection(redirect.hostname, redirect.port, timeout=10)
    try:
        connection.request("GET", f"{redirect.path}?{urllib.parse.urlencode(params)}")
        reply = connection.getresponse()
        return reply.status, reply.read()
    finally:
        connection.close()


def get_path(url: str, path: str) -> int:
    redirect = urllib.parse.urlsplit(query_of(url)["redirect_uri"])
    connection = http.client.HTTPConnection(redirect.hostname, redirect.port, timeout=10)
    try:
        connection.request("GET", path)
        return connection.getresponse().status
    finally:
        connection.close()


@dataclass
class FakeBrowser:
    """``webbrowser.open`` stand-in. When ``follow`` is set it plays the sign-in in a
    thread, as a real browser would, once the URL is opened."""

    opens: bool = True
    follow: Callable[[str], object] | None = None
    urls: list[str] = field(default_factory=list)
    threads: list[threading.Thread] = field(default_factory=list)

    def __call__(self, url: str) -> bool:
        self.urls.append(url)
        if self.follow is not None:
            follow = self.follow
            thread = threading.Thread(target=lambda: follow(url), daemon=True)
            thread.start()
            self.threads.append(thread)
        return self.opens

    def join(self) -> None:
        for thread in self.threads:
            thread.join(10)


@dataclass
class FakePrompt:
    """Records what the flow showed; ``pasted`` answers the paste fallback."""

    pasted: str | Callable[[str], str] | None = None
    shown: list[tuple[str, bool]] = field(default_factory=list)
    asked: int = 0

    def show(self, url: str, *, opened: bool) -> None:
        self.shown.append((url, opened))

    def ask_redirect(self) -> str | None:
        self.asked += 1
        if callable(self.pasted):
            return self.pasted(self.shown[-1][0])
        return self.pasted


class FakePkceSession:
    def __init__(self, found: OrgIdentity, refresh_token: str) -> None:
        self.found = found
        self._refresh = refresh_token
        self.http = object()

    def identity(self) -> OrgIdentity:
        return self.found

    @property
    def refresh_token(self) -> str:
        return self._refresh

    def keep_rotations(self, keeper: Callable[[str], None]) -> None:
        self.keeper = keeper

    def rotate(self, token: str) -> None:
        """Stand in for a refresh grant mid-session that rotates the refresh token."""
        self._refresh = token
        keeper = getattr(self, "keeper", None)
        if keeper is not None:
            keeper(token)


@dataclass
class FakePkceOpener:
    """Hands out sessions whose identity the test chose; records every call."""

    found: OrgIdentity = field(default_factory=identity)
    error: Exception | None = None
    resume_error: Exception | None = None
    issued: str = REFRESH_TOKEN
    rotated: str | None = None
    sign_ins: list[tuple[str, str]] = field(default_factory=list)
    resumes: list[tuple[str, str, str]] = field(default_factory=list)
    revoked: list[tuple[str, str]] = field(default_factory=list)

    def sign_in(self, login_url: str, consumer_key: str, prompt: BrowserPrompt) -> FakePkceSession:
        self.sign_ins.append((login_url, consumer_key))
        prompt.show(f"{login_url}/services/oauth2/authorize?client_id=x", opened=True)
        if self.error is not None:
            raise self.error
        return FakePkceSession(self.found, self.issued)

    def resume(self, login_url: str, consumer_key: str, refresh_token: str) -> FakePkceSession:
        self.resumes.append((login_url, consumer_key, refresh_token))
        if self.resume_error is not None:
            raise self.resume_error
        return FakePkceSession(self.found, self.rotated or refresh_token)

    def revoke(self, login_url: str, refresh_token: str) -> None:
        self.revoked.append((login_url, refresh_token))


class MemorySecrets:
    """An in-memory keyring."""

    def __init__(self, *, refuse: bool = False) -> None:
        self.values: dict[tuple[str, str], str] = {}
        self.refuse = refuse

    def put(self, ref: object, value: str) -> None:
        if self.refuse:
            from dataloaderpp.core.connections import ProfileSecretError

            raise ProfileSecretError("No secure keyring is available on this computer.")
        self.values[(ref.service, ref.account)] = value  # type: ignore[attr-defined]

    def get(self, ref: object) -> str | None:
        return self.values.get((ref.service, ref.account))  # type: ignore[attr-defined]

    def delete(self, ref: object) -> bool:
        return self.values.pop((ref.service, ref.account), None) is not None  # type: ignore[attr-defined]


__all__ = [
    "AUTH_CODE",
    "CONSUMER_KEY",
    "IDENTITY_URL",
    "INSTANCE_URL",
    "LOGIN_URL",
    "ORG_ID",
    "PKCE_ACCESS",
    "PKCE_FRESH",
    "REFRESH_TOKEN",
    "ROTATED_REFRESH",
    "USER_ID",
    "FakeBrowser",
    "FakePkceOpener",
    "FakePkceSession",
    "FakePrompt",
    "MemorySecrets",
    "deliver",
    "get_path",
    "grant_payload",
    "query_of",
]
