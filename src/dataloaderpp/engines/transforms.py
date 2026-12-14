"""The transform engine (INT-015, PREP-01 to 03, PREP-05; INT-017, PREP-04; §7.2).

``apply_operation`` reads a parsed table from Parquet, applies one operation with Polars and
writes a new Parquet file. The lineage column ``__dlpp_row`` stays first and is never
changed. Where values can fail to convert, failing rows are found by comparing each value
with its conversion: a non-blank value whose conversion is null has failed. Under
``block`` nothing is written; under ``quarantine`` failing rows, as they were, go to a
second file with the first failing column's name and a reason code; under ``skip`` they
are dropped and counted. Nulls and blank text never fail.

Exact duplicates (INT-017) never drop a row that differs from the one kept: identical
copies are removed and counted, and rows that share a key but differ elsewhere either block
the run or go to the quarantine file with their group's survivor row number.

Columns marked ``exclude_from_payload`` (INT-019) are listed, in table order, under
``PAYLOAD_EXCLUDED_KEY`` in the Parquet file's metadata, so the marks belong to the artifact
and its checksum. Every operation carries them forward: a rename renames the mark, a
dropped column loses it, and a column made from a marked column is marked too. A table with
no marks has no such key, so its bytes are as before.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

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
    ConvertTimeZone,
    DeduplicateExact,
    DeriveCopy,
    ErrorStrategy,
    Exclude,
    ExcludeFromPayload,
    FillNull,
    FilterRows,
    MapValues,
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
    TransformDuplicateConflictError,
    TransformFillTypeError,
    TransformResult,
    Trim,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

FAILED_COLUMN: Final = "__dlpp_failed_column"
REASON_COLUMN: Final = "__dlpp_reason"
GROUP_COLUMN: Final = "__dlpp_duplicate_group"
PAYLOAD_EXCLUDED_KEY: Final = "dataloaderpp.exclude_from_payload"
_REASON_PREFIX: Final = "__dlpp_reason_"
_VARIANT: Final = "__dlpp_variant"
_RANK: Final = "__dlpp_rank"
_FILLED: Final = "__dlpp_filled"
_PICK: Final = "__dlpp_pick"
_PICKED: Final = "__dlpp_picked"
_INTEGER: Final = r"^[+-]?[0-9]+$"
_MARKS: Final[TypeAdapter[list[str]]] = TypeAdapter(list[str])


@dataclass
class _Outcome:
    """What an operation produced before failures are handled."""

    frame: pl.DataFrame
    changed: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    keep: pl.Series | None = None


@dataclass(frozen=True)
class _Conversion:
    """One column's converted value and, where it failed, a reason code."""

    column: str
    value: pl.Expr
    reason: pl.Expr


def apply_operation(
    source: Path, target: Path, quarantine: Path, operation: Operation
) -> TransformResult:
    """Apply ``operation`` to the table at ``source``; write ``target`` and, when rows were
    quarantined, ``quarantine``. Strategy ``skip`` is applied as given: the caller checks
    authorization."""
    target.unlink(missing_ok=True)
    quarantine.unlink(missing_ok=True)
    frame = pl.read_parquet(source)
    if not frame.columns or frame.columns[0] != LINEAGE_COLUMN:
        raise TransformColumnMissingError(LINEAGE_COLUMN)
    rows_in = frame.height
    marks = payload_excluded(source)
    if isinstance(operation, DeduplicateExact):
        kept, quarantined, deduplicated = _deduplicated(frame, operation, quarantine)
        _write(kept, target, marks)
        _keep_marks(quarantine, marks)
        return TransformResult(
            rows_in=rows_in,
            rows_out=kept.height,
            rows_quarantined=quarantined,
            rows_skipped=0,
            rows_filtered=0,
            rows_deduplicated=deduplicated,
            cells_changed=0,
        )
    quarantined = skipped = 0
    if isinstance(operation, Cast | ParseDate | ParseDatetime | ParseDecimal | MapValues):
        outcome, quarantined, skipped = _converted(frame, operation, quarantine)
    else:
        outcome = _structural(frame, operation)
    out = outcome.frame
    filtered = 0
    if outcome.keep is not None:
        before = out.height
        out = out.filter(outcome.keep)
        filtered = before - out.height
    _write(out, target, _marks_after(marks, operation))
    _keep_marks(quarantine, marks)
    return TransformResult(
        rows_in=rows_in,
        rows_out=out.height,
        rows_quarantined=quarantined,
        rows_skipped=skipped,
        rows_filtered=filtered,
        cells_changed=_cells_changed(frame, out, outcome),
    )


