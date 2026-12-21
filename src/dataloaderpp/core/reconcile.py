"""Reconciliation, the error workbench and retry selection (INT-040, §11.3, AC-12, T-09).

After a load each planned input row gets one outcome: committed (with its record ID),
failed (with its error codes and fields), rolled back, unprocessed (never sent) or unknown.
The outcome is computed from the job's stored result files; it is not stored, so the files
stay the source of truth.

Collections result files are the app's own (INT-037) and carry the input row number. Bulk
result files are Salesforce's (INT-038) and carry no row number and no promised order, so
each result row is matched to an input row by a key the operation supports: the record ID's
first 15 characters for update, the external ID value (without case) for upsert, and every
uploaded value of the row for insert. Input rows that share a key, or whose key is blank,
are ambiguous: they are unknown and never retried. An input row that no result row answers
is unknown, and one answered twice is unknown and ambiguous. A result row that answers no
input row is counted, never assigned.

Results here carry row numbers, record IDs, error codes and API field names only. A
Salesforce error message can repeat a field's value, so it is never kept: a field name is
taken from ``sf__Error`` only when it looks like an API name. Error texts quote no value.

Saving results as files (INT-130) needs two things a reconciliation leaves out: whether
Salesforce created the record and the text of each error. A caller that asks for them
passes a ``ResultDetail``; it is a plain mapping held in memory for that one save, never a
contract, never logged and never stored.
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from dataclasses import field as _field
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, ClassVar, Final, Protocol, Self

from pydantic import Field, model_validator

from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.collections import (
    ERROR_CODE_PATTERN,
    RECORD_ID_PATTERN,
    RESULT_COLUMNS,
    UNPROCESSED,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.load_settings import DELIMITER_CHARS
from dataloaderpp.core.models import Count, Operation, _Contract
from dataloaderpp.core.schema import NAME_PATTERN, ApiName

#: How many row numbers an error group lists.
MAX_FIRST_ROWS: Final = 10
#: The step version of a retry table.
RETRY_STEP: Final = "retry/1"
#: How many characters of a record ID identify the record.
ID_KEY_CHARS: Final = 15

Row = Annotated[int, Field(ge=1)]
ErrorCode = Annotated[str, Field(pattern=ERROR_CODE_PATTERN)]

_CODE: Final = re.compile(ERROR_CODE_PATTERN)
_NAME: Final = re.compile(NAME_PATTERN)
_RECORD_ID: Final = re.compile(RECORD_ID_PATTERN)
_SF_ID: Final = "sf__id"
_SF_CREATED: Final = "sf__created"
_SF_ERROR: Final = "sf__error"
_OWN_HEADER: Final = ",".join(RESULT_COLUMNS).encode("ascii")


# Errors. Messages hold no value, column name or Salesforce message.


class ReconcileInputError(DataLoaderError):
    code: ClassVar[str] = "reconcile_input_invalid"


class ReconcileFileError(DataLoaderError):
    code: ClassVar[str] = "reconcile_file_unreadable"

    def __init__(self, message: str = "A job result file could not be read.") -> None:
        super().__init__(message)


class ReconcileTableError(DataLoaderError):
    code: ClassVar[str] = "reconcile_table_invalid"

    def __init__(self) -> None:
        super().__init__(
            "The plan's table has no usable input row numbers: one is missing or repeated."
        )


class ReconcileNotEndedError(DataLoaderError):
    code: ClassVar[str] = "reconcile_job_not_ended"

    def __init__(self) -> None:
        super().__init__(
            "Only a job that has ended (Succeeded, Partial, Failed or Unknown) can be reconciled."
        )


class ReconcileUploadChangedError(DataLoaderError):
    """A Bulk job's upload rebuilt now is not the one the job bound before it was sent
    (INT-071), so Salesforce's result files can't be matched to its rows."""

    code: ClassVar[str] = "reconcile_upload_changed"

    def __init__(self) -> None:
        super().__init__(
            "The upload rebuilt now isn't the one this job sent: the schema saved on this "
            "computer, the mapping or the settings have changed since. Its results can't be "
            "matched to rows, so there are no error groups or retry table for it."
        )


class ReconcileNothingToRetryError(DataLoaderError):
    code: ClassVar[str] = "reconcile_nothing_to_retry"

    def __init__(self) -> None:
        super().__init__("No row of this job is certainly unsaved, so there is nothing to retry.")


# Contracts


class RowOutcome(StrEnum):
    COMMITTED = "committed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    UNPROCESSED = "unprocessed"
    UNKNOWN = "unknown"


class RowError(_Contract):
    """One error on a row: its code and the API names of the fields it names."""

    code: ErrorCode
    fields: tuple[ApiName, ...] = ()


class RowResult(_Contract):
    row: Row
    outcome: RowOutcome
    record_id: Annotated[str, Field(pattern=RECORD_ID_PATTERN)] | None = None
    errors: tuple[RowError, ...] = ()
    ambiguous: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.outcome is RowOutcome.COMMITTED and self.record_id is None:
            raise ValueError("a committed row has its record ID")
        if self.errors and self.outcome not in (RowOutcome.FAILED, RowOutcome.ROLLED_BACK):
            raise ValueError("only a failed or rolled-back row has errors")
        if self.ambiguous and self.outcome is not RowOutcome.UNKNOWN:
            raise ValueError("only an unknown row can be ambiguous")
        return self

    @property
    def codes(self) -> frozenset[str]:
        return frozenset(error.code for error in self.errors)


class Reconciliation(_Contract):
    """One result per planned row, in row order, and the number of result rows that
    answered no planned row."""

    rows: Annotated[tuple[RowResult, ...], Field(min_length=1)]
    unmatched: Count = 0

    @model_validator(mode="after")
    def _once(self) -> Self:
        numbers = [result.row for result in self.rows]
        if len(numbers) != len(set(numbers)):
            raise ValueError("a row has more than one result")
        return self

    def count(self, outcome: RowOutcome) -> int:
        return sum(1 for result in self.rows if result.outcome is outcome)

    @property
    def ambiguous(self) -> int:
        return sum(1 for result in self.rows if result.ambiguous)


class ErrorGroup(_Contract):
    """Rows that failed with one code on one field (``None``: the error named no field,
    or the row had no code at all)."""

    field: str | None
    code: str | None
    rows: Annotated[int, Field(ge=1)]
    first_rows: Annotated[tuple[Row, ...], Field(min_length=1, max_length=MAX_FIRST_ROWS)]


class HoldReason(StrEnum):
    COMMITTED = "committed"
    UNKNOWN = "unknown"
    AMBIGUOUS = "ambiguous"
    OTHER_CODE = "other_code"


class RetrySelection(_Contract):
    """The rows that are safe to send again and the rows held back, with why."""

    rows: tuple[Row, ...]
    held: tuple[tuple[Row, HoldReason], ...]


@dataclass(slots=True)
class ResultDetail:
    """What a save of results (INT-130) needs beyond the outcome, by input row: whether
    Salesforce created the record, and the text of each error. The texts can quote record
    values, so this stays in memory for one save and is never logged or stored."""

    created: dict[int, bool] = _field(default_factory=dict)
    messages: dict[int, tuple[str, ...]] = _field(default_factory=dict)

    def __repr__(self) -> str:
        return f"ResultDetail(created={len(self.created)}, messages={len(self.messages)})"


class RetryStore(Protocol):
    """The workspace's lock and its scratch folder."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...


