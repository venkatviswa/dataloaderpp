"""The transform engine (INT-015, PREP-01 to 03, PREP-05; INT-017, PREP-04; §7.2).

``apply_operation`` applies one operation to a parsed table in Parquet and writes a new
Parquet file. Since INT-053 nothing reads the table into memory whole: each step is a
Polars lazy plan on ``scan_parquet``, counted in one streaming pass and written with the
streaming ``sink_parquet``, so memory stays about the same whatever the table's size. The
lineage column ``__dlpp_row`` stays first and is never changed. Where values can fail to
convert, failing rows are found by comparing each value with its conversion: a non-blank
value whose conversion is null has failed. Under ``block`` nothing is written; under
``quarantine`` failing rows, as they were, go to a second file (a second pass) with the
first failing column's name and a reason code; under ``skip`` they are dropped and
counted. Nulls and blank text never fail.

Exact duplicates (INT-017) never drop a row that differs from the one kept: identical
copies are removed and counted, and rows that share a key but differ elsewhere either block
the run or go to the quarantine file with their group's survivor row number. That step
runs in DuckDB, which spills to disk (``engines/dedup``).

Columns marked ``exclude_from_payload`` (INT-019) are listed, in table order, under
``PAYLOAD_EXCLUDED_KEY`` in the Parquet file's metadata, so the marks belong to the artifact
and its checksum. Every operation carries them forward: a rename renames the mark, a
dropped column loses it, and a column made from a marked column is marked too. A table with
no marks has no such key, so its bytes are as before.

``conflict_groups`` still reads its table whole: it runs on the Prepare screen's sample.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import duckdb
import polars as pl
from polars.exceptions import ComputeError, InvalidOperationError
from pydantic import TypeAdapter

from dataloaderpp.core.prepare import MAX_CONFLICT_GROUPS, MAX_GROUP_CHOICES, ConflictGroup
from dataloaderpp.core.transforms import (
    BlankToNull,
    Cast,
    ChangeCase,
    CollapseWhitespace,
    Concatenate,
    Condition,
    ConvertTimeZone,
    DeduplicateExact,
    DeriveCopy,
    ErrorStrategy,
    Exclude,
    ExcludeFromPayload,
    FillNull,
    FilterRows,
    MapValues,
    NormalizeEmail,
    NullColumns,
    Operation,
    ParseDate,
    ParseDatetime,
    ParseDecimal,
    RegexReplace,
    Rename,
    Reorder,
    Replace,
    Split,
    TransformBadPatternError,
    TransformBadZoneError,
    TransformBlockedError,
    TransformColumnExistsError,
    TransformColumnMissingError,
    TransformColumnTypeError,
    TransformFillTypeError,
    TransformResult,
    Trim,
    one_of_items,
)
from dataloaderpp.engines import dedup
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.emails import email_problem, tidy_email
from dataloaderpp.engines.row_groups import row_group_rows

FAILED_COLUMN: Final = "__dlpp_failed_column"
REASON_COLUMN: Final = "__dlpp_reason"
GROUP_COLUMN: Final = "__dlpp_duplicate_group"
PAYLOAD_EXCLUDED_KEY: Final = "dataloaderpp.exclude_from_payload"
_REASON_PREFIX: Final = "__dlpp_reason_"
_VARIANT: Final = "__dlpp_variant"
_FILLED: Final = "__dlpp_filled"
_INTEGER: Final = r"^[+-]?[0-9]+$"
_MARKS: Final[TypeAdapter[list[str]]] = TypeAdapter(list[str])


@dataclass
class _Plan:
    """What a step does, as expressions on the input: new values by column (changed or
    added), the output's column order, a rename, and the rows to keep. ``changed`` and
    ``new`` say which values count towards ``cells_changed``."""

    columns: list[str]
    values: dict[str, pl.Expr] = field(default_factory=dict)
    rename: dict[str, str] = field(default_factory=dict)
    keep: pl.Expr | None = None
    changed: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    patterns: bool = False


@dataclass(frozen=True)
class _Conversion:
    """One column's converted value and, where it failed, a reason code."""

    column: str
    value: pl.Expr
    reason: pl.Expr


