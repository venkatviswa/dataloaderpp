"""Schema cache files: one folder per environment, org and API version (INT-024, STO-11).

Layout under ``<data folder>/cache/schema``::

    env_<id>/<org id>-v<major>/<sha256 of the entry name>.json
    env_<id>/identity.stamp      (org:user:version, INT-032)

Folder and file names are IDs and hashes only, so no object name (which can name a
client) shows in a path. Folders are owner-only (0700), files 0600 on POSIX. A save goes
to a temporary file first and replaces the entry in one step. Anything here can be
deleted at any time: the service fetches it again.

When an entry was last checked against Salesforce is the file's modified time: a save sets
it, and a "not modified" answer moves it forward with ``touch`` (INT-032).
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.core.schema import ApiVersion, SchemaKey

MAX_ENTRY_BYTES: Final = 32 * 1024 * 1024
_ENTRY: Final = re.compile(r"[a-z0-9_]+(?:/[A-Za-z0-9_]+){0,2}")
_MAX_ENTRY_NAME: Final = 200
_SUFFIX: Final = ".json"
_STAMP: Final = "identity.stamp"
_MAX_STAMP_BYTES: Final = 512
_POSIX: Final = sys.platform != "win32"


def _owner_only_dir(path: Path) -> None:
    if path.is_symlink():
        raise OSError("The schema cache will not follow a link in its folders.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if _POSIX:
        path.chmod(0o700)


def _entry_file(entry: str) -> str:
    if len(entry) > _MAX_ENTRY_NAME or not _ENTRY.fullmatch(entry):
        raise ValueError("A schema cache entry name must look like object/account.")
    return hashlib.sha256(entry.encode("ascii")).hexdigest()[:32] + _SUFFIX


class FileSchemaCache:
    """``SchemaCache`` over plain JSON files in the data folder."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _key_dir(self, key: SchemaKey) -> Path:
        return (
            self._root / key.environment_id / f"{key.org_id}-v{ApiVersion(key.api_version).major}"
        )

    def load(self, key: SchemaKey, entry: str) -> str | None:
        path = self._key_dir(key) / _entry_file(entry)
        try:
            if path.is_symlink() or path.stat().st_size > MAX_ENTRY_BYTES:
                return None
            return path.read_bytes().decode("utf-8")
        except OSError, UnicodeDecodeError:
            return None

    def save(self, key: SchemaKey, entry: str, payload: str) -> None:
        name = _entry_file(entry)
        data = payload.encode("utf-8")
        if len(data) > MAX_ENTRY_BYTES:
            raise ValueError(f"A schema cache entry is too large ({len(data)} bytes).")
        _owner_only_dir(self._root)
        _owner_only_dir(self._root / key.environment_id)
        folder = self._key_dir(key)
        _owner_only_dir(folder)
        handle, temp_name = tempfile.mkstemp(dir=folder, suffix=".tmp")
        temp = Path(temp_name)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if _POSIX:
                temp.chmod(0o600)
            temp.replace(folder / name)
        except BaseException:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise

    def clear(self, key: SchemaKey) -> int:
        folder = self._key_dir(key)
        if folder.is_symlink() or not folder.is_dir():
            return 0
        count = sum(1 for item in folder.iterdir() if item.name.endswith(_SUFFIX))
        shutil.rmtree(folder)
        return count

    def checked_at(self, key: SchemaKey, entry: str) -> datetime | None:
        path = self._key_dir(key) / _entry_file(entry)
        try:
            if path.is_symlink():
                return None
            return datetime.fromtimestamp(path.stat().st_mtime, UTC)
        except OSError:
            return None

    def touch(self, key: SchemaKey, entry: str, when: datetime) -> None:
        path = self._key_dir(key) / _entry_file(entry)
        if path.is_symlink() or not path.is_file():
            return
        stamp = when.timestamp()
        os.utime(path, (stamp, stamp))

    def stamp(self, environment_id: str) -> str | None:
        path = self._root / environment_id / _STAMP
        try:
            if path.is_symlink() or path.stat().st_size > _MAX_STAMP_BYTES:
                return None
            return path.read_bytes().decode("ascii").strip()
        except OSError, UnicodeDecodeError:
            return None

    def restamp(self, environment_id: str, text: str) -> int:
        """Clear every org and version folder of one environment, then write the stamp."""
        data = text.encode("ascii")
        if len(data) > _MAX_STAMP_BYTES:
            raise ValueError("A schema cache identity stamp is too long.")
        env = self._root / environment_id
        removed = 0
        if env.is_dir() and not env.is_symlink():
            for folder in env.iterdir():
                if folder.is_dir() and not folder.is_symlink():
                    removed += sum(1 for item in folder.iterdir() if item.name.endswith(_SUFFIX))
                    shutil.rmtree(folder)
        _owner_only_dir(self._root)
        _owner_only_dir(env)
        handle, temp_name = tempfile.mkstemp(dir=env, suffix=".tmp")
        temp = Path(temp_name)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            if _POSIX:
                temp.chmod(0o600)
            temp.replace(env / _STAMP)
        except BaseException:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise
        return removed