# Reading result files


def _records(content: bytes, delimiter: str) -> list[list[str]]:
    """The file's non-empty rows, header first."""
    try:
        text = content.decode("utf-8")
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        return [row for row in reader if row]
    except UnicodeDecodeError, csv.Error:
        raise ReconcileFileError from None


def _own_rows(content: bytes) -> list[dict[str, str]]:
    """Rows of one of the app's own result files (INT-037)."""
    records = _records(content, ",")
    if not records or tuple(records[0]) != RESULT_COLUMNS:
        raise ReconcileFileError("A job result file does not have the app's own columns.")
    if any(len(record) != len(RESULT_COLUMNS) for record in records[1:]):
        raise ReconcileFileError("A job result file has a row with the wrong number of values.")
    return [dict(zip(RESULT_COLUMNS, record, strict=True)) for record in records[1:]]


def _row_number(text: str) -> int:
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise ReconcileFileError("A job result file has a row number that is not a number.")
    return int(text)


def _own_errors(codes: str, fields: str) -> tuple[RowError, ...]:
    code_list = [code for code in codes.split(";") if code] if codes else []
    field_list = fields.split(";") if fields else []
    errors: list[RowError] = []
    for index, code in enumerate(code_list):
        if not _CODE.match(code):
            raise ReconcileFileError("A job result file has an error code that is not a code.")
        names = field_list[index].split(",") if index < len(field_list) else []
        errors.append(RowError(code=code, fields=_names(names)))
    return tuple(errors)