def apply_operation(
    source: Path,
    target: Path,
    quarantine: Path,
    operation: Operation,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
) -> TransformResult:
    """Apply ``operation`` to the table at ``source``; write ``target`` and, when rows were
    quarantined, ``quarantine``. Strategy ``skip`` is applied as given: the caller checks
    authorization. ``con`` is the workspace's DuckDB connection, used by the duplicate step
    so it spills to the workspace's ``tmp/``; without one it opens its own."""
    target.unlink(missing_ok=True)
    quarantine.unlink(missing_ok=True)
    scan = pl.scan_parquet(source, glob=False)
    schema = scan.collect_schema()
    if not schema.names() or schema.names()[0] != LINEAGE_COLUMN:
        raise TransformColumnMissingError(LINEAGE_COLUMN)
    marks = payload_excluded(source)
    if isinstance(operation, DeduplicateExact):
        counts = dedup.deduplicate(
            source, target, quarantine, operation, _metadata(marks, schema.names()), con=con
        )
        return TransformResult(
            rows_in=counts.rows_in,
            rows_out=counts.rows_out,
            rows_quarantined=counts.rows_quarantined,
            rows_skipped=0,
            rows_filtered=0,
            rows_deduplicated=counts.rows_deduplicated,
            cells_changed=0,
        )
    try:
        if isinstance(
            operation, Cast | ParseDate | ParseDatetime | ParseDecimal | MapValues | NormalizeEmail
        ):
            return _run_converted(scan, schema, operation, target, quarantine, marks)
        return _run_structural(scan, schema, operation, target, marks)
    except BaseException:
        target.unlink(missing_ok=True)
        quarantine.unlink(missing_ok=True)
        raise


def _collect(frame: pl.LazyFrame, *, patterns: bool) -> pl.DataFrame:
    try:
        return frame.collect(engine="streaming")
    except ComputeError:
        if patterns:
            raise TransformBadPatternError from None
        raise


def _sink(frame: pl.LazyFrame, path: Path, marks: list[str], *, patterns: bool = False) -> None:
    names = frame.collect_schema().names()
    metadata = _metadata(marks, names)
    try:
        frame.sink_parquet(
            path,
            metadata=metadata,
            row_group_size=row_group_rows(len(names)),
            engine="streaming",
        )
    except ComputeError:
        if patterns:
            raise TransformBadPatternError from None
        raise


def _run_structural(
    scan: pl.LazyFrame, schema: pl.Schema, operation: Operation, target: Path, marks: list[str]
) -> TransformResult:
    plan = _structural(schema, operation)
    keep = plan.keep if plan.keep is not None else pl.lit(value=True)
    kept = keep.sum() if plan.keep is not None else pl.len()
    stats = [pl.len().alias("rows_in"), kept.alias("rows_out")]
    for i, name in enumerate(plan.changed):
        differs = plan.values[name].cast(pl.String).ne_missing(pl.col(name).cast(pl.String))
        stats.append((differs & keep).sum().alias(f"c{i}"))
    for i, name in enumerate(plan.new):
        stats.append((plan.values[name].is_not_null() & keep).sum().alias(f"n{i}"))
    counted = _collect(scan.select(stats), patterns=plan.patterns).row(0, named=True)
    rows_in, rows_out = int(counted["rows_in"]), int(counted["rows_out"] or 0)
    cells = sum(int(v or 0) for k, v in counted.items() if k not in {"rows_in", "rows_out"})
    out = scan
    if plan.values:
        out = out.with_columns(value.alias(name) for name, value in plan.values.items())
    if plan.keep is not None:
        out = out.filter(plan.keep)
    if plan.rename:
        out = out.rename(plan.rename)
    _sink(out.select(plan.columns), target, _marks_after(marks, operation), patterns=plan.patterns)
    return TransformResult(
        rows_in=rows_in,
        rows_out=rows_out,
        rows_quarantined=0,
        rows_skipped=0,
        rows_filtered=rows_in - rows_out,
        cells_changed=cells,
    )