def _cells_changed(before: pl.DataFrame, after: pl.DataFrame, outcome: _Outcome) -> int:
    total = 0
    if outcome.changed and after.height:
        old = before.join(after.select(LINEAGE_COLUMN), on=LINEAGE_COLUMN, how="semi")
        for name in outcome.changed:
            differs = old[name].cast(pl.String).ne_missing(after[name].cast(pl.String))
            total += int(differs.sum())
    for name in outcome.new:
        total += after.height - after[name].null_count()
    return total


# Payload marks (INT-019)


def payload_excluded(path: Path) -> list[str]:
    """The columns of the table at ``path`` marked ``exclude_from_payload``, in table
    order; empty when none is marked."""
    raw = pl.read_parquet_metadata(path).get(PAYLOAD_EXCLUDED_KEY)
    return [] if raw is None else _MARKS.validate_json(raw)


def copy_rows(source: Path, target: Path, rows: int) -> None:
    """Write the first ``rows`` rows of the table at ``source`` to ``target``, with its
    marks (a recipe dry run's sample)."""
    _write(pl.read_parquet(source, n_rows=rows), target, payload_excluded(source))


def _write(frame: pl.DataFrame, path: Path, marks: list[str]) -> None:
    marked = set(marks)
    present = [name for name in frame.columns if name in marked]
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(present)} if present else None
    frame.write_parquet(path, metadata=metadata)


def _keep_marks(quarantine: Path, marks: list[str]) -> None:
    """A quarantine file holds the input's columns, so it keeps the input's marks."""
    if marks and quarantine.exists():
        _write(pl.read_parquet(quarantine), quarantine, marks)


def _marks_after(marks: list[str], operation: Operation) -> list[str]:
    """The marks after ``operation``; ``_write`` keeps only columns still in the table."""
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


def _require(frame: pl.DataFrame, names: list[str]) -> None:
    for name in names:
        if name not in frame.columns:
            raise TransformColumnMissingError(name)


def _require_text(frame: pl.DataFrame, names: list[str]) -> None:
    _require(frame, names)
    for name in names:
        if frame.schema[name] != pl.String:
            raise TransformColumnTypeError(name)


def _require_new(frame: pl.DataFrame, names: list[str]) -> None:
    for name in names:
        if name in frame.columns:
            raise TransformColumnExistsError(name)


def _check_zone(zone: str) -> None:
    try:
        pl.Series([None], dtype=pl.Datetime("us")).dt.replace_time_zone(zone)
    except ComputeError, InvalidOperationError:
        raise TransformBadZoneError from None


def _insert_after(frame: pl.DataFrame, anchor: str, added: pl.DataFrame) -> pl.DataFrame:
    position = frame.columns.index(anchor) + 1
    columns = [*frame.columns[:position], *added.columns, *frame.columns[position:]]
    return pl.concat([frame, added], how="horizontal").select(columns)


def _evaluate(frame: pl.DataFrame, exprs: list[pl.Expr]) -> pl.DataFrame:
    """Evaluate expressions that may hold a pattern the engine cannot run."""
    try:
        return frame.with_columns(exprs)
    except ComputeError:
        raise TransformBadPatternError from None


# Operations that cannot fail


