"""Kept unique allocations for masking (INT-141, SPEC §8.4 steps 5 and 7).

Layout under ``<data folder>/mask-state``::

    <client id>.sqlite     table allocations(namespace, domain, input, output)

An input is a keyed digest of a value, never the value; an output is a made-up value.
The file can still link a later run's output to an earlier one, so it stays outside
workspaces, reports and bundles, in an owner-only folder (0700, file 0600 on POSIX).
Deleting it starts allocations over for that client.
"""

from __future__ import annotations

import re
import sqlite3
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Final

FOLDER: Final = "mask-state"
_CLIENT: Final = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_POSIX: Final = sys.platform != "win32"
_BATCH: Final = 500
_SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS allocations (
    namespace TEXT NOT NULL,
    domain TEXT NOT NULL,
    input TEXT NOT NULL,
    output TEXT NOT NULL,
    PRIMARY KEY (namespace, domain, input),
    UNIQUE (namespace, domain, output)
)
"""


class SqliteAllocations:
    """``AllocationStore`` over one client's file, for one namespace."""

    def __init__(self, con: sqlite3.Connection, namespace: str) -> None:
        self._con = con
        self._namespace = namespace

    def _chunks(self, items: Sequence[str]) -> Iterator[Sequence[str]]:
        for start in range(0, len(items), _BATCH):
            yield items[start : start + _BATCH]

    def lookup(self, domain: str, inputs: Sequence[str]) -> dict[str, str]:
        found: dict[str, str] = {}
        for chunk in self._chunks(list(inputs)):
            marks = ",".join("?" * len(chunk))
            rows = self._con.execute(
                "SELECT input, output FROM allocations WHERE namespace = ? AND domain = ? "  # noqa: S608 - placeholders only
                f"AND input IN ({marks})",
                (self._namespace, domain, *chunk),
            ).fetchall()
            found.update({str(i): str(o) for i, o in rows})
        return found

    def taken(self, domain: str, outputs: Sequence[str]) -> set[str]:
        found: set[str] = set()
        for chunk in self._chunks(list(outputs)):
            marks = ",".join("?" * len(chunk))
            rows = self._con.execute(
                "SELECT output FROM allocations WHERE namespace = ? AND domain = ? "  # noqa: S608 - placeholders only
                f"AND output IN ({marks})",
                (self._namespace, domain, *chunk),
            ).fetchall()
            found.update(str(o) for (o,) in rows)
        return found

    def save(self, domain: str, pairs: Sequence[tuple[str, str]]) -> None:
        with self._con:
            self._con.executemany(
                "INSERT INTO allocations (namespace, domain, input, output) VALUES (?, ?, ?, ?)",
                [(self._namespace, domain, mac, out) for mac, out in pairs],
            )


class SqliteAllocationFiles:
    """``AllocationFiles``: one SQLite file per client under the data folder."""

    def __init__(self, root: Path) -> None:
        self._root = root / FOLDER

    def path(self, client_id: str) -> Path:
        if not _CLIENT.fullmatch(client_id):
            raise ValueError("A client id names the allocation file.")
        return self._root / f"{client_id}.sqlite"

    @contextmanager
    def open(self, client_id: str, namespace: str) -> Iterator[SqliteAllocations]:
        path = self.path(client_id)
        if self._root.is_symlink():
            raise OSError("Masking state will not follow a link in its folder.")
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if _POSIX:
            self._root.chmod(0o700)
        con = sqlite3.connect(path, isolation_level="DEFERRED")
        try:
            if _POSIX:
                path.chmod(0o600)
            con.execute(_SCHEMA)
            con.commit()
            yield SqliteAllocations(con, namespace)
        finally:
            con.close()