def _run_converted(
    scan: pl.LazyFrame,
    schema: pl.Schema,
    operation: Cast | ParseDate | ParseDatetime | ParseDecimal | MapValues | NormalizeEmail,
    target: Path,
    quarantine: Path,
    marks: list[str],
) -> TransformResult:
    conversions = _conversions(schema, operation)
    reason_names = [f"{_REASON_PREFIX}{i}" for i in range(len(conversions))]
    failed_column = pl.coalesce(
        [
            pl.when(pl.col(name).is_not_null()).then(pl.lit(conv.column))
            for name, conv in zip(reason_names, conversions, strict=True)
        ]
    )
    flagged = scan.with_columns(
        conv.reason.alias(name) for name, conv in zip(reason_names, conversions, strict=True)
    ).with_columns(
        failed_column.alias(FAILED_COLUMN),
        pl.coalesce([pl.col(n) for n in reason_names]).alias(REASON_COLUMN),
    )
    failing = pl.col(REASON_COLUMN).is_not_null()
    stats = [pl.len().alias("rows_in"), failing.sum().alias("failing")]
    for i, conv in enumerate(conversions):
        differs = conv.value.cast(pl.String).ne_missing(pl.col(conv.column).cast(pl.String))
        stats.append((differs & ~failing).sum().alias(f"c{i}"))
    counted = _collect(flagged.select(stats), patterns=False).row(0, named=True)
    rows_in, count = int(counted["rows_in"]), int(counted["failing"] or 0)
    cells = sum(int(v or 0) for k, v in counted.items() if k not in {"rows_in", "failing"})
    quarantined = skipped = 0
    if count:
        if operation.on_error is ErrorStrategy.BLOCK:
            first = flagged.filter(failing).select(LINEAGE_COLUMN).head(10)
            rows = _collect(first, patterns=False)[LINEAGE_COLUMN].to_list()
            raise TransformBlockedError(count, rows)
        if operation.on_error is ErrorStrategy.QUARANTINE:
            held = flagged.filter(failing).select([*schema.names(), FAILED_COLUMN, REASON_COLUMN])
            _sink(held, quarantine, marks)
            quarantined = count
        else:
            skipped = count
    out = (
        flagged.filter(~failing)
        .with_columns(conv.value.alias(conv.column) for conv in conversions)
        .select(schema.names())
    )
    _sink(out, target, _marks_after(marks, operation))
    return TransformResult(
        rows_in=rows_in,
        rows_out=rows_in - quarantined - skipped,
        rows_quarantined=quarantined,
        rows_skipped=skipped,
        rows_filtered=0,
        cells_changed=cells,
    )


# Payload marks (INT-019)


def payload_excluded(path: Path) -> list[str]:
    """The columns of the table at ``path`` marked ``exclude_from_payload``, in table
    order; empty when none is marked."""
    raw = pl.read_parquet_metadata(path).get(PAYLOAD_EXCLUDED_KEY)
    return [] if raw is None else _MARKS.validate_json(raw)


def copy_rows(source: Path, target: Path, rows: int) -> None:
    """Write the first ``rows`` rows of the table at ``source`` to ``target``, with its
    marks (a recipe dry run's sample)."""
    _sink(pl.scan_parquet(source, glob=False).head(rows), target, payload_excluded(source))


def _metadata(marks: list[str], columns: list[str]) -> dict[str, str] | None:
    """The Parquet metadata for a table with ``columns``: the marked ones in table order,
    or nothing when none is marked, so an unmarked table's bytes are as before."""
    marked = set(marks)
    present = [name for name in columns if name in marked]
    return {PAYLOAD_EXCLUDED_KEY: json.dumps(present)} if present else None


def _marks_after(marks: list[str], operation: Operation) -> list[str]:
    """The marks after ``operation``; ``_metadata`` keeps only columns still in the table."""
    marked = set(marks)
    match operation:
        case Rename(mapping=mapping):
            marked = {mapping.get(name, name) for name in marked}
        case ExcludeFromPayload(columns=cols):
            marked |= set(cols)
        case DeriveCopy(column=column, into=into) if column in marked:
            marked.add(into)
        case Split(column=column, into=into) if column in marked:
            marked |= set(into)
        case Concatenate(columns=cols, into=into) if marked & set(cols):
            marked.add(into)
        case _:
            pass
    return sorted(marked)


# Checks


def _require(schema: pl.Schema, names: list[str]) -> None:
    for name in names:
        if name not in schema:
            raise TransformColumnMissingError(name)


def _require_text(schema: pl.Schema, names: list[str]) -> None:
    _require(schema, names)
    for name in names:
        if schema[name] != pl.String:
            raise TransformColumnTypeError(name)


def _require_new(schema: pl.Schema, names: list[str]) -> None:
    for name in names:
        if name in schema:
            raise TransformColumnExistsError(name)


def _check_zone(zone: str) -> None:
    try:
        pl.Series([None], dtype=pl.Datetime("us")).dt.replace_time_zone(zone)
    except ComputeError, InvalidOperationError:
        raise TransformBadZoneError from None


