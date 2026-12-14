"""REST sObject Collections writes (INT-037, §9.3, LDS-05): contracts, results and the port.

One Collections request carries 1 to 200 records of one object and states ``allOrNone``.
Salesforce answers with one entry per record, in request order. The connector implements
``CollectionsSink``; ``CollectionsRun`` in the application drives a job through the journal
(INT-036) and keeps the answers as result files. Error texts are written here and never
quote a record value or a Salesforce message: a message can repeat a field's value, so it is
kept only in the result files, which are restricted workspace artifacts.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Protocol, Self

from pydantic import Field, field_validator, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.load_settings import (
    MAX_COLLECTIONS_BATCH,
    LoadSettings,
    collections_headers,
)
from dataloaderpp.core.models import Operation, _Contract
from dataloaderpp.core.schema import ApiName

RECORD_ID_PATTERN: Final = r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$"
ERROR_CODE_PATTERN: Final = r"^[A-Z][A-Z0-9_]{0,79}$"
ROLLED_BACK_CODE: Final = "ALL_OR_NONE_OPERATION_ROLLED_BACK"
MAX_MESSAGE_CHARS: Final = 2000
MAX_FIELD_CHARS: Final = 255
MAX_ERRORS: Final = 50
#: The only headers a Collections request may carry besides the content type (LDS-02).
ALLOWED_HEADERS: Final = frozenset({"Sforce-Auto-Assign", "Sforce-Duplicate-Rule-Header"})
RESULT_COLUMNS: Final = (
    "row",
    "status",
    "record_id",
    "created",
    "error_codes",
    "error_fields",
    "error_messages",
)
UNPROCESSED: Final = "unprocessed"

RecordId = Annotated[str, Field(pattern=RECORD_ID_PATTERN)]
Row = Annotated[int, Field(ge=1)]


def clean_text(value: str, limit: int) -> str:
    """``value`` with control characters made spaces and cut to ``limit`` characters."""
    return "".join(" " if ord(char) < 32 or ord(char) == 127 else char for char in value)[:limit]


class CollectionsTarget(_Contract):
    """What every request of one run writes to, and how."""

    object: ApiName
    operation: Operation
    external_id_field: ApiName | None = None
    all_or_none: bool
    headers: tuple[tuple[str, str], ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.operation is Operation.DELETE:
            raise ValueError("delete is not a Collections write in this release")
        if (self.operation is Operation.UPSERT) != (self.external_id_field is not None):
            raise ValueError("upsert needs external_id_field, and only upsert has one")
        names = [name for name, _ in self.headers]
        if len(names) != len(set(names)):
            raise ValueError("a header is given twice")
        for name, value in self.headers:
            if name not in ALLOWED_HEADERS:
                raise ValueError("only the assignment and duplicate rule headers are allowed")
            if any(ord(char) < 32 or ord(char) == 127 for char in value):
                raise ValueError("control characters are not allowed in a header value")
        return self

    @classmethod
    def from_settings(
        cls,
        object_name: str,
        operation: Operation,
        external_id_field: str | None,
        settings: LoadSettings,
    ) -> CollectionsTarget:
        """The target for a plan's object and operation under its load settings."""
        return cls(
            object=object_name,
            operation=operation,
            external_id_field=external_id_field,
            all_or_none=settings.all_or_none,
            headers=collections_headers(settings),
        )


