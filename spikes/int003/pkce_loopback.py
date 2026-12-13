"""INT-003 spike: one browser PKCE sign-in with a loopback redirect (CON-01, CLI-14).

Run on your own machine, against your own Developer Edition org and an External Client App
whose callback URL is exactly the redirect below:

    uv run python spikes/int003/pkce_loopback.py --client-id <consumer key> \
        --login-url https://login.salesforce.com --port 1717 --out pkce.json

It opens the system browser (or prints the URL if none opens), waits for one redirect on
127.0.0.1, exchanges the code with the PKCE verifier (no client secret), revokes the
refresh token, and prints org ID and user ID (from the identity URL in the response),
instance URL and which keys came back. No token is printed or written. A refused sign-in prints the error that came
back on the redirect, which is how a blocked app (CON-10) shows up.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import json
import secrets
import threading
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

CALLBACK_PATH = "/callback"
WAIT_SECONDS = 300


class CallbackError(Exception):
    """The redirect did not come back as expected."""


def make_verifier() -> str:
    return secrets.token_urlsafe(64)[:96]


def s256_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_url(
    login_url: str, *, client_id: str, redirect_uri: str, challenge: str, state: str
) -> str:
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
    )
    return f"{login_url.rstrip('/')}/services/oauth2/authorize?{query}"


def parse_callback(path: str, *, expected_state: str) -> dict[str, str | None]:
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)

    def one(name: str) -> str | None:
        values = query.get(name)
        return values[0] if values else None

    if not secrets.compare_digest(one("state") or "", expected_state):
        raise CallbackError("state does not match; the redirect is refused")
    return {
        "code": one("code"),
        "error": one("error"),
        "error_description": one("error_description"),
    }


def token_request_body(*, code: str, client_id: str, redirect_uri: str, verifier: str) -> str:
    return urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        }
    )


def summarize_token_response(response: Mapping[str, Any]) -> dict[str, Any]:
    identity = str(response.get("id", "")).rstrip("/").split("/")
    return {
        "keys": sorted(response),
        "has_refresh_token": bool(response.get("refresh_token")),
        "instance_url": response.get("instance_url"),
        "org_id": identity[-2] if len(identity) >= 2 else None,
        "user_id": identity[-1] if identity else None,
        "scope": response.get("scope"),
        "token_type": response.get("token_type"),
    }


def _wait_for_redirect(port: int) -> str:
    received: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if not self.path.startswith(CALLBACK_PATH):
                self.send_response(404)
                self.end_headers()
                return
            received.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"DataLoader++ spike: you can close this tab.\n")

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for _ in range(WAIT_SECONDS * 10):
            if received:
                return received[0]
            threading.Event().wait(0.1)
        raise CallbackError("no redirect arrived in time")
    finally:
        server.shutdown()


def _post(url: str, body: str) -> dict[str, Any]:
    request = urllib.request.Request(  # noqa: S310 - https URL given by the user
        url, data=body.encode("ascii"), method="POST"
    )
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310
        data = reply.read()
    return json.loads(data) if data else {}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--login-url", default="https://login.salesforce.com")
    parser.add_argument("--port", type=int, default=1717)
    parser.add_argument("--no-browser", action="store_true", help="print the URL only")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    redirect_uri = f"http://127.0.0.1:{args.port}{CALLBACK_PATH}"
    verifier, state = make_verifier(), secrets.token_urlsafe(24)
    url = authorize_url(
        args.login_url,
        client_id=args.client_id,
        redirect_uri=redirect_uri,
        challenge=s256_challenge(verifier),
        state=state,
    )
    opened = False if args.no_browser else webbrowser.open(url)
    print(f"Sign in here if no browser opened:\n{url}\n")

    report: dict[str, Any] = {"browser_opened": opened, "redirect_uri": redirect_uri}
    try:
        callback = parse_callback(_wait_for_redirect(args.port), expected_state=state)
        report["callback"] = {k: v for k, v in callback.items() if k != "code"}
        report["got_code"] = callback["code"] is not None
        if callback["code"] is not None:
            token_url = f"{args.login_url.rstrip('/')}/services/oauth2/token"
            response = _post(
                token_url,
                token_request_body(
                    code=callback["code"],
                    client_id=args.client_id,
                    redirect_uri=redirect_uri,
                    verifier=verifier,
                ),
            )
            report["token_response"] = summarize_token_response(response)
            refresh = response.get("refresh_token")
            if refresh:
                _post(
                    f"{args.login_url.rstrip('/')}/services/oauth2/revoke",
                    urllib.parse.urlencode({"token": refresh}),
                )
                report["refresh_token_revoked"] = True
            del response, refresh
        report["ok"] = bool(report.get("token_response"))
    except (CallbackError, OSError, ValueError) as exc:
        report["ok"] = False
        report["error"] = f"{type(exc).__name__}: {exc}"
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
