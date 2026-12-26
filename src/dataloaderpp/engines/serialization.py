"""Collections JSON and Bulk 2.0 CSV serializers (INT-034, LDS-01 to 05, 08, 10, §9.3).

``collections_batches`` and ``bulk_parts`` turn a ready table into the exact bytes an
adapter sends, with the lineage numbers of each batch's records in order, so every result
can be tied back to its source row. Values are converted by the field's type: booleans as
``true``/``false``, numbers without a leading ``+`` or zeros, dates as ISO, date-times as
UTC. A blank is "no change" unless insert nulls is on and the entry is marked clear on an
update or upsert. A value that does not convert, or is longer than its field, is refused
with its field and a count; nothing is cut, guessed or logged.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Iterator
from collections.abc import Mapping as AbcMapping
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.load_settings import (
    BULK_NULL,
    DELIMITER_CHARS,
    LINE_ENDING_CHARS,
    Adapter,
    LoadSettings,
    PayloadColumnExcludedError,
    ReferenceUnsupportedError,
    RowTooLargeForJobError,
    SerializationMappingError,
    SerializationTableError,
    SerializationValueError,
    ValueProblem,
)
from dataloaderpp.core.mapping import FieldEntry, Mapping, Operation
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.core.xref import UserMatchTable
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.emails import email_problem
from dataloaderpp.engines.load_values import (
    DATE_FORMAT,
    UTC_FORMAT,
    as_text,
    check_time_zone,
    datetime_parts,
    parse_date,
)
from dataloaderpp.engines.transforms import payload_excluded
from dataloaderpp.engines.user_match import apply_user_match

_LENGTH_TYPES: Final = frozenset(
    {
        "string",
        "textarea",
        "email",
        "phone",
        "url",
        "encryptedstring",
        "picklist",
        "multipicklist",
        "combobox",
    }
)
_NUMBER_TYPES: Final = frozenset({"double", "currency", "percent", "int", "long"})
_TRIMMED_TYPES: Final = frozenset({"id", "reference"})
_NUMBER: Final = r"^[+-]?\d+(?:\.\d+)?$"
_TRUE: Final = ["true", "1", "yes"]
_FALSE: Final = ["false", "0", "no"]


@dataclass(frozen=True)
class CollectionsBatch:
    """One sObject Collections request: a JSON body, or for a delete the record IDs."""

    lineage: tuple[int, ...]
    body: bytes | None
    ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class BulkPart:
    """One Bulk 2.0 job's CSV upload."""

    lineage: tuple[int, ...]
    data: bytes


class _Kind(Enum):
    TEXT = auto()
    BOOLEAN = auto()
    NUMBER = auto()


@dataclass(frozen=True)
class _Out:
    """One output column: its CSV header, JSON key and how its value is written."""

    header: str
    key: str
    kind: _Kind
    value: str
    clear: str
    parent: str | None = None
    parent_key: str | None = None


@dataclass(frozen=True)
class _Prepared:
    frame: pl.DataFrame
    columns: tuple[_Out, ...]
    object_name: str


def _entries(mapping: Mapping) -> list[FieldEntry]:
    if mapping.operation is not Operation.DELETE:
        names = [entry.target.lower() for entry in mapping.fields]
        if len(set(names)) != len(names):
            raise SerializationMappingError("a field is filled by more than one entry")
        return list(mapping.fields)
    ids = [entry for entry in mapping.fields if entry.target.lower() == "id"]
    if not ids:
        raise SerializationMappingError("a delete needs an entry for Id")
    return ids[:1]


def _kind(field: FieldInfo, entry: FieldEntry) -> _Kind:
    if entry.lookup is not None:
        return _Kind.TEXT
    if field.type == "boolean":
        return _Kind.BOOLEAN
    if field.type in _NUMBER_TYPES:
        return _Kind.NUMBER
    return _Kind.TEXT


def _key_field(mapping: Mapping) -> str | None:
    if mapping.operation in (Operation.UPDATE, Operation.DELETE):
        return "id"
    if mapping.operation is Operation.UPSERT and mapping.external_id_field:
        return mapping.external_id_field.lower()
    return None