def _structural(frame: pl.DataFrame, operation: Operation) -> _Outcome:  # noqa: C901
    match operation:
        case Trim(columns=cols):
            return _text(frame, cols, lambda c: c.str.strip_chars())
        case CollapseWhitespace(columns=cols):
            return _text(frame, cols, lambda c: c.str.strip_chars().str.replace_all(r"\s+", " "))
        case ChangeCase(columns=cols, case=case):
            cases: dict[str, Callable[[pl.Expr], pl.Expr]] = {
                "upper": lambda c: c.str.to_uppercase(),
                "lower": lambda c: c.str.to_lowercase(),
                "title": lambda c: c.str.to_lowercase().str.to_titlecase(),
            }
            return _text(frame, cols, cases[case])
        case Replace(columns=cols, find=find, replace_with=repl):
            return _text(frame, cols, lambda c: c.str.replace_all(find, repl, literal=True))
        case RegexReplace(columns=cols, pattern=pattern, replace_with=repl):
            _require_text(frame, cols)
            out = _evaluate(frame, [pl.col(c).str.replace_all(pattern, repl) for c in cols])
            return _Outcome(out, changed=list(cols))
        case BlankToNull(columns=cols):
            return _text(
                frame,
                cols,
                lambda c: pl.when(c.str.strip_chars() == "").then(None).otherwise(c),
            )
        case Split():
            return _split(frame, operation)
        case Concatenate():
            return _concatenate(frame, operation)
        case Rename(mapping=mapping):
            _require(frame, list(mapping))
            names = [mapping.get(name, name) for name in frame.columns]
            for target in mapping.values():
                if names.count(target) > 1:
                    raise TransformColumnExistsError(target)
            return _Outcome(frame.rename(mapping))
        case Reorder(columns=cols):
            _require(frame, cols)
            rest = [c for c in frame.columns[1:] if c not in cols]
            return _Outcome(frame.select([LINEAGE_COLUMN, *cols, *rest]))
        case Exclude(columns=cols):
            _require(frame, cols)
            return _Outcome(frame.drop(cols))
        case DeriveCopy(column=column, into=into):
            _require(frame, [column])
            _require_new(frame, [into])
            return _Outcome(
                _insert_after(frame, column, frame.select(pl.col(column).alias(into))), new=[into]
            )
        case FillNull():
            return _fill(frame, operation)
        case FilterRows():
            return _filter(frame, operation)
        case NullColumns(columns=cols):
            _require(frame, cols)
            out = frame.with_columns(pl.lit(None, dtype=frame.schema[c]).alias(c) for c in cols)
            return _Outcome(out, changed=list(cols))
        case ExcludeFromPayload(columns=cols):
            _require(frame, cols)
            return _Outcome(frame)
        case ConvertTimeZone(columns=cols, to_zone=zone):
            _require(frame, cols)
            for name in cols:
                dtype = frame.schema[name]
                if not isinstance(dtype, pl.Datetime) or dtype.time_zone is None:
                    raise TransformColumnTypeError(name)
            _check_zone(zone)
            out = frame.with_columns(pl.col(c).dt.convert_time_zone(zone) for c in cols)
            return _Outcome(out)
    raise AssertionError(operation)  # pragma: no cover - every operation is matched above


def _text(frame: pl.DataFrame, cols: list[str], fn: Callable[[pl.Expr], pl.Expr]) -> _Outcome:
    _require_text(frame, cols)
    return _Outcome(frame.with_columns(fn(pl.col(c)).alias(c) for c in cols), changed=list(cols))


def _split(frame: pl.DataFrame, operation: Split) -> _Outcome:
    _require_text(frame, [operation.column])
    _require_new(frame, operation.into)
    pieces = frame.select(
        pl.col(operation.column).str.splitn(operation.separator, len(operation.into))
    ).unnest(operation.column)
    pieces.columns = list(operation.into)
    return _Outcome(_insert_after(frame, operation.column, pieces), new=list(operation.into))


def _concatenate(frame: pl.DataFrame, operation: Concatenate) -> _Outcome:
    _require(frame, operation.columns)
    _require_new(frame, [operation.into])
    parts = [pl.col(c).cast(pl.String) for c in operation.columns]
    joined = pl.concat_str(
        parts, separator=operation.separator, ignore_nulls=operation.nulls == "skip"
    )
    all_null = pl.all_horizontal(p.is_null() for p in parts)
    value = pl.when(all_null).then(None).otherwise(joined).alias(operation.into)
    return _Outcome(frame.with_columns(value), new=[operation.into])


def _fill(frame: pl.DataFrame, operation: FillNull) -> _Outcome:
    _require(frame, operation.columns)
    exprs = []
    for name in operation.columns:
        dtype = frame.schema[name]
        try:
            value = pl.Series([operation.value]).cast(dtype, strict=True)
        except ComputeError, InvalidOperationError:
            raise TransformFillTypeError(name) from None
        exprs.append(pl.col(name).fill_null(pl.lit(value[0], dtype=dtype)))
    return _Outcome(frame.with_columns(exprs), changed=list(operation.columns))


