"""Read a Parquet file into a table with every value as text (INT-051, EXP-07, T-06).

The connection is the workspace's locked DuckDB (INT-007), so ``source`` and ``target`` must
sit inside the workspace's ``tmp/`` or ``artifacts/``. The file's declared uncompressed size
is checked from its metadata before any data is read; because dictionary encoding lets a
small file repeat a long value many times, the size of the text the table would hold is then
counted in one streaming pass before anything is written. Every column becomes text by fixed
rules; binary and nested columns are refused by position. DuckDB's own error text can quote
the file, so it never leaves this module.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import duckdb

from dataloaderpp.core.imports import (
    MAX_PARQUET_UNCOMPRESSED,
    ParquetInvalidError,
    ParquetReservedColumnError,
    ParquetTooLargeError,
    ParquetUnsupportedColumnError,
    ParsedParquet,
)
from dataloaderpp.core.transforms import is_reserved_name
from dataloaderpp.engines._names import unique_names
from dataloaderpp.engines.row_groups import row_group_rows

LINEAGE_COLUMN: Final = "__dlpp_row"
_CAST: Final = frozenset(
    {
        "VARCHAR",
        "UUID",
        "TINYINT",
        "SMALLINT",
        "INTEGER",
        "BIGINT",
        "HUGEINT",
        "UTINYINT",
        "USMALLINT",
        "UINTEGER",
        "UBIGINT",
        "UHUGEINT",
        "FLOAT",
        "DOUBLE",
        "DATE",
        "TIME",
        "INTERVAL",
    }
)
_LOCAL_TIMESTAMPS: Final = frozenset({"TIMESTAMP", "TIMESTAMP_S", "TIMESTAMP_MS", "TIMESTAMP_NS"})
_DECIMAL: Final = re.compile(r"DECIMAL\(\d+,\d+\)")


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _name(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _as_text(column: str, kind: str) -> str | None:
    """The SQL that turns one column into text, or None when its type is refused."""
    ref = _name(column)
    if kind in _CAST or _DECIMAL.fullmatch(kind):
        return f"CAST({ref} AS VARCHAR)"
    if kind == "BOOLEAN":
        return f"CASE WHEN {ref} IS NULL THEN NULL WHEN {ref} THEN 'TRUE' ELSE 'FALSE' END"
    if kind in _LOCAL_TIMESTAMPS:
        return f"replace(CAST({ref} AS VARCHAR), ' ', 'T')"
    if kind == "TIMESTAMP WITH TIME ZONE":
        return f"replace(CAST(({ref} AT TIME ZONE 'UTC') AS VARCHAR), ' ', 'T') || 'Z'"
    return None


def _check_size(con: duckdb.DuckDBPyConnection, file: str, max_uncompressed: int) -> None:
    row = con.execute(
        f"SELECT coalesce(sum(total_uncompressed_size), 0) FROM parquet_metadata({file})"  # noqa: S608
    ).fetchone()
    if row is not None and int(row[0]) > max_uncompressed:
        raise ParquetTooLargeError


def _check_text_size(
    con: duckdb.DuckDBPyConnection, file: str, expressions: list[str], max_uncompressed: int
) -> None:
    # One sum per column, added up here: a single SQL sum of every column passes DuckDB's
    # expression depth limit (1,000) and overflows the parser's stack on Windows (INT-067).
    sums = ", ".join(f"coalesce(sum(strlen({e})), 0)" for e in expressions)
    row = con.execute(f"SELECT {sums} FROM read_parquet({file})").fetchone()  # noqa: S608
    if row is not None and sum(int(value) for value in row) > max_uncompressed:
        raise ParquetTooLargeError


def _columns(con: duckdb.DuckDBPyConnection, file: str) -> list[tuple[str, str, str]]:
    """(name in the file, name DuckDB gives it, DuckDB type) for each top-level column."""
    schema = con.execute(f"SELECT name FROM parquet_schema({file})").fetchall()  # noqa: S608
    described = con.execute(
        f"DESCRIBE SELECT * FROM read_parquet({file})"  # noqa: S608
    ).fetchall()
    raw = [str(row[0]) if row[0] is not None else "" for row in schema[1:]]
    flat = all(_as_text(str(name), str(kind)) is not None for name, kind, *_ in described)
    if flat and len(raw) != len(described):  # pragma: no cover - a flat schema has one row each
        raise ParquetInvalidError
    if not flat:
        raw = [str(name) for name, *_ in described]
    return [(raw[index], str(name), str(kind)) for index, (name, kind, *_) in enumerate(described)]


def parse_parquet(
    con: duckdb.DuckDBPyConnection,
    source: Path,
    target: Path,
    *,
    max_uncompressed: int = MAX_PARQUET_UNCOMPRESSED,
) -> ParsedParquet:
    """Read ``source`` into the Parquet file ``target`` with every value as text."""
    file = _literal(str(source))
    try:
        _check_size(con, file, max_uncompressed)
        columns = _columns(con, file)
        refused = tuple(
            index
            for index, (_, name, kind) in enumerate(columns, start=1)
            if _as_text(name, kind) is None
        )
        if refused:
            raise ParquetUnsupportedColumnError(refused)
        names = unique_names([raw for raw, _, _ in columns])
        if any(is_reserved_name(name) for name in names):
            raise ParquetReservedColumnError
        expressions = [str(_as_text(name, kind)) for _, name, kind in columns]
        _check_text_size(con, file, expressions, max_uncompressed)
        selected = ", ".join(
            f"{expression} AS {_name(alias)}"
            for expression, alias in zip(expressions, names, strict=True)
        )
        con.execute(
            f'COPY (SELECT file_row_number + 1 AS "{LINEAGE_COLUMN}", {selected} '  # noqa: S608
            f"FROM read_parquet({file}, file_row_number = true) ORDER BY file_row_number) "
            f"TO {_literal(str(target))} "
            f"(FORMAT parquet, ROW_GROUP_SIZE {row_group_rows(len(names) + 1)})"
        )
        counted = con.execute(
            f"SELECT count(*) FROM read_parquet({_literal(str(target))})"  # noqa: S608
        ).fetchone()
    except duckdb.Error:
        target.unlink(missing_ok=True)
        raise ParquetInvalidError from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return ParsedParquet(rows=int(counted[0]) if counted else 0, columns=names)
