"""Fetch describe and UI API answers over a GET-only transport (INT-024).

The transport (``HttpGet``) comes from the sign-in intents (INT-021, INT-022); this client
only builds paths, checks names before they go into a path and maps HTTP failures to
typed errors that never quote the response body.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Final, Protocol, runtime_checkable

from dataloaderpp.connectors.salesforce.schema.parse import (
    parse_global_describe,
    parse_object_describe,
    parse_picklist_values,
)
from dataloaderpp.core.schema import (
    MIN_API_VERSION,
    NAME_PATTERN,
    RECORD_TYPE_ID_PATTERN,
    ApiVersion,
    GlobalDescribe,
    ObjectDescribe,
    RecordTypePicklists,
    SchemaAccessDeniedError,
    SchemaFetchError,
    SchemaNameInvalidError,
    SchemaObjectNotFoundError,
    UnsupportedApiVersionError,
)

_NAME: Final = re.compile(NAME_PATTERN.removeprefix("^").removesuffix("$"))
_RECORD_TYPE_ID: Final = re.compile(RECORD_TYPE_ID_PATTERN.removeprefix("^").removesuffix("$"))


@dataclass(frozen=True, slots=True)
class HttpReply:
    status: int
    body: bytes
    #: Reply headers as the transport gives them; read them without regard to case.
    headers: Mapping[str, str] = field(default_factory=dict)

    def header(self, name: str) -> str | None:
        wanted = name.lower()
        for key, value in self.headers.items():
            if key.lower() == wanted:
                return value
        return None


class BinaryOut(Protocol):
    """Where a streamed answer goes: an open file or a buffer (INT-122)."""

    def write(self, data: bytes, /) -> int: ...


@runtime_checkable
class HttpDownload(Protocol):
    """Stream one GET answer into ``out`` (INT-122). A 2xx answer's body goes to ``out``
    and the reply's body is empty; any other answer comes back with a short body and
    nothing written. More than ``max_bytes`` raises ``SalesforceReplyError``; no answer
    raises ``OSError``."""

    def download(self, path: str, out: BinaryOut, *, accept: str, max_bytes: int) -> HttpReply: ...


class HttpGet(Protocol):
    """GET a path on the signed-in instance, such as ``/services/data/v62.0/sobjects/``."""

    def get(self, path: str) -> HttpReply: ...


class HttpSend(Protocol):
    """Send a request with headers; the sign-in sessions' transports have this (INT-032)."""

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply: ...


class DescribeClient:
    """``SchemaSource`` over REST describe and the UI API for one API version."""

    def __init__(self, http: HttpGet, api_version: str) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._base = f"/services/data/v{version}"

    def global_describe(self) -> GlobalDescribe:
        return parse_global_describe(self._get(f"{self._base}/sobjects/"))

    def object_describe(self, object_name: str) -> ObjectDescribe:
        name = _checked_name(object_name)
        return parse_object_describe(self._get(f"{self._base}/sobjects/{name}/describe/"))

    def object_describe_since(self, object_name: str, since: datetime) -> ObjectDescribe | None:
        """Describe again only if changed since ``since``; None means "not modified".

        Uses ``If-Modified-Since`` when the transport can send headers, and a full describe
        when it cannot.
        """
        name = _checked_name(object_name)
        path = f"{self._base}/sobjects/{name}/describe/"
        sender = getattr(self._http, "send", None)
        if sender is None:
            return parse_object_describe(self._get(path))
        stamp = format_datetime(since.astimezone(UTC), usegmt=True)
        reply = sender("GET", path, b"", headers=[("If-Modified-Since", stamp)])
        if reply.status == 304:
            return None
        return parse_object_describe(_body(reply))

    def record_type_picklists(self, object_name: str, record_type_id: str) -> RecordTypePicklists:
        name = _checked_name(object_name)
        if not isinstance(record_type_id, str) or not _RECORD_TYPE_ID.fullmatch(record_type_id):
            raise SchemaNameInvalidError("A record type ID must be a 15 or 18 character 012 ID.")
        path = f"{self._base}/ui-api/object-info/{name}/picklist-values/{record_type_id}"
        return parse_picklist_values(self._get(path), name, record_type_id)

    def _get(self, path: str) -> bytes:
        return _body(self._http.get(path))


def _body(reply: HttpReply) -> bytes:
    if reply.status == 200:
        return reply.body
    if reply.status == 404:
        raise SchemaObjectNotFoundError("Salesforce has no such object in this org.")
    if reply.status in (401, 403):
        raise SchemaAccessDeniedError(
            "Salesforce refused to describe this object for the signed-in user."
        )
    raise SchemaFetchError(f"Salesforce answered the describe request with HTTP {reply.status}.")


def _checked_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise SchemaNameInvalidError(
            "An object API name must start with a letter and hold only letters, digits and _."
        )
    return name