def _filter(frame: pl.DataFrame, operation: FilterRows) -> _Outcome:
    _require(frame, [c.column for c in operation.conditions])
    tests = []
    for condition in operation.conditions:
        column = pl.col(condition.column)
        text = column.cast(pl.String)
        value = condition.value or ""
        match condition.test:
            case "is_null":
                test = column.is_null()
            case "not_null":
                test = column.is_not_null()
            case "equals":
                test = (text == value).fill_null(value=False)
            case "not_equals":
                test = (text != value).fill_null(value=False)
            case "matches":
                test = text.str.contains(value).fill_null(value=False)
            case _:
                test = (~text.str.contains(value)).fill_null(value=False)
        tests.append(test)
    joined = pl.all_horizontal(tests) if operation.join == "all" else pl.any_horizontal(tests)
    if not operation.keep:
        joined = ~joined
    try:
        keep = frame.select(joined.alias("keep"))["keep"]
    except ComputeError:
        raise TransformBadPatternError from None
    return _Outcome(frame, keep=keep)


# Operations that can fail


def _converted(
    frame: pl.DataFrame,
    operation: Cast | ParseDate | ParseDatetime | ParseDecimal | MapValues,
    quarantine: Path,
) -> tuple[_Outcome, int, int]:
    conversions = _conversions(frame, operation)
    reason_names = [f"{_REASON_PREFIX}{i}" for i in range(len(conversions))]
    failed_column = pl.coalesce(
        [
            pl.when(pl.col(name).is_not_null()).then(pl.lit(conv.column))
            for name, conv in zip(reason_names, conversions, strict=True)
        ]
    )
    flagged = frame.with_columns(
        conv.reason.alias(name) for name, conv in zip(reason_names, conversions, strict=True)
    ).with_columns(
        failed_column.alias(FAILED_COLUMN),
        pl.coalesce([pl.col(n) for n in reason_names]).alias(REASON_COLUMN),
    )
    failing = flagged[REASON_COLUMN].is_not_null()
    count = int(failing.sum())
    quarantined = skipped = 0
    if count:
        if operation.on_error is ErrorStrategy.BLOCK:
            rows = flagged.filter(failing)[LINEAGE_COLUMN].head(10).to_list()
            raise TransformBlockedError(count, rows)
        if operation.on_error is ErrorStrategy.QUARANTINE:
            flagged.filter(failing).select(
                [*frame.columns, FAILED_COLUMN, REASON_COLUMN]
            ).write_parquet(quarantine)
            quarantined = count
        else:
            skipped = count
    survivors = frame.filter(~failing)
    out = survivors.with_columns(conv.value.alias(conv.column) for conv in conversions)
    return _Outcome(out, changed=[c.column for c in conversions]), quarantined, skipped


def _conversions(
    frame: pl.DataFrame, operation: Cast | ParseDate | ParseDatetime | ParseDecimal | MapValues
) -> list[_Conversion]:
    match operation:
        case Cast():
            _require(frame, operation.columns)
            return [_cast(name, operation) for name in operation.columns]
        case ParseDate(columns=cols, formats=formats):
            _require_text(frame, cols)
            return [_parse_date(name, formats) for name in cols]
        case ParseDatetime():
            _require_text(frame, operation.columns)
            if operation.source_zone is not None:
                _check_zone(operation.source_zone)
            return [_parse_datetime(name, operation) for name in operation.columns]
        case ParseDecimal():
            _require_text(frame, operation.columns)
            return [_parse_decimal(name, operation) for name in operation.columns]
        case MapValues():
            _require_text(frame, operation.columns)
            return [_map(name, operation) for name in operation.columns]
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


