"""The HTTPS client behind ``HttpGet``, ``HttpSend`` and ``HttpWrite`` (INT-021; CON-02,
CON-08).

It talks only to an ``https`` instance on Salesforce's own domains, only under
``/services/``, and never follows a redirect, so the bearer token can't be sent anywhere
else. A 401 gets one fresh token from the token source and one retry. Replies are capped
in size. The TLS context comes from the composition root (the OS trust store, INT-020).
``HTTPS_PROXY`` and ``NO_PROXY`` are honored with a CONNECT tunnel.

Every request names the app in ``Sforce-Call-Options: client=DataLoaderPP`` (INT-124), so
an admin can find its calls in the org's event logs; a caller that sets its own call
options keeps them. A ``Warning`` header in an answer (a deprecated API version, say) is
logged at warning level with the path; it is Salesforce's own text, never a record value.
"""

from __future__ import annotations

import base64
import copy
import http.client
import logging
import re
import ssl
import zlib
from collections.abc import Callable, Mapping, Sequence
from typing import Final, Protocol
from urllib.parse import unquote, urlsplit

from dataloaderpp.connectors.salesforce.schema.client import BinaryOut, HttpReply
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.signin import (
    SalesforceHostError,
    SalesforceReplyError,
    SalesforceReplyTooLargeError,
    SalesforceUnreachableError,
)

#: Salesforce's own domains for instances, My Domain and Lightning hosts. A host on any
#: other domain is refused (government and other clouds are in the backlog).
SALESFORCE_DOMAINS: Final = (".salesforce.com", ".force.com", ".cloudforce.com")
MAX_REPLY_BYTES: Final = 64 * 1024 * 1024
#: A streamed download (INT-122) is read in pieces of this size, and an answer that is
#: not a success keeps at most ``ERROR_BODY_BYTES`` of its body.
DOWNLOAD_CHUNK_BYTES: Final = 1024 * 1024
ERROR_BODY_BYTES: Final = 64 * 1024
_GZIP_WBITS: Final = 16 + zlib.MAX_WBITS
TIMEOUT_SECONDS: Final = 120.0
PATH_MAX: Final = 16384
_PATH: Final = re.compile(r"/services/[!-~]*")
_LABEL: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_METHODS: Final = frozenset({"GET", "POST", "PATCH", "PUT", "DELETE"})
_OWN_HEADERS: Final = frozenset({"authorization", "host", "content-length"})
_HTTPS_PORT: Final = 443
#: How the app names itself to Salesforce (INT-124): a fixed word, no version or user.
CALL_OPTIONS: Final = "client=DataLoaderPP"
_CALL_OPTIONS_HEADER: Final = "Sforce-Call-Options"
_WARNING_CHARS: Final = 300
_UNPRINTABLE: Final = re.compile(r"[^ -~]+")
_LOGGER: Final = logging.getLogger("dataloaderpp.salesforce.transport")


class TokenSource(Protocol):
    """Where the session's access token comes from; ``refresh`` gets a new one."""

    def current(self) -> str: ...
    def refresh(self) -> str: ...


class Connection(Protocol):
    def set_tunnel(
        self, host: str, port: int | None = None, headers: Mapping[str, str] | None = None
    ) -> None: ...
    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: Mapping[str, str] = ...,
    ) -> None: ...
    def getresponse(self) -> _Response: ...
    def close(self) -> None: ...


class _Response(Protocol):
    status: int

    def read(self, amount: int | None = None) -> bytes: ...
    def getheaders(self) -> list[tuple[str, str]]: ...


ConnectionFactory = Callable[..., Connection]


def https_connection(
    host: str, port: int | None = None, *, context: ssl.SSLContext, timeout: float
) -> Connection:
    return http.client.HTTPSConnection(host, port, context=context, timeout=timeout)