def _inserted_after(columns: list[str], anchor: str, added: list[str]) -> list[str]:
    position = columns.index(anchor) + 1
    return [*columns[:position], *added, *columns[position:]]


# Operations that cannot fail


def _structural(schema: pl.Schema, operation: Operation) -> _Plan:  # noqa: C901
    names = schema.names()
    match operation:
        case Trim(columns=cols):
            return _text(schema, cols, lambda c: c.str.strip_chars())
        case CollapseWhitespace(columns=cols):
            return _text(schema, cols, lambda c: c.str.strip_chars().str.replace_all(r"\s+", " "))
        case ChangeCase(columns=cols, case=case):
            cases: dict[str, Callable[[pl.Expr], pl.Expr]] = {
                "upper": lambda c: c.str.to_uppercase(),
                "lower": lambda c: c.str.to_lowercase(),
                "title": lambda c: c.str.to_lowercase().str.to_titlecase(),
            }
            return _text(schema, cols, cases[case])
        case Replace(columns=cols, find=find, replace_with=repl):
            return _text(schema, cols, lambda c: c.str.replace_all(find, repl, literal=True))
        case RegexReplace(columns=cols, pattern=pattern, replace_with=repl):
            plan = _text(schema, cols, lambda c: c.str.replace_all(pattern, repl))
            plan.patterns = True
            return plan
        case BlankToNull(columns=cols):
            return _text(
                schema,
                cols,
                lambda c: pl.when(c.str.strip_chars() == "").then(None).otherwise(c),
            )
        case Split():
            return _split(schema, operation)
        case Concatenate():
            return _concatenate(schema, operation)
        case Rename(mapping=mapping):
            _require(schema, list(mapping))
            renamed = [mapping.get(name, name) for name in names]
            for target in mapping.values():
                if renamed.count(target) > 1:
                    raise TransformColumnExistsError(target)
            return _Plan(renamed, rename=dict(mapping))
        case Reorder(columns=cols):
            _require(schema, cols)
            rest = [c for c in names[1:] if c not in cols]
            return _Plan([LINEAGE_COLUMN, *cols, *rest])
        case Exclude(columns=cols):
            _require(schema, cols)
            return _Plan([name for name in names if name not in set(cols)])
        case DeriveCopy(column=column, into=into):
            _require(schema, [column])
            _require_new(schema, [into])
            return _Plan(
                _inserted_after(names, column, [into]),
                values={into: pl.col(column)},
                new=[into],
            )
        case FillNull():
            return _fill(schema, operation)
        case FilterRows():
            return _filter(schema, operation)
        case NullColumns(columns=cols):
            _require(schema, cols)
            values = {c: pl.lit(None, dtype=schema[c]) for c in cols}
            return _Plan(names, values=values, changed=list(cols))
        case ExcludeFromPayload(columns=cols):
            _require(schema, cols)
            return _Plan(names)
        case ConvertTimeZone(columns=cols, to_zone=zone):
            _require(schema, cols)
            for name in cols:
                dtype = schema[name]
                if not isinstance(dtype, pl.Datetime) or dtype.time_zone is None:
                    raise TransformColumnTypeError(name)
            _check_zone(zone)
            return _Plan(names, values={c: pl.col(c).dt.convert_time_zone(zone) for c in cols})
    raise AssertionError(operation)  # pragma: no cover - every operation is matched above


def _text(schema: pl.Schema, cols: list[str], fn: Callable[[pl.Expr], pl.Expr]) -> _Plan:
    _require_text(schema, cols)
    return _Plan(schema.names(), values={c: fn(pl.col(c)) for c in cols}, changed=list(cols))


def _split(schema: pl.Schema, operation: Split) -> _Plan:
    _require_text(schema, [operation.column])
    _require_new(schema, operation.into)
    parts = pl.col(operation.column).str.splitn(operation.separator, len(operation.into))
    values = {name: parts.struct.field(f"field_{i}") for i, name in enumerate(operation.into)}
    columns = _inserted_after(schema.names(), operation.column, list(operation.into))
    return _Plan(columns, values=values, new=list(operation.into))


def _concatenate(schema: pl.Schema, operation: Concatenate) -> _Plan:
    _require(schema, operation.columns)
    _require_new(schema, [operation.into])
    parts = [pl.col(c).cast(pl.String) for c in operation.columns]
    joined = pl.concat_str(
        parts, separator=operation.separator, ignore_nulls=operation.nulls == "skip"
    )
    all_null = pl.all_horizontal(p.is_null() for p in parts)
    value = pl.when(all_null).then(None).otherwise(joined)
    return _Plan(
        [*schema.names(), operation.into], values={operation.into: value}, new=[operation.into]
    )


