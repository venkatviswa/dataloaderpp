"""REST sObject Collections writes (INT-037, §9.3, LDS-02, LDS-05).

``CollectionsClient`` implements ``CollectionsSink`` over ``/services/data/vNN.0/composite/
sobjects``: POST inserts, PATCH updates, PATCH ``/{object}/{externalIdField}`` upserts.
Before a request goes out its body is read back and checked against the target, so a body
built for another object, operation or ``allOrNone`` setting is never sent. Answers are
matched to rows by position, as Salesforce documents for Collections, after checking that
there is one entry per record. Anything that leaves the outcome in doubt (no answer, a
server error, an answer that cannot be read) raises ``CollectionsOutcomeUnknownError``;
nothing here ever sends a request twice. Error texts never quote a body, a value or a
Salesforce message.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Final, Protocol

from pydantic import ValidationError

from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.collections import (
    ERROR_CODE_PATTERN,
    MAX_ERRORS,
    MAX_FIELD_CHARS,
    MAX_MESSAGE_CHARS,
    RECORD_ID_PATTERN,
    ROLLED_BACK_CODE,
    BatchOutcome,
    CollectionsAccessDeniedError,
    CollectionsInputError,
    CollectionsOutcomeUnknownError,
    CollectionsRefusedError,
    CollectionsRequest,
    CollectionsTarget,
    RecordError,
    RecordOutcome,
    RecordStatus,
    clean_text,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Operation
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError
from dataloaderpp.core.signin import (
    SalesforceReplyError,
    SalesforceUnreachableError,
)

JSON: Final = "application/json"
MAX_ANSWER_BYTES: Final = 16 * 1024 * 1024
_RECORD_ID: Final = re.compile(RECORD_ID_PATTERN)
_ERROR_CODE: Final = re.compile(ERROR_CODE_PATTERN)
_METHOD: Final = {Operation.INSERT: "POST", Operation.UPDATE: "PATCH", Operation.UPSERT: "PATCH"}


class HttpWrite(Protocol):
    """Send one write request on the signed-in instance; the sign-in intents provide it.

    It raises ``OSError`` (such as ``TimeoutError`` or ``ConnectionError``) when no answer
    came back, and never retries a request by itself.
    """

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply: ...


def _unknown(detail: str) -> CollectionsOutcomeUnknownError:
    return CollectionsOutcomeUnknownError(
        f"{detail} It is not known which records Salesforce saved, so nothing is sent again."
    )


def _load(body: bytes) -> object:
    try:
        return json.loads(body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        return None


def _error_code(body: bytes) -> str | None:
    """Salesforce's error code from a refusal, if it sent one in the usual shape."""
    data = _load(body[:MAX_ANSWER_BYTES])
    first = data[0] if isinstance(data, list) and data else data
    code = first.get("errorCode") if isinstance(first, Mapping) else None
    return code if isinstance(code, str) and _ERROR_CODE.match(code) else None


def sent_ids(target: CollectionsTarget, request: CollectionsRequest) -> tuple[str | None, ...]:
    """Check a body against its target and rows; return each record's ``Id`` for an update.

    Raises ``CollectionsInputError`` when the body is not one this run may send.
    """
    data = _load(request.body)
    if not isinstance(data, Mapping) or set(data) != {"allOrNone", "records"}:
        raise CollectionsInputError("The request body is not a Collections write body.")
    if data["allOrNone"] is not target.all_or_none:
        raise CollectionsInputError("The request body does not state the planned allOrNone.")
    records = data["records"]
    if not isinstance(records, list) or len(records) != len(request.lineage):
        raise CollectionsInputError("The request body does not hold one record per row.")
    return tuple(_checked_record(target, record) for record in records)


def _checked_record(target: CollectionsTarget, record: object) -> str | None:
    """One record's check; its ``Id`` for an update, else None."""
    if not isinstance(record, Mapping):
        raise CollectionsInputError("A record in the request body is not an object.")
    attributes = record.get("attributes")
    kind = attributes.get("type") if isinstance(attributes, Mapping) else None
    if not isinstance(kind, str) or kind.casefold() != target.object.casefold():
        raise CollectionsInputError("A record in the request body is for another object.")
    record_id = record.get("Id")
    if target.operation is Operation.UPDATE:
        if not isinstance(record_id, str) or not _RECORD_ID.match(record_id):
            raise CollectionsInputError("A record to update has no record ID.")
        return record_id
    if target.operation is Operation.INSERT and "Id" in record:
        raise CollectionsInputError("A record to insert carries a record ID.")
    if target.operation is Operation.UPSERT:
        key = (target.external_id_field or "").casefold()
        if not any(name.casefold() == key and record[name] for name in record):
            raise CollectionsInputError("A record to upsert has no external ID value.")
    return None


