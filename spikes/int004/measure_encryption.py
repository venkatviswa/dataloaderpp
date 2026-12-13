"""INT-004 spike: cost and behaviour of DuckDB and Parquet encryption on synthetic rows.

Measures four cases (plain and encrypted DuckDB database, plain and encrypted Parquet file):
write and read time, file size, cost per GB, whether a wrong or missing key is refused,
whether a planted marker shows in the file's bytes and whether Polars reads the Parquet file.
The report holds counts, sizes and timings only, never a row value or a key.

DuckDB 2.0 writes encrypted files only with OpenSSL, which comes with its httpfs extension.
This script never installs an extension. --httpfs loads one that is already installed;
--unsafe sets force_mbedtls_unsafe so the built-in crypto can write, for timing comparison
only, and every case it touches is marked unsafe.

    uv run python spikes/int004/measure_encryption.py --rows 2000000 --out report.json
"""

import argparse
import json
import platform
import secrets
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

DEFAULT_MARKER = "Canary-plaintext-7Q"
_NEEDS_HTTPFS = ("httpfs", "read-only crypto module")


def _connect(*, unsafe: bool = False, httpfs: bool = False) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(
        config={"autoinstall_known_extensions": "false", "autoload_known_extensions": "false"}
    )
    if httpfs:
        con.execute("LOAD httpfs")
    if unsafe:
        con.execute("SET force_mbedtls_unsafe = 'true'")
    return con


def crypto_module(*, httpfs: bool = False) -> str:
    """Which crypto DuckDB can write with: OpenSSL through httpfs, or read-only mbedtls."""
    with _connect(httpfs=httpfs) as con:
        loaded = con.execute(
            "SELECT loaded FROM duckdb_extensions() WHERE extension_name = 'httpfs'"
        ).fetchone()
    return "openssl-httpfs" if loaded and loaded[0] else "mbedtls-read-only"


def _rows_sql(rows: int) -> str:
    count = int(rows)
    columns = "range AS id, md5(range::VARCHAR) AS digest, range % 97 AS bucket"
    note = "$marker || (range % 10)::VARCHAR AS note"
    return f"SELECT {columns}, {note} FROM range({count})"  # noqa: S608 - spike SQL, no input


def _needs_httpfs(error: Exception) -> bool:
    return any(part in str(error) for part in _NEEDS_HTTPFS)


def _has_marker(path: Path, marker: str) -> bool:
    return marker.encode("utf-8") in path.read_bytes()


def _per_gb(seconds: float, size: int) -> float:
    return round(seconds / (size / 1e9), 3) if size else 0.0