def _names(candidates: Iterable[str]) -> tuple[str, ...]:
    """The candidates that are API names, in order, once each."""
    kept: list[str] = []
    for name in (candidate.strip() for candidate in candidates):
        if _NAME.match(name) and name not in kept:
            kept.append(name)
    return tuple(kept)


_OWN_STATUS: Final = {
    "committed": RowOutcome.COMMITTED,
    "failed": RowOutcome.FAILED,
    "rolled_back": RowOutcome.ROLLED_BACK,
    UNPROCESSED: RowOutcome.UNPROCESSED,
}


def _own_result(values: Mapping[str, str]) -> RowResult:
    outcome = _OWN_STATUS.get(values["status"])
    if outcome is None:
        raise ReconcileFileError("A job result file has a status this app does not write.")
    record_id = values["record_id"] or None
    if record_id is not None and not _RECORD_ID.match(record_id):
        raise ReconcileFileError("A job result file has a record ID that is not an ID.")
    if outcome is RowOutcome.COMMITTED and record_id is None:
        raise ReconcileFileError("A job result file has a saved row without its record ID.")
    errors = (
        _own_errors(values["error_codes"], values["error_fields"])
        if outcome in (RowOutcome.FAILED, RowOutcome.ROLLED_BACK)
        else ()
    )
    return RowResult(
        row=_row_number(values["row"]), outcome=outcome, record_id=record_id, errors=errors
    )


def _flag(text: str) -> bool | None:
    word = text.strip().lower()
    return True if word == "true" else False if word == "false" else None


def sf_error_text(text: str) -> str:
    """The message part of a Bulk ``sf__Error`` value: what follows the code, without the
    trailing field list Salesforce adds (``:Field1,Field2 --``). A value with no code is
    kept whole. It can quote a record value."""
    code, colon, rest = text.strip().partition(":")
    if not colon or not _CODE.match(code):
        return text.strip()
    body = rest.strip()
    if body.endswith("--"):
        body = body[:-2].rstrip()
        head, sep, tail = body.rpartition(":")
        names = [name.strip() for name in tail.split(",")] if tail.strip() else []
        if sep and names and all(_NAME.match(name) for name in names):
            body = head.rstrip()
    return body


def _planned(rows: Sequence[int]) -> tuple[int, ...]:
    planned = tuple(rows)
    if not planned or len(planned) != len(set(planned)) or min(planned) < 1:
        raise ReconcileInputError(
            "The planned rows must be one or more row numbers from 1, each once."
        )
    return planned


def _settle(
    planned: Sequence[int],
    hits: Mapping[int, list[RowResult]],
    ambiguous: Iterable[int],
    unmatched: int,
) -> Reconciliation:
    """One result per planned row from the result rows that answered it."""
    held = set(ambiguous)
    results: list[RowResult] = []
    for row in sorted(planned):
        found = hits.get(row, [])
        if row in held or len(found) > 1:
            results.append(RowResult(row=row, outcome=RowOutcome.UNKNOWN, ambiguous=True))
        elif found:
            results.append(found[0])
        else:
            results.append(RowResult(row=row, outcome=RowOutcome.UNKNOWN))
    return Reconciliation(rows=tuple(results), unmatched=unmatched)


def _add_own(
    content: bytes,
    planned: set[int],
    hits: dict[int, list[RowResult]],
    detail: ResultDetail | None = None,
) -> int:
    """Add the rows of one of the app's own result files to ``hits``; return how many
    answered no planned row. ``detail``, when given, gets each row's created flag and
    error texts."""
    unmatched = 0
    for values in _own_rows(content):
        result = _own_result(values)
        if result.row in planned:
            hits[result.row].append(result)
            if detail is not None:
                _own_detail(detail, result.row, values)
        else:
            unmatched += 1
    return unmatched


def _own_detail(detail: ResultDetail, row: int, values: Mapping[str, str]) -> None:
    created = _flag(values["created"])
    if created is not None:
        detail.created[row] = created
    texts = tuple(text.strip() for text in values["error_messages"].split(" | ") if text.strip())
    if texts:
        detail.messages[row] = texts


