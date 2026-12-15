"""Safety test: a browser sign-in's secrets stay in memory and the keyring (CON-01, CON-03,
AC-36).

Never weakened. The real session opener runs over a fake browser flow and a fake HTTPS
connection; the registry is a real file. The access token, the refresh token, the
authorization code and the PKCE verifier must not reach the registry file, a log line or
an error message, and only a keyring reference is kept on the profile.
"""

import io
import logging
import ssl
from pathlib import Path

import pytest

from dataloaderpp.application.environments import (
    ConnectionProfileService,
    RegistryService,
    SignInService,
)
from dataloaderpp.connectors.salesforce.auth.pkce import AuthorizationCode
from dataloaderpp.connectors.salesforce.auth.pkce_session import PkceSessionOpener
from dataloaderpp.core.bindings import BrowserPrompt, OrgIdentity
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.infrastructure.registry import SqliteRegistry
from tests.unit._pkce_fakes import (
    AUTH_CODE,
    CONSUMER_KEY,
    PKCE_ACCESS,
    PKCE_FRESH,
    REFRESH_TOKEN,
    ROTATED_REFRESH,
    FakePrompt,
    MemorySecrets,
    grant_payload,
)
from tests.unit._signin_fakes import (
    ORG_ID,
    OTHER_ORG_ID,
    USER_ID,
    FakeConnectionFactory,
    FakeOpener,
    FakeReply,
    json_reply,
)

VERIFIER = "SyntheticVerifier-0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJ"
SECRETS = (PKCE_ACCESS, PKCE_FRESH, REFRESH_TOKEN, ROTATED_REFRESH, AUTH_CODE, VERIFIER)


def _org(org_id: str = ORG_ID) -> FakeReply:
    row = {"Id": org_id, "IsSandbox": True, "OrganizationType": "Enterprise Edition"}
    return json_reply({"records": [row | {"TrialExpirationDate": None}]})


def _replies(org_id: str = ORG_ID) -> list[FakeReply]:
    return [
        json_reply(grant_payload()),
        FakeReply(401, b"[]"),
        json_reply(grant_payload(access_token=PKCE_FRESH, refresh_token=ROTATED_REFRESH)),
        json_reply([{"version": "66.0"}]),
        _org(org_id),
        json_reply({"records": [{"Id": USER_ID, "IsActive": True}]}),
    ]


class Flow:
    def authorize(
        self, login_url: str, consumer_key: str, prompt: BrowserPrompt
    ) -> AuthorizationCode:
        prompt.show(f"{login_url}/services/oauth2/authorize", opened=True)
        return AuthorizationCode(
            code=AUTH_CODE, verifier=VERIFIER, redirect_uri="http://127.0.0.1:1717/callback"
        )


def _run(tmp_path: Path, org_id: str, answer: bool) -> tuple[str, bytes, list[str], MemorySecrets]:
    path = tmp_path / "registry.sqlite"
    store = SqliteRegistry.open(path)
    stream = io.StringIO()
    redactor = Redactor()
    logger = logging.getLogger("tests.security.pkce")
    logger.handlers.clear()
    logger.propagate = False
    configure_logging(stream, redactor, level=logging.DEBUG, logger=logger)
    secrets = MemorySecrets()
    errors: list[str] = []
    factory = FakeConnectionFactory([*_replies(org_id), FakeReply(200, b"")])
    try:
        registry = RegistryService(store)
        client = registry.create_client("Acme Synthetic")
        family = registry.create_family(client.id, "Acme Core")
        leaf = registry.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
        connections = ConnectionProfileService(
            store, store, secrets, redactor=redactor, logger=logger
        )
        opener = PkceSessionOpener(
            Flow(),
            ssl_context=ssl.create_default_context,
            redactor=redactor,
            connection_factory=factory,
            environ={},
        )
        service = SignInService(
            store, store, store, connections, FakeOpener(), pkce=opener, logger=logger
        )

        def confirm(found: OrgIdentity) -> bool:
            return answer

        try:
            service.login_pkce(leaf.id, CONSUMER_KEY, FakePrompt(), confirm=confirm)
        except DataLoaderError as exc:
            errors.append(f"{exc} {exc!r}")
        for _, _, body, headers in factory.requests:
            logger.debug("request %s %s", body, headers)
    finally:
        store.close()
    return stream.getvalue(), path.read_bytes(), errors, secrets


@pytest.mark.parametrize(
    ("org_id", "answer"), [(ORG_ID, True), (ORG_ID, False), (OTHER_ORG_ID, True)]
)
def test_no_secret_outside_memory_and_the_keyring(
    tmp_path: Path, org_id: str, answer: bool
) -> None:
    log, registry_bytes, errors, secrets = _run(tmp_path, org_id, answer)
    for value in SECRETS:
        assert value not in log
        assert value.encode() not in registry_bytes
        for error in errors:
            assert value not in error
    kept = set(secrets.values.values())
    assert kept <= {ROTATED_REFRESH}
    if org_id == ORG_ID and answer:
        assert kept == {ROTATED_REFRESH}
        assert errors == []
    else:
        assert kept == set()
        assert errors
