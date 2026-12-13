"""Read, write and reset ``preferences.toml`` (INT-008, STO-02, STO-03, ADR-0017).

Reads use the standard library ``tomllib``; writes go to a temporary file in the same
folder and then replace the old file, so a crash leaves either the old file or the new
one. A file that cannot be read or does not match the schema is renamed with ``.bak`` and
a UTC timestamp, and the app goes on with defaults and says so. The notice names the
backup file only and never quotes the file's content.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import platformdirs
import tomli_w

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.preferences import Preferences

APP_FOLDER: Final = "DataLoaderPP"
PREFERENCES_FILE: Final = "preferences.toml"
DATA_DIR_VARIABLE: Final = "DLPP_DATA_DIR"


def preferences_path(environ: Mapping[str, str]) -> Path:
    """Where ``preferences.toml`` lives: under ``DLPP_DATA_DIR`` when set, otherwise the
    platform user config folder (local, not roaming, on Windows). Nothing is created."""
    override = environ.get(DATA_DIR_VARIABLE)
    if override:
        return Path(override) / PREFERENCES_FILE
    folder = platformdirs.user_config_path(APP_FOLDER, appauthor=False, roaming=False)
    return folder / PREFERENCES_FILE


@dataclass(frozen=True, slots=True)
class LoadedPreferences:
    """What a load found: the preferences, and a notice and backup if the file was set aside."""

    preferences: Preferences
    notice: str | None = None
    backup: Path | None = None


def _utc_now() -> datetime:
    return datetime.now(UTC)


class PreferencesStore:
    """The one reader and writer of ``preferences.toml``."""

    def __init__(self, path: Path, *, now: Callable[[], datetime] = _utc_now) -> None:
        self.path = path
        self._now = now

    def load(self) -> LoadedPreferences:
        """Read the file; a missing file gives defaults and writes nothing."""
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return LoadedPreferences(Preferences())
        except OSError:
            notice = (
                f"{self.path.name} could not be opened, so the default preferences are in "
                "use and the file was left as it is."
            )
            return LoadedPreferences(Preferences(), notice=notice)
        try:
            data = tomllib.loads(raw.decode("utf-8"))
            return LoadedPreferences(parse_contract(Preferences, data))
        except UnicodeDecodeError, tomllib.TOMLDecodeError, ContractError:
            return self._set_aside()

    def save(self, preferences: Preferences) -> None:
        """Write the file atomically with owner-only permissions."""
        data = preferences.model_dump(mode="json", exclude_none=True)
        content = tomli_w.dumps(data).encode("utf-8")
        folder = self.path.parent
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(dir=folder, prefix=".preferences-", suffix=".tmp")
        temp = Path(temp_name)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if sys.platform != "win32":
                temp.chmod(0o600)
            temp.replace(self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise

    def reset(self) -> bool:
        """Delete the preferences file and nothing else. True if there was one."""
        try:
            self.path.unlink()
        except FileNotFoundError:
            return False
        return True

    def _set_aside(self) -> LoadedPreferences:
        stamp = self._now().astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup = self.path.with_name(f"{self.path.name}.bak-{stamp}")
        counter = 1
        while backup.exists():
            counter += 1
            backup = self.path.with_name(f"{self.path.name}.bak-{stamp}-{counter}")
        try:
            self.path.rename(backup)
        except OSError:
            notice = (
                f"{self.path.name} could not be read or renamed, so the default preferences "
                "are in use and the file was left as it is."
            )
            return LoadedPreferences(Preferences(), notice=notice)
        notice = (
            f"{self.path.name} could not be read, so it was renamed to {backup.name} and "
            "the default preferences are in use."
        )
        return LoadedPreferences(Preferences(), notice=notice, backup=backup)