def _fill(schema: pl.Schema, operation: FillNull) -> _Plan:
    _require(schema, operation.columns)
    values = {}
    for name in operation.columns:
        dtype = schema[name]
        try:
            value = pl.Series([operation.value]).cast(dtype, strict=True)
        except ComputeError, InvalidOperationError:
            raise TransformFillTypeError(name) from None
        values[name] = pl.col(name).fill_null(pl.lit(value[0], dtype=dtype))
    return _Plan(schema.names(), values=values, changed=list(operation.columns))


_VALUE_TESTS: dict[str, Callable[[pl.Expr, str], pl.Expr]] = {
    "equals": lambda text, value: text == value,
    "not_equals": lambda text, value: text != value,
    "contains": lambda text, value: text.str.contains(value, literal=True),
    "not_contains": lambda text, value: ~text.str.contains(value, literal=True),
    "starts_with": lambda text, value: text.str.starts_with(value),
    "ends_with": lambda text, value: text.str.ends_with(value),
    "is_one_of": lambda text, value: text.is_in(list(one_of_items(value))),
}


def condition_test(condition: Condition, *, ignore_case: bool = False) -> pl.Expr:
    """True where the row passes ``condition`` (INT-091). A null passes only the null and
    blank tests."""
    column = pl.col(condition.column)
    text = column.cast(pl.String)
    value = condition.value or ""
    match condition.test:
        case "is_null":
            return column.is_null()
        case "not_null":
            return column.is_not_null()
        case "is_blank":
            return column.is_null() | (text.str.strip_chars() == "")
        case "not_blank":
            return column.is_not_null() & (text.str.strip_chars() != "")
        case "matches" | "not_matches":
            found = text.str.contains(f"(?i){value}" if ignore_case else value)
            test = found if condition.test == "matches" else ~found
        case _:
            if ignore_case:
                text, value = text.str.to_lowercase(), value.lower()
            test = _VALUE_TESTS[condition.test](text, value)
    return test.fill_null(value=False)


def _filter(schema: pl.Schema, operation: FilterRows) -> _Plan:
    _require(schema, [c.column for c in operation.conditions])
    tests = [condition_test(c, ignore_case=operation.ignore_case) for c in operation.conditions]
    joined = pl.all_horizontal(tests) if operation.join == "all" else pl.any_horizontal(tests)
    if not operation.keep:
        joined = ~joined
    return _Plan(schema.names(), keep=joined, patterns=True)


# Operations that can fail


def _conversions(
    schema: pl.Schema,
    operation: Cast | ParseDate | ParseDatetime | ParseDecimal | MapValues | NormalizeEmail,
) -> list[_Conversion]:
    match operation:
        case Cast():
            _require(schema, operation.columns)
            return [_cast(name, operation) for name in operation.columns]
        case ParseDate(columns=cols, formats=formats):
            _require_text(schema, cols)
            return [_parse_date(name, formats) for name in cols]
        case ParseDatetime():
            _require_text(schema, operation.columns)
            if operation.source_zone is not None:
                _check_zone(operation.source_zone)
            return [_parse_datetime(name, operation) for name in operation.columns]
        case ParseDecimal():
            _require_text(schema, operation.columns)
            return [_parse_decimal(name, operation) for name in operation.columns]
        case MapValues():
            _require_text(schema, operation.columns)
            return [_map(name, operation) for name in operation.columns]
        case NormalizeEmail():
            _require_text(schema, operation.columns)
            return [_email(name, operation) for name in operation.columns]
    raise AssertionError(operation)  # pragma: no cover


def _stripped(name: str) -> pl.Expr:
    return pl.col(name).cast(pl.String).str.strip_chars()


def _blank(text: pl.Expr) -> pl.Expr:
    return text.is_null() | (text == "")


def _failed(name: str, text: pl.Expr, value: pl.Expr, reason: str) -> _Conversion:
    failing = ~_blank(text) & value.is_null()
    return _Conversion(name, value, pl.when(failing).then(pl.lit(reason)))


def _decimal_shape(scale: int) -> str:
    return _INTEGER if scale == 0 else rf"^[+-]?[0-9]+(\.[0-9]{{1,{scale}}})?$"