def _quote(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def measure_database(
    folder: Path,
    rows: int,
    *,
    encrypted: bool,
    unsafe: bool = False,
    httpfs: bool = False,
    marker: str = DEFAULT_MARKER,
) -> dict[str, Any]:
    case = "database-encrypted" if encrypted else "database-plain"
    work = folder / case
    work.mkdir(parents=True, exist_ok=True)
    path = work / "data.duckdb"
    key = secrets.token_hex(16)
    option = f" (ENCRYPTION_KEY '{key}')" if encrypted else ""
    read_option = f" (ENCRYPTION_KEY '{key}', READ_ONLY)" if encrypted else " (READ_ONLY)"
    result: dict[str, Any] = {"case": case, "unsafe": bool(encrypted and unsafe)}
    with _connect(unsafe=unsafe, httpfs=httpfs) as con:
        try:
            start = time.perf_counter()
            con.execute(f"ATTACH {_quote(path)} AS db{option}")
            con.execute(f"CREATE TABLE db.t AS {_rows_sql(rows)}", {"marker": marker})
            con.execute("CHECKPOINT db")
            con.execute("DETACH db")
            write = time.perf_counter() - start
        except duckdb.Error as error:
            if encrypted and _needs_httpfs(error):
                return {**result, "status": "needs_httpfs"}
            raise
        start = time.perf_counter()
        con.execute(f"ATTACH {_quote(path)} AS db{read_option}")
        counted = con.execute("SELECT count(*), sum(length(digest)) FROM db.t").fetchone()
        con.execute("DETACH db")
        read = time.perf_counter() - start
        if encrypted:
            try:
                con.execute(f"ATTACH {_quote(path)} AS wrong (ENCRYPTION_KEY '{'0' * 32}')")
                refused = False
            except duckdb.Error:
                refused = True
            result["wrong_key_refused"] = refused
    size = path.stat().st_size
    leftovers = sorted(p.name for p in work.iterdir() if p.name != path.name)
    return {
        **result,
        "status": "ok",
        "rows_read": counted[0] if counted else 0,
        "bytes": size,
        "write_seconds": round(write, 4),
        "read_seconds": round(read, 4),
        "seconds_per_gb": _per_gb(write + read, size),
        "plaintext_found": _has_marker(path, marker),
        "leftover_files": len(leftovers),
    }


def _polars_reads(path: Path) -> bool:
    try:
        pl.read_parquet(path)
    except Exception:  # noqa: BLE001 - any refusal counts as "cannot read"
        return False
    return True


def measure_parquet(
    folder: Path,
    rows: int,
    *,
    encrypted: bool,
    unsafe: bool = False,
    httpfs: bool = False,
    marker: str = DEFAULT_MARKER,
) -> dict[str, Any]:
    case = "parquet-encrypted" if encrypted else "parquet-plain"
    work = folder / case
    work.mkdir(parents=True, exist_ok=True)
    path = work / "artifact.parquet"
    result: dict[str, Any] = {"case": case, "unsafe": bool(encrypted and unsafe)}
    config = ", ENCRYPTION_CONFIG {footer_key: 'k1'}" if encrypted else ""
    read_config = ", encryption_config = {footer_key: 'k1'}" if encrypted else ""
    with _connect(unsafe=unsafe, httpfs=httpfs) as con:
        if encrypted:
            con.execute(f"PRAGMA add_parquet_key('k1', '{secrets.token_hex(16)}')")
        try:
            start = time.perf_counter()
            con.execute(
                f"COPY ({_rows_sql(rows)}) TO {_quote(path)} (FORMAT parquet{config})",
                {"marker": marker},
            )
            write = time.perf_counter() - start
        except duckdb.Error as error:
            if encrypted and _needs_httpfs(error):
                return {**result, "status": "needs_httpfs"}
            raise
        start = time.perf_counter()
        counted = con.execute(
            f"SELECT count(*), sum(length(digest)) FROM read_parquet({_quote(path)}{read_config})"  # noqa: S608
        ).fetchone()
        read = time.perf_counter() - start
    if encrypted:
        with _connect() as other:
            try:
                sql = f"SELECT count(*) FROM read_parquet({_quote(path)})"  # noqa: S608 - quoted path
                other.execute(sql).fetchone()
                refused = False
            except duckdb.Error:
                refused = True
        result["read_without_key_refused"] = refused
    size = path.stat().st_size
    return {
        **result,
        "status": "ok",
        "rows_read": counted[0] if counted else 0,
        "bytes": size,
        "write_seconds": round(write, 4),
        "read_seconds": round(read, 4),
        "seconds_per_gb": _per_gb(write + read, size),
        "plaintext_found": _has_marker(path, marker),
        "polars_reads": _polars_reads(path),
    }


def run(folder: Path, rows: int, *, unsafe: bool, httpfs: bool, marker: str) -> dict[str, Any]:
    cases = [
        measure_database(folder, rows, encrypted=False, httpfs=httpfs, marker=marker),
        measure_database(folder, rows, encrypted=True, unsafe=unsafe, httpfs=httpfs, marker=marker),
        measure_parquet(folder, rows, encrypted=False, httpfs=httpfs, marker=marker),
        measure_parquet(folder, rows, encrypted=True, unsafe=unsafe, httpfs=httpfs, marker=marker),
    ]
    return {
        "rows": rows,
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "duckdb": duckdb.__version__,
        "polars": pl.__version__,
        "crypto_module": crypto_module(httpfs=httpfs),
        "unsafe_flag": unsafe,
        "cases": cases,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=2_000_000)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--unsafe", action="store_true", help="allow mbedtls writes (timing only)")
    parser.add_argument("--httpfs", action="store_true", help="LOAD an installed httpfs")
    parser.add_argument("--marker", default=DEFAULT_MARKER)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="int004-") as work:
        report = run(
            Path(work), args.rows, unsafe=args.unsafe, httpfs=args.httpfs, marker=args.marker
        )
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
