"""INT-052: artifact files and their record are stored in one commit (STO-06, §14).

Files are staged in the workspace ``tmp/``, checksummed as streams, then moved into
``artifacts/`` and recorded in one transaction. A failure before the commit leaves no row,
no file and no record. Synthetic bytes only.
"""

import hashlib
import sqlite3
import stat
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.core.imports import ImportRecord
from dataloaderpp.core.journal import JobNotFoundError, JobResult, ResultKind
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.registry import new_client_id
from dataloaderpp.core.workspace import (
    ArtifactExistsError,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactStagingError,
    StagedArtifact,
    WorkspaceState,
    new_workspace_id,
)
from dataloaderpp.infrastructure.workspace import (
    STATE_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
)

NOW = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)
POSIX = sys.platform != "win32"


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


def _staged(folder: Path, content: bytes, *, name: str | None = None) -> StagedArtifact:
    path = folder / "tmp" / (name or f"{new_id('stg')}.bin")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    artifact = Artifact(
        id=new_id("art"),
        dataset_id=new_id("ds"),
        classification=Classification.RAW_RESTRICTED,
        sha256=hashlib.sha256(content).hexdigest(),
        schema_hash="0" * 64,
        row_count=2,
        created_at=NOW,
    )
    return StagedArtifact(artifact=artifact, path=path)


def _record(source: Artifact, table: Artifact) -> ImportRecord:
    return ImportRecord(
        source_artifact_id=source.id,
        table_artifact_id=table.id,
        source_sha256=source.sha256,
        encoding="utf-8",
        delimiter=",",
        quote='"',
        header=True,
        skip_malformed=False,
        column_count=2,
        rejected_count=0,
        step_version="csv_import/1",
        created_at=NOW,
    )