def reconcile_collections(
    rows: Sequence[int],
    success: bytes | None,
    failure: bytes | None,
    unprocessed: bytes | None,
    *,
    detail: ResultDetail | None = None,
) -> Reconciliation:
    """Reconcile a Collections job (INT-037) from its own result files. ``None`` stands
    for a file that was not kept because it had no rows."""
    planned = _planned(rows)
    hits: dict[int, list[RowResult]] = defaultdict(list)
    unmatched = sum(
        _add_own(content, set(planned), hits, detail)
        for content in (success, failure, unprocessed)
        if content is not None
    )
    return _settle(planned, hits, (), unmatched)


# Bulk


def parse_sf_error(text: str) -> RowError | None:
    """The code and field names in a Bulk ``sf__Error`` value, or ``None`` when it starts
    with no error code. Salesforce writes ``CODE:message:Field1,Field2 --``; the field part
    is kept only when every name in it is an API name, because the message part can repeat
    a value."""
    code, _, rest = text.strip().partition(":")
    if not _CODE.match(code):
        return None
    body = rest.rstrip()
    if not body.endswith("--") or ":" not in body:
        return RowError(code=code)
    tail = body[:-2].rsplit(":", 1)[1].strip()
    names = [name.strip() for name in tail.split(",")] if tail else []
    if not names or not all(_NAME.match(name) for name in names):
        return RowError(code=code)
    return RowError(code=code, fields=_names(names))


class _Keys:
    """Builds a row's key from its header, for one operation."""

    def __init__(self, target: IngestTarget, header: Sequence[str]) -> None:
        names = [name.strip().lower() for name in header]
        self.operation = target.operation
        self.columns: tuple[str, ...]
        if target.operation is Operation.UPDATE:
            self.columns = ("id",)
        elif target.operation is Operation.UPSERT and target.external_id_field is not None:
            self.columns = (target.external_id_field.lower(),)
        else:
            self.columns = tuple(names)
        if len(set(names)) != len(names) or any(column not in names for column in self.columns):
            raise ReconcileInputError("The upload has no usable key column for its operation.")

    def positions(self, header: Sequence[str]) -> tuple[int, ...]:
        names = [name.strip().lower() for name in header]
        if any(column not in names for column in self.columns):
            raise ReconcileFileError("A Bulk result file lacks a column of the upload.")
        return tuple(names.index(column) for column in self.columns)

    def key(self, record: Sequence[str], positions: Sequence[int]) -> tuple[str, ...] | None:
        """The key, or ``None`` when it is blank."""
        values = tuple(record[position] for position in positions)
        if self.operation is Operation.UPDATE:
            value = values[0].strip()
            return (value[:ID_KEY_CHARS],) if value else None
        if self.operation is Operation.UPSERT:
            value = values[0].strip()
            return (value.casefold(),) if value else None
        return values


def _upload_keys(
    target: IngestTarget, upload: IngestUpload, delimiter: str
) -> tuple[_Keys, dict[tuple[str, ...], list[int]], set[int]]:
    try:
        records = _records(upload.data, delimiter)
    except ReconcileFileError:
        raise ReconcileInputError("The upload is not readable CSV.") from None
    if not records or len(records) - 1 != len(upload.lineage):
        raise ReconcileInputError("The upload does not hold one record per row.")
    keys = _Keys(target, records[0])
    positions = keys.positions(records[0])
    index: dict[tuple[str, ...], list[int]] = defaultdict(list)
    blank: set[int] = set()
    for row, record in zip(upload.lineage, records[1:], strict=True):
        if len(record) != len(records[0]):
            raise ReconcileInputError("The upload has a record with the wrong number of values.")
        key = keys.key(record, positions)
        if key is None:
            blank.add(row)
        else:
            index[key].append(row)
    return keys, index, blank


def _bulk_result(
    kind: RowOutcome, header: Sequence[str], record: Sequence[str], row: int
) -> RowResult:
    names = [name.strip().lower() for name in header]
    if kind is RowOutcome.COMMITTED:
        record_id = record[names.index(_SF_ID)].strip()
        if not _RECORD_ID.match(record_id):
            raise ReconcileFileError("A Bulk success file has a row without a record ID.")
        return RowResult(row=row, outcome=kind, record_id=record_id)
    if kind is RowOutcome.FAILED:
        error = parse_sf_error(record[names.index(_SF_ERROR)])
        return RowResult(row=row, outcome=kind, errors=() if error is None else (error,))
    return RowResult(row=row, outcome=kind)