def _record_error(entry: object) -> RecordError:
    if not isinstance(entry, Mapping):
        raise _unknown("Salesforce sent a record error this app cannot read.")
    code = entry.get("statusCode")
    message = entry.get("message", "")
    fields = entry.get("fields", [])
    if (
        not isinstance(code, str)
        or not _ERROR_CODE.match(code)
        or not isinstance(message, str)
        or not isinstance(fields, list)
        or not all(isinstance(field, str) for field in fields)
    ):
        raise _unknown("Salesforce sent a record error this app cannot read.")
    return RecordError(
        status_code=code,
        fields=tuple(clean_text(field, MAX_FIELD_CHARS) for field in fields),
        message=clean_text(message, MAX_MESSAGE_CHARS),
    )


def _same_id(sent: str, returned: str) -> bool:
    return sent[:15] == returned[:15]


def _outcome(row: int, entry: object, sent_id: str | None) -> RecordOutcome:
    if not isinstance(entry, Mapping) or not isinstance(entry.get("success"), bool):
        raise _unknown("Salesforce sent a record answer this app cannot read.")
    record_id = entry.get("id")
    created = entry.get("created")
    errors = entry.get("errors", [])
    if (
        (
            record_id is not None
            and (not isinstance(record_id, str) or not _RECORD_ID.match(record_id))
        )
        or (created is not None and not isinstance(created, bool))
        or not isinstance(errors, list)
        or len(errors) > MAX_ERRORS
    ):
        raise _unknown("Salesforce sent a record answer this app cannot read.")
    if entry["success"]:
        if errors or record_id is None:
            raise _unknown("Salesforce sent a record answer this app cannot read.")
        if sent_id is not None and not _same_id(sent_id, record_id):
            raise _unknown("Salesforce answered for a record ID other than the one sent.")
        return RecordOutcome(
            row=row, status=RecordStatus.COMMITTED, record_id=record_id, created=created
        )
    parsed = tuple(_record_error(error) for error in errors)
    if not parsed:
        raise _unknown("Salesforce sent a record answer this app cannot read.")
    rolled_back = all(error.status_code == ROLLED_BACK_CODE for error in parsed)
    return RecordOutcome(
        row=row,
        status=RecordStatus.ROLLED_BACK if rolled_back else RecordStatus.FAILED,
        record_id=record_id,
        created=created,
        errors=parsed,
    )


def parse_answer(
    body: bytes, request: CollectionsRequest, ids: Sequence[str | None]
) -> BatchOutcome:
    """One outcome per record, matched by position. Raises ``CollectionsOutcomeUnknownError``
    when the answer cannot be read or does not have one entry per record."""
    if len(body) > MAX_ANSWER_BYTES:
        raise _unknown("Salesforce sent an answer larger than this app reads.")
    data = _load(body)
    if not isinstance(data, list) or len(data) != len(request.lineage):
        raise _unknown("Salesforce sent an answer that does not have one entry per record.")
    try:
        return BatchOutcome(
            outcomes=tuple(
                _outcome(row, entry, sent)
                for row, entry, sent in zip(request.lineage, data, ids, strict=True)
            )
        )
    except ValidationError:
        raise _unknown("Salesforce sent a record answer this app cannot read.") from None


def _per_record(
    body: bytes, request: CollectionsRequest, ids: Sequence[str | None]
) -> BatchOutcome | None:
    """Per-record entries in a 4xx answer (all-or-none failures can come this way)."""
    data = _load(body[:MAX_ANSWER_BYTES])
    if not (
        isinstance(data, list) and data and isinstance(data[0], Mapping) and "success" in data[0]
    ):
        return None
    return parse_answer(body, request, ids)


class CollectionsClient:
    """``CollectionsSink`` over ``/services/data/vNN.0/composite/sobjects``."""

    def __init__(self, http: HttpWrite, api_version: str) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._base = f"/services/data/v{version}/composite/sobjects"

    def path(self, target: CollectionsTarget) -> str:
        if target.operation is Operation.UPSERT:
            return f"{self._base}/{target.object}/{target.external_id_field}"
        return self._base

    def send(self, target: CollectionsTarget, request: CollectionsRequest) -> BatchOutcome:
        ids = sent_ids(target, request)
        headers = (("Content-Type", JSON), ("Accept", JSON), *target.headers)
        try:
            reply = self._http.send(
                _METHOD[target.operation], self.path(target), request.body, headers=headers
            )
        except OSError, SalesforceReplyError, SalesforceUnreachableError:
            raise _unknown("No answer came back from Salesforce for a write request.") from None
        except DataLoaderError:
            # A sign-in error from the token source: the write was answered 401 and the
            # refresh failed, so nothing was applied (review, Dec 22).
            raise CollectionsAccessDeniedError(401) from None
        return self._read(reply, request, ids)

    def _read(
        self, reply: HttpReply, request: CollectionsRequest, ids: Sequence[str | None]
    ) -> BatchOutcome:
        if 200 <= reply.status < 300:
            return parse_answer(reply.body, request, ids)
        if reply.status in (401, 403):
            raise CollectionsAccessDeniedError(reply.status)
        if 400 <= reply.status < 500:
            outcome = _per_record(reply.body, request, ids)
            if outcome is not None:
                return outcome
            raise CollectionsRefusedError(reply.status, _error_code(reply.body))
        raise _unknown(f"Salesforce answered a write request with HTTP {reply.status}.")


__all__ = ["CollectionsClient", "HttpWrite", "parse_answer", "sent_ids"]