def instance_host(url: str) -> str:
    """The host of an ``https`` instance URL on one of Salesforce's domains."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    labels = host.split(".")
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or parts.port is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or not all(_LABEL.fullmatch(label) for label in labels)
        or not host.endswith(SALESFORCE_DOMAINS)
    ):
        raise SalesforceHostError
    return host


def _bypassed(host: str, no_proxy: str) -> bool:
    for entry in (part.strip().lower() for part in no_proxy.split(",")):
        if entry == "*":
            return True
        name = entry.lstrip(".")
        if name and (host == name or host.endswith("." + name)):
            return True
    return False


def proxy_for(environ: Mapping[str, str], host: str) -> tuple[str, int, dict[str, str]] | None:
    """The proxy host, port and tunnel headers for ``host``, or None to connect directly."""
    url = environ.get("HTTPS_PROXY") or environ.get("https_proxy")
    if not url or _bypassed(host, environ.get("NO_PROXY") or environ.get("no_proxy") or ""):
        return None
    parts = urlsplit(url if "://" in url else f"http://{url}")
    try:
        port = parts.port or 80
    except ValueError:
        port = -1
    if parts.scheme != "http" or not parts.hostname or port < 1:
        msg = "The HTTPS_PROXY setting isn't an http:// proxy address DataLoader++ can use."
        raise SalesforceUnreachableError(msg)
    headers: dict[str, str] = {}
    if parts.username is not None:
        pair = f"{unquote(parts.username)}:{unquote(parts.password or '')}"
        headers["Proxy-Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    return parts.hostname, port, headers


def open_connection(
    host: str,
    *,
    factory: ConnectionFactory,
    proxy: tuple[str, int, dict[str, str]] | None,
    context: ssl.SSLContext,
    timeout: float,
) -> Connection:
    """An HTTPS connection to ``host`` on port 443, tunnelled through ``proxy`` if any."""
    if proxy is None:
        return factory(host, _HTTPS_PORT, context=context, timeout=timeout)
    proxy_host, proxy_port, tunnel_headers = proxy
    connection = factory(proxy_host, proxy_port, context=context, timeout=timeout)
    connection.set_tunnel(host, _HTTPS_PORT, headers=tunnel_headers)
    return connection


def _checked_path(path: str) -> str:
    if not isinstance(path, str) or len(path) > PATH_MAX or not _PATH.fullmatch(path):
        msg = "A Salesforce request path starts with /services/ and has no spaces."
        raise ValueError(msg)
    return path


class SalesforceHttp:
    """GET, POST, PATCH and ``send`` on one signed-in instance."""

    def __init__(
        self,
        instance_url: str,
        tokens: TokenSource,
        ssl_context: ssl.SSLContext,
        *,
        connection_factory: ConnectionFactory | None = None,
        environ: Mapping[str, str] | None = None,
        timeout: float = TIMEOUT_SECONDS,
        max_reply_bytes: int = MAX_REPLY_BYTES,
        user_agent: str = "DataLoaderPP",
    ) -> None:
        self._host = instance_host(instance_url)
        self._tokens = tokens
        self._context = ssl_context
        self._factory = connection_factory or https_connection
        self._proxy = proxy_for(environ or {}, self._host)
        self._timeout = timeout
        self._max = max_reply_bytes
        self._agent = user_agent

    def __repr__(self) -> str:
        return f"SalesforceHttp(host={self._host!r})"

    @property
    def host(self) -> str:
        return self._host

    @property
    def max_reply_bytes(self) -> int:
        return self._max

    def with_reply_cap(self, max_reply_bytes: int) -> SalesforceHttp:
        """A copy over the same sign-in, host, TLS context and proxy whose ordinary answers
        may be up to ``max_reply_bytes`` (INT-123: Bulk query result pages, up to 1 GiB).
        This transport keeps its own cap."""
        if max_reply_bytes < 1:
            raise ValueError("The reply cap must be at least one byte.")
        wide = copy.copy(self)
        wide._max = max_reply_bytes
        return wide

    # HttpGet, HttpSend

    def get(self, path: str) -> HttpReply:
        return self._request("GET", path, None, ())

    def post(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        return self._request("POST", path, body, (("Content-Type", content_type),))

    def patch(self, path: str, body: bytes, *, content_type: str) -> HttpReply:
        return self._request("PATCH", path, body, (("Content-Type", content_type),))

    def delete(self, path: str) -> HttpReply:
        return self._request("DELETE", path, None, ())

    # HttpDownload

    def download(self, path: str, out: BinaryOut, *, accept: str, max_bytes: int) -> HttpReply:
        """Stream a GET answer into ``out`` in pieces, asking for gzip and unpacking it on
        the way (INT-122). ``max_bytes`` is the ceiling on the unpacked answer, set by the
        caller in place of the reply cap; past it the download stops with
        ``SalesforceReplyError``, and the caller removes what was written."""
        if max_bytes < 1:
            msg = "A download needs a ceiling of at least one byte."
            raise ValueError(msg)
        checked = _checked_path(path)
        extra = (("Accept", accept), ("Accept-Encoding", "gzip"))
        reply = self._stream(checked, extra, self._tokens.current(), out, max_bytes)
        if reply.status == http.HTTPStatus.UNAUTHORIZED:
            reply = self._stream(checked, extra, self._tokens.refresh(), out, max_bytes)
        return reply

    def _stream(
        self,
        path: str,
        extra: Sequence[tuple[str, str]],
        token: str,
        out: BinaryOut,
        max_bytes: int,
    ) -> HttpReply:
        headers = {
            "User-Agent": self._agent,
            _CALL_OPTIONS_HEADER: CALL_OPTIONS,
            **dict(extra),
            "Authorization": f"Bearer {token}",
        }
        connection = self._connect()
        try:
            connection.request("GET", path, None, headers)
            response = connection.getresponse()
            answer_headers = dict(response.getheaders())
            _log_warning(path, answer_headers)
            if not 200 <= response.status < 300:
                body = response.read(ERROR_BODY_BYTES)
                if _gzipped(answer_headers):
                    body = _unpacked_error(body)
                return HttpReply(response.status, body, answer_headers)
            _copy(response, out, max_bytes, _gzipped(answer_headers))
            return HttpReply(response.status, b"", answer_headers)
        except http.client.HTTPException:
            msg = "Salesforce's answer could not be read."
            raise ConnectionError(msg) from None
        finally:
            connection.close()

    # HttpWrite

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        return self._request(method, path, body, headers)

    def _request(
        self,
        method: str,
        path: str,
        body: bytes | None,
        extra: Sequence[tuple[str, str]],
    ) -> HttpReply:
        if method not in _METHODS:
            msg = "That HTTP method isn't used with Salesforce."
            raise ValueError(msg)
        checked = _checked_path(path)
        for name, _ in extra:
            if name.lower() in _OWN_HEADERS:
                msg = "That header is set by the client itself."
                raise ValueError(msg)
        token = self._tokens.current()
        reply = self._once(method, checked, body, extra, token)
        if reply.status == http.HTTPStatus.UNAUTHORIZED:
            reply = self._once(method, checked, body, extra, self._tokens.refresh())
        return reply

    def _connect(self) -> Connection:
        return open_connection(
            self._host,
            factory=self._factory,
            proxy=self._proxy,
            context=self._context,
            timeout=self._timeout,
        )

    def _once(
        self,
        method: str,
        path: str,
        body: bytes | None,
        extra: Sequence[tuple[str, str]],
        token: str,
    ) -> HttpReply:
        headers = {
            "Accept": "application/json",
            "User-Agent": self._agent,
            _CALL_OPTIONS_HEADER: CALL_OPTIONS,
            **dict(extra),
            "Authorization": f"Bearer {token}",
        }
        connection = self._connect()
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            data = response.read(self._max + 1)
            answer = HttpReply(response.status, data, dict(response.getheaders()))
        except http.client.HTTPException:
            msg = "Salesforce's answer could not be read."
            raise ConnectionError(msg) from None
        finally:
            connection.close()
        if len(answer.body) > self._max:
            msg = f"Salesforce sent an answer larger than {self._max} bytes, so it was not read."
            raise SalesforceReplyError(msg)
        _log_warning(path, answer.headers)
        return answer


def _log_warning(path: str, headers: Mapping[str, str]) -> None:
    """Log Salesforce's ``Warning`` header, cut and printable, with the request's path."""
    for name, value in headers.items():
        if name.lower() == "warning":
            text = _UNPRINTABLE.sub(" ", value).strip()[:_WARNING_CHARS]
            log_event(
                _LOGGER,
                logging.WARNING,
                "salesforce.warning",
                path=Safe(path.split("?", 1)[0]),
                warning=Safe(text),
            )


def _gzipped(headers: Mapping[str, str]) -> bool:
    for name, value in headers.items():
        if name.lower() == "content-encoding":
            return value.strip().lower() == "gzip"
    return False


def _unpacked_error(body: bytes) -> bytes:
    """An error answer's start, unpacked when it can be, so Salesforce's error code can be
    read (gzip is asked for before the status is known). It stays at most
    ``ERROR_BODY_BYTES``; one that can't be unpacked is kept as it came."""
    try:
        return zlib.decompressobj(_GZIP_WBITS).decompress(body, ERROR_BODY_BYTES)
    except zlib.error:
        return body


def _copy(response: _Response, out: BinaryOut, max_bytes: int, gzipped: bool) -> None:
    """Copy the answer's body to ``out`` one piece at a time; refuse past ``max_bytes``."""
    unpack = zlib.decompressobj(_GZIP_WBITS) if gzipped else None
    written = 0
    while piece := response.read(DOWNLOAD_CHUNK_BYTES):
        if unpack is not None:
            try:
                # Unpack at most one byte past the ceiling, so a small packed answer can't
                # unpack into a very large one in memory.
                piece = unpack.decompress(piece, max_bytes - written + 1)
            except zlib.error:
                msg = "Salesforce sent a packed answer that could not be unpacked."
                raise SalesforceReplyError(msg) from None
            if unpack.unconsumed_tail:
                written = max_bytes + 1
        written += len(piece)
        if written > max_bytes:
            msg = f"Salesforce sent an answer larger than {max_bytes} bytes, so it was not kept."
            raise SalesforceReplyTooLargeError(msg)
        out.write(piece)
    if unpack is not None and not unpack.eof:
        msg = "Salesforce's packed answer ended early, so it was not kept."
        raise SalesforceReplyError(msg)