_SF_COLUMNS: Final = {
    RowOutcome.COMMITTED: (_SF_ID, _SF_CREATED),
    RowOutcome.FAILED: (_SF_ID, _SF_ERROR),
    RowOutcome.UNPROCESSED: (),
}


def _add_bulk(
    kind: RowOutcome,
    records: list[list[str]],
    keys: _Keys,
    index: Mapping[tuple[str, ...], list[int]],
    hits: dict[int, list[RowResult]],
    detail: ResultDetail | None = None,
) -> int:
    """Add the rows of one Salesforce result file to ``hits`` by key; return how many
    answered no input row. A key shared by several input rows assigns nothing."""
    header = records[0]
    lowered = [name.strip().lower() for name in header]
    if any(column not in lowered for column in _SF_COLUMNS[kind]):
        raise ReconcileFileError("A Bulk result file lacks a Salesforce result column.")
    positions = keys.positions(header)
    unmatched = 0
    for record in records[1:]:
        if len(record) != len(header):
            raise ReconcileFileError(
                "A Bulk result file has a row with the wrong number of values."
            )
        matched = index.get(keys.key(record, positions) or ("",), [])
        if not matched:
            unmatched += 1
        elif len(matched) == 1:
            hits[matched[0]].append(_bulk_result(kind, header, record, matched[0]))
            if detail is not None:
                _bulk_detail(detail, kind, lowered, record, matched[0])
    return unmatched


def _bulk_detail(
    detail: ResultDetail, kind: RowOutcome, lowered: Sequence[str], record: Sequence[str], row: int
) -> None:
    if kind is RowOutcome.COMMITTED:
        created = _flag(record[lowered.index(_SF_CREATED)])
        if created is not None:
            detail.created[row] = created
    elif kind is RowOutcome.FAILED:
        text = sf_error_text(record[lowered.index(_SF_ERROR)])
        if text:
            detail.messages[row] = (text,)


def reconcile_bulk(
    target: IngestTarget,
    upload: IngestUpload,
    success: bytes | None,
    failure: bytes | None,
    unprocessed: bytes | None,
    *,
    detail: ResultDetail | None = None,
) -> Reconciliation:
    """Reconcile a Bulk ingest job (INT-038) from Salesforce's result files and the upload
    rebuilt from the same frozen plan. ``None`` stands for a file that was not kept because
    it had no rows. The unprocessed file may be the app's own, written when the job never
    started; it is read by row number."""
    files = BulkPartFiles(
        rows=upload.lineage, success=success, failure=failure, unprocessed=unprocessed
    )
    return reconcile_bulk_parts(target, upload, (files,), detail=detail)


class BulkPartFiles(_Contract):
    """One part of a load sent as several Bulk jobs (INT-119): the input rows it sent and
    its three result files (``None`` for a file not kept)."""

    rows: tuple[Row, ...]
    success: bytes | None = None
    failure: bytes | None = None
    unprocessed: bytes | None = None


def _add_files(
    part: BulkPartFiles,
    keys: _Keys,
    index: Mapping[tuple[str, ...], list[int]],
    delimiter: str,
    hits: dict[int, list[RowResult]],
    detail: ResultDetail | None = None,
) -> int:
    unmatched = 0
    files = (
        (RowOutcome.COMMITTED, part.success),
        (RowOutcome.FAILED, part.failure),
        (RowOutcome.UNPROCESSED, part.unprocessed),
    )
    for kind, content in files:
        if content is None:
            continue
        own = content.split(b"\n", 1)[0].rstrip(b"\r") == _OWN_HEADER
        if kind is RowOutcome.UNPROCESSED and own:
            unmatched += _add_own(content, set(part.rows), hits, detail)
            continue
        records = _records(content, delimiter)
        if records:
            unmatched += _add_bulk(kind, records, keys, index, hits, detail)
    return unmatched


