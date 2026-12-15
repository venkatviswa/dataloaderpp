"""INT-022: the token endpoint client (CON-01, CON-02, CON-03, CON-10).

No live call: a fake HTTPS connection answers in the shapes the INT-003 live run saw.
"""

import ssl
import urllib.parse

import pytest

from dataloaderpp.connectors.salesforce.auth.oauth import OAuthClient, parse_grant
from dataloaderpp.core.signin import (
    BrowserSignInExpiredError,
    ConnectedAppBlockedError,
    SalesforceHostError,
    SalesforceReplyError,
    SalesforceUnreachableError,
    SignInRefusedError,
)
from tests.unit._pkce_fakes import (
    AUTH_CODE,
    CONSUMER_KEY,
    LOGIN_URL,
    PKCE_ACCESS,
    REFRESH_TOKEN,
    ROTATED_REFRESH,
    grant_payload,
)
from tests.unit._signin_fakes import (
    INSTANCE_URL,
    ORG_ID,
    USER_ID,
    FakeConnectionFactory,
    FakeReply,
    json_reply,
)

CONTEXT = ssl.create_default_context()
REDIRECT = "http://127.0.0.1:1717/callback"
VERIFIER = "SyntheticVerifier-0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJ"


def _client(
    *replies: FakeReply, environ: dict[str, str] | None = None
) -> tuple[OAuthClient, FakeConnectionFactory]:
    factory = FakeConnectionFactory(list(replies))
    return OAuthClient(LOGIN_URL, CONTEXT, connection_factory=factory, environ=environ), factory


def _form(body: bytes | None) -> dict[str, str]:
    assert body is not None
    return dict(urllib.parse.parse_qsl(body.decode("ascii"), strict_parsing=True))


def test_code_exchange_posts_the_verifier_and_no_secret() -> None:
    client, factory = _client(json_reply(grant_payload()))
    grant = client.exchange_code(
        code=AUTH_CODE, consumer_key=CONSUMER_KEY, redirect_uri=REDIRECT, verifier=VERIFIER
    )
    ((method, path, body, headers),) = factory.requests
    assert (method, path) == ("POST", "/services/oauth2/token")
    assert factory.connections[0].host == "login.salesforce.com"
    assert factory.connections[0].port == 443
    assert factory.contexts == [CONTEXT]
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert "Authorization" not in headers
    assert _form(body) == {
        "grant_type": "authorization_code",
        "code": AUTH_CODE,
        "client_id": CONSUMER_KEY,
        "redirect_uri": REDIRECT,
        "code_verifier": VERIFIER,
    }
    assert grant.access_token == PKCE_ACCESS
    assert grant.refresh_token == REFRESH_TOKEN
    assert grant.instance_url == INSTANCE_URL
    assert (grant.org_id, grant.user_id) == (ORG_ID, USER_ID)
    assert grant.identity_host == "login.salesforce.com"
    shown = repr(grant)
    assert PKCE_ACCESS not in shown
    assert REFRESH_TOKEN not in shown


def test_refresh_grant_keeps_or_rotates_the_refresh_token() -> None:
    client, factory = _client(
        json_reply(grant_payload(refresh_token=None)),
        json_reply(grant_payload(refresh_token=ROTATED_REFRESH)),
    )
    first = client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)
    assert first.refresh_token is None
    second = client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)
    assert second.refresh_token == ROTATED_REFRESH
    assert _form(factory.requests[0][2]) == {
        "grant_type": "refresh_token",
        "refresh_token": REFRESH_TOKEN,
        "client_id": CONSUMER_KEY,
    }


def test_first_grant_without_a_refresh_token_names_the_scope() -> None:
    client, _ = _client(json_reply(grant_payload(refresh_token=None, scope="api")))
    with pytest.raises(SignInRefusedError) as caught:
        client.exchange_code(
            code=AUTH_CODE, consumer_key=CONSUMER_KEY, redirect_uri=REDIRECT, verifier=VERIFIER
        )
    assert "refresh_token" in str(caught.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"token_type": "MAC"},
        {"access_token": None},
        {"access_token": "short"},
        {"access_token": "has a space in it 0123456789"},
        {"instance_url": "https://evil.example.com"},
        {"instance_url": "http://synthetic-dev-ed.my.salesforce.com"},
        {"id": None},
        {"id": "https://evil.example.com/id/00D5g00000SyNthEAB/005000000000001AAA"},
        {"id": "http://login.salesforce.com/id/00D5g00000SyNthEAB/005000000000001AAA"},
        {"id": f"https://login.salesforce.com/id/{USER_ID}/{ORG_ID}"},
        {"id": f"https://login.salesforce.com/elsewhere/{ORG_ID}/{USER_ID}"},
        {"id": f"https://login.salesforce.com/id/{ORG_ID}/{USER_ID}?x=1"},
        {"refresh_token": 12345},
    ],
)
def test_grant_checks_refuse_a_bad_answer(changes: dict[str, object]) -> None:
    payload = grant_payload(**changes)
    with pytest.raises((SalesforceReplyError, SalesforceHostError)) as caught:
        parse_grant(payload, need_refresh=False)
    assert PKCE_ACCESS not in str(caught.value)


