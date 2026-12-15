"""INT-022: the browser half of PKCE sign-in (CON-01, CON-10, CLI-14).

The loopback receiver is a real socket on 127.0.0.1 with a port the OS picks; the browser
is a fake that follows the sign-in URL to it, as a real one would after sign-in.
"""

import base64
import hashlib
import socket
import urllib.parse

import pytest

from dataloaderpp.connectors.salesforce.auth.pkce import (
    CALLBACK_PATH,
    DEFAULT_PORT,
    BrowserFlow,
    LoopbackReceiver,
    authorize_url,
    make_state,
    make_verifier,
    parse_redirect,
    redirect_uri,
    s256_challenge,
)
from dataloaderpp.core.signin import (
    ConnectedAppBlockedError,
    LoopbackPortBusyError,
    SignInNoRedirectError,
    SignInRedirectError,
    SignInRefusedError,
)
from tests.unit._pkce_fakes import (
    AUTH_CODE,
    CONSUMER_KEY,
    LOGIN_URL,
    FakeBrowser,
    FakePrompt,
    deliver,
    get_path,
    query_of,
)

# Only the loopback receiver is reached, on 127.0.0.1.
pytestmark = pytest.mark.loopback

STATE = "SyntheticState_0123456789abcdefABCDEF"


def _redirect(port: int = DEFAULT_PORT, *, scheme: str = "http", **params: str) -> str:
    query = urllib.parse.urlencode({"state": STATE, "code": AUTH_CODE} | params)
    return f"{scheme}://127.0.0.1:{port}{CALLBACK_PATH}?{query}"


def test_verifier_and_challenge_follow_rfc_7636() -> None:
    verifier = make_verifier()
    assert 43 <= len(verifier) <= 128
    assert set(verifier) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    )
    assert make_verifier() != verifier
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert s256_challenge(verifier) == expected.decode()
    assert "=" not in s256_challenge(verifier)
    assert len(s256_challenge(verifier)) == 43
    assert len(make_state()) >= 32
    assert make_state() != make_state()


def test_authorize_url_names_the_app_the_loopback_and_s256() -> None:
    url = authorize_url(
        LOGIN_URL,
        consumer_key=CONSUMER_KEY,
        redirect_uri=redirect_uri(DEFAULT_PORT),
        challenge="challenge",
        state=STATE,
    )
    parts = urllib.parse.urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "login.salesforce.com",
        "/services/oauth2/authorize",
    )
    query = query_of(url)
    assert query == {
        "response_type": "code",
        "client_id": CONSUMER_KEY,
        "redirect_uri": "http://127.0.0.1:1717/callback",
        "code_challenge": "challenge",
        "code_challenge_method": "S256",
        "state": STATE,
    }
    assert "secret" not in url


def test_redirect_gives_the_code() -> None:
    assert parse_redirect(_redirect(), port=DEFAULT_PORT, expected_state=STATE) == AUTH_CODE


def test_https_upgrade_is_accepted_when_pasted() -> None:
    pasted = "  " + _redirect(scheme="https") + "\n"
    assert parse_redirect(pasted, port=DEFAULT_PORT, expected_state=STATE) == AUTH_CODE


@pytest.mark.parametrize(
    "address",
    [
        _redirect(state="SomeoneElsesState_0123456789abcdef"),
        _redirect().replace(f"state={STATE}&", ""),
        _redirect() + "&state=" + STATE,
        _redirect(port=1718),
        _redirect().replace("127.0.0.1", "localhost"),
        _redirect().replace("127.0.0.1", "evil.example"),
        _redirect().replace("/callback", "/elsewhere"),
        _redirect().replace("http://", "http://user@"),
        _redirect().replace("http://", "ftp://"),
        _redirect().replace(f"code={AUTH_CODE}", "code="),
        "not an address at all",
        "",
    ],
)
def test_redirects_that_fail_a_check_are_refused(address: str) -> None:
    with pytest.raises(SignInRedirectError) as caught:
        parse_redirect(address, port=DEFAULT_PORT, expected_state=STATE)
    assert AUTH_CODE not in str(caught.value)
    assert STATE not in str(caught.value)


