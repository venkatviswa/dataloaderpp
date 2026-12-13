"""INT-003: the PKCE loopback script builds the request correctly and never prints a token."""

import json
from types import ModuleType
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.unit._spike import load_spike


def _pkce() -> ModuleType:
    return load_spike("pkce_loopback", "int003")


def test_s256_challenge_matches_rfc7636_vector() -> None:
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert _pkce().s256_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_verifier_is_long_enough_and_url_safe() -> None:
    verifier = _pkce().make_verifier()
    assert 43 <= len(verifier) <= 128
    assert set(verifier) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    )


def test_authorize_url_carries_challenge_state_and_loopback() -> None:
    url = _pkce().authorize_url(
        "https://login.salesforce.com",
        client_id="3MVG9fake",
        redirect_uri="http://127.0.0.1:1717/callback",
        challenge="abc",
        state="st4te",
    )
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == (
        "https://login.salesforce.com/services/oauth2/authorize"
    )
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert query == {
        "response_type": "code",
        "client_id": "3MVG9fake",
        "redirect_uri": "http://127.0.0.1:1717/callback",
        "code_challenge": "abc",
        "code_challenge_method": "S256",
        "state": "st4te",
    }


def test_callback_with_right_state_returns_code() -> None:
    result = _pkce().parse_callback("/callback?code=aPrx123&state=st4te", expected_state="st4te")
    assert result == {"code": "aPrx123", "error": None, "error_description": None}


def test_callback_with_wrong_state_is_refused() -> None:
    pkce = _pkce()
    with pytest.raises(pkce.CallbackError, match="state"):
        pkce.parse_callback("/callback?code=aPrx123&state=other", expected_state="st4te")


def test_callback_error_is_reported() -> None:
    result = _pkce().parse_callback(
        "/callback?error=access_denied&error_description=end-user+denied+authorization&state=st4te",
        expected_state="st4te",
    )
    assert result == {
        "code": None,
        "error": "access_denied",
        "error_description": "end-user denied authorization",
    }


def test_token_request_body_has_verifier_and_no_secret() -> None:
    body = _pkce().token_request_body(
        code="aPrx123",
        client_id="3MVG9fake",
        redirect_uri="http://127.0.0.1:1717/callback",
        verifier="v" * 50,
    )
    assert parse_qs(body) == {
        "grant_type": ["authorization_code"],
        "code": ["aPrx123"],
        "client_id": ["3MVG9fake"],
        "redirect_uri": ["http://127.0.0.1:1717/callback"],
        "code_verifier": ["v" * 50],
    }


def test_token_summary_lists_keys_and_never_tokens() -> None:
    response = {
        "access_token": "00Dxx!secretaccess",
        "refresh_token": "5Aep-secretrefresh",
        "instance_url": "https://example-dev-ed.develop.my.salesforce.com",
        "id": "https://login.salesforce.com/id/00D000000000001AAA/005000000000001AAA",
        "token_type": "Bearer",
        "issued_at": "1765632000000",
        "signature": "c2ln",
        "scope": "api refresh_token",
    }
    summary = _pkce().summarize_token_response(response)
    assert summary == {
        "keys": sorted(response),
        "has_refresh_token": True,
        "instance_url": "https://example-dev-ed.develop.my.salesforce.com",
        "org_id": "00D000000000001AAA",
        "user_id": "005000000000001AAA",
        "scope": "api refresh_token",
        "token_type": "Bearer",
    }
    text = json.dumps(summary)
    assert "secret" not in text