class _Builder:
    def __init__(self, frame: pl.DataFrame, mapping: Mapping, settings: LoadSettings) -> None:
        self.frame = frame
        self.mapping = mapping
        self.settings = settings
        self.series: dict[str, pl.Series] = {LINEAGE_COLUMN: frame[LINEAGE_COLUMN]}
        self.values: list[pl.Expr] = [pl.col(LINEAGE_COLUMN)]
        self.checks: list[tuple[str, str, pl.Expr]] = []

    def check(self, field: str, code: str, mask: pl.Expr) -> None:
        self.checks.append((field, code, mask))

    def converted(self, field: FieldInfo, entry: FieldEntry, raw: pl.Expr) -> pl.Expr:
        text = raw.str.strip_chars()
        name = field.name
        if entry.lookup is not None or field.type in _TRIMMED_TYPES:
            return text
        if field.type == "boolean":
            lower = text.str.to_lowercase()
            self.check(name, "bad_boolean", ~lower.is_in(_TRUE + _FALSE))
            return pl.when(lower.is_in(_TRUE)).then(pl.lit("true")).otherwise(pl.lit("false"))
        if field.type in _NUMBER_TYPES:
            self.check(name, "not_a_number", ~text.str.contains(_NUMBER))
            unsigned = text.str.replace(r"^\+", "")
            return unsigned.str.replace(r"^(-?)0+(\d)", "${1}${2}")
        if field.type == "date":
            day = parse_date(text, self.settings.date_order)
            self.check(name, "bad_date", day.is_null())
            return day.dt.to_string(DATE_FORMAT)
        if field.type == "datetime":
            parts = datetime_parts(raw, self.settings.source_time_zone)
            self.check(name, "bad_datetime", parts.bad)
            self.check(name, "datetime_without_zone", parts.no_zone)
            self.check(name, "datetime_ambiguous", parts.ambiguous)
            self.check(name, "datetime_nonexistent", parts.nonexistent)
            return parts.utc.dt.to_string(UTC_FORMAT)
        if field.type == "email":
            self.check(name, "bad_email", email_problem(text).is_not_null())
        if field.type in _LENGTH_TYPES and field.length:
            self.check(name, "too_long", raw.str.len_chars() > field.length)
        return raw


def _reference(field: FieldInfo, entry: FieldEntry, adapter: Adapter) -> tuple[str, str] | None:
    """The relationship name and parent key for a lookup by a parent's key, else None."""
    if entry.lookup is None:
        return None
    parents = {name.lower() for name in field.reference_to}
    if parents and entry.lookup.object.lower() not in parents:
        raise SerializationMappingError(
            f"{field.name} cannot point at {entry.lookup.object}; pick one of its parent objects"
        )
    if entry.lookup.field.lower() == "id":
        return None
    if field.relationship_name is None:
        raise ReferenceUnsupportedError(field.name)
    if entry.clear:
        raise SerializationMappingError(
            "a lookup by a parent's key cannot be marked to clear; map the Id field to clear it"
        )
    return field.relationship_name, entry.lookup.field


def _raw_series(
    entry: FieldEntry, field: FieldInfo, frame: pl.DataFrame, marks: set[str], name: str
) -> pl.Series:
    if entry.constant is not None:
        return pl.Series(name, [entry.constant] * frame.height, dtype=pl.String)
    if entry.source in marks:
        raise PayloadColumnExcludedError(field.name)
    if entry.source not in frame.columns:
        raise SerializationMappingError("a source column is not in the table")
    return as_text(frame[entry.source]).alias(name)


def _add_entry(
    builder: _Builder,
    index: int,
    entry: FieldEntry,
    field: FieldInfo,
    adapter: Adapter,
) -> _Out:
    raw = pl.col(f"__dlpp_raw{index}")
    blank = raw.is_null() | (raw.str.strip_chars() == "")
    reference = _reference(field, entry, adapter)
    start = len(builder.checks)
    converted = builder.converted(field, entry, raw)
    if adapter is Adapter.BULK2:
        builder.check(field.name, "looks_like_null", raw.str.strip_chars() == BULK_NULL)
    builder.checks[start:] = [
        (name, code, ~blank & mask) for name, code, mask in builder.checks[start:]
    ]
    if field.name.lower() == _key_field(builder.mapping):
        builder.check(field.name, "key_blank", blank)
    settings, operation = builder.settings, builder.mapping.operation
    clears = (
        settings.insert_nulls and entry.clear and operation in (Operation.UPDATE, Operation.UPSERT)
    )
    value, clear = f"__dlpp_v{index}", f"__dlpp_c{index}"
    builder.values += [
        pl.when(blank).then(None).otherwise(converted).alias(value),
        (blank & pl.lit(clears)).alias(clear),
    ]
    if reference is None:
        return _Out(field.name, field.name, _kind(field, entry), value, clear)
    relationship, parent_key = reference
    parent = entry.lookup.object if entry.lookup else ""
    header = f"{relationship}.{parent_key}"
    if field.polymorphic:
        # INT-116: Bulk 2.0 names the parent's object in front (ObjectType:Relationship.Key).
        header = f"{parent}:{header}"
    return _Out(
        header,
        relationship,
        _Kind.TEXT,
        value,
        clear,
        parent=parent,
        parent_key=parent_key,
    )


