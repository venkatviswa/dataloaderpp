"""INT-115: the client picked last is kept in registry.sqlite (schema version 7) and Home
starts on it.

Venkat's hand test, Dec 17: "So where's the step to choose client ? It's always demo", then
"Add the picker". The app always started on the first client by name. The pick is an ID, so
it lives in the registry with the other client-scoped state, never in preferences.toml
(ADR-017).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.registry.migrations import MIGRATIONS, SCHEMA_VERSION


def test_app_settings_has_a_last_client_column(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == SCHEMA_VERSION >= 7
    with closing(sqlite3.connect(path)) as raw, raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(app_settings)")]
    assert columns == ["id", "remember_recents", "last_client"]


def test_nothing_is_remembered_at_first(tmp_path: Path) -> None:
    with SqliteRegistry.open(tmp_path / "registry.sqlite") as store:
        assert RegistryService(store).last_client_key() is None


def test_a_client_pick_survives_reopening(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with SqliteRegistry.open(path) as store:
        service = RegistryService(store)
        client = service.create_client("Acme Synthetic")
        service.remember_client(client.id)
    with SqliteRegistry.open(path) as store:
        assert RegistryService(store).last_client_key() == client.id


def test_unassigned_is_remembered_as_an_empty_key(tmp_path: Path) -> None:
    with SqliteRegistry.open(tmp_path / "registry.sqlite") as store:
        service = RegistryService(store)
        service.remember_client(None)
        assert service.last_client_key() == ""


def test_an_unknown_client_is_refused(tmp_path: Path) -> None:
    with SqliteRegistry.open(tmp_path / "registry.sqlite") as store:
        service = RegistryService(store)
        with pytest.raises(DataLoaderError):
            service.remember_client(f"client_{7:032x}")
        assert service.last_client_key() is None


def test_the_store_refuses_anything_but_a_client_id(tmp_path: Path) -> None:
    with (
        SqliteRegistry.open(tmp_path / "registry.sqlite") as store,
        pytest.raises(sqlite3.IntegrityError),
    ):
        store.set_last_client("Acme Synthetic")


def test_a_version_6_file_upgrades_and_keeps_its_settings(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with closing(sqlite3.connect(path)) as raw, raw:
        for statements in MIGRATIONS[:6]:
            for statement in statements:
                raw.execute(statement)
        raw.execute("UPDATE app_settings SET remember_recents = 0 WHERE id = 1")
        raw.execute("PRAGMA user_version = 6")
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == SCHEMA_VERSION
        assert store.remember_recents() is False
        assert store.last_client() is None
