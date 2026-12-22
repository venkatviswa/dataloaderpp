"""INT-022: the PKCE session, its tokens and the identity it proves (CON-01, CON-03, CON-04).

A fake browser flow hands back a code; a fake HTTPS connection answers the token endpoint
and the instance in the shapes the INT-003 live run and INT-021 saw.
"""

import io
import json
import logging
import ssl
from collections.abc import Mapping

import pytest

from dataloaderpp.connectors.salesforce.auth.identity import read_identity_for_user
from dataloaderpp.connectors.salesforce.auth.pkce import AuthorizationCode
from dataloaderpp.connectors.salesforce.auth.pkce_session import PkceSessionOpener
from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bindings import BrowserPrompt, VerifiedType
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.signin import (
    BrowserSignInExpiredError,
    SalesforceReplyError,
    SignInRefusedError,
)
from tests.unit._pkce_fakes import (
    AUTH_CODE,
    CONSUMER_KEY,
    LOGIN_URL,
    PKCE_ACCESS,
    PKCE_FRESH,
    REFRESH_TOKEN,
    ROTATED_REFRESH,
    FakePrompt,
    grant_payload,
)
from tests.unit._signin_fakes import (
    INSTANCE_URL,
    ORG_ID,
    OTHER_ORG_ID,
    USER_ID,
    FakeConnectionFactory,
    FakeReply,
    json_reply,
)

REDIRECT = "http://127.0.0.1:1717/callback"
VERIFIER = "SyntheticVerifier-0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJ"
ORG_ROW = {
    "attributes": {"type": "Organization"},
    "Id": ORG_ID,
    "IsSandbox": True,
    "OrganizationType": "Enterprise Edition",
    "TrialExpirationDate": None,
}


def _records(*rows: Mapping[str, object]) -> FakeReply:
    return json_reply({"totalSize": len(rows), "done": True, "records": list(rows)})


def _versions() -> FakeReply:
    return json_reply([{"version": "66.0", "url": "/services/data/v66.0"}])


def _user(active: bool = True) -> FakeReply:
    return _records({"attributes": {"type": "User"}, "Id": USER_ID, "IsActive": active})


class FakeFlow:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def authorize(
        self, login_url: str, consumer_key: str, prompt: BrowserPrompt
    ) -> AuthorizationCode:
        self.calls.append((login_url, consumer_key))
        prompt.show("https://login.salesforce.com/services/oauth2/authorize", opened=True)
        return AuthorizationCode(code=AUTH_CODE, verifier=VERIFIER, redirect_uri=REDIRECT)


def _opener(
    *replies: FakeReply, redactor: Redactor | None = None
) -> tuple[PkceSessionOpener, FakeConnectionFactory, FakeFlow]:
    factory = FakeConnectionFactory(list(replies))
    flow = FakeFlow()
    opener = PkceSessionOpener(
        flow,
        ssl_context=ssl.create_default_context,
        redactor=redactor,
        connection_factory=factory,
        environ={},
    )
    return opener, factory, flow


def test_sign_in_proves_the_org_and_the_identity_urls_user() -> None:
    opener, factory, flow = _opener(
        json_reply(grant_payload()), _versions(), _records(ORG_ROW), _user()
    )
    prompt = FakePrompt()
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, prompt)
    assert flow.calls == [(LOGIN_URL, CONSUMER_KEY)]
    assert prompt.shown
    found = session.identity()
    assert (found.org_id, found.user_id) == (ORG_ID, USER_ID)
    assert found.verified_type is VerifiedType.SANDBOX
    assert found.instance_url == INSTANCE_URL
    assert found.api_version == "66.0"
    assert session.refresh_token == REFRESH_TOKEN
    hosts = [c.host for c in factory.connections]
    assert hosts[0] == "login.salesforce.com"
    assert set(hosts[1:]) == {"synthetic-dev-ed.my.salesforce.com"}
    instance_calls = factory.requests[1:]
    assert all(h["Authorization"] == f"Bearer {PKCE_ACCESS}" for _, _, _, h in instance_calls)
    user_query = instance_calls[-1][1]
    assert USER_ID in user_query
    assert "IsActive" in user_query
    assert REFRESH_TOKEN not in repr(session)
    assert PKCE_ACCESS not in repr(session)


def test_org_must_be_the_identity_urls_org() -> None:
    other = ORG_ROW | {"Id": OTHER_ORG_ID}
    opener, _, _ = _opener(json_reply(grant_payload()), _versions(), _records(other), _user())
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    with pytest.raises(SalesforceReplyError) as caught:
        session.identity()
    assert "different org" in str(caught.value)


def test_inactive_or_missing_user_is_refused() -> None:
    for reply in (_user(active=False), _records()):
        opener, _, _ = _opener(json_reply(grant_payload()), _versions(), _records(ORG_ROW), reply)
        session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
        with pytest.raises(SalesforceReplyError):
            session.identity()