def _owner_ids(
    raw: pl.Series, entry: FieldEntry, owners: AbcMapping[str, UserMatchTable]
) -> pl.Series:
    """The target user or queue IDs for a column of owners' emails, usernames or federation
    IDs (INT-118). Every non-blank value must have matched one active user or taken the
    plan's default owner; anything else stops the send, since Validate blocks those rows."""
    table = owners.get(entry.target.lower())
    if table is None:
        raise SerializationMappingError(
            "a column of owners has no owner match table; check owners on Map and validate again"
        )
    code, target_id = apply_user_match(raw, table)
    if code.drop_nulls().filter(code.drop_nulls() != "xref_default_owner").len():
        raise SerializationMappingError(
            "some owners did not match one active user; validate again and leave those rows out"
        )
    return target_id.alias(raw.name)


def _prepare(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    settings: LoadSettings,
    adapter: Adapter,
    owners: AbcMapping[str, UserMatchTable] | None = None,
) -> _Prepared:
    if settings.source_time_zone is not None:
        check_time_zone(settings.source_time_zone)
    frame = pl.read_parquet(table)
    if not frame.columns or frame.columns[0] != LINEAGE_COLUMN:
        raise SerializationTableError
    marks = set(payload_excluded(table))
    by_name = {field.name.lower(): field for field in describe.fields}
    builder = _Builder(frame, mapping, settings)
    columns: list[_Out] = []
    for index, entry in enumerate(_entries(mapping)):
        field = by_name.get(entry.target.lower())
        if field is None:
            raise SerializationMappingError("a target field is not on the object")
        name = f"__dlpp_raw{index}"
        raw = _raw_series(entry, field, frame, marks, name)
        if entry.match_user_by is not None:
            raw = _owner_ids(raw, entry, owners or {})
        builder.series[name] = raw
        columns.append(_add_entry(builder, index, entry, field, adapter))
    work = pl.DataFrame(builder.series)
    _raise_problems(work, builder.checks)
    return _Prepared(work.select(builder.values), tuple(columns), describe.name)


def _raise_problems(work: pl.DataFrame, checks: list[tuple[str, str, pl.Expr]]) -> None:
    if not checks:
        return
    counts = work.select(
        mask.fill_null(False).sum().alias(str(i)) for i, (_, _, mask) in enumerate(checks)
    ).row(0)
    problems = tuple(
        ValueProblem(field=name, check=code, rows=int(count))
        for (name, code, _), count in zip(checks, counts, strict=True)
        if count
    )
    if problems:
        raise SerializationValueError(problems)


def _fragment(column: _Out, value: str) -> str:
    if column.kind is not _Kind.TEXT:
        return value
    if column.parent is not None and column.parent_key is not None:
        return (
            '{"attributes":{"type":'
            + json.dumps(column.parent)
            + "},"
            + json.dumps(column.parent_key)
            + ":"
            + json.dumps(value, ensure_ascii=False)
            + "}"
        )
    return json.dumps(value, ensure_ascii=False)


def _record(object_name: str, columns: tuple[_Out, ...], row: dict[str, object]) -> str:
    parts = ['{"attributes":{"type":' + json.dumps(object_name) + "}"]
    for column in columns:
        value = row[column.value]
        if value is None:
            if row[column.clear]:
                parts.append(json.dumps(column.key) + ":null")
            continue
        parts.append(json.dumps(column.key) + ":" + _fragment(column, str(value)))
    return ",".join(parts) + "}"


