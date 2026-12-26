"""``FileWorkspaceStore``: the only code that writes workspace folders (INT-007).

Layout under the data folder (STO-09)::

    clients/<client-uuid>/workspaces/<workspace-uuid>/
    unassigned/workspaces/<workspace-uuid>/
        state.sqlite   identity and artifact index, no values (STO-06, ENC-06)
        data.duckdb    working tables, joins and staging (STO-07)
        artifacts/     one file per artifact, named by its ID, read-only once written
        recipes/       one JSON file per recipe, named by its slug (§5.3)
        mappings/      one folder per mapping, one file per saved version (INT-031)
        validation/    one manifest per validated table: rows left out and why (INT-031)
        tmp/           spill files; emptied when the workspace opens (STO-07)
        opened/        strict workspaces only: plain copies of sealed artifacts while they
                       are read; emptied when the workspace opens or closes (INT-147)

A strict privacy workspace is sealed once (INT-147): its artifact files are AES-GCM
encrypted with the workspace's data key from the OS keyring (``sealing``), and its DuckDB
database is opened in memory, so ``data.duckdb`` is no longer written. Engines still read a
plain file: ``artifact_path`` opens the sealed file into ``opened/`` and returns that copy.

Folders are owner-only (0700) and files 0600 on macOS and Linux; on Windows the user
profile's permissions apply.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import sqlite3
import sys
import uuid
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import duckdb
from pydantic import BaseModel, ValidationError

from dataloaderpp.core.errors import ApprovalMismatchError
from dataloaderpp.core.exports import ExportRecord
from dataloaderpp.core.failure_review import FailureSummary
from dataloaderpp.core.imports import ImportRecord, ParquetImportRecord, XlsxImportRecord
from dataloaderpp.core.journal import (
    JobConflictError,
    JobDiagnosis,
    JobEvent,
    JobHeader,
    JobNotFoundError,
    JobPayload,
    JobRecord,
    JobRecordInvalidError,
    JobResult,
)
from dataloaderpp.core.mapping_versions import (
    MappingVersionExistsError,
    MappingVersionNotFoundError,
)
from dataloaderpp.core.models import ID_PATTERN, Approval, Artifact, ExecutionPlan, sha256_file
from dataloaderpp.core.plans import PlanIntegrityError, PlanNotFoundError
from dataloaderpp.core.recipes import SLUG_PATTERN, RecipeNotFoundError, RecipeRunRecord
from dataloaderpp.core.transforms import TransformRecord
from dataloaderpp.core.workspace import (
    ArtifactExistsError,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactStagingError,
    StagedArtifact,
    WorkspaceKeyMissingError,
    WorkspaceKeys,
    WorkspaceState,
    WorkspaceVersionError,
    folder_part,
)
from dataloaderpp.infrastructure.workspace import duckdb_store, sealing
from dataloaderpp.infrastructure.workspace.run_lock import any_held
from dataloaderpp.infrastructure.workspace.state_migrations import MIGRATIONS, SCHEMA_VERSION

STATE_FILE: Final = "state.sqlite"
STATE_SCHEMA_VERSION: Final = SCHEMA_VERSION
ARTIFACTS: Final = "artifacts"
RECIPES: Final = "recipes"
MAPPINGS: Final = "mappings"
VALIDATION: Final = "validation"
USER_MATCHES: Final = "user-matches"
#: Saved owner match tables a workspace lists; older ones are left on disk, unread.
MAX_USER_MATCH_FILES: Final = 200
_USER_MATCH: Final = re.compile(r"^users-[0-9a-f]{16}$")
_RECIPE_SUFFIX: Final = ".json"
_VERSION_FILE: Final = re.compile(r"^v(\d{4})\.json$")
_MANIFEST_SUFFIX: Final = ".manifest.json"
_SLUG: Final = re.compile(SLUG_PATTERN)
_ENTITY: Final = re.compile(ID_PATTERN)
TMP: Final = "tmp"
OPENED: Final = "opened"
_SEALING_SUFFIX: Final = ".sealing"

_POSIX: Final = sys.platform != "win32"
#: How long a writer waits for another's write lock (a commit moving large files).
_LOCK_SECONDS: Final = 60.0


def _owner_only_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if _POSIX:
        path.chmod(0o700)


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).isoformat()


@contextlib.contextmanager
def _connect(path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(path, isolation_level=None, timeout=_LOCK_SECONDS)
    try:
        yield connection
    finally:
        connection.close()


@contextlib.contextmanager
def _transaction(db: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def _version(db: sqlite3.Connection) -> int:
    return int(db.execute("PRAGMA user_version").fetchone()[0])


def _migrate(db: sqlite3.Connection) -> None:
    found = _version(db)
    if found > SCHEMA_VERSION:
        raise WorkspaceVersionError(found, SCHEMA_VERSION)
    for version in range(found, SCHEMA_VERSION):
        with _transaction(db):
            if _version(db) > version:
                continue  # another process ran this step while this one waited for the lock
            for statement in MIGRATIONS[version]:
                db.execute(statement)
            db.execute(f"PRAGMA user_version = {version + 1}")


def _count_files(folder: Path) -> int:
    return sum(1 for path in folder.rglob("*") if not path.is_dir())


def _empty(folder: Path) -> int:
    """Remove everything inside ``folder``; return the number of files removed."""
    removed = _count_files(folder)
    for child in folder.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    return removed


def _remove(path: Path) -> None:
    """Remove a file or folder that may be read-only."""
    if path.is_dir() and not path.is_symlink():
        for child in path.rglob("*"):
            if not child.is_symlink():
                child.chmod(0o700 if child.is_dir() else 0o600)
        shutil.rmtree(path)
        return
    if not path.is_symlink():
        path.chmod(0o600)
    path.unlink(missing_ok=True)


def _user_match_data(workspace_id: str, version: str) -> bytes:
    """The associated data for a sealed user-match file: a file moved to another name or
    workspace doesn't open."""
    return sealing.associated_data(workspace_id, f"{USER_MATCHES}/{version}")