def test_state_is_checked_before_an_error_is_believed() -> None:
    forged = _redirect(state="Forged_0123456789abcdef0123456789", error="access_denied")
    with pytest.raises(SignInRedirectError):
        parse_redirect(forged, port=DEFAULT_PORT, expected_state=STATE)


def test_a_refusal_reports_salesforces_error() -> None:
    address = _redirect(code="", error="access_denied", error_description="end-user denied")
    with pytest.raises(SignInRefusedError) as caught:
        parse_redirect(address, port=DEFAULT_PORT, expected_state=STATE)
    assert "access_denied" in str(caught.value)
    assert "end-user denied" in str(caught.value)


def test_a_refusal_with_odd_text_is_not_repeated() -> None:
    address = _redirect(
        code="",
        error="<script>alert(1)</script>",
        error_description="user synthetic.user@example.invalid at https://x.example",
    )
    with pytest.raises(SignInRefusedError) as caught:
        parse_redirect(address, port=DEFAULT_PORT, expected_state=STATE)
    text = str(caught.value)
    assert "<script>" not in text
    assert "synthetic.user@example.invalid" not in text
    assert "x.example" not in text


def test_a_blocked_app_gets_the_admin_message() -> None:
    address = _redirect(
        code="",
        error="OAUTH_APP_BLOCKED",
        error_description="this app is blocked by admin",
    )
    with pytest.raises(ConnectedAppBlockedError) as caught:
        parse_redirect(address, port=DEFAULT_PORT, expected_state=STATE)
    assert "External Client App" in str(caught.value)
    assert "sf CLI" not in str(caught.value)


def test_receiver_listens_on_loopback_only_and_answers_one_callback() -> None:
    with LoopbackReceiver(0) as receiver:
        assert receiver.host == "127.0.0.1"
        assert receiver.port > 0
        url = authorize_url(
            LOGIN_URL,
            consumer_key=CONSUMER_KEY,
            redirect_uri=redirect_uri(receiver.port),
            challenge="c",
            state=STATE,
        )
        assert get_path(url, "/favicon.ico") == 404
        status, body = deliver(url)
        assert status == 200
        assert b"close this tab" in body
        assert AUTH_CODE.encode() not in body
        target = receiver.wait(5)
    assert target is not None
    assert target.startswith(f"{CALLBACK_PATH}?")
    assert f"code={AUTH_CODE}" in target


def test_receiver_with_no_request_gives_none() -> None:
    with LoopbackReceiver(0) as receiver:
        assert receiver.wait(0.2) is None


def test_busy_port_is_a_plain_error() -> None:
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        holder.bind(("127.0.0.1", 0))
        holder.listen(1)
        port = holder.getsockname()[1]
        with pytest.raises(LoopbackPortBusyError) as caught, LoopbackReceiver(port):
            pass
        assert str(port) in str(caught.value)
    finally:
        holder.close()


def test_flow_opens_the_browser_and_takes_the_redirect() -> None:
    browser = FakeBrowser(follow=deliver)
    prompt = FakePrompt()
    flow = BrowserFlow(port=0, wait=10, open_browser=browser)
    got = flow.authorize(LOGIN_URL, CONSUMER_KEY, prompt)
    browser.join()
    assert got.code == AUTH_CODE
    assert len(browser.urls) == 1
    assert prompt.shown == [(browser.urls[0], True)]
    assert prompt.asked == 0
    query = query_of(browser.urls[0])
    assert query["redirect_uri"] == got.redirect_uri
    assert s256_challenge(got.verifier) == query["code_challenge"]
    assert got.verifier not in browser.urls[0]
    assert "verifier" not in repr(got)
    assert got.verifier not in repr(got)
    assert AUTH_CODE not in repr(got)


