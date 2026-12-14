"""Profiling engine (INT-011, EXP-03 to EXP-06, SPEC §6 and §14).

``profile_table`` profiles a parsed table from INT-009 (a Parquet file whose first column is
the lineage column and whose other columns are text) in the workspace's DuckDB.

Row, null and blank counts are one exact scan of the whole table. Everything else (types,
distinct and duplicate counts, lengths, summaries, top values) is exact, or computed on a
sample of ``sample_rows`` rows when the table is larger. The sample is the rows with the
smallest hash of their lineage number, so the same table always gives the same sample, on
any thread count. Results carry no record value unless ``include_values`` is on.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, Final, Literal

import duckdb

from dataloaderpp.core.profiling import (
    ColumnFlag,
    ColumnProfile,
    DatasetProfile,
    InferredType,
    Method,
    NumericSummary,
    ProfileNotATableError,
    ProfileOptions,
    ValueCount,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

_SAMPLE: Final = "__dlpp_profile_sample"
#: Columns whose null and blank counts one query computes (INT-052). One query over
#: every column of a wide table holds far more memory than a few smaller ones.
COUNT_BATCH: Final = 25
_MIN_FOR_SHAPE: Final = 10  # candidate ID and high cardinality need at least this many values
_MIXED_SHARE: Final = 0.5
_DIGITS: Final = 9

_NON_BLANK: Final = "v IS NOT NULL AND trim(v) <> ''"
_PATTERNS: Final[dict[InferredType, str]] = {
    InferredType.BOOLEAN: "lower(trim(v)) IN ('true', 'false')",
    InferredType.INTEGER: (
        "regexp_full_match(trim(v), '[+-]?[0-9]+') AND TRY_CAST(trim(v) AS BIGINT) IS NOT NULL"
    ),
    InferredType.DECIMAL: (
        "regexp_full_match(trim(v), '[+-]?([0-9]+[.]?[0-9]*|[.][0-9]+)([eE][+-]?[0-9]+)?') "
        "AND isfinite(TRY_CAST(trim(v) AS DOUBLE))"
    ),
    InferredType.DATE: (
        "regexp_full_match(trim(v), '[0-9]{4}-[0-9]{2}-[0-9]{2}') "
        "AND TRY_CAST(trim(v) AS DATE) IS NOT NULL"
    ),
    InferredType.DATETIME: (
        "regexp_full_match(trim(v), "
        "'[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}([.][0-9]+)?)?') "
        "AND TRY_CAST(trim(v) AS TIMESTAMP) IS NOT NULL"
    ),
}
_SALESFORCE_ID: Final = (
    "regexp_full_match(v, '[A-Za-z0-9]{15}([A-Za-z0-9]{3})?') AND regexp_matches(v, '[0-9]')"
)


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _round(value: Any) -> float | None:
    return None if value is None else round(float(value), _DIGITS)


def _columns(con: duckdb.DuckDBPyConnection, base: str) -> tuple[str, ...]:
    described = con.execute(f"DESCRIBE SELECT * FROM {base}").fetchall()  # noqa: S608 - quoted path
    names = tuple(str(row[0]) for row in described)
    if not names or names[0] != LINEAGE_COLUMN:
        raise ProfileNotATableError
    return names[1:]


def _exact_counts(
    con: duckdb.DuckDBPyConnection, base: str, columns: tuple[str, ...]
) -> tuple[int, list[tuple[int, int]]]:
    """Rows, and nulls and blanks per column, ``COUNT_BATCH`` columns per query."""
    rows = 0
    counts: list[tuple[int, int]] = []
    for start in range(0, max(len(columns), 1), COUNT_BATCH):
        batch = columns[start : start + COUNT_BATCH]
        parts = ["count(*)"]
        for name in batch:
            column = _ident(name)
            parts.append(f"count(*) FILTER (WHERE {column} IS NULL)")
            parts.append(f"count(*) FILTER (WHERE {column} IS NOT NULL AND trim({column}) = '')")
        row = con.execute(f"SELECT {', '.join(parts)} FROM {base}").fetchone()  # noqa: S608 - quoted names
        if row is None:
            return 0, [(0, 0) for _ in columns]
        rows = int(row[0])
        counts.extend((int(row[1 + 2 * i]), int(row[2 + 2 * i])) for i in range(len(batch)))
    return rows, counts


def _duplicate_rows(con: duckdb.DuckDBPyConnection, base: str, columns: tuple[str, ...]) -> int:
    """Rows that repeat an earlier row. Rows are grouped by a hash of the whole row
    first, and only rows that share a hash are compared value by value, so a wide
    table is not held in memory to find that it has no repeats."""
    if not columns:
        return 0
    names = ", ".join(_ident(name) for name in columns)
    shared = (
        f"(SELECT k FROM (SELECT hash({names}) AS k FROM {base}) GROUP BY k HAVING count(*) > 1)"  # noqa: S608 - quoted names
    )
    found = con.execute(f"SELECT count(*) FROM {shared}").fetchone()  # noqa: S608 - quoted names
    if not found or not found[0]:
        return 0
    candidates = f"(SELECT {names} FROM {base} WHERE hash({names}) IN {shared})"  # noqa: S608 - quoted names
    row = con.execute(
        f"SELECT count(*) - (SELECT count(*) FROM (SELECT DISTINCT {names} FROM {candidates})) "  # noqa: S608 - quoted names
        f"FROM {candidates}"
    ).fetchone()
    return int(row[0]) if row else 0


def _shape(con: duckdb.DuckDBPyConnection, source: str, name: str) -> dict[str, Any]:
    """One column's shape in one query. DuckDB reads only that column and runs the
    query in parallel; one query for many columns measured slower (INT-052)."""
    matches = ", ".join(
        f"count(*) FILTER (WHERE {pattern})" for pattern in (*_PATTERNS.values(), _SALESFORCE_ID)
    )
    row = con.execute(
        f"SELECT count(*), count(DISTINCT v), min(length(v)), max(length(v)), avg(length(v)), "  # noqa: S608 - quoted names
        f"{matches} FROM (SELECT {_ident(name)} AS v FROM {source}) WHERE {_NON_BLANK}"
    ).fetchone() or (0, 0, None, None, None, *([0] * (len(_PATTERNS) + 1)))
    kinds = list(_PATTERNS)
    return {
        "values": int(row[0]),
        "distinct": int(row[1]),
        "min_length": None if row[2] is None else int(row[2]),
        "max_length": None if row[3] is None else int(row[3]),
        "mean_length": _round(row[4]),
        "matches": {kind: int(row[5 + i]) for i, kind in enumerate(kinds)},
        "salesforce_ids": int(row[5 + len(kinds)]),
    }


def _infer(values: int, matches: dict[InferredType, int]) -> tuple[InferredType, float]:
    if values == 0:
        return InferredType.EMPTY, 1.0
    best, share = InferredType.TEXT, 0.0
    for kind, count in matches.items():  # narrowest first, so ties keep the narrower type
        if count / values > share:
            best, share = kind, count / values
    if share < _MIXED_SHARE:
        return InferredType.TEXT, 1.0
    return best, round(share, _DIGITS)


def _numeric(con: duckdb.DuckDBPyConnection, source: str, name: str) -> NumericSummary | None:
    row = con.execute(
        "SELECT min(x), max(x), avg(x), stddev_samp(x), quantile_cont(x, 0.25), "  # noqa: S608 - quoted names
        "quantile_cont(x, 0.5), quantile_cont(x, 0.75) FROM ("
        f"SELECT TRY_CAST(trim(v) AS DOUBLE) AS x FROM (SELECT {_ident(name)} AS v FROM {source}) "
        f"WHERE {_PATTERNS[InferredType.DECIMAL]})"
    ).fetchone()
    if row is None or row[0] is None:
        return None
    names = ("minimum", "maximum", "mean", "std", "p25", "p50", "p75")
    return NumericSummary.model_validate(
        {name: _round(value) for name, value in zip(names, row, strict=True)}
    )


def _iso(value: date | datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _range(
    con: duckdb.DuckDBPyConnection, source: str, name: str, kind: InferredType
) -> tuple[str | None, str | None]:
    cast = "DATE" if kind is InferredType.DATE else "TIMESTAMP"
    row = con.execute(
        f"SELECT min(x), max(x) FROM (SELECT TRY_CAST(trim(v) AS {cast}) AS x FROM "  # noqa: S608 - quoted names
        f"(SELECT {_ident(name)} AS v FROM {source}) WHERE {_PATTERNS[kind]})"
    ).fetchone()
    return (None, None) if row is None else (_iso(row[0]), _iso(row[1]))


def _top(
    con: duckdb.DuckDBPyConnection, source: str, name: str, limit: int
) -> tuple[ValueCount, ...]:
    rows = con.execute(
        f"SELECT v, count(*) AS n FROM (SELECT {_ident(name)} AS v FROM {source}) "  # noqa: S608 - quoted names
        f"WHERE {_NON_BLANK} GROUP BY v ORDER BY n DESC, v LIMIT {int(limit)}"
    ).fetchall()
    return tuple(ValueCount(value=str(value), count=int(count)) for value, count in rows)


def _flags(
    shape: dict[str, Any], kind: InferredType, share: float, missing: int, ratio: float
) -> tuple[ColumnFlag, ...]:
    values, distinct = shape["values"], shape["distinct"]
    flags: list[ColumnFlag] = []
    if values == 0:
        return (ColumnFlag.ALL_NULL,) if missing > 0 else ()
    if distinct == 1:
        flags.append(ColumnFlag.CONSTANT)
    if share < 1 and kind is not InferredType.TEXT:
        flags.append(ColumnFlag.MIXED_FORMAT)
    candidate = values >= _MIN_FOR_SHAPE and (
        (missing == 0 and distinct == values) or shape["salesforce_ids"] == values
    )
    if candidate:
        flags.append(ColumnFlag.CANDIDATE_ID)
    elif kind is InferredType.TEXT and values >= _MIN_FOR_SHAPE and distinct / values >= ratio:
        flags.append(ColumnFlag.HIGH_CARDINALITY)
    return tuple(flags)


def profile_table(
    con: duckdb.DuckDBPyConnection, table: Path, options: ProfileOptions
) -> DatasetProfile:
    """Profile the parsed table at ``table``. Typed columns (from a transform, INT-015)
    are profiled by their text form. Null and blank counts are computed ``COUNT_BATCH``
    columns per query; a light profile skips numeric summaries, date ranges and top values."""
    raw = f"read_parquet({_literal(str(table))})"
    columns = _columns(con, raw)
    as_text = ", ".join(f"CAST({_ident(n)} AS VARCHAR) AS {_ident(n)}" for n in columns)
    base = f"(SELECT {_ident(LINEAGE_COLUMN)}{', ' if columns else ''}{as_text} FROM {raw})"  # noqa: S608 - quoted names and path
    rows, missing = _exact_counts(con, base, columns)
    duplicate_rows = _duplicate_rows(con, base, columns)
    limit = options.sample_rows
    sampled = limit is not None and rows > limit
    method = Method(kind="sampled", sample_size=limit) if sampled else Method(kind="exact")
    wide = len(columns) > options.wide_columns
    depth: Literal["full", "light"] = (
        ("light" if wide else "full") if options.depth == "auto" else options.depth
    )
    full = depth == "full"
    source = base
    try:
        if sampled:
            lineage = _ident(LINEAGE_COLUMN)
            con.execute(
                f"CREATE OR REPLACE TEMP TABLE {_SAMPLE} AS SELECT * FROM {base} "  # noqa: S608 - quoted path
                f"ORDER BY hash({lineage}), {lineage} LIMIT {int(limit or 0)}"
            )
            source = _SAMPLE
        profiles = []
        for position, (name, (nulls, blanks)) in enumerate(zip(columns, missing, strict=True), 1):
            shape = _shape(con, source, name)
            kind, share = _infer(shape["values"], shape["matches"])
            numeric = (
                _numeric(con, source, name)
                if full and kind in (InferredType.INTEGER, InferredType.DECIMAL)
                else None
            )
            earliest, latest = (
                _range(con, source, name, kind)
                if full and kind in (InferredType.DATE, InferredType.DATETIME)
                else (None, None)
            )
            top = (
                _top(con, source, name, options.top_values)
                if full and options.include_values and options.top_values > 0
                else ()
            )
            profiles.append(
                ColumnProfile(
                    name=name,
                    position=position,
                    rows=rows,
                    nulls=nulls,
                    blanks=blanks,
                    inferred_type=kind,
                    type_share=share,
                    distinct=shape["distinct"],
                    duplicates=shape["values"] - shape["distinct"],
                    min_length=shape["min_length"],
                    max_length=shape["max_length"],
                    mean_length=shape["mean_length"],
                    numeric=numeric,
                    earliest=earliest,
                    latest=latest,
                    top_values=top,
                    flags=_flags(
                        shape, kind, share, nulls + blanks, options.high_cardinality_ratio
                    ),
                    method=method,
                )
            )
    finally:
        con.execute(f"DROP TABLE IF EXISTS {_SAMPLE}")
    return DatasetProfile(
        rows=rows,
        duplicate_rows=duplicate_rows,
        columns=tuple(profiles),
        method=method,
        include_values=options.include_values,
        depth=depth,
    )