def _empty_files(folder: Path) -> int:
    """Remove the files inside ``folder``, read-only ones too; return how many."""
    removed = 0
    for child in folder.iterdir():
        _remove(child)
        removed += 1
    return removed


def _sync(path: Path) -> None:
    """Flush a staged file to disk before it is moved (a writable handle, for Windows)."""
    try:
        handle = os.open(path, os.O_RDWR)
    except PermissionError:
        handle = os.open(path, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def _sync_dir(folder: Path) -> None:
    """Flush the folder's entries, so the moves survive a power cut (POSIX only)."""
    if not _POSIX:
        return
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def _finish(db: sqlite3.Connection) -> None:
    db.execute("COMMIT")


def _remove_moved(paths: Sequence[Path]) -> None:
    for path in paths:
        with contextlib.suppress(OSError):
            _remove(path)


class FileWorkspaceStore:
    """Workspace folders under one data folder."""

    def __init__(self, data_root: Path, keys: WorkspaceKeys | None = None) -> None:
        self._root = data_root
        self._keys = keys
        self._sealed: set[str] = set()

    # Sealing (INT-147, ENC-04, ENC-05)

    def sealed(self, folder: str) -> bool:
        """Is this a sealed (strict privacy) workspace? Sealing is never undone."""
        key = str(Path(folder).resolve())
        if key in self._sealed:
            return True
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            found = db.execute("SELECT 1 FROM sealing WHERE id = 1").fetchone() is not None
        if found:
            self._sealed.add(key)
        return found

    def _key(self, folder: str) -> tuple[str, bytes]:
        """The workspace ID and its data key; ``WorkspaceKeyMissingError`` without one."""
        if self._keys is None:
            raise WorkspaceKeyMissingError
        workspace_id = self.read_state(folder).workspace_id
        return workspace_id, self._keys.key(workspace_id)

    def seal(self, folder: str) -> int:
        """Seal the workspace: make its data key if it has none, mark it sealed, encrypt
        every artifact file that isn't yet, and remove ``data.duckdb``. Safe to run again,
        and after a crash part way: a file already sealed is left as it is. Returns how
        many files were encrypted now."""
        if self._keys is None:
            raise WorkspaceKeyMissingError
        root = Path(folder)
        self._keys.create(self.read_state(folder).workspace_id)
        workspace_id, key = self._key(folder)
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                db.execute(
                    "INSERT OR IGNORE INTO sealing (id, sealed_at) VALUES (1, ?)",
                    (_iso(datetime.now(UTC)),),
                )
                live = [
                    str(row[0])
                    for row in db.execute("SELECT id FROM artifacts WHERE deleted_at IS NULL")
                ]
        self._sealed.add(str(root.resolve()))
        artifacts = root / ARTIFACTS
        done = 0
        for artifact_id in live:
            path = artifacts / artifact_id
            if not path.is_file() or path.is_symlink() or sealing.is_sealed(path):
                continue
            target = artifacts / f"{artifact_id}{_SEALING_SUFFIX}"
            if target.exists() or target.is_symlink():  # left by a crash part way
                _remove(target)
            sealing.seal_file(path, target, key, sealing.associated_data(workspace_id, artifact_id))
            path.chmod(0o600)
            os.replace(target, path)  # noqa: PTH105 - one call to watch in tests
            path.chmod(0o400)
            done += 1
        _sync_dir(artifacts)
        done += self._seal_user_matches(folder)
        # A sealed workspace's database lives in memory. Sealing can happen while a file
        # database is open (strict turned on for the client, first use inside a step), and
        # Windows won't remove an open file: the next open removes it then.
        with contextlib.suppress(OSError):
            duckdb_store.remove(root)
        return done

    def close_opened(self, folder: str) -> int:
        """Remove the plain copies in ``opened/``, unless a run holds a job's run lock (it
        may be reading one). Returns how many went."""
        opened = Path(folder) / OPENED
        if not opened.is_dir() or any_held(folder):
            return 0
        return _empty_files(opened)

    def _opened(self, folder: str, artifact_id: str, digest: str) -> Path:
        """The checked plain copy of a sealed artifact in ``opened/``, made if needed."""
        workspace_id, key = self._key(folder)
        opened = Path(folder) / OPENED
        _owner_only_dir(opened)
        copy = opened / artifact_id
        if copy.is_file() and not copy.is_symlink() and sha256_file(copy) == digest:
            return copy
        part = opened / f"{artifact_id}.{uuid.uuid4().hex}.part"
        sealing.open_file(
            Path(folder) / ARTIFACTS / artifact_id,
            part,
            key,
            sealing.associated_data(workspace_id, artifact_id),
        )
        if sha256_file(part) != digest:
            _remove(part)
            raise ArtifactIntegrityError
        part.chmod(0o400)
        if copy.exists() or copy.is_symlink():
            _remove(copy)
        os.replace(part, copy)  # noqa: PTH105 - one call to watch in tests
        return copy

    def default_folder(self, client_id: str | None, workspace_id: str) -> str:
        scope = (
            self._root / "unassigned"
            if client_id is None
            else self._root / "clients" / folder_part(client_id)
        )
        return str(scope / "workspaces" / folder_part(workspace_id))

    def create(self, folder: str, state: WorkspaceState) -> None:
        root = Path(folder)
        if root.exists() and any(root.iterdir()):
            msg = "The chosen folder is not empty."
            raise FileExistsError(msg)
        self._make_parents(root)
        _owner_only_dir(root)
        _owner_only_dir(root / ARTIFACTS)
        _owner_only_dir(root / TMP)
        state_path = root / STATE_FILE
        handle = os.open(state_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(handle)
        if _POSIX:
            state_path.chmod(0o600)
        with _connect(state_path) as db:
            _migrate(db)
            with _transaction(db):
                db.execute(
                    "INSERT INTO workspace (id, workspace_id, client_id) VALUES (1, ?, ?)",
                    (state.workspace_id, state.client_id),
                )
        with self.database(folder):
            pass

    @contextlib.contextmanager
    def database(self, folder: str) -> Iterator[duckdb.DuckDBPyConnection]:
        """The workspace's ``data.duckdb``, locked to its own folder (STO-07). Orphaned
        spill files are removed once the database is open, so a running session's files
        are never touched, and not at all while a run holds a job's run lock."""
        root = Path(folder)
        self._state_path(folder)
        tmp = root / TMP
        _owner_only_dir(tmp)
        sealed = self.sealed(folder)
        # opened/ is readable even before sealing: a workspace can be sealed while this
        # connection is open, and its plain copies are read from there.
        _owner_only_dir(root / OPENED)
        readable = (root / ARTIFACTS, tmp, root / OPENED)
        if sealed:
            with contextlib.suppress(OSError):
                duckdb_store.remove(root)
        with duckdb_store.connect(root, tmp=tmp, readable=readable, in_memory=sealed) as db:
            if not any_held(folder):
                _empty(tmp)
            yield db

    def _state_path(self, folder: str) -> Path:
        path = Path(folder) / STATE_FILE
        if not path.is_file():
            msg = "The workspace folder has no state file."
            raise FileNotFoundError(msg)
        return path

    def read_state(self, folder: str) -> WorkspaceState:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            row = db.execute("SELECT workspace_id, client_id FROM workspace").fetchone()
            version = _version(db)
        if row is None:
            msg = "The workspace state file is empty."
            raise FileNotFoundError(msg)
        return WorkspaceState(workspace_id=row[0], client_id=row[1], schema_version=version)

    def _make_parents(self, root: Path) -> None:
        for parent in reversed(root.parents):
            if parent.is_relative_to(self._root) and not parent.exists():
                _owner_only_dir(parent)

    def _set_client(self, folder: Path, client_id: str | None) -> None:
        with _connect(folder / STATE_FILE) as db:
            _migrate(db)
            with _transaction(db):
                db.execute("UPDATE workspace SET client_id = ? WHERE id = 1", (client_id,))

    def reassign(self, folder: str, client_id: str | None, new_folder: str | None) -> None:
        """Record ``client_id`` in the folder's state, moving the folder to ``new_folder``
        first when one is given. A failed state write moves the folder back."""
        source = Path(folder)
        self._state_path(folder)
        target = source if new_folder is None else Path(new_folder)
        if target != source:
            if target.exists():
                msg = "The workspace's new folder already exists."
                raise FileExistsError(msg)
            self._make_parents(target)
            source.rename(target)
        try:
            self._set_client(target, client_id)
        except BaseException:
            if target != source:
                target.rename(source)
            raise

    def scratch(self, folder: str) -> Path:
        """The workspace's ``tmp/`` folder, for files that live only during one step. It is
        emptied each time the workspace database opens, unless a run is in progress."""
        self._state_path(folder)
        tmp = Path(folder) / TMP
        _owner_only_dir(tmp)
        return tmp

    _IMPORT_COLUMNS: Final = (
        "source_artifact_id, table_artifact_id, source_sha256, encoding, delimiter, quote, "
        "header, skip_malformed, column_count, rejected_count, step_version, created_at"
    )

    def record_import(self, folder: str, record: ImportRecord) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, record)

    def list_imports(self, folder: str) -> list[ImportRecord]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._IMPORT_COLUMNS} FROM imports "  # noqa: S608 - fixed columns
                "ORDER BY created_at, table_artifact_id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [
            ImportRecord.model_validate(
                row | {"header": bool(row["header"]), "skip_malformed": bool(row["skip_malformed"])}
            )
            for row in rows
        ]

    _XLSX_IMPORT_COLUMNS: Final = (
        "table_artifact_id, source_artifact_id, source_sha256, sheet_number, header, "
        "column_count, step_version, created_at"
    )

    def record_xlsx_import(self, folder: str, record: XlsxImportRecord) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, record)

    def list_xlsx_imports(self, folder: str) -> list[XlsxImportRecord]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._XLSX_IMPORT_COLUMNS} FROM xlsx_imports "  # noqa: S608 - fixed columns
                "ORDER BY created_at, table_artifact_id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [
            XlsxImportRecord.model_validate(row | {"header": bool(row["header"])}) for row in rows
        ]

    _PARQUET_IMPORT_COLUMNS: Final = (
        "table_artifact_id, source_artifact_id, source_sha256, column_count, step_version, "
        "created_at"
    )

    def record_parquet_import(self, folder: str, record: ParquetImportRecord) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, record)

    def list_parquet_imports(self, folder: str) -> list[ParquetImportRecord]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._PARQUET_IMPORT_COLUMNS} FROM parquet_imports "  # noqa: S608 - fixed columns
                "ORDER BY created_at, table_artifact_id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [ParquetImportRecord.model_validate(row) for row in rows]

    _TRANSFORM_COLUMNS: Final = (
        "output_artifact_id, input_artifact_id, quarantine_artifact_id, operation, "
        "operation_version, operation_sha256, on_error, rows_in, rows_out, rows_quarantined, "
        "rows_skipped, rows_filtered, rows_deduplicated, created_at"
    )

    def record_transform(self, folder: str, record: TransformRecord) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, record)

    def list_transforms(self, folder: str) -> list[TransformRecord]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._TRANSFORM_COLUMNS} FROM transforms "  # noqa: S608 - fixed columns
                "ORDER BY created_at, output_artifact_id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [TransformRecord.model_validate(row) for row in rows]

    _EXPORT_COLUMNS: Final = (
        "export_id, artifact_id, artifact_sha256, format, rows, column_count, "
        "columns_excluded, file_sha256, created_at"
    )

    def record_export(self, folder: str, record: ExportRecord) -> None:
        params = record.model_dump(mode="json") | {"created_at": _iso(record.created_at)}
        placeholders = ", ".join(f":{name.strip()}" for name in self._EXPORT_COLUMNS.split(","))
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                db.execute(
                    f"INSERT INTO exports ({self._EXPORT_COLUMNS}) "  # noqa: S608 - fixed columns
                    f"VALUES ({placeholders})",
                    params,
                )

    def list_exports(self, folder: str) -> list[ExportRecord]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._EXPORT_COLUMNS} FROM exports "  # noqa: S608 - fixed columns
                "ORDER BY created_at, export_id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [ExportRecord.model_validate(row) for row in rows]

    def _recipe_path(self, folder: str, recipe_id: str) -> Path:
        self._state_path(folder)
        if not _SLUG.fullmatch(recipe_id):
            raise RecipeNotFoundError
        return Path(folder) / RECIPES / f"{recipe_id}{_RECIPE_SUFFIX}"

    def save_recipe(self, folder: str, recipe_id: str, text: str) -> None:
        """Write ``recipes/<recipe_id>.json`` through a temporary file, replacing any file
        of that name."""
        target = self._recipe_path(folder, recipe_id)
        _owner_only_dir(target.parent)
        partial = target.with_suffix(".partial")
        handle = os.open(partial, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if _POSIX:
            partial.chmod(0o600)
        partial.replace(target)

    def load_recipe(self, folder: str, recipe_id: str) -> str:
        path = self._recipe_path(folder, recipe_id)
        if not path.is_file():
            raise RecipeNotFoundError
        return path.read_text(encoding="utf-8")

    def list_recipes(self, folder: str) -> list[str]:
        self._state_path(folder)
        recipes = Path(folder) / RECIPES
        if not recipes.is_dir():
            return []
        return sorted(
            path.stem
            for path in recipes.iterdir()
            if path.suffix == _RECIPE_SUFFIX and path.is_file() and _SLUG.fullmatch(path.stem)
        )

    # Mapping versions (INT-031): written once, never replaced.

    def _mapping_folder(self, folder: str, mapping_id: str) -> Path:
        self._state_path(folder)
        if not _SLUG.fullmatch(mapping_id):
            raise MappingVersionNotFoundError
        return Path(folder) / MAPPINGS / mapping_id

    def save_mapping_version(self, folder: str, mapping_id: str, version: int, text: str) -> None:
        """Write ``mappings/<mapping_id>/v<NNNN>.json`` once; an existing version is
        refused, never replaced."""
        target = self._mapping_folder(folder, mapping_id) / f"v{version:04d}.json"
        _owner_only_dir(target.parent.parent)
        _owner_only_dir(target.parent)
        self._write_new(target, text, MappingVersionExistsError)

    def load_mapping_version(self, folder: str, mapping_id: str, version: int) -> str:
        path = self._mapping_folder(folder, mapping_id) / f"v{version:04d}.json"
        if not path.is_file():
            raise MappingVersionNotFoundError
        return path.read_text(encoding="utf-8")

    def list_mapping_versions(self, folder: str, mapping_id: str) -> list[int]:
        versions = self._mapping_folder(folder, mapping_id)
        if not versions.is_dir():
            return []
        found = (_VERSION_FILE.fullmatch(path.name) for path in versions.iterdir())
        return sorted(int(match.group(1)) for match in found if match)

    def list_mappings(self, folder: str) -> list[str]:
        self._state_path(folder)
        root = Path(folder) / MAPPINGS
        if not root.is_dir():
            return []
        return sorted(
            path.name
            for path in root.iterdir()
            if path.is_dir()
            and _SLUG.fullmatch(path.name)
            and self.list_mapping_versions(folder, path.name)
        )

    # User match tables (INT-118): restricted, owner-only, written once.

    # In a sealed workspace each file is encrypted like an artifact (board 44, Venkat's yes
    # Dec 26): a table can hold Salesforce user names. Plain files saved before sealing are
    # encrypted when the workspace is sealed and again each time it opens.

    def save_user_match(self, folder: str, version: str, text: str) -> None:
        """Write ``user-matches/<version>.json`` once. The version comes from the table's
        content, so a table that is already there is the same table and is kept."""
        self._state_path(folder)
        if not _USER_MATCH.fullmatch(version):
            raise ArtifactNotFoundError
        target = Path(folder) / USER_MATCHES / f"{version}.json"
        _owner_only_dir(target.parent)
        if target.exists():
            return
        if not self.sealed(folder):
            self._write_new(target, text, ArtifactExistsError)
            return
        workspace_id, key = self._key(folder)
        partial = target.with_name(f".{target.name}.{uuid.uuid4().hex}{_SEALING_SUFFIX}")
        sealing.seal_bytes(
            text.encode("utf-8"), partial, key, _user_match_data(workspace_id, version)
        )
        try:
            with contextlib.suppress(FileExistsError):  # the same table, saved meanwhile
                os.link(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        _sync_dir(target.parent)

    def list_user_matches(self, folder: str) -> list[str]:
        """The saved tables' files, newest first, at most ``MAX_USER_MATCH_FILES``."""
        found = self._user_match_files(folder)
        found.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
        chosen = found[:MAX_USER_MATCH_FILES]
        if not any(sealing.is_sealed(path) for path in chosen):
            return [path.read_text(encoding="utf-8") for path in chosen]
        workspace_id, key = self._key(folder)
        return [
            sealing.open_bytes(path, key, _user_match_data(workspace_id, path.stem)).decode("utf-8")
            if sealing.is_sealed(path)
            else path.read_text(encoding="utf-8")
            for path in chosen
        ]

    def _user_match_files(self, folder: str) -> list[Path]:
        self._state_path(folder)
        root = Path(folder) / USER_MATCHES
        if not root.is_dir():
            return []
        return [
            path
            for path in root.iterdir()
            if path.suffix == ".json"
            and path.is_file()
            and not path.is_symlink()
            and _USER_MATCH.fullmatch(path.stem)
        ]

    def _seal_user_matches(self, folder: str) -> int:
        """Encrypt, in place, the user-match files of a sealed workspace that are still
        plain, and remove what a crash part way left. Returns how many were encrypted."""
        root = Path(folder) / USER_MATCHES
        if not root.is_dir():
            return 0
        for left in root.glob(f".*{_SEALING_SUFFIX}"):
            _remove(left)
        plain = [path for path in self._user_match_files(folder) if not sealing.is_sealed(path)]
        if not plain:
            return 0
        workspace_id, key = self._key(folder)
        for path in plain:
            partial = path.with_name(f".{path.name}.{uuid.uuid4().hex}{_SEALING_SUFFIX}")
            sealing.seal_file(path, partial, key, _user_match_data(workspace_id, path.stem))
            mtime = path.stat().st_mtime_ns
            os.utime(partial, ns=(mtime, mtime))  # keep "newest first" as it was
            os.replace(partial, path)  # noqa: PTH105 - one call to watch in tests
        _sync_dir(root)
        return len(plain)

    def save_manifest(self, folder: str, artifact_id: str, text: str) -> None:
        """Write ``validation/<artifact_id>.manifest.json`` once (INT-031): the rows a
        validated table left out and why."""
        self._state_path(folder)
        if not _ENTITY.fullmatch(artifact_id):
            raise ArtifactNotFoundError
        target = Path(folder) / VALIDATION / f"{artifact_id}{_MANIFEST_SUFFIX}"
        _owner_only_dir(target.parent)
        self._write_new(target, text, ArtifactExistsError)

    def load_manifest(self, folder: str, artifact_id: str) -> str | None:
        self._state_path(folder)
        path = Path(folder) / VALIDATION / f"{artifact_id}{_MANIFEST_SUFFIX}"
        if not _ENTITY.fullmatch(artifact_id) or not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    @staticmethod
    def _write_new(target: Path, text: str, exists: type[Exception]) -> None:
        """Write ``target`` through a temporary file and link it in place, so a file that is
        already there is never replaced."""
        if target.exists():
            raise exists()
        partial = target.with_name(f".{target.name}.{uuid.uuid4().hex}.partial")
        handle = os.open(partial, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(partial, target)
            except FileExistsError:
                raise exists() from None
        finally:
            partial.unlink(missing_ok=True)
        _sync_dir(target.parent)

    _RECIPE_RUN_COLUMNS: Final = (
        "output_artifact_id, input_artifact_id, recipe_sha256, step_count, rows_in, rows_out, "
        "rows_quarantined, rows_skipped, rows_filtered, rows_deduplicated, created_at"
    )

    def record_recipe_run(self, folder: str, record: RecipeRunRecord) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, record)

    def list_recipe_runs(self, folder: str) -> list[RecipeRunRecord]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._RECIPE_RUN_COLUMNS} FROM recipe_runs "  # noqa: S608 - fixed columns
                "ORDER BY created_at, output_artifact_id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [RecipeRunRecord.model_validate(row) for row in rows]

    # Plans and approvals (INT-033). Never deleted or updated; a plan whose JSON no longer
    # gives its stored hash is refused.

    def record_plan(self, folder: str, plan: ExecutionPlan) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                db.execute(
                    "INSERT INTO plans (id, plan_hash, plan_json, created_at) VALUES (?, ?, ?, ?)",
                    (
                        plan.id,
                        plan.plan_hash,
                        plan.model_dump_json(exclude={"plan_hash"}),
                        _iso(plan.created_at),
                    ),
                )

    @staticmethod
    def _plan_from_row(plan_hash: str, plan_json: str) -> ExecutionPlan:
        try:
            plan = ExecutionPlan.model_validate_json(plan_json)
        except ValidationError:
            raise PlanIntegrityError from None
        if plan.plan_hash != plan_hash:
            raise PlanIntegrityError
        return plan

    def get_plan(self, folder: str, plan_id: str) -> ExecutionPlan | None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            row = db.execute(
                "SELECT plan_hash, plan_json FROM plans WHERE id = ?", (plan_id,)
            ).fetchone()
        return None if row is None else self._plan_from_row(row[0], row[1])

    def list_plans(self, folder: str) -> list[ExecutionPlan]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            rows = db.execute(
                "SELECT plan_hash, plan_json FROM plans ORDER BY created_at, id"
            ).fetchall()
        return [self._plan_from_row(plan_hash, text) for plan_hash, text in rows]

    _APPROVAL_COLUMNS: Final = (
        "id, plan_id, plan_hash, approved_by, method, approved_at, production_acknowledged"
    )

    def record_approval(self, folder: str, approval: Approval) -> None:
        params = approval.model_dump(mode="json") | {
            "approved_at": _iso(approval.approved_at),
            "production_acknowledged": int(approval.production_acknowledged),
        }
        placeholders = ", ".join(f":{name.strip()}" for name in self._APPROVAL_COLUMNS.split(","))
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                found = db.execute(
                    "SELECT 1 FROM plans WHERE id = ?", (approval.plan_id,)
                ).fetchone()
                if found is None:
                    raise PlanNotFoundError
                db.execute(
                    f"INSERT INTO approvals ({self._APPROVAL_COLUMNS}) "  # noqa: S608 - fixed columns
                    f"VALUES ({placeholders})",
                    params,
                )

    def list_approvals(self, folder: str, plan_id: str) -> list[Approval]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._APPROVAL_COLUMNS} FROM approvals "  # noqa: S608 - fixed columns
                "WHERE plan_id = ? ORDER BY approved_at, id",
                (plan_id,),
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [
            Approval.model_validate(
                row | {"production_acknowledged": bool(row["production_acknowledged"])}
            )
            for row in rows
        ]

    # The job journal (INT-036). Never deleted or updated; an event must take the next
    # sequence number, so two processes cannot both move one job.

    _JOB_COLUMNS: Final = (
        "id, plan_id, plan_hash, approval_id, api, expected, created_at, parent_id, part, parts"
    )
    _EVENT_COLUMNS: Final = (
        "job_id, seq, state, reason, remote_job_id, submitted, succeeded, failed, unprocessed, at"
    )

    @staticmethod
    def _placeholders(columns: str) -> str:
        return ", ".join(f":{name.strip()}" for name in columns.split(","))

    @staticmethod
    def _event_params(event: JobEvent) -> dict[str, Any]:
        return event.model_dump(mode="json") | {"at": _iso(event.at)}

    def create_job(self, folder: str, header: JobHeader, first: JobEvent) -> None:
        params = header.model_dump(mode="json") | {"created_at": _iso(header.created_at)}
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                found = db.execute(
                    "SELECT 1 FROM approvals WHERE id = ? AND plan_id = ? AND plan_hash = ?",
                    (header.approval_id, header.plan_id, header.plan_hash),
                ).fetchone()
                if found is None:
                    msg = "No approval matches this job's plan and hash."
                    raise ApprovalMismatchError(msg)
                try:
                    db.execute(
                        f"INSERT INTO jobs ({self._JOB_COLUMNS}) "  # noqa: S608 - fixed columns
                        f"VALUES ({self._placeholders(self._JOB_COLUMNS)})",
                        params,
                    )
                except sqlite3.IntegrityError:
                    raise JobConflictError from None
                self._insert_event(db, first)

    def _insert_event(self, db: sqlite3.Connection, event: JobEvent) -> None:
        try:
            db.execute(
                f"INSERT INTO job_events ({self._EVENT_COLUMNS}) "  # noqa: S608 - fixed columns
                f"VALUES ({self._placeholders(self._EVENT_COLUMNS)})",
                self._event_params(event),
            )
        except sqlite3.IntegrityError:
            raise JobConflictError from None

    def append_event(self, folder: str, event: JobEvent) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                row = db.execute(
                    "SELECT MAX(seq) FROM job_events WHERE job_id = ?", (event.job_id,)
                ).fetchone()
                if row[0] is None:
                    raise JobNotFoundError
                if event.seq != int(row[0]) + 1:
                    raise JobConflictError
                self._insert_event(db, event)

    def record_result(self, folder: str, result: JobResult) -> None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, result)

    @staticmethod
    def _rows(db: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> list[dict[str, Any]]:
        cursor = db.execute(sql, params)
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def _job_records(self, folder: str, job_id: str | None) -> list[JobRecord]:
        where, params = ("WHERE id = ?", (job_id,)) if job_id is not None else ("", ())
        by_job = "WHERE job_id = ?" if job_id is not None else ""
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            jobs = self._rows(
                db,
                f"SELECT {self._JOB_COLUMNS} FROM jobs {where} "  # noqa: S608 - fixed text
                "ORDER BY created_at, id",
                params,
            )
            events = self._rows(
                db,
                f"SELECT {self._EVENT_COLUMNS} FROM job_events {by_job} "  # noqa: S608 - fixed text
                "ORDER BY job_id, seq",
                params,
            )
            results = self._rows(
                db,
                f"SELECT job_id, kind, artifact_id, rows FROM job_results {by_job} "  # noqa: S608 - fixed text
                "ORDER BY job_id, rowid",
                params,
            )
        try:
            return [
                JobRecord.model_validate(
                    {
                        "header": job,
                        "events": [e for e in events if e["job_id"] == job["id"]],
                        "results": [r for r in results if r["job_id"] == job["id"]],
                    }
                )
                for job in jobs
            ]
        except ValidationError:
            raise JobRecordInvalidError from None

    _PAYLOAD_COLUMNS: Final = (
        "job_id, artifact_sha256, target_sha256, rows, rows_sha256, requests_sha256, at"
    )

    def bind_payload(self, folder: str, payload: JobPayload) -> None:
        """Keep the payload a run is about to send; a job binds one, so a second bind is
        refused (INT-066)."""
        params = payload.model_dump(mode="json") | {"at": _iso(payload.at)}
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                if (
                    db.execute("SELECT 1 FROM jobs WHERE id = ?", (payload.job_id,)).fetchone()
                    is None
                ):
                    raise JobNotFoundError
                try:
                    db.execute(
                        f"INSERT INTO job_sends ({self._PAYLOAD_COLUMNS}) "  # noqa: S608 - fixed columns
                        f"VALUES ({self._placeholders(self._PAYLOAD_COLUMNS)})",
                        params,
                    )
                except sqlite3.IntegrityError:
                    raise JobConflictError from None

    def get_payload(self, folder: str, job_id: str) -> JobPayload | None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            rows = self._rows(
                db,
                f"SELECT {self._PAYLOAD_COLUMNS} FROM job_sends WHERE job_id = ?",  # noqa: S608 - fixed columns
                (job_id,),
            )
        return JobPayload.model_validate(rows[0]) if rows else None

    _DIAGNOSIS_COLUMNS: Final = (
        "job_id, retries, total_processing_ms, api_active_processing_ms, apex_processing_ms, "
        "job_type, concurrency_mode, message_artifact_id, at"
    )

    def record_diagnosis(self, folder: str, diagnosis: JobDiagnosis) -> None:
        """Keep what Salesforce said about how a job ran; a job keeps one, so a second is
        refused (INT-124). One that names a message file goes in with that file instead,
        through ``put_artifact``."""
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                self._insert_record(db, diagnosis)

    def get_diagnosis(self, folder: str, job_id: str) -> JobDiagnosis | None:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            rows = self._rows(
                db,
                f"SELECT {self._DIAGNOSIS_COLUMNS} FROM job_diagnoses WHERE job_id = ?",  # noqa: S608 - fixed columns
                (job_id,),
            )
        return JobDiagnosis.model_validate(rows[0]) if rows else None

    # Past-failure summaries (INT-131): codes, field names and counts only.

    def record_failure_summary(self, folder: str, summary: FailureSummary) -> None:
        """Keep a job's failure summary, replacing the one kept for that job before."""
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                db.execute(
                    "INSERT OR REPLACE INTO failure_summaries "
                    "(job_id, object, operation, finished_at, summary) VALUES (?, ?, ?, ?, ?)",
                    (
                        summary.job_id,
                        summary.object,
                        summary.operation.value,
                        summary.finished_at.isoformat(),
                        summary.model_dump_json(),
                    ),
                )

    def failure_summaries(self, folder: str) -> list[FailureSummary]:
        """Every kept failure summary, newest first."""
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            rows = db.execute(
                "SELECT summary FROM failure_summaries ORDER BY finished_at DESC, job_id"
            ).fetchall()
        return [FailureSummary.model_validate_json(row[0]) for row in rows]

    def clear_failure_summaries(self, folder: str) -> int:
        """Delete every kept failure summary and say how many there were."""
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                cursor = db.execute("DELETE FROM failure_summaries")
        return cursor.rowcount

    def get_job(self, folder: str, job_id: str) -> JobRecord | None:
        found = self._job_records(folder, job_id)
        return found[0] if found else None

    def list_jobs(self, folder: str) -> list[JobRecord]:
        return self._job_records(folder, None)

    # Records that name artifacts. Each goes in through ``_insert_record``, so a record
    # stored on its own and one stored with its files in ``commit`` are the same rows.

    _RECORD_TABLES: Final[dict[type, tuple[str, str]]] = {
        ImportRecord: ("imports", _IMPORT_COLUMNS),
        XlsxImportRecord: ("xlsx_imports", _XLSX_IMPORT_COLUMNS),
        ParquetImportRecord: ("parquet_imports", _PARQUET_IMPORT_COLUMNS),
        TransformRecord: ("transforms", _TRANSFORM_COLUMNS),
        RecipeRunRecord: ("recipe_runs", _RECIPE_RUN_COLUMNS),
    }

    def _insert_record(self, db: sqlite3.Connection, record: object) -> None:
        if isinstance(record, JobResult):
            self._insert_result(db, record)
            return
        if isinstance(record, JobDiagnosis):
            self._insert_diagnosis(db, record)
            return
        found = self._RECORD_TABLES.get(type(record))
        if found is None or not isinstance(record, BaseModel):
            msg = "This record cannot be stored with artifacts."
            raise TypeError(msg)
        table, columns = found
        params = record.model_dump(mode="json") | {"created_at": _iso(record.created_at)}  # type: ignore[attr-defined]
        placeholders = ", ".join(f":{name.strip()}" for name in columns.split(","))
        db.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",  # noqa: S608 - fixed names
            params,
        )

    def _insert_diagnosis(self, db: sqlite3.Connection, diagnosis: JobDiagnosis) -> None:
        if db.execute("SELECT 1 FROM jobs WHERE id = ?", (diagnosis.job_id,)).fetchone() is None:
            raise JobNotFoundError
        if diagnosis.message_artifact_id is not None:
            found = db.execute(
                "SELECT 1 FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                (diagnosis.message_artifact_id,),
            ).fetchone()
            if found is None:
                raise ArtifactNotFoundError
        params = diagnosis.model_dump(mode="json") | {"at": _iso(diagnosis.at)}
        try:
            db.execute(
                f"INSERT INTO job_diagnoses ({self._DIAGNOSIS_COLUMNS}) "  # noqa: S608 - fixed columns
                f"VALUES ({self._placeholders(self._DIAGNOSIS_COLUMNS)})",
                params,
            )
        except sqlite3.IntegrityError:
            raise JobConflictError from None

    @staticmethod
    def _insert_result(db: sqlite3.Connection, result: JobResult) -> None:
        if db.execute("SELECT 1 FROM jobs WHERE id = ?", (result.job_id,)).fetchone() is None:
            raise JobNotFoundError
        found = db.execute(
            "SELECT 1 FROM artifacts WHERE id = ? AND deleted_at IS NULL", (result.artifact_id,)
        ).fetchone()
        if found is None:
            raise ArtifactNotFoundError
        db.execute(
            "INSERT INTO job_results (artifact_id, job_id, kind, rows) "
            "VALUES (:artifact_id, :job_id, :kind, :rows)",
            result.model_dump(mode="json"),
        )

    # Artifacts (INT-007, INT-052). A file is staged in ``tmp/``, checksummed as a stream,
    # then ``commit`` holds the write lock from its first row to COMMIT: rows and records
    # go in, files move into ``artifacts/`` and are made read-only, then COMMIT. A failure
    # rolls the rows back and removes the moved files; a process that dies part-way leaves
    # only files with no live row, which ``recover`` removes under the same lock.

    def recover(self, folder: str) -> int:
        """Empty ``tmp/`` and remove every file or folder in ``artifacts/`` that no live
        row names. Returns how many were removed. While a run holds a job's run lock, here
        or in another process, ``tmp/`` is left as it is: the run may be streaming a result
        file into it."""
        root = Path(folder)
        tmp = root / TMP
        _owner_only_dir(tmp)
        removed = 0 if any_held(folder) else _empty(tmp)
        removed += self.close_opened(folder)
        if self.sealed(folder):
            self._seal_user_matches(folder)
        artifacts = root / ARTIFACTS
        _owner_only_dir(artifacts)
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                live = {
                    str(row[0])
                    for row in db.execute("SELECT id FROM artifacts WHERE deleted_at IS NULL")
                }
                for path in artifacts.iterdir():
                    if path.name not in live or not path.is_file() or path.is_symlink():
                        _remove(path)
                        removed += 1
        return removed

    def _staged_path(self, folder: str, staged: StagedArtifact) -> Path:
        tmp = (Path(folder) / TMP).resolve()
        path = staged.path
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(tmp):
            raise ArtifactStagingError
        return path

    def commit(
        self, folder: str, staged: Sequence[StagedArtifact], records: Sequence[object] = ()
    ) -> None:
        """Store the staged files as artifacts, and ``records``, in one transaction."""
        paths = [self._staged_path(folder, item) for item in staged]
        for item, path in zip(staged, paths, strict=True):
            if sha256_file(path) != item.artifact.sha256:
                raise ArtifactIntegrityError
            _sync(path)
        sizes = [path.stat().st_size for path in paths]
        plain = list(paths)
        sealed: list[Path] = []
        if self.sealed(folder):
            workspace_id, key = self._key(folder)
            try:
                for item, path in zip(staged, paths, strict=True):
                    target = path.with_name(f"{path.name}{_SEALING_SUFFIX}")
                    sealing.seal_file(
                        path, target, key, sealing.associated_data(workspace_id, item.artifact.id)
                    )
                    sealed.append(target)
            except BaseException:
                _remove_moved(sealed)
                raise
            paths = sealed
        try:
            self._commit(folder, staged, paths, sizes, records)
        finally:
            _remove_moved(sealed)
        if sealed:  # the plain staged files are stored sealed; nothing plain is left
            _remove_moved(plain)

    def _commit(
        self,
        folder: str,
        staged: Sequence[StagedArtifact],
        paths: Sequence[Path],
        sizes: Sequence[int],
        records: Sequence[object],
    ) -> None:
        artifacts = Path(folder) / ARTIFACTS
        moved: list[Path] = []
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            db.execute("BEGIN IMMEDIATE")
            try:
                for item, size in zip(staged, sizes, strict=True):
                    try:
                        db.execute(
                            "INSERT INTO artifacts VALUES (:id, :dataset_id, :classification, "
                            ":sha256, :schema_hash, :row_count, :parent_id, :step_version, "
                            ":size_bytes, :created_at, NULL)",
                            self._artifact_params(item.artifact, size),
                        )
                    except sqlite3.IntegrityError:
                        raise ArtifactExistsError from None
                for record in records:
                    self._insert_record(db, record)
                for item, path in zip(staged, paths, strict=True):
                    target = artifacts / item.artifact.id
                    if target.exists() or target.is_symlink():  # an orphan; no live row
                        _remove(target)
                    os.replace(path, target)  # noqa: PTH105 - one call to watch in tests
                    moved.append(target)
                    target.chmod(0o400)
                _sync_dir(artifacts)
                _finish(db)
            except BaseException:
                with contextlib.suppress(sqlite3.Error):
                    db.execute("ROLLBACK")
                _remove_moved(moved)
                raise

    def put_artifact(
        self, folder: str, artifact: Artifact, content: bytes, records: Sequence[object] = ()
    ) -> None:
        """Store ``content`` as ``artifact``, with ``records``: staged in ``tmp/`` and
        committed."""
        if hashlib.sha256(content).hexdigest() != artifact.sha256:
            raise ArtifactIntegrityError
        staged = self.scratch(folder) / f"put-{uuid.uuid4().hex}.bin"
        try:
            handle = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(handle, "wb") as out:
                out.write(content)
            self.commit(folder, (StagedArtifact(artifact, staged),), records)
        finally:
            staged.unlink(missing_ok=True)

    def artifact_path(self, folder: str, artifact_id: str) -> Path:
        """The read-only file of a live artifact, after checking it still gives its
        checksum. Read it in place; never write to it."""
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            row = db.execute(
                "SELECT sha256 FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                (artifact_id,),
            ).fetchone()
        if row is None:
            raise ArtifactNotFoundError
        path = Path(folder) / ARTIFACTS / artifact_id
        try:
            if sealing.is_sealed(path):
                return self._opened(folder, artifact_id, str(row[0]))
            found = sha256_file(path)
        except FileNotFoundError:
            raise ArtifactNotFoundError from None
        if found != row[0]:
            raise ArtifactIntegrityError
        return path

    @staticmethod
    def _artifact_params(artifact: Artifact, size: int) -> dict[str, Any]:
        return {
            "id": artifact.id,
            "dataset_id": artifact.dataset_id,
            "classification": artifact.classification.value,
            "sha256": artifact.sha256,
            "schema_hash": artifact.schema_hash,
            "row_count": artifact.row_count,
            "parent_id": artifact.parent_id,
            "step_version": artifact.step_version,
            "size_bytes": size,
            "created_at": _iso(artifact.created_at),
        }

    _COLUMNS: Final = (
        "id, dataset_id, classification, sha256, schema_hash, row_count, parent_id, "
        "step_version, created_at"
    )

    def list_artifacts(self, folder: str) -> list[Artifact]:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            cursor = db.execute(
                f"SELECT {self._COLUMNS} FROM artifacts "  # noqa: S608 - fixed columns
                "WHERE deleted_at IS NULL ORDER BY created_at, id"
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return [Artifact.model_validate(row) for row in rows]

    def read_artifact(self, folder: str, artifact_id: str) -> bytes:
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            row = db.execute(
                "SELECT sha256 FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                (artifact_id,),
            ).fetchone()
        if row is None:
            raise ArtifactNotFoundError
        path = Path(folder) / ARTIFACTS / artifact_id
        try:
            if sealing.is_sealed(path):
                workspace_id, key = self._key(folder)
                content = sealing.open_bytes(
                    path, key, sealing.associated_data(workspace_id, artifact_id)
                )
            else:
                content = path.read_bytes()
        except FileNotFoundError:
            raise ArtifactNotFoundError from None
        if hashlib.sha256(content).hexdigest() != row[0]:
            raise ArtifactIntegrityError
        return content

    def purge(self, folder: str) -> int:
        """Delete-on-close: remove every artifact file and spill file, reset ``data.duckdb``
        to empty, keep the index rows marked deleted. Returns the number of artifacts
        removed."""
        root = Path(folder)
        with _connect(self._state_path(folder)) as db:
            _migrate(db)
            with _transaction(db):
                removed = db.execute(
                    "UPDATE artifacts SET deleted_at = ? WHERE deleted_at IS NULL",
                    (_iso(datetime.now(UTC)),),
                ).rowcount
        for path in (root / ARTIFACTS).iterdir():
            path.chmod(0o600)
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        _empty(root / TMP)
        if (root / OPENED).is_dir():
            _empty_files(root / OPENED)
        duckdb_store.remove(root)
        with self.database(folder):
            pass
        return removed