def reconcile_bulk_parts(
    target: IngestTarget,
    upload: IngestUpload,
    parts: Sequence[BulkPartFiles],
    *,
    detail: ResultDetail | None = None,
) -> Reconciliation:
    """Reconcile a load sent as one or more Bulk jobs (INT-038, INT-119). ``upload`` holds
    every row the load planned, the parts joined in order; each part's files are matched
    by key to that part's rows only, since each part was its own Salesforce job. A key
    shared by two rows of one part is ambiguous; the same key in two parts is not. Rows no
    part answers stay Unknown."""
    delimiter = DELIMITER_CHARS[target.column_delimiter]
    keys, index, blank = _upload_keys(target, upload, delimiter)
    planned = set(upload.lineage)
    covered: set[int] = set()
    hits: dict[int, list[RowResult]] = defaultdict(list)
    ambiguous: set[int] = set()
    unmatched = 0
    for part in parts:
        rows = set(part.rows)
        if not rows <= planned or rows & covered:
            raise ReconcileInputError("The parts do not cover the upload's rows once each.")
        covered |= rows
        part_index = {
            key: mine for key, found in index.items() if (mine := [r for r in found if r in rows])
        }
        ambiguous |= (blank & rows) | {
            row for found in part_index.values() if len(found) > 1 for row in found
        }
        unmatched += _add_files(part, keys, part_index, delimiter, hits, detail)
    return _settle(upload.lineage, hits, ambiguous, unmatched)


# The error workbench


def group_errors(reconciliation: Reconciliation) -> tuple[ErrorGroup, ...]:
    """Failed and rolled-back rows grouped by field and error code, largest group first.
    A row is in one group for each field of each of its errors."""
    groups: dict[tuple[str | None, str | None], list[int]] = defaultdict(list)
    for result in reconciliation.rows:
        if result.outcome not in (RowOutcome.FAILED, RowOutcome.ROLLED_BACK):
            continue
        if not result.errors:
            groups[None, None].append(result.row)
        for error in result.errors:
            for field in error.fields or (None,):
                if result.row not in groups[field, error.code]:
                    groups[field, error.code].append(result.row)
    ordered = sorted(
        groups.items(),
        key=lambda item: (
            -len(item[1]),
            item[0][0] is None,
            item[0][0] or "",
            item[0][1] is None,
            item[0][1] or "",
        ),
    )
    return tuple(
        ErrorGroup(
            field=field,
            code=code,
            rows=len(rows),
            first_rows=tuple(sorted(rows)[:MAX_FIRST_ROWS]),
        )
        for (field, code), rows in ordered
    )


_NOT_SAVED: Final = frozenset({RowOutcome.FAILED, RowOutcome.ROLLED_BACK, RowOutcome.UNPROCESSED})


def retry_rows(
    reconciliation: Reconciliation,
    codes: frozenset[str] | None = None,
    *,
    rows: frozenset[int] | None = None,
) -> RetrySelection:
    """The rows certainly not in Salesforce: failed (with one of ``codes``, when given),
    rolled back or unprocessed; with ``rows``, only those of them (one group of the
    Advisor's failure review, INT-131). Saved, unknown and ambiguous rows are held back
    (T-09)."""
    if codes is not None and (not codes or not all(_CODE.match(code) for code in codes)):
        raise ReconcileInputError("The retry codes must be one or more Salesforce error codes.")
    if rows is not None and not rows:
        raise ReconcileInputError("A retry of chosen rows needs at least one row.")
    chosen: list[int] = []
    held: list[tuple[int, HoldReason]] = []
    for result in reconciliation.rows:
        if rows is not None and result.row not in rows and result.outcome in _NOT_SAVED:
            held.append((result.row, HoldReason.OTHER_CODE))
            continue
        match result.outcome:
            case RowOutcome.COMMITTED:
                held.append((result.row, HoldReason.COMMITTED))
            case RowOutcome.UNKNOWN:
                reason = HoldReason.AMBIGUOUS if result.ambiguous else HoldReason.UNKNOWN
                held.append((result.row, reason))
            case RowOutcome.FAILED if codes is not None and not result.codes & codes:
                held.append((result.row, HoldReason.OTHER_CODE))
            case _:
                chosen.append(result.row)
    return RetrySelection(rows=tuple(chosen), held=tuple(held))


__all__ = [
    "ID_KEY_CHARS",
    "MAX_FIRST_ROWS",
    "RETRY_STEP",
    "BulkPartFiles",
    "ErrorGroup",
    "HoldReason",
    "ReconcileFileError",
    "ReconcileInputError",
    "ReconcileNotEndedError",
    "ReconcileNothingToRetryError",
    "ReconcileTableError",
    "ReconcileUploadChangedError",
    "Reconciliation",
    "ResultDetail",
    "RetrySelection",
    "RetryStore",
    "RowError",
    "RowOutcome",
    "RowResult",
    "group_errors",
    "parse_sf_error",
    "reconcile_bulk",
    "reconcile_bulk_parts",
    "reconcile_collections",
    "retry_rows",
    "sf_error_text",
]