def _to_decimal(text: pl.Expr, scale: int) -> pl.Expr:
    return (
        pl.when(text.str.contains(_decimal_shape(scale)))
        .then(text.str.strip_prefix("+").cast(pl.Decimal(38, scale), strict=False))
        .otherwise(None)
    )


def _cast(name: str, operation: Cast) -> _Conversion:
    text = _stripped(name)
    match operation.to:
        case "text":
            value = pl.col(name).cast(pl.String)
            return _Conversion(name, value, pl.lit(None, dtype=pl.String))
        case "integer":
            value = (
                pl.when(text.str.contains(_INTEGER))
                .then(text.str.strip_prefix("+").cast(pl.Int64, strict=False))
                .otherwise(None)
            )
            return _failed(name, text, value, "cast_integer")
        case "decimal":
            return _failed(name, text, _to_decimal(text, operation.scale or 0), "cast_decimal")
        case _:
            lowered = text.str.to_lowercase()
            truthy = [v.strip().lower() for v in operation.true_values]
            falsy = [v.strip().lower() for v in operation.false_values]
            value = (
                pl.when(lowered.is_in(truthy))
                .then(pl.lit(value=True))
                .when(lowered.is_in(falsy))
                .then(pl.lit(value=False))
                .otherwise(pl.lit(None, dtype=pl.Boolean))
            )
            return _failed(name, text, value, "cast_boolean")


def _parse_date(name: str, formats: list[str]) -> _Conversion:
    text = _stripped(name)
    value = pl.coalesce([text.str.to_date(fmt, strict=False) for fmt in formats])
    return _failed(name, text, value, "parse_date")


def _parse_datetime(name: str, operation: ParseDatetime) -> _Conversion:
    text = _stripped(name)
    parsed = pl.coalesce(
        [text.str.to_datetime(fmt, strict=False, time_unit="us") for fmt in operation.formats]
    )
    if operation.source_zone is None:
        return _failed(name, text, parsed.dt.convert_time_zone("UTC"), "parse_datetime")
    zone = operation.source_zone
    exact = parsed.dt.replace_time_zone(zone, ambiguous="null", non_existent="null")
    earliest = parsed.dt.replace_time_zone(zone, ambiguous="earliest", non_existent="null")
    reason = (
        pl.when(~_blank(text) & parsed.is_null())
        .then(pl.lit("parse_datetime"))
        .when(parsed.is_not_null() & earliest.is_null())
        .then(pl.lit("time_not_in_zone"))
        .when(earliest.is_not_null() & exact.is_null())
        .then(pl.lit("time_ambiguous_in_zone"))
    )
    return _Conversion(name, exact.dt.convert_time_zone("UTC"), reason)


def _parse_decimal(name: str, operation: ParseDecimal) -> _Conversion:
    text = _stripped(name)
    normal = text
    if operation.grouping_separator:
        normal = normal.str.replace_all(operation.grouping_separator, "", literal=True)
    if operation.decimal_separator == ",":
        normal = normal.str.replace_all(",", ".", literal=True)
    return _failed(name, text, _to_decimal(normal, operation.scale), "parse_decimal")


def _email(name: str, operation: NormalizeEmail) -> _Conversion:
    """A tidied address; a bad one fails with its reason, or is cleared when the step
    says so. A blank value is left as it is (INT-092)."""
    text = _stripped(name)
    problem = email_problem(text)
    tidy = tidy_email(text, whole=operation.lowercase == "whole")
    blank = _blank(text)
    if operation.if_bad == "clear":
        value = (
            pl.when(blank)
            .then(pl.col(name))
            .when(problem.is_null())
            .then(tidy)
            .otherwise(pl.lit(None, dtype=pl.String))
        )
        return _Conversion(name, value, pl.lit(None, dtype=pl.String))
    return _Conversion(name, pl.when(blank).then(pl.col(name)).otherwise(tidy), problem)


def _map(name: str, operation: MapValues) -> _Conversion:
    column = pl.col(name)
    keys = list(operation.mapping)
    mapped = column.replace_strict(
        keys,
        list(operation.mapping.values()),
        default=None if operation.unmapped == "null" else column,
        return_dtype=pl.String,
    )
    if operation.unmapped != "error":
        return _Conversion(name, mapped, pl.lit(None, dtype=pl.String))
    unmapped = ~_blank(column.str.strip_chars()) & ~column.is_in(keys)
    return _Conversion(name, mapped, pl.when(unmapped).then(pl.lit("unmapped_value")))


