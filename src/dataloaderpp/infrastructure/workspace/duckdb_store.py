"""One ``data.duckdb`` per workspace (INT-007 part 2, STO-07, ENV-09).

The connection is set up in a fixed order and then locked, so no later statement can
change it:

1. ``temp_directory`` is the workspace's ``tmp/``, so spill files stay in the owner-only
   folder and are removed when the workspace opens. ``memory_limit`` is 40% of the
   computer's memory and at least 1 GiB (INT-053), so big imports, profiles and the
   duplicate step spill there instead of running the computer out of memory.
2. Extensions never install or load on their own, and unsigned or community extensions
   are refused.
3. File access is limited to this workspace's ``artifacts/`` and ``tmp/``; external access
   is then switched off, which also refuses ``ATTACH`` of any other database, another
   workspace's or client's included.
4. ``lock_configuration`` is set last.

Moving data between Polars and DuckDB in memory needs PyArrow, which is not a dependency;
engines pass data through Parquet files in ``tmp/`` or ``artifacts/`` instead.
"""

from __future__ import annotations

import contextlib
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import duckdb

from dataloaderpp.core.resources import duckdb_memory_limit
from dataloaderpp.infrastructure.system_memory import OsResourceProbe

DATA_FILE: Final = "data.duckdb"
_WAL_SUFFIX: Final = ".wal"
_POSIX: Final = sys.platform != "win32"

_START_CONFIG: Final[dict[str, str | bool | int | float | list[str]]] = {
    "autoinstall_known_extensions": False,
    "autoload_known_extensions": False,
    "allow_unsigned_extensions": False,
    "allow_community_extensions": False,
}


def _literal(path: Path) -> str:
    return "'" + (str(path) + os.sep).replace("'", "''") + "'"


@contextlib.contextmanager
def connect(
    folder: Path,
    *,
    tmp: Path,
    readable: tuple[Path, ...],
    physical_memory: int | None = None,
    in_memory: bool = False,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open ``folder/data.duckdb`` read-write with the locked settings above.
    ``physical_memory`` is the computer's memory in bytes; ``None`` asks the operating
    system. ``in_memory`` (a sealed strict privacy workspace, INT-147) opens a database in
    memory instead, so nothing is written to ``data.duckdb``; spill still goes to ``tmp/``."""
    path = folder / DATA_FILE
    new = not in_memory and not path.exists()
    memory = physical_memory if physical_memory is not None else OsResourceProbe().physical_memory()
    config = _START_CONFIG | {
        "temp_directory": str(tmp),
        "memory_limit": f"{duckdb_memory_limit(memory) // (1024 * 1024)}MiB",
    }
    connection = duckdb.connect(":memory:" if in_memory else str(path), config=config)
    try:
        if new and _POSIX:
            path.chmod(0o600)
        allowed = ", ".join(_literal(p) for p in readable)
        connection.execute(f"SET allowed_directories = [{allowed}]")
        connection.execute("SET enable_external_access = false")
        connection.execute("SET lock_configuration = true")
        yield connection
    finally:
        connection.close()


def remove(folder: Path) -> None:
    """Delete the database file and its write-ahead log."""
    for name in (DATA_FILE, DATA_FILE + _WAL_SUFFIX):
        (folder / name).unlink(missing_ok=True)
