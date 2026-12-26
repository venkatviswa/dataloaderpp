"""Bulk API 2.0 query jobs (INT-039, §9.3): contracts, polling policy and the source port.

A large extract runs as a server-side query job: create it, poll until it finishes, then
read its result pages, each a CSV with the header row, until Salesforce sends no next
locator. The connector implements ``BulkQuerySource``; the application service drives it
and stores the result in a workspace. Error texts are written here and never quote the
SOQL, a response body or a record value: a query's WHERE clause can hold client data.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Protocol, Self

from pydantic import Field, field_validator, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count, _Contract

MAX_SOQL_CHARS: Final = 100_000
MAX_PAGE_SIZE: Final = 1_000_000
JOB_ID_PATTERN: Final = r"^750[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?$"
LOCATOR_PATTERN: Final = r"^[A-Za-z0-9+=_-]{1,256}$"
#: The page size the app reads query results at (INT-123): Salesforce's pages can pass the
#: 64 MiB reply cap, so the query client gets a transport and a page limit of 1 GiB.
QUERY_PAGE_BYTES: Final = 1024**3
#: Rows from which ORDER BY or LIMIT noticeably slow a job that can't split into chunks.
LARGE_JOB_ROWS: Final = 100_000
#: Longest job-level message kept from Salesforce (INT-124); a longer one is cut.
MAX_JOB_MESSAGE_CHARS: Final = 2000
_JOB_WORD: Final = r"^[A-Za-z][A-Za-z0-9]{0,39}$"
_CONTROL: Final = re.compile(r"[\x00-\x1f\x7f]+")
_SPACES: Final = re.compile(r"\s+")


class QueryOperation(StrEnum):
    """``query`` returns live records; ``queryAll`` also returns deleted and archived records
    (those in the Recycle Bin and archived activities)."""

    QUERY = "query"
    QUERY_ALL = "queryAll"


class QueryJobState(StrEnum):
    UPLOAD_COMPLETE = "UploadComplete"
    IN_PROGRESS = "InProgress"
    JOB_COMPLETE = "JobComplete"
    FAILED = "Failed"
    ABORTED = "Aborted"

    @property
    def finished(self) -> bool:
        return self in (QueryJobState.JOB_COMPLETE, QueryJobState.FAILED, QueryJobState.ABORTED)


class QueryRequest(_Contract):
    soql: Annotated[str, Field(min_length=1, max_length=MAX_SOQL_CHARS)]
    operation: QueryOperation = QueryOperation.QUERY
    #: ``maxRecords`` per result page; none lets Salesforce choose.
    page_size: Annotated[int | None, Field(ge=1, le=MAX_PAGE_SIZE)] = None

    @field_validator("soql")
    @classmethod
    def _select_only(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
            raise ValueError("control characters are not allowed")
        words = value.split(maxsplit=1)
        if not words or words[0].upper() != "SELECT":
            raise ValueError("a query starts with SELECT")
        return value


def _count(data: Mapping[str, object], key: str) -> int | None:
    value = data.get(key)
    # A bool is an int in Python; Salesforce never sends one for a count or a time.
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _word(data: Mapping[str, object], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) and re.match(_JOB_WORD, value) else None


def _message(data: Mapping[str, object]) -> str | None:
    value = data.get("errorMessage")
    if not isinstance(value, str):
        return None
    text = _SPACES.sub(" ", _CONTROL.sub(" ", value)).strip()
    return text[:MAX_JOB_MESSAGE_CHARS] or None


class JobDiagnostics(_Contract):
    """Why a Bulk job failed or ran slowly, as Salesforce reports it (INT-124). A field
    Salesforce leaves out (an older API version, or a query job, which has no API or Apex
    time) stays None, never 0. Times are milliseconds.

    ``error_message`` can quote a field value, so it is left out of the repr, shown only to
    the person, and kept only as a restricted file in the workspace: never in the workspace
    state, the log or the offline CLI's output."""

    error_message: Annotated[str, Field(min_length=1, max_length=MAX_JOB_MESSAGE_CHARS)] | None = (
        Field(default=None, repr=False)
    )
    retries: Count | None = None
    total_processing_ms: Count | None = None
    api_active_processing_ms: Count | None = None
    apex_processing_ms: Count | None = None
    job_type: Annotated[str, Field(pattern=_JOB_WORD)] | None = None
    concurrency_mode: Annotated[str, Field(pattern=_JOB_WORD)] | None = None

    @classmethod
    def from_job_info(cls, data: Mapping[str, object]) -> JobDiagnostics:
        """Read the fields from a job info answer; a value of the wrong kind is read as not
        said rather than refusing the whole answer."""
        return cls(
            error_message=_message(data),
            retries=_count(data, "retries"),
            total_processing_ms=_count(data, "totalProcessingTime"),
            api_active_processing_ms=_count(data, "apiActiveProcessingTime"),
            apex_processing_ms=_count(data, "apexProcessingTime"),
            job_type=_word(data, "jobType"),
            concurrency_mode=_word(data, "concurrencyMode"),
        )


