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

V3: Final[tuple[str, ...]] = (
    # INT-015: one row per transform run. The operation's name, version and a hash of its
    # JSON, the strategy and counts only: never a parameter, column name or value.
    """
    CREATE TABLE transforms (
        output_artifact_id TEXT PRIMARY KEY REFERENCES artifacts (id),
        input_artifact_id TEXT NOT NULL REFERENCES artifacts (id),
        quarantine_artifact_id TEXT REFERENCES artifacts (id),
        operation TEXT NOT NULL,
        operation_version INTEGER NOT NULL CHECK (operation_version >= 1),
        operation_sha256 TEXT NOT NULL,
        on_error TEXT CHECK (on_error IN ('block', 'quarantine', 'skip')),
        rows_in INTEGER NOT NULL CHECK (rows_in >= 0),
        rows_out INTEGER NOT NULL CHECK (rows_out >= 0),
        rows_quarantined INTEGER NOT NULL CHECK (rows_quarantined >= 0),
        rows_skipped INTEGER NOT NULL CHECK (rows_skipped >= 0),
        rows_filtered INTEGER NOT NULL CHECK (rows_filtered >= 0),
        created_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE TRIGGER transforms_never_deleted BEFORE DELETE ON transforms "
    "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END",
)

V4: Final[tuple[str, ...]] = (
    # INT-016: one row per recipe run. Artifact IDs, the recipe's hash, its step count and
    # row counts only: never the recipe ID, a step ID, a parameter or a value.
    """
    CREATE TABLE recipe_runs (
        output_artifact_id TEXT PRIMARY KEY REFERENCES artifacts (id),
        input_artifact_id TEXT NOT NULL REFERENCES artifacts (id),
        recipe_sha256 TEXT NOT NULL,
        step_count INTEGER NOT NULL CHECK (step_count >= 1),
        rows_in INTEGER NOT NULL CHECK (rows_in >= 0),
        rows_out INTEGER NOT NULL CHECK (rows_out >= 0),
        rows_quarantined INTEGER NOT NULL CHECK (rows_quarantined >= 0),
        rows_skipped INTEGER NOT NULL CHECK (rows_skipped >= 0),
        rows_filtered INTEGER NOT NULL CHECK (rows_filtered >= 0),
        created_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE TRIGGER recipe_runs_never_deleted BEFORE DELETE ON recipe_runs "
    "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END",
)

V5: Final[tuple[str, ...]] = (
    # INT-017: identical copies removed by exact duplicate steps. Rows written before this
    # read as 0, which is right: no earlier operation removed duplicates.
    "ALTER TABLE transforms ADD COLUMN rows_deduplicated INTEGER NOT NULL DEFAULT 0 "
    "CHECK (rows_deduplicated >= 0)",
    "ALTER TABLE recipe_runs ADD COLUMN rows_deduplicated INTEGER NOT NULL DEFAULT 0 "
    "CHECK (rows_deduplicated >= 0)",
)

V6: Final[tuple[str, ...]] = (
    # INT-019: one row per export. IDs, format, counts and the file's checksum only: never
    # the export path (a folder name can name a client, STO-09), a column name or a value.
    """
    CREATE TABLE exports (
        export_id TEXT PRIMARY KEY,
        artifact_id TEXT NOT NULL REFERENCES artifacts (id),
        artifact_sha256 TEXT NOT NULL,
        format TEXT NOT NULL CHECK (format IN ('csv', 'parquet')),
        rows INTEGER NOT NULL CHECK (rows >= 0),
        column_count INTEGER NOT NULL CHECK (column_count >= 1),
        columns_excluded INTEGER NOT NULL CHECK (columns_excluded >= 0),
        file_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE TRIGGER exports_never_deleted BEFORE DELETE ON exports "
    "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END",
)

V7: Final[tuple[str, ...]] = (
    # INT-010: one row per XLSX import. The sheet's number, never its name; no file name,
    # column name or value.
    """
    CREATE TABLE xlsx_imports (
        table_artifact_id TEXT PRIMARY KEY REFERENCES artifacts (id),
        source_artifact_id TEXT NOT NULL REFERENCES artifacts (id),
        source_sha256 TEXT NOT NULL,
        sheet_number INTEGER NOT NULL CHECK (sheet_number >= 1),
        header INTEGER NOT NULL CHECK (header IN (0, 1)),
        column_count INTEGER NOT NULL CHECK (column_count >= 0),
        step_version TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE TRIGGER xlsx_imports_never_deleted BEFORE DELETE ON xlsx_imports "
    "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END",
)

V8: Final[tuple[str, ...]] = (
    # INT-051: one row per Parquet import. No file name, column name or value.
    """
    CREATE TABLE parquet_imports (
        table_artifact_id TEXT PRIMARY KEY REFERENCES artifacts (id),
        source_artifact_id TEXT NOT NULL REFERENCES artifacts (id),
        source_sha256 TEXT NOT NULL,
        column_count INTEGER NOT NULL CHECK (column_count >= 0),
        step_version TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE TRIGGER parquet_imports_never_deleted BEFORE DELETE ON parquet_imports "
    "BEGIN SELECT RAISE(ABORT, 'workspace state rows are never deleted'); END",
)

V9: Final[tuple[str, ...]] = (
    # INT-033: frozen plans and approval records. A plan is its own canonical JSON (IDs,
    # hashes, setting names and values, times); an approval names the plan and its hash.
    # Neither is ever deleted or updated, so what was approved stays attributable (AC-24).
    """
    CREATE TABLE plans (
        id TEXT PRIMARY KEY,
        plan_hash TEXT NOT NULL,
        plan_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE approvals (
        id TEXT PRIMARY KEY,
        plan_id TEXT NOT NULL REFERENCES plans (id),
        plan_hash TEXT NOT NULL,
        approved_by TEXT NOT NULL,
        method TEXT NOT NULL CHECK (method IN ('ui', 'terminal')),
        approved_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE INDEX approvals_by_plan ON approvals (plan_id)",
    *(
        f"CREATE TRIGGER {table}_never_{action}d BEFORE {action.upper()} ON {table} "
        f"BEGIN SELECT RAISE(ABORT, 'plans and approvals are never {action}d'); END"
        for table in ("plans", "approvals")
        for action in ("delete", "update")
    ),
)

V10: Final[tuple[str, ...]] = (
    # INT-036: the job journal. A job names its plan and approval; each step is a new event
    # row, numbered from 1, so the current state is the last event and a step already taken
    # by another process is refused. Result files are restricted artifacts, linked here by
    # ID. IDs, states, reasons, counts and times only (ENC-06).
    """
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY,
        plan_id TEXT NOT NULL REFERENCES plans (id),
        plan_hash TEXT NOT NULL,
        approval_id TEXT NOT NULL REFERENCES approvals (id),
        api TEXT NOT NULL CHECK (api IN ('rest_collections', 'bulk_ingest')),
        expected INTEGER NOT NULL CHECK (expected >= 0),
        created_at TEXT NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE job_events (
        job_id TEXT NOT NULL REFERENCES jobs (id),
        seq INTEGER NOT NULL CHECK (seq >= 1),
        state TEXT NOT NULL,
        reason TEXT NOT NULL,
        remote_job_id TEXT,
        submitted INTEGER NOT NULL CHECK (submitted >= 0),
        succeeded INTEGER NOT NULL CHECK (succeeded >= 0),
        failed INTEGER NOT NULL CHECK (failed >= 0),
        unprocessed INTEGER NOT NULL CHECK (unprocessed >= 0),
        at TEXT NOT NULL,
        PRIMARY KEY (job_id, seq)
    ) STRICT
    """,
    """
    CREATE TABLE job_results (
        artifact_id TEXT PRIMARY KEY REFERENCES artifacts (id),
        job_id TEXT NOT NULL REFERENCES jobs (id),
        kind TEXT NOT NULL CHECK (kind IN ('success', 'failure', 'unprocessed')),
        rows INTEGER NOT NULL CHECK (rows >= 0)
    ) STRICT
    """,
    "CREATE INDEX job_results_by_job ON job_results (job_id)",
    *(
        f"CREATE TRIGGER {table}_never_{action}d BEFORE {action.upper()} ON {table} "
        f"BEGIN SELECT RAISE(ABORT, 'job journal rows are never {action}d'); END"
        for table in ("jobs", "job_events", "job_results")
        for action in ("delete", "update")
    ),
)

V11: Final[tuple[str, ...]] = (
    # INT-066: the payload a run binds to its job right before the first request. One row
    # per job, never changed; hashes, counts and a time only (ENC-06). Named job_sends, not
    # payloads, so no state column reads like a value (tests/security/test_state_has_no_values).
    """
    CREATE TABLE job_sends (
        job_id TEXT PRIMARY KEY REFERENCES jobs (id),
        artifact_sha256 TEXT NOT NULL,
        target_sha256 TEXT NOT NULL,
        rows INTEGER NOT NULL CHECK (rows >= 0),
        rows_sha256 TEXT NOT NULL,
        requests_sha256 TEXT NOT NULL,
        at TEXT NOT NULL
    ) STRICT
    """,
    *(
        f"CREATE TRIGGER job_sends_never_{action}d BEFORE {action.upper()} ON job_sends "
        f"BEGIN SELECT RAISE(ABORT, 'job sends are never {action}d'); END"
        for action in ("delete", "update")
    ),
)

V12: Final[tuple[str, ...]] = (
    # INT-119: a Bulk plan too big for one Bulk job runs as parts. The plan's job is the
    # parent; each part is a job of its own that names its parent, its number and how many
    # parts there are. A job that is not a part keeps part 0 of 0 and no parent.
    "ALTER TABLE jobs ADD COLUMN parent_id TEXT REFERENCES jobs (id)",
    "ALTER TABLE jobs ADD COLUMN part INTEGER NOT NULL DEFAULT 0 CHECK (part >= 0)",
    "ALTER TABLE jobs ADD COLUMN parts INTEGER NOT NULL DEFAULT 0 CHECK (parts >= 0)",
    "CREATE INDEX jobs_by_parent ON jobs (parent_id)",
)

V13: Final[tuple[str, ...]] = (
    # INT-124: what Salesforce said about how a Bulk job ran, one row per job, kept once.
    # Numbers and fixed words only; Salesforce's message can quote a value, so it is a
    # restricted artifact and only its ID is here (ENC-06).
    """
    CREATE TABLE job_diagnoses (
        job_id TEXT PRIMARY KEY REFERENCES jobs (id),
        retries INTEGER CHECK (retries >= 0),
        total_processing_ms INTEGER CHECK (total_processing_ms >= 0),
        api_active_processing_ms INTEGER CHECK (api_active_processing_ms >= 0),
        apex_processing_ms INTEGER CHECK (apex_processing_ms >= 0),
        job_type TEXT,
        concurrency_mode TEXT,
        message_artifact_id TEXT REFERENCES artifacts (id),
        at TEXT NOT NULL
    ) STRICT
    """,
    *(
        f"CREATE TRIGGER job_diagnoses_never_{action}d BEFORE {action.upper()} "
        f"ON job_diagnoses BEGIN SELECT RAISE(ABORT, 'job diagnoses are never {action}d'); END"
        for action in ("delete", "update")
    ),
)

V14: Final[tuple[str, ...]] = (
    # INT-131: past-failure summaries, kept only while the opt-in Advisor setting is on.
    # Codes, field names and counts as JSON, with the job, object and operation; no value
    # and no row number. One row per job, replaced when the job is read again; Clear in
    # Settings deletes them, so unlike the journal this table allows delete.
    """
    CREATE TABLE failure_summaries (
        job_id TEXT PRIMARY KEY REFERENCES jobs (id),
        object TEXT NOT NULL,
        operation TEXT NOT NULL,
        finished_at TEXT NOT NULL,
        summary TEXT NOT NULL
    ) STRICT
    """,
)

V15: Final[tuple[str, ...]] = (
    # INT-147: a strict privacy workspace is sealed once: from then on its artifact files are
    # encrypted with its data key and its DuckDB database lives in memory. One row, never
    # changed or deleted; it holds a time only, never the key (ENC-06).
    """
    CREATE TABLE sealing (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        sealed_at TEXT NOT NULL
    ) STRICT
    """,
    *(
        f"CREATE TRIGGER sealing_never_{action}d BEFORE {action.upper()} "
        f"ON sealing BEGIN SELECT RAISE(ABORT, 'sealing is never {action}d'); END"
        for action in ("delete", "update")
    ),
)

V16: Final[tuple[str, ...]] = (
    # INT-148: an approval says whether the approver ticked "I understand this is a
    # production load". Rows written before stay 0; approvals are still never changed.
    "ALTER TABLE approvals ADD COLUMN production_acknowledged INTEGER NOT NULL DEFAULT 0 "
    "CHECK (production_acknowledged IN (0, 1))",
)

MIGRATIONS: Final[tuple[tuple[str, ...], ...]] = (
    V1,
    V2,
    V3,
    V4,
    V5,
    V6,
    V7,
    V8,
    V9,
    V10,
    V11,
    V12,
    V13,
    V14,
    V15,
    V16,
)
SCHEMA_VERSION: Final = len(MIGRATIONS)
