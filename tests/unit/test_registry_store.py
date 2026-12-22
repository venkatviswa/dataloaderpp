"""INT-006: registry.sqlite (STO-05, ENV-02, ENV-10, §5.1.1)."""

import sqlite3
import sys
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.registry import (
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RecentEntry,
    RecentKind,
    RegistryConflictError,
    RegistryNotFoundError,
    RegistryStatus,
    RegistryVersionError,
    new_client_id,
    new_environment_id,
    new_family_id,
    new_recent_id,
)
from dataloaderpp.core.workspace import Workspace, WorkspaceNotFoundError, new_workspace_id
from dataloaderpp.infrastructure.registry import (
    REGISTRY_FILE,
    SCHEMA_VERSION,
    SqliteRegistry,
    registry_path,
)

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / REGISTRY_FILE


@pytest.fixture
def store(path: Path) -> Iterator[SqliteRegistry]:
    registry = SqliteRegistry.open(path)
    try:
        yield registry
    finally:
        registry.close()


def _client(name: str = "Acme") -> Client:
    return Client(id=new_client_id(), display_name=name, created_at=NOW)


def _family(client: Client, name: str = "Core CRM") -> OrgFamily:
    return OrgFamily(id=new_family_id(), client_id=client.id, display_name=name, created_at=NOW)


def _env(family: OrgFamily, alias: str, kind: ExpectedType = ExpectedType.SANDBOX) -> Environment:
    policy = AccessPolicy.READ_ONLY if kind is ExpectedType.PRODUCTION else AccessPolicy.READ_WRITE
    return Environment(
        id=new_environment_id(),
        org_family_id=family.id,
        alias=alias,
        expected_type=kind,
        access_policy=policy,
        created_at=NOW,
    )


def _archived[T: (Client, OrgFamily, Environment)](record: T) -> T:
    return record.model_copy(update={"status": RegistryStatus.ARCHIVED, "archived_at": NOW})


def test_path_under_the_data_folder(tmp_path: Path) -> None:
    assert registry_path({"DLPP_DATA_DIR": str(tmp_path)}) == tmp_path / "registry.sqlite"


def test_fresh_file_is_migrated(store: SqliteRegistry, path: Path) -> None:
    assert path.exists()
    assert store.schema_version() == SCHEMA_VERSION >= 1
    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_reopen_keeps_data(path: Path) -> None:
    client = _client()
    first = SqliteRegistry.open(path)
    first.add_client(client)
    first.close()
    second = SqliteRegistry.open(path)
    try:
        assert second.get_client(client.id) == client
    finally:
        second.close()


def test_newer_file_is_refused(path: Path) -> None:
    SqliteRegistry.open(path).close()
    with closing(sqlite3.connect(path)) as raw:
        raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(RegistryVersionError):
        SqliteRegistry.open(path)


def test_foreign_keys_are_on(store: SqliteRegistry) -> None:
    orphan = OrgFamily(
        id=new_family_id(), client_id=new_client_id(), display_name="Lost", created_at=NOW
    )
    with pytest.raises(RegistryNotFoundError):
        store.add_family(orphan)


def test_round_trip_of_each_record(store: SqliteRegistry) -> None:
    client = _client()
    family = _family(client)
    env = _env(family, "Prod", ExpectedType.PRODUCTION)
    store.add_client(client)
    store.add_family(family)
    store.add_environment(env)
    assert store.get_client(client.id) == client
    assert store.get_family(family.id) == family
    assert store.get_environment(env.id) == env
    assert store.list_clients(include_archived=False) == [client]
    assert store.list_families(client.id, include_archived=False) == [family]
    assert store.list_environments(family.id, include_archived=False) == [env]


def test_missing_record(store: SqliteRegistry) -> None:
    for getter in (store.get_client, store.get_family, store.get_environment):
        with pytest.raises(RegistryNotFoundError):
            getter("client_" + "0" * 32)


def test_update_writes_rename_and_archive(store: SqliteRegistry) -> None:
    client = _client()
    store.add_client(client)
    renamed = client.model_copy(update={"display_name": "Acme Holdings"})
    store.update_client(renamed)
    assert store.get_client(client.id).display_name == "Acme Holdings"
    store.update_client(_archived(renamed))
    assert store.list_clients(include_archived=False) == []
    assert store.list_clients(include_archived=True)[0].status is RegistryStatus.ARCHIVED


def test_update_of_a_missing_record(store: SqliteRegistry) -> None:
    with pytest.raises(RegistryNotFoundError):
        store.update_client(_client())