def _rows(folder: Path, table: str) -> int:
    with closing(sqlite3.connect(folder / STATE_FILE)) as db:
        return int(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608 - fixed names


def _files(folder: Path) -> list[str]:
    return sorted(path.name for path in (folder / "artifacts").iterdir())


def test_sha256_file_reads_in_pieces(tmp_path: Path) -> None:
    path = tmp_path / "big.bin"
    content = bytes(range(256)) * 20_000  # about 5 MB, more than one read
    path.write_bytes(content)
    assert sha256_file(path) == hashlib.sha256(content).hexdigest()


def test_files_and_record_land_together(store: FileWorkspaceStore, folder: Path) -> None:
    source = _staged(folder, b"a,b\n1,2\n")
    table = _staged(folder, b"parquet bytes")
    store.commit(str(folder), (source, table), (_record(source.artifact, table.artifact),))
    assert _files(folder) == sorted([source.artifact.id, table.artifact.id])
    assert _rows(folder, "artifacts") == 2
    assert _rows(folder, "imports") == 1
    assert not source.path.exists()
    assert not table.path.exists()
    assert store.read_artifact(str(folder), table.artifact.id) == b"parquet bytes"
    if POSIX:
        mode = stat.S_IMODE((folder / "artifacts" / table.artifact.id).stat().st_mode)
        assert mode == 0o400


def test_a_failing_record_leaves_nothing(store: FileWorkspaceStore, folder: Path) -> None:
    source = _staged(folder, b"source")
    table = _staged(folder, b"table")
    # The job result names a job the journal does not have, so its insert fails after
    # both files were moved and the import record went in.
    orphan = JobResult(
        job_id=new_id("job"), kind=ResultKind.SUCCESS, artifact_id=table.artifact.id, rows=1
    )
    with pytest.raises(JobNotFoundError):
        store.commit(
            str(folder), (source, table), (_record(source.artifact, table.artifact), orphan)
        )
    assert _files(folder) == []
    assert _rows(folder, "artifacts") == 0
    assert _rows(folder, "imports") == 0


def test_a_failure_on_the_second_file_leaves_nothing(
    store: FileWorkspaceStore, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _staged(folder, b"first")
    second = _staged(folder, b"second")
    import dataloaderpp.infrastructure.workspace.store as module

    real = module.os.replace
    calls = 0

    def flaky(src: object, dst: object) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")
        real(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(module.os, "replace", flaky)
    with pytest.raises(OSError, match="disk full"):
        store.commit(str(folder), (first, second), ())
    assert _files(folder) == []
    assert _rows(folder, "artifacts") == 0
    with pytest.raises(ArtifactNotFoundError):
        store.read_artifact(str(folder), first.artifact.id)


def test_a_staged_file_that_changed_is_refused(store: FileWorkspaceStore, folder: Path) -> None:
    staged = _staged(folder, b"what was hashed")
    staged.path.write_bytes(b"what is there now")
    with pytest.raises(ArtifactIntegrityError):
        store.commit(str(folder), (staged,), ())
    assert _files(folder) == []
    assert _rows(folder, "artifacts") == 0


def test_a_staged_file_outside_tmp_is_refused(
    store: FileWorkspaceStore, folder: Path, tmp_path: Path
) -> None:
    staged = _staged(folder, b"bytes")
    outside = tmp_path / "elsewhere.bin"
    outside.write_bytes(b"bytes")
    with pytest.raises(ArtifactStagingError):
        store.commit(str(folder), (StagedArtifact(staged.artifact, outside),), ())
    assert outside.exists()
    assert _rows(folder, "artifacts") == 0


def test_a_staged_file_in_a_subfolder_of_tmp_is_accepted(
    store: FileWorkspaceStore, folder: Path
) -> None:
    staged = _staged(folder, b"bytes", name="run-1/steps/step-001.parquet")
    store.commit(str(folder), (staged,), ())
    assert _files(folder) == [staged.artifact.id]


def test_a_live_artifact_is_never_overwritten(store: FileWorkspaceStore, folder: Path) -> None:
    first = _staged(folder, b"kept")
    store.commit(str(folder), (first,), ())
    again = _staged(folder, b"kept")
    clash = StagedArtifact(first.artifact, again.path)
    with pytest.raises(ArtifactExistsError):
        store.commit(str(folder), (clash,), ())
    assert store.read_artifact(str(folder), first.artifact.id) == b"kept"
    assert again.path.exists()


def test_an_orphan_file_with_the_same_id_is_replaced(
    store: FileWorkspaceStore, folder: Path
) -> None:
    staged = _staged(folder, b"the real one")
    orphan = folder / "artifacts" / staged.artifact.id
    orphan.write_bytes(b"left by a crash")
    orphan.chmod(0o400)
    store.commit(str(folder), (staged,), ())
    assert store.read_artifact(str(folder), staged.artifact.id) == b"the real one"


def test_put_artifact_still_takes_bytes_and_leaves_tmp_empty(
    store: FileWorkspaceStore, folder: Path
) -> None:
    staged = _staged(folder, b"bytes")
    staged.path.unlink()
    store.put_artifact(str(folder), staged.artifact, b"bytes")
    assert store.read_artifact(str(folder), staged.artifact.id) == b"bytes"
    assert list((folder / "tmp").iterdir()) == []


def test_artifact_path_is_checked_and_read_only(store: FileWorkspaceStore, folder: Path) -> None:
    staged = _staged(folder, b"table bytes")
    store.commit(str(folder), (staged,), ())
    path = store.artifact_path(str(folder), staged.artifact.id)
    assert path == folder / "artifacts" / staged.artifact.id
    assert path.read_bytes() == b"table bytes"
    path.chmod(0o600)
    path.write_bytes(b"changed under it")
    with pytest.raises(ArtifactIntegrityError):
        store.artifact_path(str(folder), staged.artifact.id)
    with pytest.raises(ArtifactNotFoundError):
        store.artifact_path(str(folder), new_id("art"))
