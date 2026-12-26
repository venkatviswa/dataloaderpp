"""INT-007: workspace folders, state.sqlite and artifacts (STO-06, STO-09, ENV-09)."""

import hashlib
import sqlite3
import stat
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.registry import new_client_id
from dataloaderpp.core.workspace import (
    ArtifactExistsError,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    WorkspaceState,
    WorkspaceVersionError,
    new_workspace_id,
)
from dataloaderpp.infrastructure.workspace import (
    DATA_FILE,
    STATE_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
)

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
POSIX = sys.platform != "win32"


def _artifact(content: bytes) -> Artifact:
    return Artifact(
        id=new_id("art"),
        dataset_id=new_id("ds"),
        classification=Classification.RAW_RESTRICTED,
        sha256=hashlib.sha256(content).hexdigest(),
        schema_hash="0" * 64,
        row_count=2,
        created_at=NOW,
    )


@pytest.fixture
def store(tmp_path: Path) -> FileWorkspaceStore:
    return FileWorkspaceStore(tmp_path / "data")


@pytest.fixture
def state() -> WorkspaceState:
    return WorkspaceState(
        workspace_id=new_workspace_id(),
        client_id=new_client_id(),
        schema_version=STATE_SCHEMA_VERSION,
    )


def _created(store: FileWorkspaceStore, state: WorkspaceState) -> Path:
    folder = Path(store.default_folder(state.client_id, state.workspace_id))
    store.create(str(folder), state)
    return folder


def test_default_folder_uses_uuid_parts(store: FileWorkspaceStore, tmp_path: Path) -> None:
    client_id = new_client_id()
    workspace_id = new_workspace_id()
    folder = Path(store.default_folder(client_id, workspace_id))
    assert folder == (
        tmp_path
        / "data"
        / "clients"
        / client_id.removeprefix("client_")
        / "workspaces"
        / workspace_id.removeprefix("ws_")
    )
    unassigned = Path(store.default_folder(None, workspace_id))
    assert unassigned == tmp_path / "data" / "unassigned" / "workspaces" / folder.name


def test_create_makes_the_layout(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    assert sorted(p.name for p in folder.iterdir()) == [
        "artifacts",
        DATA_FILE,
        "opened",
        STATE_FILE,
        "tmp",
    ]
    assert store.read_state(str(folder)) == state


@pytest.mark.skipif(not POSIX, reason="owner-only modes are POSIX")
def test_owner_only_permissions(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    for path in (folder, folder / "artifacts", folder / "tmp", folder.parent.parent):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / STATE_FILE).stat().st_mode) == 0o600


def test_create_refuses_a_folder_with_files(
    store: FileWorkspaceStore, state: WorkspaceState, tmp_path: Path
) -> None:
    folder = tmp_path / "custom"
    folder.mkdir()
    (folder / "something.txt").write_text("x")
    with pytest.raises(FileExistsError):
        store.create(str(folder), state)
    empty = tmp_path / "empty"
    empty.mkdir()
    store.create(str(empty), state)


