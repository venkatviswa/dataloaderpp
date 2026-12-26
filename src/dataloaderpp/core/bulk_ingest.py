"""Bulk API 2.0 ingest jobs (INT-038, §9.3, LDS-01, LDS-05, LDS-08): contracts, upload
checks, record counting, the polling policy and the port.

One ingest job writes one CSV to one object: create the job (it comes back Open), upload
the CSV, mark the upload complete, wait while Salesforce processes it, then download the
success, failure and unprocessed files. Nothing is processed before the upload is marked
complete. The connector implements ``BulkIngestSink``; ``BulkIngestRun`` in the
application drives a job through the journal (INT-036). Error texts are written here and
never quote a record value or a Salesforce message.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, ClassVar, Final, Protocol, Self

from pydantic import Field, ValidationError, field_validator, model_validator

from dataloaderpp.core.bulk_query import JOB_ID_PATTERN, JobDiagnostics
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import ResultKind
from dataloaderpp.core.load_settings import (
    BULK_ASSIGNMENT_OBJECTS,
    DELIMITER_CHARS,
    MAX_BULK_BYTES,
    ColumnDelimiter,
    LineEnding,
)
from dataloaderpp.core.models import Count, Operation, _Contract
from dataloaderpp.core.schema import ApiName

#: The largest CSV one job takes (LDS-05). A plan that needs more is refused here.
MAX_UPLOAD_BYTES: Final = MAX_BULK_BYTES
#: The largest result file the app keeps from one download.
MAX_RESULT_BYTES: Final = 512 * 1024 * 1024
ASSIGNMENT_RULE_PATTERN: Final = r"^01Q[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?$"
INGEST_OPERATIONS: Final = frozenset({Operation.INSERT, Operation.UPDATE, Operation.UPSERT})
#: The job properties this app sends; any other key is refused.
PROPERTY_KEYS: Final = frozenset(
    {
        "object",
        "operation",
        "contentType",
        "columnDelimiter",
        "lineEnding",
        "externalIdFieldName",
        "assignmentRuleId",
    }
)
CONTENT_TYPE: Final = "CSV"

Row = Annotated[int, Field(ge=1)]
#: A quoted CSV value, with doubled quotes inside it.
_QUOTED: Final = re.compile(rb'"[^"]*(?:""[^"]*)*"')


class IngestError(DataLoaderError):
    """Base for the Bulk ingest errors below."""

    code: ClassVar[str] = "bulk_ingest_error"


class IngestInputError(IngestError):
    """Refused before anything was sent."""

    code: ClassVar[str] = "bulk_ingest_input_invalid"


class IngestRefusedError(IngestError):
    """Salesforce refused one step of the job; ``error_code`` is its code, if it sent one."""

    code: ClassVar[str] = "bulk_ingest_refused"

    def __init__(self, status: int, error_code: str | None) -> None:
        detail = f" (error code {error_code})" if error_code else ""
        super().__init__(f"Salesforce refused the Bulk ingest request with HTTP {status}{detail}.")
        self.status = status
        self.error_code = error_code


class IngestAccessDeniedError(IngestError):
    code: ClassVar[str] = "bulk_ingest_access_denied"

    def __init__(self, status: int) -> None:
        super().__init__("Salesforce refused the Bulk ingest request for the signed-in user.")
        self.status = status


class IngestNoAnswerError(IngestError):
    """No usable answer came back. What that means depends on the step."""

    code: ClassVar[str] = "bulk_ingest_no_answer"

    def __init__(self, message: str = "No usable answer came back from Salesforce.") -> None:
        super().__init__(message)


class IngestResultTooLargeError(IngestError):
    code: ClassVar[str] = "bulk_ingest_result_too_large"

    def __init__(self) -> None:
        super().__init__("A Bulk result file is larger than the app keeps from one download.")


class IngestStillRunningError(IngestError):
    """The wait ran out with the job still running in Salesforce; resume it later."""

    code: ClassVar[str] = "bulk_ingest_still_running"

    def __init__(self) -> None:
        super().__init__(
            "The Bulk job is still running in Salesforce. It was left running; resume it later."
        )


class IngestJobState(StrEnum):
    OPEN = "Open"
    UPLOAD_COMPLETE = "UploadComplete"
    IN_PROGRESS = "InProgress"
    JOB_COMPLETE = "JobComplete"
    FAILED = "Failed"
    ABORTED = "Aborted"

    @property
    def finished(self) -> bool:
        return self in (IngestJobState.JOB_COMPLETE, IngestJobState.FAILED, IngestJobState.ABORTED)


class IngestJob(_Contract):
    """A Salesforce ingest job as create, close, abort and status return it."""

    id: Annotated[str, Field(pattern=JOB_ID_PATTERN)]
    state: IngestJobState
    processed: Count = 0
    failed: Count = 0
    #: Salesforce's message, retries, times, job type and concurrency mode (INT-124).
    diagnostics: JobDiagnostics = JobDiagnostics()

    @model_validator(mode="after")
    def _counts(self) -> Self:
        if self.failed > self.processed:
            raise ValueError("more records failed than were processed")
        return self


class IngestTarget(_Contract):
    """What the job writes to, and how its CSV is laid out."""

    object: ApiName
    operation: Operation
    external_id_field: ApiName | None = None
    column_delimiter: ColumnDelimiter = ColumnDelimiter.COMMA
    line_ending: LineEnding = LineEnding.LF
    assignment_rule_id: Annotated[str, Field(pattern=ASSIGNMENT_RULE_PATTERN)] | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.operation not in INGEST_OPERATIONS:
            raise ValueError("only insert, update and upsert are Bulk ingest writes here")
        if (self.operation is Operation.UPSERT) != (self.external_id_field is not None):
            raise ValueError("upsert needs external_id_field, and only upsert has one")
        if (
            self.assignment_rule_id is not None
            and self.object.lower() not in BULK_ASSIGNMENT_OBJECTS
        ):
            raise ValueError("an assignment rule applies to Case and Lead only")
        return self

    @classmethod
    def from_properties(cls, properties: Mapping[str, str]) -> IngestTarget:
        """The target for job properties such as ``bulk_job_properties`` builds (INT-034)."""
        if set(properties) - PROPERTY_KEYS or "object" not in properties:
            raise IngestInputError("The Bulk job properties hold a key this app does not send.")
        if properties.get("contentType", CONTENT_TYPE) != CONTENT_TYPE:
            raise IngestInputError("A Bulk ingest job here takes CSV only.")
        fields: dict[str, object] = {
            "object": properties["object"],
            "operation": properties.get("operation"),
            "external_id_field": properties.get("externalIdFieldName"),
            "assignment_rule_id": properties.get("assignmentRuleId"),
        }
        if "columnDelimiter" in properties:
            fields["column_delimiter"] = properties["columnDelimiter"]
        if "lineEnding" in properties:
            fields["line_ending"] = properties["lineEnding"]
        try:
            return cls.model_validate(fields)
        except ValidationError:
            raise IngestInputError(
                "The Bulk job properties are not a job this app sends."
            ) from None

    def properties(self) -> dict[str, str]:
        """The job definition sent to create the job [S20]."""
        props = {
            "object": self.object,
            "operation": self.operation.value,
            "contentType": CONTENT_TYPE,
            "columnDelimiter": self.column_delimiter.value,
            "lineEnding": self.line_ending.value,
        }
        if self.external_id_field is not None:
            props["externalIdFieldName"] = self.external_id_field
        if self.assignment_rule_id is not None:
            props["assignmentRuleId"] = self.assignment_rule_id
        return props


class IngestUpload(_Contract):
    """The input row numbers and the CSV that holds one record for each, in that order."""

    lineage: Annotated[tuple[Row, ...], Field(min_length=1)]
    data: Annotated[bytes, Field(min_length=1)]

    @field_validator("lineage")
    @classmethod
    def _unique(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if len(value) != len(set(value)):
            raise ValueError("a row is in the upload twice")
        return value


def join_uploads(uploads: Sequence[IngestUpload]) -> IngestUpload:
    """The parts of one load (INT-119) as one upload: the first part whole, then every
    later part without its header line, so the rows read as one CSV in part order. Every
    part starts with the same header; the joined upload is only read, never sent."""
    if not uploads:
        raise IngestInputError("There are no parts to join.")
    first = uploads[0]
    header = first.data.split(b"\n", 1)[0] + b"\n"
    rest: list[bytes] = []
    for upload in uploads[1:]:
        if not upload.data.startswith(header):
            raise IngestInputError("The parts do not share one header.")
        rest.append(upload.data[len(header) :])
    lineage = tuple(row for upload in uploads for row in upload.lineage)
    return IngestUpload(lineage=lineage, data=first.data + b"".join(rest))


class IngestPolicy(_Contract):
    first_poll_seconds: Annotated[float, Field(gt=0, le=60)] = 2
    max_poll_seconds: Annotated[float, Field(gt=0, le=300)] = 30
    timeout_seconds: Annotated[float, Field(gt=0, le=24 * 3600)] = 3600

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.first_poll_seconds > self.max_poll_seconds:
            raise ValueError("the first poll cannot wait longer than the longest poll")
        return self


def ingest_delays(policy: IngestPolicy) -> Iterator[float]:
    """Waits between status reads: doubling from the first poll up to the longest."""
    delay = policy.first_poll_seconds
    while True:
        yield delay
        delay = min(delay * 2, policy.max_poll_seconds)


def _rows(text: str, target: IngestTarget) -> list[list[str]]:
    """The CSV's non-empty rows, header first. Raises ``csv.Error`` when it is not CSV."""
    reader = csv.reader(
        io.StringIO(text, newline=""),
        delimiter=DELIMITER_CHARS[target.column_delimiter],
        strict=True,
    )
    return [row for row in reader if row]