def test_active_sibling_names_clash_case_blind(store: SqliteRegistry) -> None:
    store.add_client(_client("Acme"))
    with pytest.raises(RegistryConflictError):
        store.add_client(_client("  ACME "))


def test_archived_name_can_be_reused(store: SqliteRegistry) -> None:
    old = _client("Acme")
    store.add_client(old)
    store.update_client(_archived(old))
    store.add_client(_client("Acme"))
    assert len(store.list_clients(include_archived=True)) == 2


def test_same_name_in_different_parents_is_fine(store: SqliteRegistry) -> None:
    a, b = _client("A"), _client("B")
    store.add_client(a)
    store.add_client(b)
    store.add_family(_family(a, "Core"))
    store.add_family(_family(b, "Core"))
    family = _family(a, "Service")
    store.add_family(family)
    store.add_environment(_env(family, "UAT"))
    with pytest.raises(RegistryConflictError):
        store.add_environment(_env(family, "uat"))


def test_rename_into_a_clash(store: SqliteRegistry) -> None:
    store.add_client(_client("Acme"))
    other = _client("Globex")
    store.add_client(other)
    with pytest.raises(RegistryConflictError):
        store.update_client(other.model_copy(update={"display_name": "acme"}))
    assert store.get_client(other.id).display_name == "Globex"


def test_one_active_production_per_family(store: SqliteRegistry) -> None:
    client = _client()
    family = _family(client)
    store.add_client(client)
    store.add_family(family)
    prod = _env(family, "Prod", ExpectedType.PRODUCTION)
    store.add_environment(prod)
    with pytest.raises(RegistryConflictError) as caught:
        store.add_environment(_env(family, "Prod 2", ExpectedType.PRODUCTION))
    assert "production" in caught.value.message
    store.add_environment(_env(family, "UAT"))
    store.update_environment(_archived(prod))
    store.add_environment(_env(family, "New Prod", ExpectedType.PRODUCTION))


def test_retyping_into_a_second_production_is_refused(store: SqliteRegistry) -> None:
    client = _client()
    family = _family(client)
    store.add_client(client)
    store.add_family(family)
    store.add_environment(_env(family, "Prod", ExpectedType.PRODUCTION))
    uat = _env(family, "UAT")
    store.add_environment(uat)
    with pytest.raises(RegistryConflictError):
        store.update_environment(uat.model_copy(update={"expected_type": ExpectedType.PRODUCTION}))


def test_zero_production_is_fine(store: SqliteRegistry) -> None:
    client = _client()
    family = _family(client, "Scratch only")
    store.add_client(client)
    store.add_family(family)
    store.add_environment(_env(family, "Scratch 1", ExpectedType.SCRATCH))
    store.add_environment(_env(family, "Dev 1", ExpectedType.DEVELOPER))


@pytest.mark.parametrize("table", ["clients", "org_families", "environments"])
def test_rows_are_never_deleted(store: SqliteRegistry, path: Path, table: str) -> None:
    client = _client()
    family = _family(client)
    store.add_client(client)
    store.add_family(family)
    store.add_environment(_env(family, "UAT"))
    store.close()
    with closing(sqlite3.connect(path)) as raw, pytest.raises(sqlite3.DatabaseError):
        raw.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names


def test_store_has_no_delete_for_registry_rows() -> None:
    import inspect

    import dataloaderpp.infrastructure.registry.store as module

    source = inspect.getsource(module).upper()
    for table in ("CLIENTS", "ORG_FAMILIES", "ENVIRONMENTS"):
        assert "DELETE FROM " + table not in source  # noqa: S608 - searches source text, runs no SQL


def test_failed_change_leaves_nothing(store: SqliteRegistry) -> None:
    store.add_client(_client("Acme"))
    with pytest.raises(RegistryConflictError):
        store.add_client(_client("acme"))
    assert len(store.list_clients(include_archived=True)) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_file_is_owner_only(store: SqliteRegistry, path: Path) -> None:
    assert path.stat().st_mode & 0o777 == 0o600


def test_lists_are_ordered_by_name(store: SqliteRegistry) -> None:
    for name in ("globex", "Acme", "initech"):
        store.add_client(_client(name))
    assert [c.display_name for c in store.list_clients(include_archived=False)] == [
        "Acme",
        "globex",
        "initech",
    ]


# Recents (STO-08)