def collections_batches(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    settings: LoadSettings,
    owners: AbcMapping[str, UserMatchTable] | None = None,
) -> tuple[CollectionsBatch, ...]:
    """The sObject Collections requests for ``table``, ``settings.collections_batch_size``
    records each, in table order. ``owners`` holds the user match table of each column of
    owners' emails, by target field in lower case (INT-118)."""
    prepared = _prepare(table, mapping, describe, settings, Adapter.COLLECTIONS, owners)
    size = settings.collections_batch_size
    rows = prepared.frame.to_dicts()
    batches: list[CollectionsBatch] = []
    head = '{"allOrNone":' + ("true" if settings.all_or_none else "false") + ',"records":['
    for start in range(0, len(rows), size):
        chunk = rows[start : start + size]
        lineage = tuple(int(str(row[LINEAGE_COLUMN])) for row in chunk)
        if mapping.operation is Operation.DELETE:
            value = prepared.columns[0].value
            ids = tuple(str(row[value]) for row in chunk)
            batches.append(CollectionsBatch(lineage=lineage, body=None, ids=ids))
            continue
        records = ",".join(_record(prepared.object_name, prepared.columns, row) for row in chunk)
        body = (head + records + "]}").encode("utf-8")
        batches.append(CollectionsBatch(lineage=lineage, body=body))
    return tuple(batches)


class _Lines:
    def __init__(self, settings: LoadSettings) -> None:
        self.buffer = io.StringIO()
        self.writer = csv.writer(
            self.buffer,
            delimiter=DELIMITER_CHARS[settings.column_delimiter],
            lineterminator=LINE_ENDING_CHARS[settings.line_ending],
            quoting=csv.QUOTE_MINIMAL,
        )

    def line(self, values: list[str]) -> bytes:
        self.buffer.seek(0)
        self.buffer.truncate()
        self.writer.writerow(values)
        return self.buffer.getvalue().encode("utf-8")


def _bulk_rows(prepared: _Prepared, lines: _Lines) -> Iterator[tuple[int, bytes]]:
    """Each row's lineage number and its Bulk 2.0 CSV line, in table order."""
    for row in prepared.frame.iter_rows(named=True):
        values = []
        for column in prepared.columns:
            value = row[column.value]
            if value is None:
                values.append(BULK_NULL if row[column.clear] else "")
            else:
                values.append(str(value))
        yield int(row[LINEAGE_COLUMN]), lines.line(values)


def bulk_parts(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    settings: LoadSettings,
    owners: AbcMapping[str, UserMatchTable] | None = None,
) -> tuple[BulkPart, ...]:
    """The Bulk 2.0 CSV uploads for ``table``, split so that no part holds more than
    ``settings.bulk_records_per_job`` records or ``settings.bulk_bytes_per_job`` bytes.
    ``owners`` is as for ``collections_batches``."""
    prepared = _prepare(table, mapping, describe, settings, Adapter.BULK2, owners)
    lines = _Lines(settings)
    header = lines.line([column.header for column in prepared.columns])
    limit = settings.bulk_bytes_per_job
    parts: list[BulkPart] = []
    body: list[bytes] = []
    lineage: list[int] = []
    size = len(header)

    def flush() -> None:
        if lineage:
            parts.append(BulkPart(lineage=tuple(lineage), data=header + b"".join(body)))

    for number, line in _bulk_rows(prepared, lines):
        if len(header) + len(line) > limit:
            raise RowTooLargeForJobError
        if size + len(line) > limit or len(lineage) == settings.bulk_records_per_job:
            flush()
            body, lineage, size = [], [], len(header)
        body.append(line)
        lineage.append(number)
        size += len(line)
    flush()
    return tuple(parts)


@dataclass(frozen=True)
class BulkFile:
    """What ``write_bulk_csv`` wrote: the headers in order, the rows and the checksum."""

    headers: tuple[str, ...]
    rows: int
    sha256: str


def write_bulk_csv(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    settings: LoadSettings,
    target: Path,
    owners: AbcMapping[str, UserMatchTable] | None = None,
) -> BulkFile:
    """Write the exact Bulk 2.0 CSV for ``table`` as one file (INT-149): the same headers
    and values ``bulk_parts`` sends, with no split. Every value is converted before the
    first byte is written, so a refused value leaves no file. ``target`` is replaced."""
    prepared = _prepare(table, mapping, describe, settings, Adapter.BULK2, owners)
    lines = _Lines(settings)
    headers = tuple(column.header for column in prepared.columns)
    digest = hashlib.sha256()
    rows = 0
    with target.open("wb") as handle:
        header = lines.line(list(headers))
        handle.write(header)
        digest.update(header)
        for _, line in _bulk_rows(prepared, lines):
            handle.write(line)
            digest.update(line)
            rows += 1
    return BulkFile(headers=headers, rows=rows, sha256=digest.hexdigest())


__all__ = [
    "BulkFile",
    "BulkPart",
    "CollectionsBatch",
    "bulk_parts",
    "collections_batches",
    "write_bulk_csv",
]
