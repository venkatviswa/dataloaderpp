"""Fakes for the sign-in tests (INT-021): a fake `sf` CLI, a fake HTTPS connection and a
fake session opener. Every ID, name and token here is made up."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from dataloaderpp.core.bindings import OrgIdentity, VerifiedType, canonical_org_id

ORG_15 = "00D5g00000SyNth"
ORG_ID = canonical_org_id(ORG_15)
OTHER_ORG_ID = canonical_org_id("00D5g00000OtHer")
USER_ID = "005000000000001AAA"
OTHER_USER_ID = "005000000000002AAA"
USERNAME = "synthetic.user@example.invalid"
INSTANCE_URL = "https://synthetic-dev-ed.my.salesforce.com"
ACCESS_TOKEN = f"{ORG_15}!AQ0AQSyntheticAccessTokenValue.0123456789abcdef"  # nosecret: synthetic
FRESH_TOKEN = f"{ORG_15}!AQ0AQSyntheticFreshTokenValue.fedcba9876543210"  # nosecret: synthetic
SF_PATH = "/opt/synthetic/bin/sf"


def identity(
    *,
    org_id: str = ORG_ID,
    user_id: str = USER_ID,
    verified_type: VerifiedType = VerifiedType.SANDBOX,
) -> OrgIdentity:
    return OrgIdentity(
        org_id=org_id,
        user_id=user_id,
        verified_type=verified_type,
        organization_type="Enterprise Edition",
        api_version="66.0",
        instance_url=INSTANCE_URL,
    )


def _ok(result: Mapping[str, Any], warnings: Sequence[str] = ()) -> str:
    return json.dumps({"status": 0, "result": dict(result), "warnings": list(warnings)})


def _error(name: str, message: str) -> str:
    return json.dumps({"status": 1, "name": name, "message": message, "exitCode": 1})


@dataclass
class FakeSfCli:
    """Stands in for ``subprocess.run`` when `sf` is called. Each answer is set per
    subcommand; every call is recorded with its arguments and environment."""

    version: str = "@salesforce/cli/2.160.6 darwin-arm64 node-v22.11.0"
    display: str = field(
        default_factory=lambda: _ok(
            {
                "id": ORG_ID,
                "instanceUrl": INSTANCE_URL,
                "username": USERNAME,
                "apiVersion": "66.0",
                "accessToken": "[REDACTED]",
                "connectedStatus": "Connected",
                "alias": "synthetic-dev",
            }
        )
    )
    tokens: list[str] = field(default_factory=lambda: [ACCESS_TOKEN])
    token_error: str | None = None
    display_error: str | None = None
    timeout: bool = False
    calls: list[list[str]] = field(default_factory=list)
    envs: list[dict[str, str]] = field(default_factory=list)
    kwargs: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, args: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        argv = list(args)
        self.calls.append(argv)
        self.envs.append(dict(kwargs.get("env") or {}))
        self.kwargs.append(kwargs)
        if self.timeout:
            raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 0))
        rest = argv[1:]
        if rest == ["--version"]:
            return subprocess.CompletedProcess(argv, 0, self.version + "\n", "")
        if rest[:2] == ["org", "display"]:
            if self.display_error is not None:
                return subprocess.CompletedProcess(argv, 1, self.display_error, "")
            return subprocess.CompletedProcess(argv, 0, self.display, "")
        if rest[:3] == ["org", "auth", "show-access-token"]:
            if self.token_error is not None:
                return subprocess.CompletedProcess(argv, 1, self.token_error, "")
            token = self.tokens.pop(0) if len(self.tokens) > 1 else self.tokens[0]
            warning = "This command will expose a sensitive access token."
            return subprocess.CompletedProcess(argv, 0, _ok({"accessToken": token}, [warning]), "")
        return subprocess.CompletedProcess(argv, 2, _error("UnknownCommand", "?"), "")


def sf_error(name: str, message: str) -> str:
    return _error(name, message)


def sf_ok(result: Mapping[str, Any]) -> str:
    return _ok(result)


@dataclass
class FakeReply:
    status: int
    body: bytes
    headers: list[tuple[str, str]] = field(default_factory=list)

    def read(self, amount: int | None = None) -> bytes:
        return self.body if amount is None else self.body[:amount]

    def getheaders(self) -> list[tuple[str, str]]:
        return self.headers


@dataclass
class FakeConnection:
    """One HTTPS connection; answers come from the factory's queue."""

    factory: FakeConnectionFactory
    host: str
    port: int | None
    tunnel: tuple[str, int | None, dict[str, str]] | None = None

    def set_tunnel(
        self, host: str, port: int | None = None, headers: Mapping[str, str] | None = None
    ) -> None:
        self.tunnel = (host, port, dict(headers or {}))

    def request(
        self, method: str, url: str, body: bytes | None = None, headers: Mapping[str, str] = {}
    ) -> None:
        self.factory.requests.append((method, url, body, dict(headers)))

    def getresponse(self) -> FakeReply:
        return self.factory.replies.pop(0)

    def close(self) -> None:
        self.factory.closed += 1


@dataclass
class FakeConnectionFactory:
    replies: list[FakeReply] = field(default_factory=list)
    requests: list[tuple[str, str, bytes | None, dict[str, str]]] = field(default_factory=list)
    connections: list[FakeConnection] = field(default_factory=list)
    contexts: list[object] = field(default_factory=list)
    closed: int = 0

    def __call__(
        self, host: str, port: int | None = None, *, context: object, timeout: float
    ) -> FakeConnection:
        self.contexts.append(context)
        connection = FakeConnection(self, host, port)
        self.connections.append(connection)
        return connection


def json_reply(payload: object, status: int = 200) -> FakeReply:
    return FakeReply(status, json.dumps(payload).encode("utf-8"))


class FakeTokens:
    def __init__(self, tokens: Sequence[str] = (ACCESS_TOKEN, FRESH_TOKEN)) -> None:
        self._tokens = list(tokens)
        self.refreshes = 0

    def current(self) -> str:
        return self._tokens[0]

    def refresh(self) -> str:
        self.refreshes += 1
        if len(self._tokens) > 1:
            self._tokens.pop(0)
        return self._tokens[0]


class FakeSession:
    def __init__(self, found: OrgIdentity) -> None:
        self.found = found

    def identity(self) -> OrgIdentity:
        return self.found


class FakeOpener:
    """Hands out a session whose identity the test chose; records each target."""

    def __init__(self, found: OrgIdentity | None = None, error: Exception | None = None) -> None:
        self.found = found or identity()
        self.error = error
        self.targets: list[str] = []

    def open_sf_cli(self, target: str) -> FakeSession:
        self.targets.append(target)
        if self.error is not None:
            raise self.error
        return FakeSession(self.found)