def _deduplicated(
    frame: pl.DataFrame, operation: DeduplicateExact, quarantine: Path
) -> tuple[pl.DataFrame, int, int]:
    """Return the kept rows in input order, the number set aside and the number of
    identical copies removed."""
    data = [name for name in frame.columns if name != LINEAGE_COLUMN]
    keys = list(operation.keys) if operation.keys is not None else data
    _require(frame, keys)
    if operation.order_by is not None:
        _require(frame, [operation.order_by])
        dtype = frame.schema[operation.order_by]
        if not (dtype.is_numeric() or dtype.is_temporal()):
            raise TransformColumnTypeError(operation.order_by)
    if not data or frame.height == 0:
        return frame, 0, 0
    keyed = (
        pl.all_horizontal(pl.col(name).is_not_null() for name in keys)
        if operation.keys is not None
        else pl.lit(value=True)
    )
    by, descending = _survivor_order(operation)
    first = pl.col(_RANK) == 0
    picks = list(operation.keep_rows or ())
    # A hand-picked row counts only inside a conflicting group; the earliest pick of a
    # group sorts first, ahead of the survivor rule.
    variant = pl.struct(data).rank("dense")
    conflict_now = variant.n_unique().over(keys) > 1
    pick_order = (
        pl.when(conflict_now & pl.col(LINEAGE_COLUMN).is_in(picks))
        .then(pl.col(LINEAGE_COLUMN))
        .otherwise(None)
    )
    ranked = (
        frame.filter(keyed)
        .with_columns(
            variant.alias(_VARIANT),
            pl.sum_horizontal(pl.col(name).is_not_null() for name in data).alias(_FILLED),
            pick_order.alias(_PICK),
        )
        .sort([_PICK, *by], descending=[False, *descending], nulls_last=True)
        .with_columns(pl.int_range(pl.len()).over(keys).alias(_RANK))
        .with_columns(
            pl.col(LINEAGE_COLUMN).filter(first).first().over(keys).alias(GROUP_COLUMN),
            (pl.col(_VARIANT).n_unique().over(keys) > 1).alias("__dlpp_conflict"),
            (pl.col(_VARIANT) == pl.col(_VARIANT).filter(first).first().over(keys)).alias(
                "__dlpp_same"
            ),
            pl.col(_PICK).is_not_null().any().over(keys).alias(_PICKED),
            pl.coalesce(
                [
                    pl.when(pl.col(name).n_unique().over(keys) > 1).then(pl.lit(name))
                    for name in data
                ]
            ).alias(FAILED_COLUMN),
        )
        .sort(LINEAGE_COLUMN)
    )
    conflict = pl.col("__dlpp_conflict")
    picked = pl.col(_PICKED)
    not_survivor = conflict & ~pl.col("__dlpp_same")
    conflicting = ranked.filter(conflict & ~picked)
    if conflicting.height and operation.on_conflict == "block":
        rows = conflicting[LINEAGE_COLUMN].head(10).to_list()
        raise TransformDuplicateConflictError(conflicting.height, rows)
    if operation.on_conflict == "quarantine":
        aside = (conflict & ~picked) | (picked & not_survivor)
        kept = first & (~conflict | picked)
        reason = (
            pl.when(picked)
            .then(pl.lit("duplicate_not_survivor"))
            .otherwise(pl.lit("duplicate_conflict"))
        )
    else:
        aside = not_survivor
        kept = first
        reason = pl.lit("duplicate_not_survivor")
    held = ranked.filter(aside)
    if held.height:
        held.with_columns(reason.alias(REASON_COLUMN)).select(
            [*frame.columns, FAILED_COLUMN, REASON_COLUMN, GROUP_COLUMN]
        ).write_parquet(quarantine)
    out = pl.concat([frame.filter(~keyed), ranked.filter(kept).select(frame.columns)]).sort(
        LINEAGE_COLUMN
    )
    return out, held.height, frame.height - out.height - held.height


def conflict_groups(source: Path, operation: DeduplicateExact) -> tuple[ConflictGroup, ...]:
    """The duplicate groups whose rows differ, for picking a survivor on the Prepare screen
    (INT-018): the row the survivor rule keeps, one row per version (at most
    ``MAX_GROUP_CHOICES``) plus the row picked by hand, the columns that differ, and the
    group's size and number of versions. At most ``MAX_CONFLICT_GROUPS``, earliest group
    first."""
    frame = pl.read_parquet(source)
    data = [name for name in frame.columns if name != LINEAGE_COLUMN]
    keys = list(operation.keys) if operation.keys is not None else data
    _require(frame, keys)
    if not data or frame.height == 0:
        return ()
    if operation.order_by is not None:
        _require(frame, [operation.order_by])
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
