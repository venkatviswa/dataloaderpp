"""INT-013, ENV-03, ENV-05: the Environment Manager's expanded nodes live in registry.sqlite
(schema version 3), as IDs only, and survive reopening."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.errors import ContractError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.registry.migrations import MIGRATIONS, SCHEMA_VERSION


def _client(n: int) -> str:
    return f"client_{n:032x}"


def _family(n: int) -> str:
    return f"family_{n:032x}"


def test_schema_is_version_3_with_a_tree_state_table(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == SCHEMA_VERSION == 3
    with closing(sqlite3.connect(path)) as raw, raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(tree_state)")]
    assert columns == ["node_id"]


def test_expanded_nodes_start_empty_and_are_replaced_whole(tmp_path: Path) -> None:
    with SqliteRegistry.open(tmp_path / "registry.sqlite") as store:
        assert store.expanded_nodes() == frozenset()
        store.set_expanded_nodes([_client(1), _family(2)])
        assert store.expanded_nodes() == {_client(1), _family(2)}
        store.set_expanded_nodes([_family(3)])
        assert store.expanded_nodes() == {_family(3)}
        store.set_expanded_nodes([])
        assert store.expanded_nodes() == frozenset()


def test_expanded_nodes_survive_reopening(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with SqliteRegistry.open(path) as store:
        store.set_expanded_nodes([_client(7), _client(7)])
    with SqliteRegistry.open(path) as store:
        assert store.expanded_nodes() == {_client(7)}


@pytest.mark.parametrize(
    "bad",
    ["env_" + "0" * 32, "Acme Synthetic", "client_123", "", "recent_" + "0" * 32],
)
def test_only_client_and_family_ids_are_kept(tmp_path: Path, bad: str) -> None:
    with SqliteRegistry.open(tmp_path / "registry.sqlite") as store:
        service = RegistryService(store)
        with pytest.raises(ContractError):
            service.set_expanded_nodes([_client(1), bad])
        assert service.expanded_nodes() == frozenset()


def test_the_table_itself_refuses_other_ids(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with SqliteRegistry.open(path):
        pass
    with closing(sqlite3.connect(path)) as raw, raw, pytest.raises(sqlite3.IntegrityError):
        raw.execute("INSERT INTO tree_state VALUES ('Acme Synthetic')")


def test_a_version_2_file_migrates_and_keeps_its_rows(tmp_path: Path) -> None:
    path = tmp_path / "registry.sqlite"
    with closing(sqlite3.connect(path)) as raw, raw:
        for statements in MIGRATIONS[:2]:
            for statement in statements:
                raw.execute(statement)
        raw.execute("PRAGMA user_version = 2")
        raw.execute(
            "INSERT INTO clients VALUES (?, 'Acme Synthetic', 'acme synthetic', 'active', "
            "'2026-12-14T10:00:00+00:00', NULL)",
            (_client(1),),
        )
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == 3
        assert [c.display_name for c in store.list_clients(include_archived=False)] == [
            "Acme Synthetic"
        ]
        store.set_expanded_nodes([_client(1)])
        assert store.expanded_nodes() == {_client(1)}


def test_service_passes_expanded_nodes_through(tmp_path: Path) -> None:
    with SqliteRegistry.open(tmp_path / "registry.sqlite") as store:
        service = RegistryService(store)
        client = service.create_client("Acme Synthetic")
        family = service.create_family(client.id, "Sales")
        service.set_expanded_nodes([client.id, family.id])
        assert service.expanded_nodes() == {client.id, family.id}