def schema_hash(path: Path) -> str:
    """Checksum of a table's column names and types; the names themselves are never
    stored."""
    schema = pl.read_parquet_schema(path)
    listing = [[name, str(dtype)] for name, dtype in schema.items()]
    return hashlib.sha256(json.dumps(listing).encode("utf-8")).hexdigest()


# PREP-04 exact duplicates


def _survivor_order(operation: DeduplicateExact) -> tuple[list[str], list[bool]]:
    """Sort columns and directions that put each group's survivor first; lineage breaks
    every tie."""
    if operation.order_by is not None:
        # The model allows order_by only with latest_by and earliest_by.
        return [operation.order_by, LINEAGE_COLUMN], [operation.survivor == "latest_by", False]
    if operation.survivor == "last":
        return [LINEAGE_COLUMN], [True]
    if operation.survivor == "most_complete":
        return [_FILLED, LINEAGE_COLUMN], [True, False]
    return [LINEAGE_COLUMN], [False]


def conflict_groups(source: Path, operation: DeduplicateExact) -> tuple[ConflictGroup, ...]:
    """The duplicate groups whose rows differ, for picking a survivor on the Prepare screen
    (INT-018): the row the survivor rule keeps, one row per version (at most
    ``MAX_GROUP_CHOICES``) plus the row picked by hand, the columns that differ, and the
    group's size and number of versions. At most ``MAX_CONFLICT_GROUPS``, earliest group
    first."""
    frame = pl.read_parquet(source)
    data = [name for name in frame.columns if name != LINEAGE_COLUMN]
    keys = list(operation.keys) if operation.keys is not None else data
    _require(frame.schema, keys)
    if not data or frame.height == 0:
        return ()
    if operation.order_by is not None:
        _require(frame.schema, [operation.order_by])
    keyed = (
        pl.all_horizontal(pl.col(name).is_not_null() for name in keys)
        if operation.keys is not None
        else pl.lit(value=True)
    )
    by, descending = _survivor_order(operation)
    work = frame.filter(keyed).with_columns(
        pl.struct(data).rank("dense").alias(_VARIANT),
        pl.sum_horizontal(pl.col(name).is_not_null() for name in data).alias(_FILLED),
    )
    work = work.filter(pl.col(_VARIANT).n_unique().over(keys) > 1)
    if work.height == 0:
        return ()
    work = work.sort(by, descending=descending, nulls_last=True).with_columns(
        pl.col(LINEAGE_COLUMN).first().over(keys).alias(GROUP_COLUMN),
        *[
            (pl.col(name).n_unique().over(keys) > 1).alias(f"{_VARIANT}:{i}")
            for i, name in enumerate(data)
        ],
    )
    picks = list(operation.keep_rows or ())
    first = "__dlpp_first_of_version"
    work = work.with_columns(
        (pl.col(LINEAGE_COLUMN) == pl.col(LINEAGE_COLUMN).min().over(_VARIANT)).alias(first)
    )
    summary = (
        work.group_by(GROUP_COLUMN)
        .agg(
            pl.len().alias("size"),
            pl.col(_VARIANT).n_unique().alias("versions"),
            pl.col(LINEAGE_COLUMN)
            .filter(pl.col(first))
            .sort()
            .head(MAX_GROUP_CHOICES)
            .alias("rows"),
            pl.col(LINEAGE_COLUMN)
            .filter(pl.col(LINEAGE_COLUMN).is_in(picks))
            .min()
            .alias("picked"),
            *[pl.col(f"{_VARIANT}:{i}").first() for i in range(len(data))],
        )
        .sort(GROUP_COLUMN)
        .head(MAX_CONFLICT_GROUPS)
    )
    groups: list[ConflictGroup] = []
    for record in summary.iter_rows(named=True):
        picked = None if record["picked"] is None else int(record["picked"])
        rows = {int(row) for row in record["rows"]} | ({picked} if picked is not None else set())
        groups.append(
            ConflictGroup(
                group_row=int(record[GROUP_COLUMN]),
                rows=tuple(sorted(rows)),
                columns=tuple(name for i, name in enumerate(data) if record[f"{_VARIANT}:{i}"]),
                picked=picked,
                size=int(record["size"]),
                versions=int(record["versions"]),
            )
        )
    return tuple(groups)