class CollectionsRequest(_Contract):
    """One request: the input row numbers and the JSON body, in the same record order."""

    lineage: Annotated[tuple[Row, ...], Field(min_length=1, max_length=MAX_COLLECTIONS_BATCH)]
    body: Annotated[bytes, Field(min_length=1)]

    @field_validator("lineage")
    @classmethod
    def _unique(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if len(value) != len(set(value)):
            raise ValueError("a row is in the request twice")
        return value


class RecordStatus(StrEnum):
    COMMITTED = "committed"
    FAILED = "failed"
    #: Not saved because another record in its all-or-none request failed.
    ROLLED_BACK = "rolled_back"


class RecordError(_Contract):
    status_code: Annotated[str, Field(pattern=ERROR_CODE_PATTERN)]
    fields: tuple[Annotated[str, Field(max_length=MAX_FIELD_CHARS)], ...] = ()
    message: Annotated[str, Field(max_length=MAX_MESSAGE_CHARS)] = ""


class RecordOutcome(_Contract):
    row: Row
    status: RecordStatus
    record_id: RecordId | None = None
    created: bool | None = None
    errors: Annotated[tuple[RecordError, ...], Field(max_length=MAX_ERRORS)] = ()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.status is RecordStatus.COMMITTED:
            if self.errors:
                raise ValueError("a committed record has no errors")
            if self.record_id is None:
                raise ValueError("a committed record has its ID")
        elif not self.errors:
            raise ValueError("a record that was not saved says why")
        return self


class BatchOutcome(_Contract):
    """One outcome per record of a request, in request order."""

    outcomes: Annotated[
        tuple[RecordOutcome, ...], Field(min_length=1, max_length=MAX_COLLECTIONS_BATCH)
    ]

    def count(self, status: RecordStatus) -> int:
        return sum(1 for outcome in self.outcomes if outcome.status is status)


def _writer(buffer: io.StringIO) -> csv.DictWriter[str]:
    writer = csv.DictWriter(buffer, fieldnames=RESULT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    return writer


def result_csv(outcomes: Iterable[RecordOutcome]) -> bytes:
    """A result file for answered records. Several errors are joined with ``;`` and their
    fields with ``,``; messages are joined with `` | ``."""
    buffer = io.StringIO()
    writer = _writer(buffer)
    for outcome in outcomes:
        writer.writerow(
            {
                "row": outcome.row,
                "status": outcome.status.value,
                "record_id": outcome.record_id or "",
                "created": "" if outcome.created is None else str(outcome.created).lower(),
                "error_codes": ";".join(error.status_code for error in outcome.errors),
                "error_fields": ";".join(",".join(error.fields) for error in outcome.errors),
                "error_messages": " | ".join(error.message for error in outcome.errors),
            }
        )
    return buffer.getvalue().encode("utf-8")


def unprocessed_csv(rows: Iterable[int]) -> bytes:
    """A result file for rows that were never sent."""
    buffer = io.StringIO()
    writer = _writer(buffer)
    for row in rows:
        writer.writerow({"row": row, "status": UNPROCESSED})
    return buffer.getvalue().encode("utf-8")


class CollectionsSink(Protocol):
    """Sends one request and returns one outcome per record, or raises one of the errors
    below. ``CollectionsOutcomeUnknownError`` means Salesforce may have saved the records."""

    def send(self, target: CollectionsTarget, request: CollectionsRequest) -> BatchOutcome: ...


class CollectionsInputError(DataLoaderError):
    """Refused before anything was sent."""

    code: ClassVar[str] = "collections_input_invalid"


class CollectionsRefusedError(DataLoaderError):
    """Salesforce refused the whole request, so none of its records were saved."""

    code: ClassVar[str] = "collections_refused"

    def __init__(self, status: int, error_code: str | None) -> None:
        detail = f" (error code {error_code})" if error_code else ""
        super().__init__(f"Salesforce refused the write request with HTTP {status}{detail}.")
        self.status = status
        self.error_code = error_code


class CollectionsAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "collections_access_denied"

    def __init__(self, status: int) -> None:
        super().__init__("Salesforce refused the write request for the signed-in user.")
        self.status = status


class CollectionsOutcomeUnknownError(DataLoaderError):
    """No usable answer came back: the records may or may not have been saved."""

    code: ClassVar[str] = "collections_outcome_unknown"


__all__ = [
    "ALLOWED_HEADERS",
    "ERROR_CODE_PATTERN",
    "RECORD_ID_PATTERN",
    "RESULT_COLUMNS",
    "ROLLED_BACK_CODE",
    "BatchOutcome",
    "CollectionsAccessDeniedError",
    "CollectionsInputError",
    "CollectionsOutcomeUnknownError",
    "CollectionsRefusedError",
    "CollectionsRequest",
    "CollectionsSink",
    "CollectionsTarget",
    "RecordError",
    "RecordOutcome",
    "RecordStatus",
    "clean_text",
    "result_csv",
    "unprocessed_csv",
]
