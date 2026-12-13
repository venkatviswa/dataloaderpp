"""Measure profiling at SPEC §14 scale (INT-011): 1M rows by 30 mixed-type text columns.

Builds a synthetic parsed table (lineage column plus text columns, as INT-009 writes them),
profiles it with the app's engine and writes a report of counts, seconds and peak process
memory. The report holds no values. Synthetic data only.

    uv run python scripts/measure_profile.py --rows 1000000 --out profile-report.json
"""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import sys
import tempfile
import time
from pathlib import Path

import duckdb

from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.profiling import profile_table

# One SQL expression per kind of column, over ``i`` (0, 1, 2 …). Every value is text.
_KINDS: tuple[str, ...] = (
    "'A' || lpad(i::VARCHAR, 9, '0')",  # unique key
    "CASE WHEN i % 13 = 0 THEN NULL ELSE (i % 1000)::VARCHAR END",  # integer with nulls
    "((i % 100000) / 100.0)::VARCHAR",  # decimal
    "strftime(DATE '2020-01-01' + (i % 2000)::INTEGER, '%Y-%m-%d')",  # date
    "strftime(TIMESTAMP '2024-01-01' + to_seconds(i % 86400 * 37), '%Y-%m-%dT%H:%M:%S')",
    "CASE WHEN i % 2 = 0 THEN 'true' ELSE 'false' END",  # boolean
    "['red', 'green', 'blue', 'amber'][i % 4 + 1]",  # category
    "'synthetic note ' || i::VARCHAR || ' for row'",  # free text
    "CASE WHEN i % 5 = 0 THEN '' ELSE 'x' || (i % 50)::VARCHAR END",  # text with blanks
    "'001' || lpad((i % 400000)::VARCHAR, 12, '0')",  # Salesforce-like ID
)


def build_table(path: Path, *, rows: int, columns: int) -> None:
    """Write the synthetic table to ``path``."""
    parts = [f"{_KINDS[index % len(_KINDS)]} AS c{index + 1:02d}" for index in range(columns)]
    with duckdb.connect() as con:
        con.execute(
            f'COPY (SELECT i + 1 AS "{LINEAGE_COLUMN}", {", ".join(parts)} '  # noqa: S608 - fixed synthetic SQL
            f"FROM range(?) AS t(i) ORDER BY i) TO '{path.as_posix()}' (FORMAT parquet)",
            [rows],
        )


def peak_memory_mb() -> float:
    """Peak resident memory of this process, in MB."""
    if sys.platform == "win32":

        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        windll = ctypes.WinDLL("psapi")  # type: ignore[attr-defined, unused-ignore]
        kernel = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined, unused-ignore]
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        handle = kernel.GetCurrentProcess()
        windll.GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(counters), counters.cb)
        return round(counters.PeakWorkingSetSize / 1_048_576, 1)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = 1_048_576 if sys.platform == "darwin" else 1024  # bytes on macOS, KB on Linux
    return round(peak / divisor, 1)


def run(rows: int, columns: int, sample: int | None) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "table.parquet"
        started = time.perf_counter()
        build_table(path, rows=rows, columns=columns)
        built = time.perf_counter()
        with duckdb.connect() as con:
            profile = profile_table(con, path, ProfileOptions(sample_rows=sample))
        finished = time.perf_counter()
    return {
        "rows": rows,
        "columns": columns,
        "profiled_rows": profile.rows,
        "profiled_columns": len(profile.columns),
        "method": profile.method.kind,
        "build_seconds": round(built - started, 2),
        "seconds": round(finished - built, 2),
        "peak_memory_mb": peak_memory_mb(),
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "duckdb": duckdb.__version__,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--columns", type=int, default=30)
    parser.add_argument("--sample", type=int, default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run(args.rows, args.columns, args.sample)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
