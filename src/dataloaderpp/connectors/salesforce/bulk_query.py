"""Bulk API 2.0 query jobs over REST (INT-039, §9.3).

``BulkQueryClient`` implements ``BulkQuerySource``: POST creates a query job (CSV, comma,
LF), GET reads its state and its result pages, PATCH aborts it, and DELETE removes the
ended job and its result files from Salesforce (board 44: strict privacy workspaces, once
the results are kept). Nothing else is sent: a query job reads records and never changes
them, and the delete touches only the job itself. Job IDs and locators are pattern-checked
before they go into a path, and error texts never quote the SOQL or a response body; a
refusal carries only Salesforce's error code, such as ``MALFORMED_QUERY``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Final, Protocol, runtime_checkable

from pydantic import ValidationError

from dataloaderpp.connectors.salesforce.schema.client import HttpReply
from dataloaderpp.core.bulk_query import (
    JOB_ID_PATTERN,
    LOCATOR_PATTERN,
    JobDiagnostics,
    QueryAccessDeniedError,
    QueryFetchError,
    QueryInputError,
    QueryJob,
    QueryJobState,
    QueryRefusedError,
    QueryRequest,
    QueryResponseInvalidError,
    ResultPage,
)
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError

MAX_JOB_BYTES: Final = 1024 * 1024
DEFAULT_MAX_PAGE_BYTES: Final = 256 * 1024 * 1024
JSON: Final = "application/json"
_JOB_ID: Final = re.compile(JOB_ID_PATTERN)
_LOCATOR: Final = re.compile(LOCATOR_PATTERN)
_ERROR_CODE: Final = re.compile(r"^[A-Z][A-Z0-9_]{0,79}$")
_COUNT: Final = re.compile(r"^[0-9]{1,12}$")
_NO_LOCATOR: Final = "null"


class HttpSend(Protocol):
    """GET, POST and PATCH on the signed-in instance; the sign-in intents provide it."""

    def get(self, path: str) -> HttpReply: ...
    def post(self, path: str, body: bytes, *, content_type: str) -> HttpReply: ...
    def patch(self, path: str, body: bytes, *, content_type: str) -> HttpReply: ...


@runtime_checkable
class HttpDelete(Protocol):
    """DELETE on the signed-in instance, for removing an ended query job."""

    def delete(self, path: str) -> HttpReply: ...


def _invalid() -> QueryResponseInvalidError:
    return QueryResponseInvalidError("Salesforce sent a query job answer this app cannot read.")


def _error_code(body: bytes) -> str | None:
    """Salesforce's error code from a refusal, if it sent one in the usual shape."""
    try:
        data = json.loads(body[:MAX_JOB_BYTES].decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        return None
    first = data[0] if isinstance(data, list) and data else data
    code = first.get("errorCode") if isinstance(first, Mapping) else None
    return code if isinstance(code, str) and _ERROR_CODE.match(code) else None


def _check(reply: HttpReply) -> None:
    if 200 <= reply.status < 300:
        return
    if reply.status in (401, 403):
        raise QueryAccessDeniedError(
            "Salesforce refused the query job request for the signed-in user."
        )
    if 400 <= reply.status < 500:
        raise QueryRefusedError(reply.status, _error_code(reply.body))
    raise QueryFetchError(f"Salesforce answered the query job request with HTTP {reply.status}.")


def parse_job(body: bytes) -> QueryJob:
    """A job's ID, state, records processed and, when given, whether it splits into
    chunks, from a create or status answer. A chunking value that isn't true or false is
    read as not said."""
    if len(body) > MAX_JOB_BYTES:
        raise _invalid()
    try:
        data = json.loads(body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        raise _invalid() from None
    if not isinstance(data, Mapping):
        raise _invalid()
    records = data.get("numberRecordsProcessed", 0)
    state = data.get("state")
    if isinstance(records, bool) or not isinstance(records, int) or not isinstance(state, str):
        raise _invalid()
    chunking = data.get("isPkChunkingSupported")
    try:
        return QueryJob(
            id=data.get("id"),
            state=QueryJobState(state),
            records_processed=records,
            pk_chunking=chunking if isinstance(chunking, bool) else None,
            diagnostics=JobDiagnostics.from_job_info(data),
        )
    except ValueError, ValidationError:
        raise _invalid() from None


def _job_id(job_id: str) -> str:
    if not _JOB_ID.match(job_id):
        raise QueryInputError("That is not a Bulk query job ID.")
    return job_id


class BulkQueryClient:
    """``BulkQuerySource`` over ``/services/data/vNN.0/jobs/query`` for one API version."""

    def __init__(
        self, http: HttpSend, api_version: str, *, max_page_bytes: int = DEFAULT_MAX_PAGE_BYTES
    ) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._jobs = f"/services/data/v{version}/jobs/query"
        self._max_page_bytes = max_page_bytes

    def create(self, request: QueryRequest) -> QueryJob:
        body = json.dumps(
            {
                "operation": request.operation.value,
                "query": request.soql,
                "contentType": "CSV",
                "columnDelimiter": "COMMA",
                "lineEnding": "LF",
            }
        ).encode("utf-8")
        reply = self._http.post(self._jobs, body, content_type=JSON)
        _check(reply)
        return parse_job(reply.body)

    def status(self, job_id: str) -> QueryJob:
        reply = self._http.get(f"{self._jobs}/{_job_id(job_id)}")
        _check(reply)
        return parse_job(reply.body)

    def page(self, job_id: str, locator: str | None, max_records: int | None) -> ResultPage:
        path = f"{self._jobs}/{_job_id(job_id)}/results"
        params: list[str] = []
        if locator is not None:
            if not _LOCATOR.match(locator):
                raise QueryInputError("That is not a result page locator.")
            params.append(f"locator={locator}")
        if max_records is not None:
            params.append(f"maxRecords={int(max_records)}")
        reply = self._http.get(f"{path}?{'&'.join(params)}" if params else path)
        _check(reply)
        if len(reply.body) > self._max_page_bytes:
            raise QueryResponseInvalidError(
                f"A result page is larger than {self._max_page_bytes} bytes."
            )
        next_locator = reply.header("Sforce-Locator")
        records = reply.header("Sforce-NumberOfRecords")
        if next_locator is None or records is None or not _COUNT.match(records):
            raise _invalid()
        if next_locator == _NO_LOCATOR:
            next_locator = None
        elif not _LOCATOR.match(next_locator):
            raise _invalid()
        return ResultPage(body=reply.body, locator=next_locator, records=int(records))

    def abort(self, job_id: str) -> None:
        body = json.dumps({"state": QueryJobState.ABORTED.value}).encode("utf-8")
        reply = self._http.patch(f"{self._jobs}/{_job_id(job_id)}", body, content_type=JSON)
        _check(reply)

    def delete(self, job_id: str) -> None:
        """Remove an ended query job and its result files from Salesforce. Salesforce
        takes it once the job is JobComplete, Aborted or Failed, and answers 204."""
        path = f"{self._jobs}/{_job_id(job_id)}"
        if not isinstance(self._http, HttpDelete):
            raise QueryFetchError("This sign-in can't delete a query job.")
        _check(self._http.delete(path))


__all__ = ["BulkQueryClient", "HttpDelete", "HttpSend", "parse_job"]