def test_no_browser_prints_the_url_and_still_listens() -> None:
    browser = FakeBrowser()

    def retyped_with_http(url: str) -> str:
        # The user fixed the address in the browser, then pressed Enter at the prompt.
        deliver(url)
        return ""

    prompt = FakePrompt(pasted=retyped_with_http)
    flow = BrowserFlow(port=0, wait=0.2, open_browser=browser, use_browser=False)
    assert flow.authorize(LOGIN_URL, CONSUMER_KEY, prompt).code == AUTH_CODE
    assert browser.urls == []
    assert prompt.shown[0][1] is False
    assert prompt.asked == 1


def test_a_browser_that_does_not_open_is_reported() -> None:
    browser = FakeBrowser(opens=False, follow=deliver)
    prompt = FakePrompt()
    flow = BrowserFlow(port=0, wait=10, open_browser=browser)
    assert flow.authorize(LOGIN_URL, CONSUMER_KEY, prompt).code == AUTH_CODE
    browser.join()
    assert prompt.shown[0][1] is False


def test_a_browser_error_counts_as_not_opened() -> None:
    def broken(url: str) -> bool:
        raise RuntimeError("no display")

    prompt = FakePrompt(pasted=None)
    flow = BrowserFlow(port=0, wait=0.1, open_browser=broken)
    with pytest.raises(SignInNoRedirectError):
        flow.authorize(LOGIN_URL, CONSUMER_KEY, prompt)
    assert prompt.shown[0][1] is False


def test_no_redirect_offers_the_paste_fallback() -> None:
    def paste(url: str) -> str:
        query = query_of(url)
        port = urllib.parse.urlsplit(query["redirect_uri"]).port
        params = urllib.parse.urlencode({"code": AUTH_CODE, "state": query["state"]})
        return f"https://127.0.0.1:{port}/callback?{params}"

    prompt = FakePrompt(pasted=paste)
    flow = BrowserFlow(port=0, wait=0.1, open_browser=FakeBrowser())
    assert flow.authorize(LOGIN_URL, CONSUMER_KEY, prompt).code == AUTH_CODE
    assert prompt.asked == 1


def test_no_redirect_and_nothing_pasted_explains_the_https_fix() -> None:
    flow = BrowserFlow(port=0, wait=0.1, open_browser=FakeBrowser())
    with pytest.raises(SignInNoRedirectError) as caught:
        flow.authorize(LOGIN_URL, CONSUMER_KEY, FakePrompt(pasted=None))
    message = str(caught.value)
    assert "https" in message
    assert "http://127.0.0.1" in message


def test_pasted_redirect_from_another_sign_in_is_refused() -> None:
    prompt = FakePrompt(pasted=_redirect(port=1717))
    flow = BrowserFlow(port=0, wait=0.1, open_browser=FakeBrowser())
    with pytest.raises(SignInRedirectError):
        flow.authorize(LOGIN_URL, CONSUMER_KEY, prompt)


def test_refusal_on_the_loopback_is_reported() -> None:
    def refuse(url: str) -> object:
        return deliver(url, code="", error="access_denied", error_description="end-user denied")

    browser = FakeBrowser(follow=refuse)
    flow = BrowserFlow(port=0, wait=10, open_browser=browser)
    with pytest.raises(SignInRefusedError):
        flow.authorize(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    browser.join()


def test_the_port_is_free_again_after_the_flow() -> None:
    flow = BrowserFlow(port=0, wait=0.05, open_browser=FakeBrowser())
    with pytest.raises(SignInNoRedirectError):
        flow.authorize(LOGIN_URL, CONSUMER_KEY, FakePrompt())
    port = flow.last_port
    assert port is not None
    with LoopbackReceiver(port) as again:
        assert again.port == port
