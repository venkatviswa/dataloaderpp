"""The browser half of PKCE sign-in (INT-022; CON-01, CON-10, CLI-14).

DataLoader++ is a public client: it has no client secret. It proves the sign-in is its own
with a PKCE verifier (RFC 7636, S256) and a random ``state``, opens the system browser at
the login host's authorize page, and listens on ``127.0.0.1`` for the one redirect back.

The INT-003 live run found that a browser can upgrade the loopback address to https,
which nothing answers. So the person is told up front how to fix the address, and when no
redirect arrives they can paste the address the browser ended on. Either way the same
checks run: loopback host and port, ``/callback``, the state in constant time, and only
then Salesforce's own ``error``.

The code, verifier and state are never logged, printed or kept beyond the sign-in.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import os
import re
import secrets
import socket
import threading
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from types import TracebackType
from typing import Final, Self
from urllib.parse import parse_qs, urlencode, urlsplit

from dataloaderpp.connectors.salesforce.auth.sf_cli import BLOCKED_WORDS
from dataloaderpp.connectors.salesforce.transport import instance_host
from dataloaderpp.core.bindings import (
    DEFAULT_LOOPBACK_PORT,
    DEFAULT_SIGN_IN_WAIT,
    BrowserPrompt,
)
from dataloaderpp.core.signin import (
    ConnectedAppBlockedError,
    LoopbackPortBusyError,
    SignInNoRedirectError,
    SignInRedirectError,
    SignInRefusedError,
)

CALLBACK_PATH: Final = "/callback"
LOOPBACK_HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = DEFAULT_LOOPBACK_PORT
WAIT_SECONDS: Final = DEFAULT_SIGN_IN_WAIT
#: After the person presses Enter at the paste prompt having fixed the address in the
#: browser, how long the redirect may still take to arrive.
GRACE_SECONDS: Final = 5.0
MAX_ADDRESS_CHARS: Final = 8192
VERIFIER_CHARS: Final = 96
_CODE: Final = re.compile(r"[!-~]{1,2048}")
_PAGE: Final = (
    b"DataLoader++ received the sign-in. You can close this tab and go back to DataLoader++.\n"
)

BrowserOpener = Callable[[str], bool]


def make_verifier() -> str:
    """A PKCE code verifier: 96 characters from the RFC 7636 unreserved set."""
    return secrets.token_urlsafe(VERIFIER_CHARS)[:VERIFIER_CHARS]


def s256_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def make_state() -> str:
    return secrets.token_urlsafe(32)


def redirect_uri(port: int) -> str:
    return f"http://{LOOPBACK_HOST}:{port}{CALLBACK_PATH}"


def authorize_url(
    login_url: str, *, consumer_key: str, redirect_uri: str, challenge: str, state: str
) -> str:
    """The login host's authorize page for this sign-in. The login host must be an https
    host on Salesforce's own domains; no secret is ever part of it."""
    host = instance_host(login_url.rstrip("/"))
    query = urlencode(
        {
            "response_type": "code",
            "client_id": consumer_key,
            "redirect_uri": redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
    )
    return f"https://{host}/services/oauth2/authorize?{query}"


def _refused_address() -> SignInRedirectError:
    return SignInRedirectError(
        "That address isn't the sign-in's own redirect to DataLoader++ (it must be "
        f"http://{LOOPBACK_HOST} on the port it listens on, under {CALLBACK_PATH}), so it "
        "was not used. Sign in again."
    )


def parse_redirect(text: str, *, port: int, expected_state: str) -> str:
    """The authorization code from the redirect address, after every check passes.

    ``https`` is accepted as well as ``http``, because a browser may upgrade the loopback
    address before the person pastes it. The state is checked before Salesforce's
    ``error`` is believed, so a forged refusal can't be shown.
    """
    address = text.strip() if isinstance(text, str) else ""
    if not address or len(address) > MAX_ADDRESS_CHARS:
        raise _refused_address()
    try:
        parts = urlsplit(address)
        given_port = parts.port
    except ValueError:
        raise _refused_address() from None
    if (
        parts.scheme not in ("http", "https")
        or parts.hostname != LOOPBACK_HOST
        or given_port != port
        or parts.username is not None
        or parts.password is not None
        or parts.path != CALLBACK_PATH
        or parts.fragment
    ):
        raise _refused_address()
    query = parse_qs(parts.query, keep_blank_values=True)
    states = query.get("state", [])
    if len(states) != 1 or not secrets.compare_digest(
        states[0].encode("utf-8"), expected_state.encode("utf-8")
    ):
        msg = (
            "The redirect didn't carry this sign-in's state, so it was not used. It may be "
            "from another sign-in; sign in again."
        )
        raise SignInRedirectError(msg)
    errors = query.get("error", [])
    if errors:
        descriptions = query.get("error_description", [])
        description = descriptions[0] if descriptions else None
        if BLOCKED_WORDS.search(f"{errors[0]} {description or ''}"):
            raise ConnectedAppBlockedError(external_client_app=True)
        raise SignInRefusedError(errors[0], description)
    codes = query.get("code", [])
    if len(codes) != 1 or not _CODE.fullmatch(codes[0]):
        msg = "The redirect carried no usable sign-in code, so it was not used. Sign in again."
        raise SignInRedirectError(msg)
    return codes[0]


class _Server(http.server.ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets another program take a port that is in use, so it is
    # left off there and the port is held exclusively instead.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if os.name == "nt" and exclusive is not None:  # pragma: no cover - Windows only
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


class LoopbackReceiver:
    """Listens on ``127.0.0.1`` for the one ``/callback`` request, then stops on exit."""

    host: Final = LOOPBACK_HOST

    def __init__(self, port: int = DEFAULT_PORT) -> None:
        self._requested_port = port
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self._arrived = threading.Event()
        self._target: str | None = None
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return f"LoopbackReceiver(port={self.port})"

    @property
    def port(self) -> int:
        if self._server is None:
            return self._requested_port
        return int(self._server.server_address[1])

    def _handler(self) -> type[http.server.BaseHTTPRequestHandler]:
        receiver = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 10

            def do_GET(self) -> None:
                if urlsplit(self.path).path != CALLBACK_PATH:
                    self.send_error(404)
                    return
                receiver._took(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", str(len(_PAGE)))
                self.end_headers()
                self.wfile.write(_PAGE)

            def log_message(self, format: str, *args: object) -> None:
                return

        return Handler

    def _took(self, target: str) -> None:
        with self._lock:
            if self._target is None:
                self._target = target
                self._arrived.set()

    def __enter__(self) -> Self:
        try:
            self._server = _Server((LOOPBACK_HOST, self._requested_port), self._handler())
        except OSError:
            raise LoopbackPortBusyError(self._requested_port) from None
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(5)

    def wait(self, seconds: float) -> str | None:
        """The redirect's request target (path and query), or None if none came in time."""
        self._arrived.wait(max(seconds, 0.0))
        with self._lock:
            return self._target


@dataclass(frozen=True, slots=True)
class AuthorizationCode:
    """What the browser half hands to the token exchange. Never shown."""

    code: str
    verifier: str
    redirect_uri: str

    def __repr__(self) -> str:
        return f"AuthorizationCode(redirect_uri={self.redirect_uri!r}, <hidden>)"


class BrowserFlow:
    """Opens the browser, shows the address and the https hint, and takes the redirect."""

    def __init__(
        self,
        *,
        port: int = DEFAULT_PORT,
        wait: float = WAIT_SECONDS,
        open_browser: BrowserOpener = webbrowser.open,
        use_browser: bool = True,
        receiver_factory: Callable[[int], LoopbackReceiver] = LoopbackReceiver,
    ) -> None:
        self._port = port
        self._wait = wait
        self._open_browser = open_browser
        self._use_browser = use_browser
        self._receiver_factory = receiver_factory
        self.last_port: int | None = None

    def _open(self, url: str) -> bool:
        if not self._use_browser:
            return False
        try:
            return bool(self._open_browser(url))
        except webbrowser.Error, OSError, RuntimeError:
            return False

    def authorize(
        self, login_url: str, consumer_key: str, prompt: BrowserPrompt
    ) -> AuthorizationCode:
        verifier, state = make_verifier(), make_state()
        with self._receiver_factory(self._port) as receiver:
            port = receiver.port
            self.last_port = port
            uri = redirect_uri(port)
            url = authorize_url(
                login_url,
                consumer_key=consumer_key,
                redirect_uri=uri,
                challenge=s256_challenge(verifier),
                state=state,
            )
            prompt.show(url, opened=self._open(url))
            target = receiver.wait(self._wait)
            if target is None:
                pasted = prompt.ask_redirect()
                if pasted is None:
                    raise SignInNoRedirectError
                if pasted.strip():
                    return AuthorizationCode(
                        parse_redirect(pasted, port=port, expected_state=state), verifier, uri
                    )
                target = receiver.wait(GRACE_SECONDS)
                if target is None:
                    raise SignInNoRedirectError
        address = f"http://{LOOPBACK_HOST}:{port}{target}"
        return AuthorizationCode(
            parse_redirect(address, port=port, expected_state=state), verifier, uri
        )


__all__ = [
    "CALLBACK_PATH",
    "DEFAULT_PORT",
    "LOOPBACK_HOST",
    "WAIT_SECONDS",
    "AuthorizationCode",
    "BrowserFlow",
    "LoopbackReceiver",
    "authorize_url",
    "make_state",
    "make_verifier",
    "parse_redirect",
    "redirect_uri",
    "s256_challenge",
]
