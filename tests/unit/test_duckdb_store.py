"""INT-007 part 2: one data.duckdb per workspace (STO-07, ENV-09)."""

import sys
from pathlib import Path

import duckdb
import polars as pl
import pytest

from dataloaderpp.core.registry import new_client_id
from dataloaderpp.core.workspace import WorkspaceState, new_workspace_id
from dataloaderpp.infrastructure.workspace import (
    DATA_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
)

POSIX = sys.platform != "win32"


@pytest.fixture
def store(tmp_path: Path) -> FileWorkspaceStore:
    return FileWorkspaceStore(tmp_path / "data")


def _workspace(store: FileWorkspaceStore, client_id: str | None = None) -> Path:
    workspace_id = new_workspace_id()
    folder = Path(store.default_folder(client_id, workspace_id))
    store.create(
        str(folder),
        WorkspaceState(
            workspace_id=workspace_id, client_id=client_id, schema_version=STATE_SCHEMA_VERSION
        ),
    )
    return folder


def _quoted(path: Path) -> str:
    return str(path).replace("'", "''")


def test_create_makes_one_database(store: FileWorkspaceStore) -> None:
    folder = _workspace(store)
    assert (folder / DATA_FILE).is_file()
    with store.database(str(folder)) as db:
        db.execute("CREATE TABLE t AS SELECT 1 AS i")
    with store.database(str(folder)) as db:
        assert db.execute("SELECT i FROM t").fetchall() == [(1,)]


def test_spill_goes_to_the_workspace_tmp(store: FileWorkspaceStore) -> None:
    folder = _workspace(store)
    with store.database(str(folder)) as db:
        setting = db.execute("SELECT current_setting('temp_directory')").fetchone()
    assert setting is not None
    assert Path(setting[0]) == folder / "tmp"


def test_another_database_cannot_be_attached(store: FileWorkspaceStore) -> None:
    mine = _workspace(store, new_client_id())
    theirs = _workspace(store, new_client_id())
    with store.database(str(mine)) as db:
        for target in (
            theirs / DATA_FILE,
            mine / "artifacts" / ".." / ".." / theirs.name / DATA_FILE,
        ):
            with pytest.raises(duckdb.Error):
                db.execute(f"ATTACH '{_quoted(target)}' AS other")


def test_files_outside_the_workspace_are_refused(store: FileWorkspaceStore, tmp_path: Path) -> None:
    folder = _workspace(store)
    outside = tmp_path / "outside.parquet"
    pl.DataFrame({"a": [9]}).write_parquet(outside)
    inside = folder / "tmp" / "inside.parquet"
    with store.database(str(folder)) as db:
        pl.DataFrame({"a": [1, 2]}).write_parquet(inside)
        query = f"SELECT sum(a) FROM read_parquet('{_quoted(inside)}')"  # noqa: S608 - test path
        assert db.execute(query).fetchone() == (3,)
        with pytest.raises(duckdb.Error):
            db.execute(f"SELECT * FROM read_parquet('{_quoted(outside)}')")  # noqa: S608 - test path
        with pytest.raises(duckdb.Error):
            db.execute(f"COPY (SELECT 1) TO '{_quoted(tmp_path / 'out.csv')}'")


def test_configuration_is_locked(store: FileWorkspaceStore, tmp_path: Path) -> None:
    folder = _workspace(store)
    with store.database(str(folder)) as db:
        for statement in (
            f"SET temp_directory = '{_quoted(tmp_path)}'",
            "SET enable_external_access = true",
            "SET lock_configuration = false",
            "SET allowed_directories = ['/']",
            "LOAD httpfs",
        ):
            with pytest.raises(duckdb.Error):
                db.execute(statement)


def test_orphaned_spill_files_are_removed_on_open(store: FileWorkspaceStore) -> None:
    folder = _workspace(store)
    (folder / "tmp" / "duckdb_temp_storage-0.tmp").write_bytes(b"x")
    (folder / "tmp" / "old").mkdir()
    with store.database(str(folder)):
        assert list((folder / "tmp").iterdir()) == []


def test_purge_resets_the_database(store: FileWorkspaceStore) -> None:
    folder = _workspace(store)
    with store.database(str(folder)) as db:
        db.execute("CREATE TABLE t AS SELECT 1 AS i")
    store.purge(str(folder))
    with store.database(str(folder)) as db:
        tables = db.execute("SELECT table_name FROM information_schema.tables").fetchall()
    assert tables == []


def test_a_folder_without_state_is_refused(store: FileWorkspaceStore, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError), store.database(str(tmp_path)):
        pass
    assert not (tmp_path / DATA_FILE).exists()


@pytest.mark.skipif(not POSIX, reason="owner-only modes are POSIX")
def test_database_file_is_owner_only(store: FileWorkspaceStore) -> None:
    folder = _workspace(store)
    assert (folder / DATA_FILE).stat().st_mode & 0o077 == 0


def test_memory_is_capped_and_the_cap_is_locked(store: FileWorkspaceStore) -> None:
    """INT-053: a cap below the computer's memory makes big imports, profiles and the
    duplicate step spill to tmp/ instead of running out of memory."""
    folder = _workspace(store)
    with store.database(str(folder)) as db:
        row = db.execute("SELECT current_setting('memory_limit')").fetchone()
        assert row is not None
        assert row[0] != ""
        with pytest.raises(duckdb.Error):
            db.execute("SET memory_limit = '64GB'")


def test_the_cap_follows_the_computers_memory(tmp_path: Path) -> None:
    from dataloaderpp.core.resources import GIB
    from dataloaderpp.infrastructure.workspace import duckdb_store

    folder = tmp_path / "w"
    (folder / "tmp").mkdir(parents=True)
    with duckdb_store.connect(
        folder, tmp=folder / "tmp", readable=(folder / "tmp",), physical_memory=10 * GIB
    ) as db:
        row = db.execute("SELECT current_setting('memory_limit')").fetchone()
    assert row is not None
    assert row[0] == "4.0 GiB"