def _recent(client: Client | None, ref: str, at: datetime) -> RecentEntry:
    return RecentEntry(
        id=new_recent_id(),
        client_id=client.id if client else None,
        kind=RecentKind.WORKSPACE,
        ref_id=ref,
        opened_at=at,
    )


def _ref(n: int) -> str:
    return f"ws_{n:032x}"


def test_recents_are_scoped(store: SqliteRegistry) -> None:
    a, b = _client("A"), _client("B")
    store.add_client(a)
    store.add_client(b)
    store.put_recent(_recent(a, _ref(1), NOW), keep=20)
    store.put_recent(_recent(b, _ref(2), NOW), keep=20)
    store.put_recent(_recent(None, _ref(3), NOW), keep=20)
    assert [r.ref_id for r in store.list_recents(a.id)] == [_ref(1)]
    assert [r.ref_id for r in store.list_recents(b.id)] == [_ref(2)]
    assert [r.ref_id for r in store.list_recents(None)] == [_ref(3)]


def test_recents_newest_first_reopen_moves_up_and_cap(store: SqliteRegistry) -> None:
    client = _client()
    store.add_client(client)
    for n in range(5):
        store.put_recent(_recent(client, _ref(n), NOW + timedelta(minutes=n)), keep=3)
    assert [r.ref_id for r in store.list_recents(client.id)] == [_ref(4), _ref(3), _ref(2)]
    store.put_recent(_recent(client, _ref(2), NOW + timedelta(hours=1)), keep=3)
    assert [r.ref_id for r in store.list_recents(client.id)] == [_ref(2), _ref(4), _ref(3)]


def test_source_file_recents_dedupe_by_path(store: SqliteRegistry) -> None:
    for minute in (1, 2):
        store.put_recent(
            RecentEntry(
                id=new_recent_id(),
                client_id=None,
                kind=RecentKind.SOURCE_FILE,
                source_path="/data/in.csv",
                opened_at=NOW + timedelta(minutes=minute),
            ),
            keep=20,
        )
    assert len(store.list_recents(None)) == 1


def test_clear_recents_per_scope_and_all(store: SqliteRegistry) -> None:
    a, b = _client("A"), _client("B")
    store.add_client(a)
    store.add_client(b)
    store.put_recent(_recent(a, _ref(1), NOW), keep=20)
    store.put_recent(_recent(b, _ref(2), NOW), keep=20)
    store.put_recent(_recent(None, _ref(3), NOW), keep=20)
    assert store.clear_recents(a.id) == 1
    assert store.list_recents(b.id)
    assert store.clear_all_recents() == 2
    assert store.list_recents(b.id) == []
    assert store.list_recents(None) == []


def test_remember_recents_setting(store: SqliteRegistry, path: Path) -> None:
    assert store.remember_recents() is True
    store.set_remember_recents(enabled=False)
    store.close()
    again = SqliteRegistry.open(path)
    try:
        assert again.remember_recents() is False
    finally:
        again.close()


# Workspace index (INT-007, STO-06, migration 2)


def _workspace(client_id: str | None, name: str = "Q4", **changes: object) -> Workspace:
    workspace_id = new_workspace_id()
    data: dict[str, object] = {
        "id": workspace_id,
        "client_id": client_id,
        "display_name": name,
        "location": "default",
        "folder": f"/data/{workspace_id}",
        "retention": "keep",
        "created_at": NOW,
    }
    data.update(changes)
    return parse_contract(Workspace, data)


def test_migration_two_adds_the_workspace_index(store: SqliteRegistry, path: Path) -> None:
    assert SCHEMA_VERSION >= 2
    with closing(sqlite3.connect(path)) as raw:
        tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    assert "workspaces" in tables


def test_workspace_index_round_trip(store: SqliteRegistry) -> None:
    client = _client("Acme")
    store.add_client(client)
    workspace = _workspace(client.id)
    store.add_workspace(workspace)
    assert store.get_workspace(workspace.id) == workspace
    unassigned = _workspace(None, "Offline")
    store.add_workspace(unassigned)
    assert store.list_workspaces(client.id, include_archived=False) == [workspace]
    assert store.list_workspaces(None, include_archived=False) == [unassigned]