def _line_ending_fits(data: bytes, target: IngestTarget) -> bool:
    """Every line break outside a quoted value is the job's line ending."""
    bare = _QUOTED.sub(b'""', data)
    if target.line_ending is LineEnding.CRLF:
        return bare.count(b"\n") == bare.count(b"\r\n")
    return b"\r" not in bare


def _check_header(target: IngestTarget, header: list[str]) -> None:
    names = {name.strip().lower() for name in header}
    if target.operation is Operation.INSERT and "id" in names:
        raise IngestInputError("An insert upload carries a record ID column.")
    if target.operation is Operation.UPDATE and "id" not in names:
        raise IngestInputError("An update upload has no Id column.")
    key = target.external_id_field
    if target.operation is Operation.UPSERT and key is not None and key.lower() not in names:
        raise IngestInputError("An upsert upload has no external ID column.")


def check_upload(target: IngestTarget, upload: IngestUpload) -> None:
    """Refuse an upload that one job cannot take or that does not fit its target."""
    if len(upload.data) > MAX_UPLOAD_BYTES:
        raise IngestInputError(
            "The upload is larger than one Bulk job takes; the plan splits it into parts "
            "that each fit."
        )
    try:
        text = upload.data.decode("utf-8")
    except UnicodeDecodeError:
        raise IngestInputError("The upload is not UTF-8.") from None
    if not _line_ending_fits(upload.data, target):
        raise IngestInputError("The upload's line ending is not the one the job states.")
    try:
        rows = _rows(text, target)
    except csv.Error:
        raise IngestInputError("The upload is not well-formed CSV.") from None
    if not rows or len(rows) - 1 != len(upload.lineage):
        raise IngestInputError("The upload does not hold one record per row.")
    _check_header(target, rows[0])


