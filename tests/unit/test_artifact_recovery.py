"""INT-052: startup recovery removes artifact files that no live row points at (STO-07).

A crash between moving a file into ``artifacts/`` and the commit leaves a file with no row.
Opening the workspace removes it, and keeps every live artifact. Recovery takes the same
write lock as a commit, so it never removes a file another process is committing.
"""

import hashlib
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.registry import new_client_id
from dataloaderpp.core.workspace import StagedArtifact, WorkspaceState, new_workspace_id
from dataloaderpp.infrastructure.workspace import (
    STATE_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
)

NOW = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> FileWorkspaceStore:
    return FileWorkspaceStore(tmp_path / "data")


@pytest.fixture
def folder(store: FileWorkspaceStore) -> Path:
    state = WorkspaceState(
        workspace_id=new_workspace_id(),
        client_id=new_client_id(),
        schema_version=STATE_SCHEMA_VERSION,
    )
    path = store.default_folder(state.client_id, state.workspace_id)
    store.create(path, state)
    return Path(path)


def _artifact(content: bytes) -> Artifact:
    return Artifact(
        id=new_id("art"),
        dataset_id=new_id("ds"),
        classification=Classification.RAW_RESTRICTED,
        sha256=hashlib.sha256(content).hexdigest(),
        schema_hash="0" * 64,
        row_count=1,
        created_at=NOW,
    )


def test_an_orphan_file_is_removed_and_a_live_one_kept(
    store: FileWorkspaceStore, folder: Path
) -> None:
    live = _artifact(b"live")
    store.put_artifact(str(folder), live, b"live")
    orphan = folder / "artifacts" / new_id("art")
    orphan.write_bytes(b"left by a crash")
    orphan.chmod(0o400)
    leftover = folder / "artifacts" / new_id("art")
    leftover.mkdir()
    (leftover / "part").write_bytes(b"x")
    assert store.recover(str(folder)) == 2
    assert sorted(p.name for p in (folder / "artifacts").iterdir()) == [live.id]
    assert store.read_artifact(str(folder), live.id) == b"live"
    assert store.recover(str(folder)) == 0


def test_recovery_still_empties_tmp(store: FileWorkspaceStore, folder: Path) -> None:
    (folder / "tmp" / "spill.tmp").write_bytes(b"x")
    assert store.recover(str(folder)) == 1
    assert list((folder / "tmp").iterdir()) == []


def test_recovery_waits_for_a_commit_in_progress(store: FileWorkspaceStore, folder: Path) -> None:
    """Another process holds the write lock while its file is already in ``artifacts/``
    but not yet committed; recovery waits and then keeps the committed file."""
    artifact = _artifact(b"being committed")
    target = folder / "artifacts" / artifact.id
    holder = sqlite3.connect(folder / STATE_FILE, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    holder.execute(
        "INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, 1, NULL, NULL, 15, ?, NULL)",
        (
            artifact.id,
            artifact.dataset_id,
            artifact.classification.value,
            artifact.sha256,
            artifact.schema_hash,
            NOW.isoformat(),
        ),
    )
    target.write_bytes(b"being committed")
    result: list[int] = []
    worker = threading.Thread(target=lambda: result.append(store.recover(str(folder))))
    worker.start()
    time.sleep(0.3)
    assert worker.is_alive()  # waiting for the lock
    holder.execute("COMMIT")
    holder.close()
    worker.join(timeout=10)
    assert result == [0]
    assert target.exists()
    assert store.read_artifact(str(folder), artifact.id) == b"being committed"


def test_a_commit_interrupted_before_its_end_is_cleaned_on_open(
    store: FileWorkspaceStore, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A process killed after moving its file but before the commit: simulated by a
    commit whose cleanup never runs."""
    content = b"half done"
    artifact = _artifact(content)
    staged = folder / "tmp" / "half.bin"
    staged.write_bytes(content)
    import dataloaderpp.infrastructure.workspace.store as module

    def killed(*_: object) -> None:
        raise SystemExit  # stands in for the process ending

    monkeypatch.setattr(module, "_remove_moved", killed)
    real_commit = module._finish
    monkeypatch.setattr(module, "_finish", lambda db: (_ for _ in ()).throw(SystemExit()))
    with pytest.raises(SystemExit):
        store.commit(str(folder), (StagedArtifact(artifact, staged),), ())
    monkeypatch.setattr(module, "_finish", real_commit)
    assert (folder / "artifacts" / artifact.id).exists()  # the file got there
    assert store.recover(str(folder)) >= 1
    assert list((folder / "artifacts").iterdir()) == []


def test_tmp_is_left_alone_while_a_run_sends_a_job(store: FileWorkspaceStore, folder: Path) -> None:
    """A run (a `dlpp run` in a terminal, or the window) streams result files into
    ``tmp/`` while it holds its job's run lock. Opening the workspace elsewhere must not
    remove them; the next open after the run ends does."""
    from dataloaderpp.infrastructure.workspace import FileRunLocks

    result = folder / "tmp" / "res-streaming.csv"
    with FileRunLocks().hold(str(folder), new_id("job")):
        result.write_text("sf__Id,sf__Created\n", encoding="utf-8")
        assert store.recover(str(folder)) == 0
        with store.database(str(folder)):
            pass
        assert result.is_file()
    store.recover(str(folder))
    assert not result.exists()
