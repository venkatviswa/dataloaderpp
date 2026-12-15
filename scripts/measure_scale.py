"""Measure the offline flow at scale (INT-052, SPEC §14): import, profile, recipe, export.

Builds a synthetic CSV of ``--rows`` rows by ``--columns`` text columns, then runs the
real ``dlpp`` commands against a throwaway data folder: import the CSV, profile the
table, run a recipe (trim three columns, then exact duplicates on the key), and export
the result to CSV. Each command runs in its own process, so its seconds and peak
resident memory are its own. The report holds counts, seconds and megabytes, never a
value. Synthetic data only; no network.

Local measurement, not a CI gate:

    uv run python scripts/measure_scale.py --rows 1000000 --columns 30 --out report.json

Peak memory is read from the finished child with ``os.wait4`` on Linux and macOS; Windows
has no ``wait4``, so there the report gives seconds and leaves peak memory empty (INT-067).
A child starts with its parent's peak, so the CSV is built in a process of its own and this
script stays small (INT-053).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import duckdb

# One SQL expression per kind of column, over ``i`` (0, 1, 2 …). Every value is text.
_KINDS: tuple[str, ...] = (
    "'A' || lpad(i::VARCHAR, 9, '0')",  # unique key
    "CASE WHEN i % 13 = 0 THEN NULL ELSE (i % 1000)::VARCHAR END",  # integer with nulls
    "((i % 100000) / 100.0)::VARCHAR",  # decimal
    "strftime(DATE '2020-01-01' + (i % 2000)::INTEGER, '%Y-%m-%d')",  # date
    "strftime(TIMESTAMP '2024-01-01' + to_seconds(i % 86400 * 37), '%Y-%m-%dT%H:%M:%S')",
    "CASE WHEN i % 2 = 0 THEN 'true' ELSE 'false' END",  # boolean
    "['red', 'green', 'blue', 'amber'][i % 4 + 1]",  # category
    "'  synthetic note ' || i::VARCHAR || ' for row '",  # free text with spaces to trim
    "CASE WHEN i % 5 = 0 THEN '' ELSE 'x' || (i % 50)::VARCHAR END",  # text with blanks
    "'001' || lpad((i % 400000)::VARCHAR, 12, '0')",  # Salesforce-like ID
)

_RECIPE: dict[str, Any] = {
    "schema_version": 1,
    "recipe_id": "scale-check",
    "name": "Scale check",
    "steps": [
        {"id": "s1", "op": "trim", "version": 1, "columns": ["c08"]},
        {"id": "s2", "op": "trim", "version": 1, "columns": ["c09"]},
        {"id": "s3", "op": "trim", "version": 1, "columns": ["c07"]},
        {
            "id": "s4",
            "op": "deduplicate_exact",
            "version": 1,
            "keys": ["c01"],
            "survivor": "first",
            "on_conflict": "quarantine",
        },
    ],
}


def build_csv(path: Path, *, rows: int, columns: int) -> None:
    """Write the synthetic CSV to ``path``."""
    parts = [f"{_KINDS[index % len(_KINDS)]} AS c{index + 1:02d}" for index in range(columns)]
    with duckdb.connect() as con:
        con.execute(
            f"COPY (SELECT {', '.join(parts)} FROM range(?) AS t(i) ORDER BY i) "  # noqa: S608 - fixed synthetic SQL
            f"TO '{path.as_posix()}' (FORMAT csv, HEADER)",
            [rows],
        )


def _build_apart(path: Path, *, rows: int, columns: int) -> None:
    """Build the CSV in a child process, so this process's peak stays low.

    A child inherits its parent's peak memory, so a CSV built here would set a floor
    under every stage's reading.
    """
    script = str(Path(__file__).resolve())
    command = [sys.executable, script, "--build-csv", str(path), "--rows", str(rows)]
    subprocess.run([*command, "--columns", str(columns)], check=True)  # noqa: S603 - fixed argument list


def _megabytes(maxrss: int | None) -> float | None:
    if maxrss is None:
        return None
    divisor = 1_048_576 if sys.platform == "darwin" else 1024  # bytes on macOS, KB on Linux
    return round(maxrss / divisor, 1)


class StageFailedError(Exception):
    """A command ended with an error; ``code`` is its exit code (-9: killed, usually out of
    memory). The report keeps the stages before it and marks this one failed."""

    def __init__(self, code: int, seconds: float, peak: float | None) -> None:
        super().__init__(f"exit {code}")
        self.code, self.seconds, self.peak = code, seconds, peak


def _run(command: list[str], env: dict[str, str]) -> tuple[dict[str, Any], float, float | None]:
    """Run one command; return its JSON result, seconds and peak memory in MB (None on
    Windows, which has no ``os.wait4``)."""
    started = time.perf_counter()
    with subprocess.Popen(  # noqa: S603 - fixed argument list
        command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as child:
        out = child.stdout.read() if child.stdout else b""
        maxrss: int | None = None
        if hasattr(os, "wait4"):
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            maxrss = usage.ru_maxrss
        else:
            child.wait()
    seconds = time.perf_counter() - started
    if child.returncode != 0:
        raise StageFailedError(child.returncode, round(seconds, 2), _megabytes(maxrss))
    return json.loads(out)["result"], round(seconds, 2), _megabytes(maxrss)


def run(rows: int, columns: int, keep: Path | None) -> dict[str, Any]:
    if columns < 10:
        raise SystemExit("--columns must be at least 10")
    dlpp = shutil.which("dlpp") or str(Path(sys.executable).with_name("dlpp"))
    folder = Path(tempfile.mkdtemp(prefix="dlpp-scale-"))
    try:
        env = {**os.environ, "DLPP_DATA_DIR": str(folder / "data")}
        csv = folder / "in.csv"
        recipe = folder / "recipe.json"
        recipe.write_text(json.dumps(_RECIPE), encoding="utf-8")
        started = time.perf_counter()
        _build_apart(csv, rows=rows, columns=columns)
        built = round(time.perf_counter() - started, 2)
        base = [dlpp, "--json"]
        _run([*base, "client", "create", "Scale"], env)
        _run([*base, "workspace", "create", "Scale", "--client", "Scale"], env)
        scope = ["--workspace", "Scale", "--client", "Scale"]
        stages: dict[str, dict[str, float | None]] = {}
        imported: dict[str, Any] = {}
        output = folder / "out.csv"
        steps: list[tuple[str, Any]] = [
            ("import", lambda: [*base, "import", str(csv), *scope]),
            ("profile", lambda: [*base, "profile", imported["table_id"], *scope]),
            ("recipe", lambda: [*base, "recipe", "run", str(recipe), imported["table_id"], *scope]),
            ("export", lambda: [*base, "export", imported["output"], str(output), *scope]),
        ]
        failed: str | None = None
        for name, command in steps:
            try:
                result, seconds, peak = _run(command(), env)
            except StageFailedError as error:
                stages[name] = {
                    "seconds": error.seconds,
                    "peak_memory_mb": error.peak,
                    "exit_code": error.code,
                }
                failed = name
                break
            stages[name] = {"seconds": seconds, "peak_memory_mb": peak}
            if name == "import":
                imported.update(result)
            elif name == "recipe":
                imported["output"] = _table_id(result)
        return {
            "rows": rows,
            "columns": columns,
            "csv_mb": round(csv.stat().st_size / 1_048_576, 1),
            "imported_rows": imported.get("rows"),
            "build_seconds": built,
            "stages": stages,
            "failed_stage": failed,
            "workspace_mb": round(_size(folder / "data") / 1_048_576, 1),
            "platform": f"{platform.system()} {platform.machine()}",
            "cpus": os.cpu_count(),
            "python": platform.python_version(),
        }
    finally:
        if keep is None:
            shutil.rmtree(folder, ignore_errors=True)
        else:
            shutil.move(folder, keep)


def _table_id(ran: dict[str, Any]) -> str:
    table = ran.get("table_id") or ran.get("table", {}).get("id")
    if not isinstance(table, str):
        raise SystemExit("recipe run printed no table ID")
    return table


def _size(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--columns", type=int, default=30)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--build-csv", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--keep", type=Path, default=None, help="Keep the data folder here.")
    args = parser.parse_args(argv)
    if args.build_csv is not None:
        build_csv(args.build_csv, rows=args.rows, columns=args.columns)
        return 0
    if args.out is None:
        parser.error("--out is required")
    report = run(args.rows, args.columns, args.keep)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0 if report["failed_stage"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
