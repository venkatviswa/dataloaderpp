"""INT-021: binding history in registry.sqlite (schema version 5; ENV-12, CON-07)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.core.bindings import (
    AuthMethod,
    EnvironmentBinding,
    VerifiedType,
    new_binding_id,
)
from dataloaderpp.core.connections import (
    ConnectionProfile,
    LoginHost,
    SignInMethod,
    new_profile_id,
)
from dataloaderpp.core.registry import (
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RegistryConflictError,
    RegistryStatus,
    new_client_id,
    new_environment_id,
    new_family_id,
)
from dataloaderpp.infrastructure.registry import SCHEMA_VERSION, SqliteRegistry
from dataloaderpp.infrastructure.registry.migrations import MIGRATIONS
from tests.unit._signin_fakes import INSTANCE_URL, ORG_ID, OTHER_ORG_ID, USER_ID

NOW = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "registry.sqlite"


@pytest.fixture
def store(path: Path) -> Iterator[SqliteRegistry]:
    with SqliteRegistry.open(path) as registry:
        yield registry


def _leaf(
    store: SqliteRegistry, alias: str = "UAT", family: OrgFamily | None = None
) -> Environment:
    if family is None:
        client = Client(id=new_client_id(), display_name=f"Acme {alias}", created_at=NOW)
        family = OrgFamily(
            id=new_family_id(), client_id=client.id, display_name="Core", created_at=NOW
        )
        store.add_client(client)
        store.add_family(family)
    leaf = Environment(
        id=new_environment_id(),
        org_family_id=family.id,
        alias=alias,
        expected_type=ExpectedType.SANDBOX,
        access_policy=AccessPolicy.READ_WRITE,
        created_at=NOW,
    )
    store.add_environment(leaf)
    return leaf


def _profile(store: SqliteRegistry, leaf: Environment) -> ConnectionProfile:
    profile = ConnectionProfile(
        id=new_profile_id(),
        environment_id=leaf.id,
        display_name="Salesforce CLI",
        method=SignInMethod.SF_CLI,
        login_host=LoginHost.SANDBOX,
        sf_target="synthetic-dev",
        created_at=NOW,
    )
    store.add_profile(profile)
    return profile


def _binding(
    leaf: Environment, profile: ConnectionProfile, version: int = 1, org_id: str = ORG_ID
) -> EnvironmentBinding:
    return EnvironmentBinding(
        id=new_binding_id(),
        environment_id=leaf.id,
        profile_id=profile.id,
        version=version,
        org_id=org_id,
        verified_type=VerifiedType.SANDBOX,
        auth_method=AuthMethod.SF_CLI_DELEGATED,
        api_version="66.0",
        instance_url=INSTANCE_URL,
        verified_at=NOW,
    )


def test_schema_version_5_added_bindings(store: SqliteRegistry, path: Path) -> None:
    assert store.schema_version() == SCHEMA_VERSION >= 6  # INT-115 added version 7
    with closing(sqlite3.connect(path)) as raw, raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(environment_bindings)")]
        profile_columns = [row[1] for row in raw.execute("PRAGMA table_info(connection_profiles)")]
    assert columns == [
        "id",
        "environment_id",
        "profile_id",
        "version",
        "org_id",
        "verified_type",
        "auth_method",
        "api_version",
        "instance_url",
        "verified_at",
    ]
    assert profile_columns[-2:] == ["verified_user_id", "consumer_key"]
    assert not any("token" in c or "password" in c or "secret" in c for c in columns)


def test_bindings_round_trip_newest_first(store: SqliteRegistry) -> None:
    leaf = _leaf(store)
    profile = _profile(store, leaf)
    assert store.latest_binding(leaf.id) is None
    first = _binding(leaf, profile)
    second = _binding(leaf, profile, version=2, org_id=OTHER_ORG_ID)
    store.add_binding(first)
    store.add_binding(second)
    assert store.latest_binding(leaf.id) == second
    assert store.list_bindings(leaf.id) == [second, first]


def test_versions_are_unique_per_leaf(store: SqliteRegistry) -> None:
    leaf = _leaf(store)
    profile = _profile(store, leaf)
    store.add_binding(_binding(leaf, profile))
    with pytest.raises(RegistryConflictError):
        store.add_binding(_binding(leaf, profile))


def test_bindings_are_never_changed_or_deleted(store: SqliteRegistry, path: Path) -> None:
    leaf = _leaf(store)
    store.add_binding(_binding(leaf, _profile(store, leaf)))
    with closing(sqlite3.connect(path)) as raw:
        with pytest.raises(sqlite3.IntegrityError), raw:
            raw.execute("UPDATE environment_bindings SET org_id = ?", (OTHER_ORG_ID,))
        with pytest.raises(sqlite3.IntegrityError), raw:
            raw.execute("DELETE FROM environment_bindings")


def test_leaves_bound_to_an_org_use_the_newest_binding_of_active_leaves(
    store: SqliteRegistry,
) -> None:
    first = _leaf(store, "UAT")
    profile = _profile(store, first)
    store.add_binding(_binding(first, profile))
    assert store.leaves_bound_to(ORG_ID) == [first.id]
    store.add_binding(_binding(first, profile, version=2, org_id=OTHER_ORG_ID))
    assert store.leaves_bound_to(ORG_ID) == []
    assert store.leaves_bound_to(OTHER_ORG_ID) == [first.id]
    archived = first.model_copy(update={"status": RegistryStatus.ARCHIVED, "archived_at": NOW})
    store.update_environment(archived)
    assert store.leaves_bound_to(OTHER_ORG_ID) == []


def test_profile_keeps_its_verified_user(store: SqliteRegistry) -> None:
    leaf = _leaf(store)
    profile = _profile(store, leaf)
    assert store.get_profile(profile.id).verified_user_id is None
    store.update_profile(profile.model_copy(update={"verified_user_id": USER_ID}))
    assert store.get_profile(profile.id).verified_user_id == USER_ID


def test_version_4_file_upgrades(path: Path) -> None:
    with closing(sqlite3.connect(path)) as raw, raw:
        for statements in MIGRATIONS[:4]:
            for statement in statements:
                raw.execute(statement)
        raw.execute("PRAGMA user_version = 4")
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == SCHEMA_VERSION
        leaf = _leaf(store)
        assert store.latest_binding(leaf.id) is None
