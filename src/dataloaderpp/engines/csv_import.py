"""Read a CSV into a Parquet table with every value as written (INT-009, EXP-01, §5.2).

The connection is the workspace's locked DuckDB (INT-007), so ``source`` and ``target`` must
sit inside the workspace's ``tmp/`` or ``artifacts/``. Every column is read as text; an
unquoted empty field becomes null and a quoted empty field an empty string. The table gets
a lineage column, 1, 2, 3 … in file order. DuckDB's own error text quotes the offending
line, so it never leaves this module: callers see line numbers and reason codes only.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Final

import duckdb

from dataloaderpp.core.imports import (
    CsvEmptyError,
    CsvEncodingError,
    CsvMalformedError,
    CsvOptions,
    CsvReservedColumnError,
    ParsedCsv,
    RejectedLine,
    RejectReason,
)

LINEAGE_COLUMN: Final = "__dlpp_row"
_TABLE: Final = "__dlpp_import"
_REJECTS: Final = "__dlpp_rejects"
_SCANS: Final = "__dlpp_scans"
_LINE = re.compile(r"Line: (\d+)")
_REASONS: Final = {
    "TOO MANY COLUMNS": RejectReason.TOO_MANY_COLUMNS,
    "MISSING COLUMNS": RejectReason.MISSING_COLUMNS,
    "UNQUOTED VALUE": RejectReason.UNQUOTED_VALUE,
    "INVALID UNICODE": RejectReason.INVALID_UNICODE,
    "LINE SIZE OVER MAXIMUM": RejectReason.LINE_TOO_LONG,
}


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


_PYTHON_CODEC: Final = {"utf-8": "utf-8-sig", "utf-16": "utf-16", "latin-1": "latin-1"}


def _unique(names: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for index, raw in enumerate(names):
        name = raw.strip() or f"column{index}"
        candidate, n = name, 1
        while candidate in seen:
            candidate, n = f"{name}_{n}", n + 1
        seen.add(candidate)
        result.append(candidate)
    return tuple(result)


def _header(source: Path, options: CsvOptions) -> tuple[str, ...]:
    """Column names from the first record, or column0, column1 … without a header."""
    with source.open("rb") as raw:
        text = io.TextIOWrapper(raw, encoding=_PYTHON_CODEC[options.encoding], newline="")
        reader = csv.reader(
            text, delimiter=options.delimiter, quotechar=options.quote, doublequote=True
        )
        try:
            first = next(reader, None)
        except UnicodeDecodeError:
            raise CsvEncodingError(options.encoding) from None
        except csv.Error:
            raise CsvMalformedError((RejectedLine(line=1, reason=RejectReason.OTHER),)) from None
    if not first:
        raise CsvEmptyError
    if options.header:
        return _unique(first)
    return tuple(f"column{index}" for index in range(len(first)))


def _read_csv(source: Path, options: CsvOptions, columns: tuple[str, ...]) -> str:
    types = ", ".join(f"{_literal(name)}: 'VARCHAR'" for name in columns)
    settings = ", ".join(
        (
            "auto_detect = false",
            f"columns = {{{types}}}",
            "all_varchar = true",
            "allow_quoted_nulls = false",
            f"header = {'true' if options.header else 'false'}",
            f"delim = {_literal(options.delimiter)}",
            f"quote = {_literal(options.quote)}",
            f"escape = {_literal(options.quote)}",
            f"encoding = {_literal(options.encoding)}",
            "strict_mode = true",
            "null_padding = false",
            "ignore_errors = true",
            "store_rejects = true",
            f"rejects_table = {_literal(_REJECTS)}",
            f"rejects_scan = {_literal(_SCANS)}",
        )
    )
    return f"read_csv({_literal(str(source))}, {settings})"


def _reason(error_type: str) -> RejectReason:
    return _REASONS.get(error_type.upper(), RejectReason.OTHER)


def _translate(error: duckdb.Error, options: CsvOptions) -> Exception:
    """Map a DuckDB error to a typed error without any of its text."""
    text = str(error)
    if "unicode" in text.lower() or "encod" in text.lower():
        return CsvEncodingError(options.encoding)
    found = _LINE.search(text)
    line = int(found.group(1)) if found else 1
    return CsvMalformedError((RejectedLine(line=max(line, 1), reason=RejectReason.OTHER),))


def _rejected(con: duckdb.DuckDBPyConnection) -> tuple[RejectedLine, ...]:
    rows = con.execute(
        f"SELECT line, min(error_type) FROM {_REJECTS} GROUP BY line ORDER BY line"  # noqa: S608
    ).fetchall()
    return tuple(
        RejectedLine(line=max(int(line), 1), reason=_reason(str(kind))) for line, kind in rows
    )


def _drop(con: duckdb.DuckDBPyConnection) -> None:
    for table in (_TABLE, _REJECTS, _SCANS):
        con.execute(f"DROP TABLE IF EXISTS {table}")


def parse_csv(
    con: duckdb.DuckDBPyConnection, source: Path, target: Path, options: CsvOptions
) -> ParsedCsv:
    """Parse ``source`` into the Parquet file ``target``; refuse malformed files."""
    if source.stat().st_size == 0:
        raise CsvEmptyError
    header = _header(source, options)
    if LINEAGE_COLUMN in header:
        raise CsvReservedColumnError
    query = f"SELECT * FROM {_read_csv(source, options, header)}"  # noqa: S608 - names are quoted literals
    try:
        con.execute(f"CREATE OR REPLACE TEMP TABLE {_TABLE} AS {query}")
        rejected = _rejected(con)
        if rejected and not options.skip_malformed:
            raise CsvMalformedError(rejected)
        columns = tuple(str(row[0]) for row in con.execute(f"DESCRIBE {_TABLE}").fetchall())
        con.execute(
            f'COPY (SELECT rowid + 1 AS "{LINEAGE_COLUMN}", * FROM {_TABLE} ORDER BY rowid) '  # noqa: S608
            f"TO {_literal(str(target))} (FORMAT parquet)"
        )
        counted = con.execute(f"SELECT count(*) FROM {_TABLE}").fetchone()  # noqa: S608
    except duckdb.Error as error:
        target.unlink(missing_ok=True)
        raise _translate(error, options) from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        _drop(con)
    return ParsedCsv(rows=int(counted[0]) if counted else 0, columns=columns, rejected=rejected)
