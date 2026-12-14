# Every name and path in the SQL here goes through _name or _text, and picks are integers.
# ruff: noqa: S608
"""Exact duplicates out of core (INT-053; INT-017, PREP-04, §7.1).

The rules are INT-017's (see ``engines/transforms``): identical copies are removed and
counted; rows that share a key but differ elsewhere block the run, go to the quarantine
file, or lose to the survivor; a row picked by hand wins inside a conflicting group.

DuckDB decides, because its window and sort operators spill to the workspace's ``tmp/``
when memory is short: it reads the input where it is and writes only row numbers and the
quarantine columns (failed column, reason, group) to two small Parquet files beside the
target. Polars then streams the input once for the kept rows (an anti join on the rows to
drop) and once for the quarantine rows (an inner join), both keeping file order, so column
types and payload marks are exactly the input's. The helper files are removed afterwards.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import duckdb
import polars as pl

from dataloaderpp.core.transforms import (
    DeduplicateExact,
    TransformColumnMissingError,
    TransformColumnTypeError,
    TransformDuplicateCheckError,
    TransformDuplicateConflictError,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.row_groups import row_group_rows

FAILED_COLUMN: Final = "__dlpp_failed_column"
REASON_COLUMN: Final = "__dlpp_reason"
GROUP_COLUMN: Final = "__dlpp_duplicate_group"
_NARROW: Final = "__dlpp_dedup_narrow"
_GROUPS: Final = "__dlpp_dedup_groups"
_DECISIONS: Final = "__dlpp_dedup_decisions"
_FAILED: Final = "__dlpp_dedup_failed"
_FIRST_ROWS: Final = 10


@dataclass(frozen=True, slots=True)
class DedupCounts:
    rows_in: int
    rows_out: int
    rows_quarantined: int
    rows_deduplicated: int


def _name(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _order(operation: DeduplicateExact) -> list[str]:
    """ORDER BY terms that put each group's survivor first; nulls last, lineage breaks ties
    (the same order as INT-017's Polars sort)."""
    lineage = _name(LINEAGE_COLUMN)
    if operation.order_by is not None:
        direction = "DESC" if operation.survivor == "latest_by" else "ASC"
        return [f"{_name(operation.order_by)} {direction} NULLS LAST", f"{lineage} ASC"]
    if operation.survivor == "last":
        return [f"{lineage} DESC"]
    if operation.survivor == "most_complete":
        return ["__dlpp_filled DESC", f"{lineage} ASC"]
    return [f"{lineage} ASC"]


@contextlib.contextmanager
def _connection(
    con: duckdb.DuckDBPyConnection | None, spill: Path
) -> Iterator[duckdb.DuckDBPyConnection]:
    if con is not None:
        yield con
        return
    own = duckdb.connect(
        config={
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "temp_directory": str(spill),
        }
    )
    try:
        yield own
    finally:
        own.close()


def _checked(schema: pl.Schema, operation: DeduplicateExact) -> tuple[list[str], list[str] | None]:
    data = [name for name in schema.names() if name != LINEAGE_COLUMN]
    keys = list(operation.keys) if operation.keys is not None else None
    for name in keys or ():
        if name not in schema:
            raise TransformColumnMissingError(name)
    if operation.order_by is not None:
        if operation.order_by not in schema:
            raise TransformColumnMissingError(operation.order_by)
        dtype = schema[operation.order_by]
        if not (dtype.is_numeric() or dtype.is_temporal()):
            raise TransformColumnTypeError(operation.order_by)
    return data, keys


def _decide(
    con: duckdb.DuckDBPyConnection,
    source: Path,
    operation: DeduplicateExact,
    data: list[str],
    keys: list[str] | None,
) -> None:
    """Fill the decisions table: one row per keyed input row with its group, whether the
    group conflicts or holds a pick, and whether the row is the survivor or equals it.

    Only narrow columns go through the window operators: the row number, the key columns,
    the order column and a 64-bit hash of the whole row. A row counts as equal to its
    survivor when the hashes match; ``_verify`` then compares every such row with its
    survivor value by value, so a hash collision can never drop a row that differs. With no
    business key the whole row is the key, so groups are rows with the same hash and never
    conflict."""
    lineage = _name(LINEAGE_COLUMN)
    scan = f"read_parquet({_text(str(source))})"
    version = _version(data)
    filled = _total([f"({_name(d)} IS NOT NULL)::INTEGER" for d in data])
    extra = [operation.order_by] if operation.order_by is not None else []
    if keys is not None:
        carried = list(dict.fromkeys([*keys, *extra]))
        keyed = " AND ".join(f"{_name(k)} IS NOT NULL" for k in keys)
    else:
        carried = list(dict.fromkeys(extra))
        keyed = "true"
    columns = ", ".join([lineage, *(_name(c) for c in carried)])
    picks = ", ".join(str(int(row)) for row in operation.keep_rows or ())
    in_picks = f"{lineage} IN ({picks})" if picks else "false"
    order = ", ".join(["__dlpp_pick ASC NULLS LAST", *_order(operation)])
    whole = "ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING"
    for table in (_DECISIONS, _NARROW, _GROUPS):
        con.execute(f"DROP TABLE IF EXISTS {table}")
    # Each step is a plain table so DuckDB can spill it; window operators only see narrow
    # columns, and the per-group facts come from a GROUP BY, which spills well.
    con.execute(
        f"CREATE TEMP TABLE {_NARROW} AS SELECT {columns}, {version} AS __dlpp_version, "
        f"{filled} AS __dlpp_filled FROM {scan} WHERE {keyed}"
    )
    if keys is not None:
        names = ", ".join(_name(k) for k in keys)
        con.execute(
            f"CREATE TEMP TABLE {_GROUPS} AS SELECT {names}, "
            f"count(DISTINCT __dlpp_version) > 1 AS __dlpp_conflict, "
            f"bool_or({in_picks}) AS __dlpp_has_pick FROM {_NARROW} GROUP BY {names}"
        )
        joined = (
            f"SELECT n.*, g.__dlpp_conflict, g.__dlpp_conflict AND g.__dlpp_has_pick "
            f"AS __dlpp_picked FROM {_NARROW} n JOIN {_GROUPS} g USING ({names})"
        )
        part = "PARTITION BY " + ", ".join(_name(k) for k in keys)
    else:
        joined = f"SELECT *, false AS __dlpp_conflict, false AS __dlpp_picked FROM {_NARROW}"
        part = "PARTITION BY __dlpp_version"
    con.execute(
        f"""
        CREATE TEMP TABLE {_DECISIONS} AS
        WITH facts AS (
            SELECT *, CASE WHEN __dlpp_conflict AND {in_picks} THEN {lineage} END AS __dlpp_pick
            FROM ({joined})
        )
        SELECT {lineage} AS row_number,
               first_value({lineage}) OVER survivor AS grp,
               __dlpp_conflict AS conflict,
               __dlpp_picked AS picked,
               row_number() OVER survivor = 1 AS is_first,
               __dlpp_version = first_value(__dlpp_version) OVER survivor AS is_same
        FROM facts
        WINDOW survivor AS ({part} ORDER BY {order} {whole})
        """
    )
    for table in (_NARROW, _GROUPS):
        con.execute(f"DROP TABLE IF EXISTS {table}")


def _total(terms: list[str]) -> str:
    """``a + b + c ...`` as a balanced tree, so a table of any width stays under DuckDB's
    expression depth limit of 1,000."""
    if len(terms) == 1:
        return terms[0]
    middle = len(terms) // 2
    return f"({_total(terms[:middle])} + {_total(terms[middle:])})"


def _version(data: list[str]) -> str:
    """A 64-bit hash of the whole row (nulls included), the only wide value the window
    operators see."""
    return "hash(row(" + ", ".join(_name(d) for d in data) + "))"


def _verify(con: duckdb.DuckDBPyConnection, source: Path, data: list[str], dropped: str) -> None:
    """Every row dropped as a copy must equal its group's survivor in every column."""
    scan = f"read_parquet({_text(str(source))})"
    lineage = _name(LINEAGE_COLUMN)
    left = "row(" + ", ".join(f"a.{_name(d)}" for d in data) + ")"
    right = "row(" + ", ".join(f"b.{_name(d)}" for d in data) + ")"
    found = con.execute(
        f"""
        SELECT count(*) FROM {_DECISIONS} d
        JOIN {scan} a ON a.{lineage} = d.row_number
        JOIN {scan} b ON b.{lineage} = d.grp
        WHERE {dropped} AND {left} IS DISTINCT FROM {right}
        """
    ).fetchone()
    if found and int(found[0]):
        raise TransformDuplicateCheckError


def _failed_columns(
    con: duckdb.DuckDBPyConnection, source: Path, data: list[str], aside: str
) -> None:
    """For each group with rows set aside, the first column (in table order) holding more
    than one value; a null counts as a value, as in Polars ``n_unique``.

    A column holds more than one value when its smallest and largest differ, or when it
    has both nulls and values. ``min`` and ``max`` keep one value per group and spill to
    disk; ``count(DISTINCT ...)`` keeps every value and ran out of memory at 1M x 300."""
    scan = f"read_parquet({_text(str(source))})"
    lineage = _name(LINEAGE_COLUMN)
    tests = ", ".join(
        f"CASE WHEN min(s.{(c := _name(d))}) IS DISTINCT FROM max(s.{c}) "
        f"OR count(s.{c}) NOT IN (0, count(*)) THEN {_text(d)} END"
        for d in data
    )
    con.execute(f"DROP TABLE IF EXISTS {_FAILED}")
    found = con.execute(f"SELECT count(*) FROM {_DECISIONS} WHERE {aside}").fetchone()
    if not found or not int(found[0]):
        con.execute(
            f"CREATE TEMP TABLE {_FAILED} AS "
            f"SELECT grp, NULL::VARCHAR AS failed FROM {_DECISIONS} WHERE false"
        )
        return
    con.execute(
        f"""
        CREATE TEMP TABLE {_FAILED} AS
        SELECT d.grp, coalesce({tests}) AS failed
        FROM {scan} s JOIN {_DECISIONS} d ON s.{lineage} = d.row_number
        WHERE d.grp IN (SELECT grp FROM {_DECISIONS} WHERE {aside})
        GROUP BY d.grp
        """
    )


def deduplicate(
    source: Path,
    target: Path,
    quarantine: Path,
    operation: DeduplicateExact,
    metadata: dict[str, str] | None,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
) -> DedupCounts:
    """Apply ``operation`` to the table at ``source``; write ``target`` and, when rows were
    set aside, ``quarantine``. Both files carry ``metadata`` (the input's payload marks):
    the target has the input's columns and the quarantine file adds three."""
    scan = pl.scan_parquet(source, glob=False)
    schema = scan.collect_schema()
    data, keys = _checked(schema, operation)
    rows_in = int(scan.select(pl.len()).collect(engine="streaming").item())
    columns = schema.names()
    rows = row_group_rows(len(columns))
    if not data or rows_in == 0:
        scan.sink_parquet(target, metadata=metadata, row_group_size=rows, engine="streaming")
        return DedupCounts(rows_in, rows_in, 0, 0)
    token = uuid.uuid4().hex
    drop_file = target.with_name(f"{target.name}.{token}.drop.parquet")
    aside_file = target.with_name(f"{target.name}.{token}.aside.parquet")
    if operation.on_conflict == "quarantine":
        aside = "(conflict AND NOT picked) OR (picked AND conflict AND NOT is_same)"
        kept = "is_first AND (NOT conflict OR picked)"
        reason = "CASE WHEN picked THEN 'duplicate_not_survivor' ELSE 'duplicate_conflict' END"
    else:
        aside = "conflict AND NOT is_same"
        kept = "is_first"
        reason = "'duplicate_not_survivor'"
    try:
        with _connection(con, target.parent) as db:
            try:
                _decide(db, source, operation, data, keys)
                if operation.on_conflict == "block":
                    blocked = db.execute(
                        f"SELECT count(*), list(row_number ORDER BY row_number)[1:{_FIRST_ROWS}] "
                        f"FROM {_DECISIONS} WHERE conflict AND NOT picked"
                    ).fetchone()
                    if blocked and int(blocked[0]):
                        raise TransformDuplicateConflictError(
                            int(blocked[0]), [int(r) for r in blocked[1]]
                        )
                _verify(db, source, data, f"NOT ({kept}) AND NOT ({aside})")
                _failed_columns(db, source, data, aside)
                db.execute(
                    f"COPY (SELECT row_number AS {_name(LINEAGE_COLUMN)} FROM {_DECISIONS} "
                    f"WHERE NOT ({kept}) ORDER BY row_number) "
                    f"TO {_text(str(drop_file))} (FORMAT parquet)"
                )
                db.execute(
                    f"COPY (SELECT d.row_number AS {_name(LINEAGE_COLUMN)}, "
                    f"f.failed AS {_name(FAILED_COLUMN)}, {reason} AS {_name(REASON_COLUMN)}, "
                    f"d.grp AS {_name(GROUP_COLUMN)} "
                    f"FROM {_DECISIONS} d JOIN {_FAILED} f USING (grp) "
                    f"WHERE {aside} ORDER BY d.row_number) "
                    f"TO {_text(str(aside_file))} (FORMAT parquet)"
                )
            finally:
                db.execute(f"DROP TABLE IF EXISTS {_DECISIONS}")
                db.execute(f"DROP TABLE IF EXISTS {_FAILED}")
        lineage_type = schema[LINEAGE_COLUMN]
        drop = pl.scan_parquet(drop_file, glob=False).select(
            pl.col(LINEAGE_COLUMN).cast(lineage_type)
        )
        held = pl.scan_parquet(aside_file, glob=False).with_columns(
            pl.col(LINEAGE_COLUMN).cast(lineage_type),
            pl.col(GROUP_COLUMN).cast(lineage_type),
        )
        dropped = int(drop.select(pl.len()).collect(engine="streaming").item())
        set_aside = int(held.select(pl.len()).collect(engine="streaming").item())
        scan.join(drop, on=LINEAGE_COLUMN, how="anti", maintain_order="left").sink_parquet(
            target, metadata=metadata, row_group_size=rows, engine="streaming"
        )
        if set_aside:
            scan.join(held, on=LINEAGE_COLUMN, how="inner", maintain_order="left").select(
                [*columns, FAILED_COLUMN, REASON_COLUMN, GROUP_COLUMN]
            ).sink_parquet(
                quarantine,
                metadata=metadata,
                row_group_size=row_group_rows(len(columns) + 3),
                engine="streaming",
            )
    except BaseException:
        target.unlink(missing_ok=True)
        quarantine.unlink(missing_ok=True)
        raise
    finally:
        drop_file.unlink(missing_ok=True)
        aside_file.unlink(missing_ok=True)
    return DedupCounts(
        rows_in=rows_in,
        rows_out=rows_in - dropped,
        rows_quarantined=set_aside,
        rows_deduplicated=dropped - set_aside,
    )
