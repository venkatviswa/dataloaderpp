"""Schema migrations for a workspace's state.sqlite (INT-007, STO-06).

Each workspace has its own schema version, so a folder can move or be archived as a unit.
Entries are never edited once released; a change is a new entry. A newer file is refused.
The tables hold IDs, labels, checksums, counts and times only: never a record value, a
query literal or a file name a user chose (ENC-06).
"""

from __future__ import annotations

from typing import Final

V1: Final[tuple[str, ...]] = (
    """
    CREATE TABLE workspace (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        workspace_id TEXT NOT NULL,
        client_id TEXT
    ) STRICT
    """,
    """
    CREATE TABLE artifacts (
        id TEXT PRIMARY KEY,
        dataset_id TEXT NOT NULL,
        classification TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        schema_hash TEXT NOT NULL,
        row_count INTEGER NOT NULL CHECK (row_count >= 0),
        parent_id TEXT,
        step_version TEXT,
        size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
        created_at TEXT NOT NULL,
        deleted_at TEXT
    ) STRICT
    """,
    *(
        f"CREATE TRIGGER {table}_never_deleted BEFORE DELETE ON {table} "
        "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END"
        for table in ("workspace", "artifacts")
    ),
)

V2: Final[tuple[str, ...]] = (
    # INT-009: one row per CSV import. Options, checksum and counts only: no file name,
    # column name or value.
    """
    CREATE TABLE imports (
        table_artifact_id TEXT PRIMARY KEY REFERENCES artifacts (id),
        source_artifact_id TEXT NOT NULL REFERENCES artifacts (id),
        source_sha256 TEXT NOT NULL,
        encoding TEXT NOT NULL,
        delimiter TEXT NOT NULL,
        quote TEXT NOT NULL,
        header INTEGER NOT NULL CHECK (header IN (0, 1)),
        skip_malformed INTEGER NOT NULL CHECK (skip_malformed IN (0, 1)),
        column_count INTEGER NOT NULL CHECK (column_count >= 0),
        rejected_count INTEGER NOT NULL CHECK (rejected_count >= 0),
        step_version TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE TRIGGER imports_never_deleted BEFORE DELETE ON imports "
    "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END",
)

MIGRATIONS: Final[tuple[tuple[str, ...], ...]] = (V1, V2)
SCHEMA_VERSION: Final = len(MIGRATIONS)