class QueryJob(_Contract):
    id: Annotated[str, Field(pattern=JOB_ID_PATTERN)]
    state: QueryJobState
    records_processed: Count = 0
    #: Whether Salesforce splits the job into chunks (``isPkChunkingSupported``), when it
    #: says (INT-123).
    pk_chunking: bool | None = None
    #: Salesforce's message, retries and processing time (INT-124).
    diagnostics: JobDiagnostics = JobDiagnostics()


class ResultPage(_Contract):
    """One page of CSV results; ``locator`` is none on the last page."""

    body: bytes
    locator: Annotated[str | None, Field(pattern=LOCATOR_PATTERN)] = None
    records: Count = 0


class QueryPolicy(_Contract):
    first_poll_seconds: Annotated[float, Field(gt=0, le=60)] = 1
    max_poll_seconds: Annotated[float, Field(gt=0, le=300)] = 30
    timeout_seconds: Annotated[float, Field(gt=0, le=24 * 3600)] = 3600
    max_pages: Annotated[int, Field(ge=1)] = 10_000
    max_page_bytes: Annotated[int, Field(ge=1)] = 256 * 1024 * 1024

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.first_poll_seconds > self.max_poll_seconds:
            raise ValueError("the first poll cannot wait longer than the longest poll")
        return self


def poll_delays(policy: QueryPolicy) -> Iterator[float]:
    """Waits between status reads: doubling from the first poll up to the longest."""
    delay = policy.first_poll_seconds
    while True:
        yield delay
        delay = min(delay * 2, policy.max_poll_seconds)


class BulkQuerySource(Protocol):
    def create(self, request: QueryRequest) -> QueryJob: ...
    def status(self, job_id: str) -> QueryJob: ...
    def page(self, job_id: str, locator: str | None, max_records: int | None) -> ResultPage: ...
    def abort(self, job_id: str) -> None: ...
    def delete(self, job_id: str) -> None: ...


class QueryInputError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_input_invalid"


class QueryRefusedError(DataLoaderError):
    """Salesforce refused the request; ``error_code`` is its code, such as MALFORMED_QUERY."""

    code: ClassVar[str] = "bulk_query_refused"

    def __init__(self, status: int, error_code: str | None) -> None:
        detail = f" (error code {error_code})" if error_code else ""
        super().__init__(f"Salesforce refused the query request with HTTP {status}{detail}.")
        self.status = status
        self.error_code = error_code


class QueryAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_access_denied"


class QueryFetchError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_fetch_failed"


class QueryJobFailedError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_failed"


class QueryJobAbortedError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_aborted"


class QueryTimeoutError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_timeout"


class QueryResponseInvalidError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_response_invalid"


class QueryIncompleteError(DataLoaderError):
    code: ClassVar[str] = "bulk_query_incomplete"


def chunking_hint(*, ordered: bool, limited: bool, expected_rows: int | None) -> str | None:
    """The tip shown before a large job whose ORDER BY or LIMIT keeps Salesforce from
    splitting it into chunks (board 26), or none. A row count below ``LARGE_JOB_ROWS``
    needs no tip; an unknown count gets it."""
    clauses = [name for name, used in (("ORDER BY", ordered), ("LIMIT", limited)) if used]
    if not clauses:
        return None
    if expected_rows is not None and expected_rows < LARGE_JOB_ROWS:
        return None
    named = " and ".join(clauses)
    verb = "stops" if len(clauses) == 1 else "stop"
    return (
        f"{named} {verb} Salesforce from splitting a large job into chunks, so this job may "
        "run slower. The table can be sorted after it arrives."
    )


__all__ = [
    "JOB_ID_PATTERN",
    "LARGE_JOB_ROWS",
    "LOCATOR_PATTERN",
    "MAX_JOB_MESSAGE_CHARS",
    "MAX_PAGE_SIZE",
    "MAX_SOQL_CHARS",
    "QUERY_PAGE_BYTES",
    "BulkQuerySource",
    "JobDiagnostics",
    "QueryAccessDeniedError",
    "QueryFetchError",
    "QueryIncompleteError",
    "QueryInputError",
    "QueryJob",
    "QueryJobAbortedError",
    "QueryJobFailedError",
    "QueryJobState",
    "QueryOperation",
    "QueryPolicy",
    "QueryRefusedError",
    "QueryRequest",
    "QueryResponseInvalidError",
    "QueryTimeoutError",
    "ResultPage",
    "chunking_hint",
    "poll_delays",
]