def test_newer_state_is_refused(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    with closing(sqlite3.connect(folder / STATE_FILE)) as raw:
        raw.execute(f"PRAGMA user_version = {STATE_SCHEMA_VERSION + 1}")
    with pytest.raises(WorkspaceVersionError):
        store.read_state(str(folder))


def test_missing_state_is_not_found(store: FileWorkspaceStore, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        store.read_state(str(tmp_path / "nowhere"))


def test_artifact_round_trip(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    content = b"Name,Email\nA,a@example.invalid\n"
    artifact = _artifact(content)
    store.put_artifact(str(folder), artifact, content)
    assert store.list_artifacts(str(folder)) == [artifact]
    assert store.read_artifact(str(folder), artifact.id) == content
    path = folder / "artifacts" / artifact.id
    assert path.exists()
    if POSIX:
        assert stat.S_IMODE(path.stat().st_mode) == 0o400


def test_artifact_checksum_must_match(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    artifact = _artifact(b"one")
    with pytest.raises(ArtifactIntegrityError):
        store.put_artifact(str(folder), artifact, b"two")
    assert store.list_artifacts(str(folder)) == []
    assert list((folder / "artifacts").iterdir()) == []


def test_artifact_written_once(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    artifact = _artifact(b"one")
    store.put_artifact(str(folder), artifact, b"one")
    with pytest.raises(ArtifactExistsError):
        store.put_artifact(str(folder), artifact, b"one")


def test_tampered_artifact_is_refused(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    artifact = _artifact(b"one")
    store.put_artifact(str(folder), artifact, b"one")
    path = folder / "artifacts" / artifact.id
    path.chmod(0o600)
    path.write_bytes(b"changed")
    with pytest.raises(ArtifactIntegrityError):
        store.read_artifact(str(folder), artifact.id)


def test_unknown_artifact(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    with pytest.raises(ArtifactNotFoundError):
        store.read_artifact(str(folder), new_id("art"))


def test_recover_empties_tmp(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    (folder / "tmp" / "spill-1.tmp").write_bytes(b"x")
    nested = folder / "tmp" / "nested"
    nested.mkdir()
    (nested / "spill-2.tmp").write_bytes(b"y")
    assert store.recover(str(folder)) == 2
    assert list((folder / "tmp").iterdir()) == []
    assert store.recover(str(folder)) == 0


def test_purge_removes_artifacts_and_tmp(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    for n in range(3):
        content = f"row {n}".encode()
        store.put_artifact(str(folder), _artifact(content), content)
    (folder / "tmp" / "spill.tmp").write_bytes(b"x")
    assert store.purge(str(folder)) == 3
    assert list((folder / "artifacts").iterdir()) == []
    assert list((folder / "tmp").iterdir()) == []
    assert store.list_artifacts(str(folder)) == []
    assert (folder / STATE_FILE).exists()
    assert store.purge(str(folder)) == 0


def test_state_rows_are_never_deleted(store: FileWorkspaceStore, state: WorkspaceState) -> None:
    folder = _created(store, state)
    store.put_artifact(str(folder), _artifact(b"one"), b"one")
    with closing(sqlite3.connect(folder / STATE_FILE)) as raw, pytest.raises(sqlite3.Error):
        raw.execute("DELETE FROM artifacts")


# INT-047: reassign moves an Unassigned workspace to a client (ENV-09)


def test_reassign_moves_the_folder_and_state(store: FileWorkspaceStore) -> None:
    workspace_id = new_workspace_id()
    client_id = new_client_id()
    old = store.default_folder(None, workspace_id)
    store.create(old, WorkspaceState(workspace_id=workspace_id, client_id=None, schema_version=1))
    content = b"a,b\n1,2\n"
    artifact = _artifact(content)
    store.put_artifact(old, artifact, content)
    new = store.default_folder(client_id, workspace_id)
    store.reassign(old, client_id, new)
    assert not Path(old).exists()
    assert store.read_state(new).client_id == client_id
    assert store.read_artifact(new, artifact.id) == content
    if POSIX:
        assert stat.S_IMODE(Path(new).parent.stat().st_mode) == 0o700


def test_reassign_in_place(store: FileWorkspaceStore, tmp_path: Path) -> None:
    workspace_id = new_workspace_id()
    client_id = new_client_id()
    folder = str(tmp_path / "chosen")
    store.create(
        folder, WorkspaceState(workspace_id=workspace_id, client_id=None, schema_version=1)
    )
    store.reassign(folder, client_id, None)
    assert store.read_state(folder).client_id == client_id
    store.reassign(folder, None, None)
    assert store.read_state(folder).client_id is None


def test_reassign_refuses_a_taken_target(store: FileWorkspaceStore, tmp_path: Path) -> None:
    workspace_id = new_workspace_id()
    old = store.default_folder(None, workspace_id)
    store.create(old, WorkspaceState(workspace_id=workspace_id, client_id=None, schema_version=1))
    taken = tmp_path / "taken"
    taken.mkdir()
    with pytest.raises(FileExistsError):
        store.reassign(old, new_client_id(), str(taken))
    assert store.read_state(old).client_id is None
    with pytest.raises(FileNotFoundError):
        store.reassign(str(tmp_path / "missing"), new_client_id(), None)


def test_migration_5_adds_deduplicated_counts_with_zero_for_old_rows(
    store: FileWorkspaceStore, state: WorkspaceState
) -> None:
    """INT-017: a workspace written at version 4 keeps its transform and recipe rows, which
    read back with ``rows_deduplicated`` 0."""
    from dataloaderpp.infrastructure.workspace.state_migrations import V3, V4

    assert STATE_SCHEMA_VERSION >= 5
    folder = _created(store, state)
    source, output = new_id("art"), new_id("art")
    with closing(sqlite3.connect(folder / STATE_FILE, isolation_level=None)) as raw:
        for name in ("transforms", "recipe_runs", "exports", "xlsx_imports", "parquet_imports"):
            raw.execute(f"DROP TRIGGER {name}_never_deleted")
            raw.execute(f"DROP TABLE {name}")
        # INT-033 schema 9, INT-036 schema 10, INT-066 schema 11, INT-124 schema 13 and
        # INT-131 schema 14 and INT-147 schema 15; triggers go with their tables.
        for name in (
            "sealing",
            "failure_summaries",
            "job_diagnoses",
            "job_sends",
            "job_results",
            "job_events",
            "jobs",
            "approvals",
            "plans",
        ):
            raw.execute(f"DROP TABLE {name}")
        for statement in (*V3, *V4):
            raw.execute(statement)
        raw.execute("PRAGMA user_version = 4")
        raw.execute(
            "INSERT INTO transforms VALUES (?, ?, NULL, 'trim', 1, ?, NULL, 2, 2, 0, 0, 0, ?)",
            (output, source, "0" * 64, NOW.isoformat()),
        )
        raw.execute(
            "INSERT INTO recipe_runs VALUES (?, ?, ?, 1, 2, 2, 0, 0, 0, ?)",
            (output, source, "1" * 64, NOW.isoformat()),
        )
    (transform,) = store.list_transforms(str(folder))
    (recipe_run,) = store.list_recipe_runs(str(folder))
    assert transform.rows_deduplicated == 0
    assert recipe_run.rows_deduplicated == 0
    with closing(sqlite3.connect(folder / STATE_FILE)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone() == (STATE_SCHEMA_VERSION,)
        for name in ("transforms", "recipe_runs"):
            columns = [row[1] for row in raw.execute(f"PRAGMA table_info({name})")]
            assert "rows_deduplicated" in columns


def test_migration_6_adds_an_exports_table(
    store: FileWorkspaceStore, state: WorkspaceState
) -> None:
    """INT-019: one row per export; IDs, format, counts and the file's checksum, never its
    path, a column name or a value. Rows are never deleted."""
    from dataloaderpp.core.exports import ExportRecord

    assert STATE_SCHEMA_VERSION >= 6
    folder = _created(store, state)
    artifact = _artifact(b"table bytes")
    store.put_artifact(str(folder), artifact, b"table bytes")
    record = ExportRecord(
        export_id=new_id("exp"),
        artifact_id=artifact.id,
        artifact_sha256=artifact.sha256,
        format="csv",  # type: ignore[arg-type]
        rows=2,
        column_count=3,
        columns_excluded=1,
        file_sha256="f" * 64,
        created_at=NOW,
    )
    store.record_export(str(folder), record)
    assert store.list_exports(str(folder)) == [record]
    with closing(sqlite3.connect(folder / STATE_FILE)) as raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(exports)")]
        assert columns == [
            "export_id",
            "artifact_id",
            "artifact_sha256",
            "format",
            "rows",
            "column_count",
            "columns_excluded",
            "file_sha256",
            "created_at",
        ]
        with pytest.raises(sqlite3.DatabaseError):
            raw.execute("DELETE FROM exports")


def test_migration_7_adds_an_xlsx_imports_table(
    store: FileWorkspaceStore, state: WorkspaceState
) -> None:
    """INT-010: one row per XLSX import; artifact IDs, checksum, sheet number and counts,
    never a sheet name, column name or value. Rows are never deleted."""
    from dataloaderpp.core.imports import XlsxImportRecord

    assert STATE_SCHEMA_VERSION >= 7
    folder = _created(store, state)
    source, table = _artifact(b"source bytes"), _artifact(b"table bytes")
    store.put_artifact(str(folder), source, b"source bytes")
    store.put_artifact(str(folder), table, b"table bytes")
    record = XlsxImportRecord(
        source_artifact_id=source.id,
        table_artifact_id=table.id,
        source_sha256=source.sha256,
        sheet_number=2,
        header=False,
        column_count=3,
        step_version="xlsx_import/1",
        created_at=NOW,
    )
    store.record_xlsx_import(str(folder), record)
    assert store.list_xlsx_imports(str(folder)) == [record]
    assert store.list_imports(str(folder)) == []
    with closing(sqlite3.connect(folder / STATE_FILE)) as raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(xlsx_imports)")]
        assert columns == [
            "table_artifact_id",
            "source_artifact_id",
            "source_sha256",
            "sheet_number",
            "header",
            "column_count",
            "step_version",
            "created_at",
        ]
        with pytest.raises(sqlite3.DatabaseError):
            raw.execute("DELETE FROM xlsx_imports")


def test_migration_8_adds_a_parquet_imports_table(
    store: FileWorkspaceStore, state: WorkspaceState
) -> None:
    """INT-051: one row per Parquet import; artifact IDs, checksum and column count, never a
    column name or value. Rows are never deleted."""
    from dataloaderpp.core.imports import ParquetImportRecord

    assert STATE_SCHEMA_VERSION >= 8
    folder = _created(store, state)
    source, table = _artifact(b"source bytes"), _artifact(b"table bytes")
    store.put_artifact(str(folder), source, b"source bytes")
    store.put_artifact(str(folder), table, b"table bytes")
    record = ParquetImportRecord(
        source_artifact_id=source.id,
        table_artifact_id=table.id,
        source_sha256=source.sha256,
        column_count=3,
        step_version="parquet_import/1",
        created_at=NOW,
    )
    store.record_parquet_import(str(folder), record)
    assert store.list_parquet_imports(str(folder)) == [record]
    assert store.list_xlsx_imports(str(folder)) == []
    with closing(sqlite3.connect(folder / STATE_FILE)) as raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(parquet_imports)")]
        assert columns == [
            "table_artifact_id",
            "source_artifact_id",
            "source_sha256",
            "column_count",
            "step_version",
            "created_at",
        ]
        with pytest.raises(sqlite3.DatabaseError):
            raw.execute("DELETE FROM parquet_imports")


def test_a_migration_another_process_finished_first_is_not_run_again(
    store: FileWorkspaceStore, state: WorkspaceState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two processes opening a workspace after an upgrade both read the old version; the
    one that waits for the write lock must see the version the other left, not rerun it."""
    from dataloaderpp.infrastructure.workspace import store as module

    folder = _created(store, state)
    real = module._version
    reads = iter([STATE_SCHEMA_VERSION - 1])
    monkeypatch.setattr(module, "_version", lambda db: next(reads, None) or real(db))
    assert store.read_state(str(folder)).schema_version == STATE_SCHEMA_VERSION