def test_401_refreshes_with_the_refresh_token_and_keeps_a_rotated_one() -> None:
    opener, factory, _ = _opener(
        json_reply(grant_payload()),
        FakeReply(401, b"[]"),
        json_reply(grant_payload(access_token=PKCE_FRESH, refresh_token=ROTATED_REFRESH)),
        _versions(),
        _records(ORG_ROW),
        _user(),
    )
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    session.identity()
    refresh_post = factory.requests[2]
    assert refresh_post[1] == "/services/oauth2/token"
    assert b"grant_type=refresh_token" in (refresh_post[2] or b"")
    assert factory.requests[3][3]["Authorization"] == f"Bearer {PKCE_FRESH}"
    assert session.refresh_token == ROTATED_REFRESH


def test_a_token_rotated_during_the_session_is_handed_to_its_keeper() -> None:
    """Review, Dec 22: with rotation on, the refresh grant mid-session invalidates the
    saved refresh token, so the new one is handed on to be saved, once."""
    opener, _, _ = _opener(
        json_reply(grant_payload()),
        FakeReply(401, b"[]"),
        json_reply(grant_payload(access_token=PKCE_FRESH, refresh_token=ROTATED_REFRESH)),
        _versions(),
        _records(ORG_ROW),
        _user(),
    )
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    kept: list[str] = []
    session.keep_rotations(kept.append)
    session.identity()
    assert kept == [ROTATED_REFRESH]


def test_a_refresh_that_keeps_the_same_token_hands_nothing_on() -> None:
    opener, _, _ = _opener(
        json_reply(grant_payload()),
        FakeReply(401, b"[]"),
        json_reply(grant_payload(access_token=PKCE_FRESH, refresh_token=None)),
        _versions(),
        _records(ORG_ROW),
        _user(),
    )
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    kept: list[str] = []
    session.keep_rotations(kept.append)
    session.identity()
    assert kept == []


def test_a_refresh_that_moves_the_session_is_refused() -> None:
    moved = grant_payload(
        access_token=PKCE_FRESH, instance_url="https://elsewhere.my.salesforce.com"
    )
    opener, _, _ = _opener(json_reply(grant_payload()), FakeReply(401, b"[]"), json_reply(moved))
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    with pytest.raises(SalesforceReplyError):
        session.identity()


def test_resume_uses_the_saved_refresh_token() -> None:
    opener, factory, flow = _opener(
        json_reply(grant_payload(refresh_token=None)), _versions(), _records(ORG_ROW), _user()
    )
    session = opener.resume(LOGIN_URL, CONSUMER_KEY, REFRESH_TOKEN)
    assert flow.calls == []
    assert session.identity().user_id == USER_ID
    assert session.refresh_token == REFRESH_TOKEN
    assert b"grant_type=refresh_token" in (factory.requests[0][2] or b"")


def test_resume_with_an_expired_sign_in() -> None:
    expired = json_reply({"error": "invalid_grant", "error_description": "expired"}, 400)
    opener, _, _ = _opener(expired)
    with pytest.raises(BrowserSignInExpiredError):
        opener.resume(LOGIN_URL, CONSUMER_KEY, REFRESH_TOKEN)


def test_first_grant_must_carry_a_refresh_token() -> None:
    opener, _, _ = _opener(json_reply(grant_payload(refresh_token=None)))
    with pytest.raises(SignInRefusedError):
        opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())


def test_revoke_is_best_effort() -> None:
    opener, factory, _ = _opener(FakeReply(200, b""))
    opener.revoke(LOGIN_URL, REFRESH_TOKEN)
    assert factory.requests[0][1] == "/services/oauth2/revoke"
    empty, _, _ = _opener(FakeReply(503, b"down"))
    empty.revoke(LOGIN_URL, REFRESH_TOKEN)


def test_tokens_are_registered_with_the_redactor() -> None:
    redactor = Redactor()
    opener, _, _ = _opener(
        json_reply(grant_payload()),
        FakeReply(401, b"[]"),
        json_reply(grant_payload(access_token=PKCE_FRESH, refresh_token=ROTATED_REFRESH)),
        _versions(),
        _records(ORG_ROW),
        _user(),
        redactor=redactor,
    )
    session = opener.sign_in(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    session.identity()
    stream = io.StringIO()
    logger = logging.getLogger("tests.pkce.redaction")
    logger.handlers.clear()
    logger.propagate = False
    configure_logging(stream, redactor, level=logging.INFO, logger=logger)
    for value in (PKCE_ACCESS, PKCE_FRESH, REFRESH_TOKEN, ROTATED_REFRESH):
        logger.info("leak %s", value)
    text = stream.getvalue()
    for value in (PKCE_ACCESS, PKCE_FRESH, REFRESH_TOKEN, ROTATED_REFRESH):
        assert value not in text


def test_read_identity_for_user_alone() -> None:
    class Http:
        def __init__(self) -> None:
            self.paths: list[str] = []

        def get(self, path: str) -> HttpReply:
            self.paths.append(path)
            if path == "/services/data/":
                return HttpReply(200, json.dumps([{"version": "62.0"}]).encode())
            if "Organization" in path:
                return HttpReply(200, _records(ORG_ROW).body)
            return HttpReply(200, _user().body)

    http = Http()
    found = read_identity_for_user(
        http, user_id=USER_ID[:15], expected_org_id=ORG_ID[:15], instance_url=INSTANCE_URL
    )
    assert (found.org_id, found.user_id, found.api_version) == (ORG_ID, USER_ID, "62.0")