def test_workspace_names_unique_per_scope_and_folders_unique(store: SqliteRegistry) -> None:
    a = _client("A")
    b = _client("B")
    store.add_client(a)
    store.add_client(b)
    store.add_workspace(_workspace(a.id, "Q4"))
    store.add_workspace(_workspace(b.id, "Q4"))
    with pytest.raises(RegistryConflictError):
        store.add_workspace(_workspace(a.id, "q4 "))
    store.add_workspace(_workspace(None, "Q4"))
    with pytest.raises(RegistryConflictError):
        store.add_workspace(_workspace(None, "Q4"))
    first = _workspace(a.id, "Q1", folder="/same")
    store.add_workspace(first)
    with pytest.raises(RegistryConflictError):
        store.add_workspace(_workspace(a.id, "Q2", folder="/same"))


def test_workspace_for_unknown_client(store: SqliteRegistry) -> None:
    with pytest.raises(RegistryNotFoundError):
        store.add_workspace(_workspace(new_client_id()))


def test_workspace_update_and_archive(store: SqliteRegistry, path: Path) -> None:
    workspace = _workspace(None)
    store.add_workspace(workspace)
    archived = workspace.model_copy(
        update={"status": RegistryStatus.ARCHIVED, "archived_at": NOW + timedelta(days=1)}
    )
    store.update_workspace(archived)
    assert store.get_workspace(workspace.id).status is RegistryStatus.ARCHIVED
    assert store.list_workspaces(None, include_archived=False) == []
    with closing(sqlite3.connect(path)) as raw, pytest.raises(sqlite3.Error):
        raw.execute("DELETE FROM workspaces")


def test_unknown_workspace(store: SqliteRegistry) -> None:
    with pytest.raises(WorkspaceNotFoundError):
        store.get_workspace("ws_" + "0" * 32)
    with pytest.raises(WorkspaceNotFoundError):
        store.update_workspace(_workspace(None))


# INT-047: assigning an Unassigned workspace to a client (ENV-09)


def test_assign_workspace_moves_scope_and_folder(store: SqliteRegistry) -> None:
    client = _client("Acme")
    store.add_client(client)
    workspace = _workspace(None, "Offline")
    store.add_workspace(workspace)
    moved = workspace.model_copy(update={"client_id": client.id, "folder": "/data/moved"})
    store.assign_workspace(moved)
    assert store.get_workspace(workspace.id) == moved
    assert store.list_workspaces(None, include_archived=False) == []
    assert store.list_workspaces(client.id, include_archived=False) == [moved]


def test_assign_refuses_an_assigned_workspace(store: SqliteRegistry) -> None:
    a = _client("A")
    b = _client("B")
    store.add_client(a)
    store.add_client(b)
    workspace = _workspace(a.id)
    store.add_workspace(workspace)
    with pytest.raises(WorkspaceNotFoundError):
        store.assign_workspace(workspace.model_copy(update={"client_id": b.id}))
    assert store.get_workspace(workspace.id).client_id == a.id


def test_assign_keeps_names_unique(store: SqliteRegistry) -> None:
    client = _client("Acme")
    store.add_client(client)
    store.add_workspace(_workspace(client.id, "Q4"))
    workspace = _workspace(None, "q4")
    store.add_workspace(workspace)
    with pytest.raises(RegistryConflictError):
        store.assign_workspace(workspace.model_copy(update={"client_id": client.id}))
    with pytest.raises(RegistryNotFoundError):
        store.assign_workspace(workspace.model_copy(update={"client_id": new_client_id()}))


def test_a_background_job_can_read_and_write_while_the_window_does(
    store: SqliteRegistry,
) -> None:
    """INT-031: a validation run reads the registry off the window's thread."""
    import threading

    clients = [_client(f"Client {n}") for n in range(40)]
    errors: list[BaseException] = []

    def job() -> None:
        try:
            for client in clients[:20]:
                store.add_client(client)
                assert store.get_client(client.id) == client
        except BaseException as error:  # noqa: BLE001 - reported below
            errors.append(error)

    worker = threading.Thread(target=job)
    worker.start()
    for client in clients[20:]:
        store.add_client(client)
        store.list_clients(include_archived=False)
    worker.join(30)
    assert not errors
    assert len(store.list_clients(include_archived=False)) == 40


def test_a_migration_another_process_finished_first_is_not_run_again(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two processes opening the registry after an upgrade both read the old version; the
    one that waits for the write lock must see the version the other left, not rerun it."""
    SqliteRegistry.open(path).close()
    real = SqliteRegistry.schema_version
    reads = iter([SCHEMA_VERSION - 1])
    monkeypatch.setattr(
        SqliteRegistry, "schema_version", lambda self: next(reads, None) or real(self)
    )
    opened = SqliteRegistry.open(path)
    try:
        assert real(opened) == SCHEMA_VERSION
    finally:
        opened.close()