def count_records(content: bytes, target: IngestTarget) -> int:
    """How many records a result file holds, not counting its header.

    Raises ``IngestNoAnswerError`` when the file cannot be read as CSV.
    """
    try:
        rows = _rows(content.decode("utf-8"), target)
    except UnicodeDecodeError, csv.Error:
        raise IngestNoAnswerError("A Bulk result file could not be read as CSV.") from None
    return max(len(rows) - 1, 0)


def count_record_lines(lines: Iterable[str], target: IngestTarget) -> int:
    """``count_records`` over a result file read line by line (INT-122), so a large file is
    never held whole. Open the file with ``newline=""`` so quoted line breaks stay inside
    their value.

    Raises ``IngestNoAnswerError`` when the file cannot be read as CSV.
    """
    reader = csv.reader(lines, delimiter=DELIMITER_CHARS[target.column_delimiter], strict=True)
    rows = 0
    try:
        for row in reader:
            if row:
                rows += 1
    except UnicodeDecodeError, csv.Error:
        raise IngestNoAnswerError("A Bulk result file could not be read as CSV.") from None
    return max(rows - 1, 0)


class BulkIngestSink(Protocol):
    """One Salesforce ingest job's steps. Each raises one of the errors above."""

    def create(self, target: IngestTarget) -> IngestJob: ...
    def upload(self, job_id: str, data: bytes) -> None: ...
    def close(self, job_id: str) -> IngestJob: ...
    def abort(self, job_id: str) -> IngestJob: ...
    def status(self, job_id: str) -> IngestJob: ...
    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None: ...
    def delete(self, job_id: str) -> None: ...


__all__ = [
    "ASSIGNMENT_RULE_PATTERN",
    "MAX_RESULT_BYTES",
    "MAX_UPLOAD_BYTES",
    "BulkIngestSink",
    "IngestAccessDeniedError",
    "IngestError",
    "IngestInputError",
    "IngestJob",
    "IngestJobState",
    "IngestNoAnswerError",
    "IngestPolicy",
    "IngestRefusedError",
    "IngestResultTooLargeError",
    "IngestStillRunningError",
    "IngestTarget",
    "IngestUpload",
    "JobDiagnostics",
    "check_upload",
    "count_record_lines",
    "count_records",
    "ingest_delays",
    "join_uploads",
]
