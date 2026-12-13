"""INT-008: preferences.toml on disk (STO-02, STO-03, ADR-0017)."""

import os
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import platformdirs
import pytest

from dataloaderpp.core.preferences import OutputFormat, Preferences, Theme
from dataloaderpp.infrastructure.preferences import (
    APP_FOLDER,
    PREFERENCES_FILE,
    PreferencesStore,
    preferences_path,
)
from tests.security._planted import PLANTED

FIXED = datetime(2026, 12, 13, 9, 30, 15, tzinfo=UTC)


def _store(folder: Path) -> PreferencesStore:
    return PreferencesStore(folder / PREFERENCES_FILE, now=lambda: FIXED)


def _everything_set() -> Preferences:
    return (
        Preferences()
        .with_setting("appearance.theme", "dark")
        .with_setting("appearance.font_scale", 1.25)
        .with_setting("grid.page_size", 2000)
        .with_setting("import_defaults.delimiter", "semicolon")
        .with_setting("import_defaults.encoding", "cp1252")
        .with_setting("import_defaults.header_row", False)
        .with_setting("window.geometry", "AdnQywADAAAAAAAAAAAAAA==")
        .with_setting("window.state", "AAAA/wAAAAD9AAAAAQ==")
        .with_setting("cli.output", "json")
    )


def test_path_uses_dlpp_data_dir_when_set(tmp_path: Path) -> None:
    assert preferences_path({"DLPP_DATA_DIR": str(tmp_path)}) == tmp_path / PREFERENCES_FILE


def test_path_uses_the_platform_config_folder_otherwise() -> None:
    expected = platformdirs.user_config_path(APP_FOLDER, appauthor=False, roaming=False)
    got = preferences_path({})
    assert got == expected / PREFERENCES_FILE
    assert APP_FOLDER == "DataLoaderPP"


def test_missing_file_gives_defaults_and_writes_nothing(tmp_path: Path) -> None:
    loaded = _store(tmp_path).load()
    assert loaded.preferences == Preferences()
    assert loaded.notice is None
    assert loaded.backup is None
    assert list(tmp_path.iterdir()) == []


def test_round_trip(tmp_path: Path) -> None:
    store = _store(tmp_path)
    prefs = _everything_set()
    store.save(prefs)
    loaded = store.load()
    assert loaded.preferences == prefs
    assert loaded.notice is None
    data = tomllib.loads((tmp_path / PREFERENCES_FILE).read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["appearance"]["theme"] == "dark"


def test_save_creates_the_folder(tmp_path: Path) -> None:
    store = _store(tmp_path / "deeper" / "config")
    store.save(Preferences().with_setting("cli.output", "json"))
    assert store.load().preferences.cli.output is OutputFormat.JSON


def test_atomic_write_leaves_only_the_file(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.save(Preferences())
    store.save(_everything_set())
    assert [p.name for p in tmp_path.iterdir()] == [PREFERENCES_FILE]


def test_failed_write_keeps_the_old_file_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    store.save(Preferences().with_setting("appearance.theme", "light"))
    before = (tmp_path / PREFERENCES_FILE).read_bytes()

    def broken_replace(src: object, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError, match="disk full"):
        store.save(_everything_set())
    monkeypatch.undo()
    assert (tmp_path / PREFERENCES_FILE).read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == [PREFERENCES_FILE]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_file_is_owner_only(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.save(Preferences())
    assert (tmp_path / PREFERENCES_FILE).stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "content",
    [
        b"this is = = not toml\n" + PLANTED[0].encode(),
        b"schema_version = 1\n[grid]\npage_size = 3\n",
        b'schema_version = 1\nlast_client = "' + PLANTED[3].encode() + b'"\n',
        b"\xff\xfe\x00 not utf-8",
        b"schema_version = 99\n",
    ],
)
def test_corrupt_or_invalid_file_is_set_aside(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / PREFERENCES_FILE
    path.write_bytes(content)
    loaded = _store(tmp_path).load()
    assert loaded.preferences == Preferences()
    backup = tmp_path / "preferences.toml.bak-20261213T093015Z"
    assert loaded.backup == backup
    assert backup.read_bytes() == content
    assert not path.exists()
    assert loaded.notice is not None
    assert backup.name in loaded.notice
    assert "default" in loaded.notice
    for value in PLANTED:
        assert value not in loaded.notice


def test_a_second_backup_in_the_same_second_does_not_overwrite(tmp_path: Path) -> None:
    path = tmp_path / PREFERENCES_FILE
    store = _store(tmp_path)
    path.write_text("broken = = 1", encoding="utf-8")
    first = store.load().backup
    path.write_text("broken = = 2", encoding="utf-8")
    second = store.load().backup
    assert first is not None
    assert second is not None
    assert first != second
    assert first.read_text(encoding="utf-8") == "broken = = 1"
    assert second.read_text(encoding="utf-8") == "broken = = 2"


def test_reset_deletes_only_the_preferences_file(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.save(_everything_set())
    (tmp_path / "registry.sqlite").write_bytes(b"not touched")
    (tmp_path / "preferences.toml.bak-20261212T000000Z").write_text("old", encoding="utf-8")
    assert store.reset() is True
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "preferences.toml.bak-20261212T000000Z",
        "registry.sqlite",
    ]
    assert store.load().preferences == Preferences()
    assert store.reset() is False


def test_written_file_holds_no_planted_value_path_or_name(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.save(_everything_set())
    text = (tmp_path / PREFERENCES_FILE).read_text(encoding="utf-8")
    for value in PLANTED:
        assert value not in text
    for marker in (str(tmp_path), str(Path.home()), "://", "00D", "@", "\\"):
        assert marker not in text
    assert Theme.DARK.value in text


def test_unopenable_file_gives_defaults_and_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / PREFERENCES_FILE
    path.write_text("schema_version = 1\n", encoding="utf-8")

    def refuse(self: Path) -> bytes:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    loaded = _store(tmp_path).load()
    monkeypatch.undo()
    assert loaded.preferences == Preferences()
    assert loaded.backup is None
    assert loaded.notice is not None
    assert "default" in loaded.notice
    assert path.exists()


def test_corrupt_file_that_cannot_be_renamed_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / PREFERENCES_FILE
    path.write_text("broken = = 1", encoding="utf-8")

    def refuse(self: Path, target: object) -> Path:
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "rename", refuse)
    loaded = _store(tmp_path).load()
    monkeypatch.undo()
    assert loaded.preferences == Preferences()
    assert loaded.backup is None
    assert loaded.notice is not None
    assert path.read_text(encoding="utf-8") == "broken = = 1"
