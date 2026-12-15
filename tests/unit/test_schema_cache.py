"""INT-024: the schema cache folder in the data folder (his pick, Dec 13)."""

import functools
import sys
from pathlib import Path

import pytest

from dataloaderpp.core.schema import SchemaKey
from dataloaderpp.infrastructure.locations import schema_cache_dir
from dataloaderpp.infrastructure.schema_cache import MAX_ENTRY_BYTES, FileSchemaCache

ENV_A = "env_" + "a" * 32
ENV_B = "env_" + "b" * 32
ORG = "00D" + "C" * 15


@functools.cache
def _key() -> SchemaKey:
    return SchemaKey(environment_id=ENV_A, org_id=ORG, api_version="62.0")


POSIX = sys.platform != "win32"


def test_cache_lives_in_the_data_folder(tmp_path: Path) -> None:
    folder = schema_cache_dir({"DLPP_DATA_DIR": str(tmp_path)})
    assert folder == tmp_path / "cache" / "schema"
    assert not folder.exists()


def test_round_trip(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    assert cache.load(_key(), "global") is None
    cache.save(_key(), "global", '{"objects": []}')
    assert cache.load(_key(), "global") == '{"objects": []}'


def test_paths_hold_ids_only(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    cache.save(_key(), "object/acme_secret_project__c", "{}")
    cache.save(_key(), "picklists/acme_secret_project__c/012Dn0000000SynAAA", "{}")
    paths = [str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*")]
    assert paths
    assert not any("acme" in p.lower() for p in paths)
    assert all(ENV_A in p or p == "schema" for p in paths)


def test_keys_are_kept_apart(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    other_env = SchemaKey(environment_id=ENV_B, org_id=ORG, api_version="62.0")
    other_version = SchemaKey(environment_id=ENV_A, org_id=ORG, api_version="61.0")
    other_org = SchemaKey(environment_id=ENV_A, org_id="00D" + "D" * 15, api_version="62.0")
    cache.save(_key(), "global", "A")
    for key in (other_env, other_version, other_org):
        assert cache.load(key, "global") is None


def test_clear_removes_one_key_only(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    other = SchemaKey(environment_id=ENV_B, org_id=ORG, api_version="62.0")
    cache.save(_key(), "global", "A")
    cache.save(_key(), "object/account", "B")
    cache.save(other, "global", "C")
    assert cache.clear(_key()) == 2
    assert cache.load(_key(), "global") is None
    assert cache.load(other, "global") == "C"
    assert cache.clear(_key()) == 0


def test_save_replaces_and_leaves_no_temp_files(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    cache.save(_key(), "global", "first")
    cache.save(_key(), "global", "second")
    assert cache.load(_key(), "global") == "second"
    assert not [p for p in tmp_path.rglob("*") if p.name.endswith(".tmp")]


@pytest.mark.skipif(not POSIX, reason="POSIX permissions")
def test_files_are_owner_only(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    cache.save(_key(), "global", "x")
    for path in (tmp_path / "schema").rglob("*"):
        mode = path.stat().st_mode & 0o777
        assert mode == (0o700 if path.is_dir() else 0o600)


def test_oversized_entry_is_ignored_on_load(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    cache.save(_key(), "global", "x")
    (entry,) = list((tmp_path / "schema").rglob("*.json"))
    with entry.open("wb") as handle:
        handle.truncate(MAX_ENTRY_BYTES + 1)
    assert cache.load(_key(), "global") is None


def test_unreadable_entry_counts_as_missing(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    cache.save(_key(), "global", "x")
    (entry,) = list((tmp_path / "schema").rglob("*.json"))
    entry.write_bytes(b"\xff\xfe not utf-8")
    assert cache.load(_key(), "global") is None


def test_oversized_save_is_refused(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    with pytest.raises(ValueError, match="too large"):
        cache.save(_key(), "global", "x" * (MAX_ENTRY_BYTES + 1))


@pytest.mark.parametrize("entry", ["", "../global", "/etc/passwd", "object/a b", "x" * 300])
def test_odd_entry_names_are_refused(tmp_path: Path, entry: str) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    with pytest.raises(ValueError, match="entry name"):
        cache.save(_key(), entry, "x")


@pytest.mark.skipif(not POSIX, reason="symlinks")
def test_symlinked_key_folder_is_not_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "schema"
    root.mkdir()
    (root / ENV_A).symlink_to(outside)
    cache = FileSchemaCache(root)
    with pytest.raises(OSError, match="link"):
        cache.save(_key(), "global", "x")
    assert list(outside.iterdir()) == []


# INT-032: freshness and the identity stamp.


def test_checked_at_is_the_save_time_and_touch_moves_it(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    cache = FileSchemaCache(tmp_path / "schema")
    assert cache.checked_at(_key(), "object/account") is None
    before = datetime.now(UTC) - timedelta(seconds=5)
    cache.save(_key(), "object/account", "{}")
    saved = cache.checked_at(_key(), "object/account")
    assert saved is not None
    assert saved >= before
    later = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
    cache.touch(_key(), "object/account", later)
    assert cache.checked_at(_key(), "object/account") == later
    assert cache.load(_key(), "object/account") == "{}"


def test_touch_of_a_missing_entry_does_nothing(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    cache = FileSchemaCache(tmp_path / "schema")
    cache.touch(_key(), "object/account", datetime(2027, 1, 1, tzinfo=UTC))
    assert not (tmp_path / "schema").exists()


def test_restamp_clears_every_folder_of_the_environment_only(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    other_version = SchemaKey(environment_id=ENV_A, org_id=ORG, api_version="61.0")
    other_org = SchemaKey(environment_id=ENV_A, org_id="00D" + "D" * 15, api_version="62.0")
    other_env = SchemaKey(environment_id=ENV_B, org_id=ORG, api_version="62.0")
    for key in (_key(), other_version, other_org, other_env):
        cache.save(key, "global", "{}")
        cache.save(key, "object/account", "{}")
    assert cache.stamp(ENV_A) is None
    assert cache.restamp(ENV_A, "first") == 6
    assert cache.stamp(ENV_A) == "first"
    assert cache.load(_key(), "global") is None
    assert cache.load(other_org, "global") is None
    assert cache.load(other_env, "global") == "{}"
    assert cache.restamp(ENV_A, "second") == 0
    assert cache.stamp(ENV_A) == "second"


def test_stamp_holds_no_secret_and_is_owner_only(tmp_path: Path) -> None:
    cache = FileSchemaCache(tmp_path / "schema")
    cache.restamp(ENV_A, "00DCCCCCCCCCCCCCCC:005CCCCCCCCCCCCCCC:62.0")
    files = [p for p in (tmp_path / "schema" / ENV_A).iterdir() if p.is_file()]
    assert len(files) == 1
    if POSIX:
        assert files[0].stat().st_mode & 0o777 == 0o600