def test_fifteen_character_ids_in_the_identity_url_are_canonical() -> None:
    grant = parse_grant(
        grant_payload(id=f"https://test.salesforce.com/id/{ORG_ID[:15]}/{USER_ID[:15]}"),
        need_refresh=True,
    )
    assert (grant.org_id, grant.user_id) == (ORG_ID, USER_ID)
    assert grant.identity_host == "test.salesforce.com"


def test_salesforce_error_is_a_refusal_with_its_code() -> None:
    reply = json_reply(
        {"error": "invalid_grant", "error_description": "authentication failure"}, 400
    )
    client, _ = _client(reply)
    with pytest.raises(SignInRefusedError) as caught:
        client.exchange_code(
            code=AUTH_CODE, consumer_key=CONSUMER_KEY, redirect_uri=REDIRECT, verifier=VERIFIER
        )
    assert "invalid_grant" in str(caught.value)
    assert AUTH_CODE not in str(caught.value)


def test_expired_refresh_token_asks_for_a_new_sign_in() -> None:
    reply = json_reply(
        {"error": "invalid_grant", "error_description": "expired access/refresh token"}, 400
    )
    client, _ = _client(reply)
    with pytest.raises(BrowserSignInExpiredError) as caught:
        client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)
    assert "--method pkce" in str(caught.value)
    assert REFRESH_TOKEN not in str(caught.value)


def test_blocked_app_is_the_admin_message() -> None:
    reply = json_reply(
        {"error": "invalid_client", "error_description": "app must be installed into org"}, 400
    )
    client, _ = _client(reply)
    with pytest.raises(ConnectedAppBlockedError):
        client.exchange_code(
            code=AUTH_CODE, consumer_key=CONSUMER_KEY, redirect_uri=REDIRECT, verifier=VERIFIER
        )


@pytest.mark.parametrize(
    "reply",
    [
        FakeReply(200, b"not json"),
        FakeReply(500, b"<html>oops</html>"),
        json_reply([1, 2, 3]),
        FakeReply(200, b"{" * 100000),
    ],
)
def test_unreadable_answers(reply: FakeReply) -> None:
    client, _ = _client(reply)
    with pytest.raises((SalesforceReplyError, SignInRefusedError)):
        client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)


def test_login_host_must_be_salesforce() -> None:
    factory = FakeConnectionFactory()
    with pytest.raises(SalesforceHostError):
        OAuthClient("https://login.evil.example", CONTEXT, connection_factory=factory)
    with pytest.raises(SalesforceHostError):
        OAuthClient("http://login.salesforce.com", CONTEXT, connection_factory=factory)
    domain = OAuthClient(
        "https://acme--uat.sandbox.my.salesforce.com", CONTEXT, connection_factory=factory
    )
    assert domain.host == "acme--uat.sandbox.my.salesforce.com"


def test_proxy_tunnels_to_the_login_host() -> None:
    client, factory = _client(
        json_reply(grant_payload()), environ={"HTTPS_PROXY": "http://proxy.synthetic:3128"}
    )
    client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)
    connection = factory.connections[0]
    assert (connection.host, connection.port) == ("proxy.synthetic", 3128)
    assert connection.tunnel is not None
    assert connection.tunnel[:2] == ("login.salesforce.com", 443)


class Broken(FakeConnectionFactory):
    error: Exception = OSError("down")

    def __call__(  # type: ignore[override]
        self, host: str, port: int | None = None, *, context: object, timeout: float
    ) -> object:
        raise self.error


def test_unreachable_and_untrusted_certificates() -> None:
    broken = Broken()
    client = OAuthClient(LOGIN_URL, CONTEXT, connection_factory=broken)
    with pytest.raises(SalesforceUnreachableError):
        client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)
    broken.error = ssl.SSLCertVerificationError("self signed")
    with pytest.raises(SalesforceUnreachableError) as caught:
        client.refresh(consumer_key=CONSUMER_KEY, refresh_token=REFRESH_TOKEN)
    assert "certificate" in str(caught.value)


def test_revoke_posts_the_token_and_never_raises() -> None:
    client, factory = _client(
        FakeReply(200, b""), FakeReply(400, b'{"error":"unsupported_token_type"}')
    )
    assert client.revoke(REFRESH_TOKEN) is True
    assert client.revoke(REFRESH_TOKEN) is False
    method, path, body, _ = factory.requests[0]
    assert (method, path) == ("POST", "/services/oauth2/revoke")
    assert _form(body) == {"token": REFRESH_TOKEN}
    down = OAuthClient(LOGIN_URL, CONTEXT, connection_factory=Broken())
    assert down.revoke(REFRESH_TOKEN) is False
