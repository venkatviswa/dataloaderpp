"""INT-020: connection profiles in registry.sqlite (schema version 4; ENV-07, ENV-10)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.connections import (
    ConnectionProfile,
    LoginHost,
    SignInMethod,
    keyring_ref,
    new_profile_id,
)
from dataloaderpp.core.registry import (
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RegistryConflictError,
    RegistryNotFoundError,
    RegistryStatus,
    new_client_id,
    new_environment_id,
    new_family_id,
)
from dataloaderpp.infrastructure.registry import SCHEMA_VERSION, SqliteRegistry
from dataloaderpp.infrastructure.registry.migrations import MIGRATIONS

NOW = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "registry.sqlite"


@pytest.fixture
def store(path: Path) -> Iterator[SqliteRegistry]:
    with SqliteRegistry.open(path) as registry:
        yield registry


def _leaf(store: SqliteRegistry) -> tuple[Client, Environment]:
    client = Client(id=new_client_id(), display_name="Acme Synthetic", created_at=NOW)
    family = OrgFamily(id=new_family_id(), client_id=client.id, display_name="Core", created_at=NOW)
    leaf = Environment(
        id=new_environment_id(),
        org_family_id=family.id,
        alias="UAT",
        expected_type=ExpectedType.SANDBOX,
        access_policy=AccessPolicy.READ_WRITE,
        created_at=NOW,
    )
    store.add_client(client)
    store.add_family(family)
    store.add_environment(leaf)
    return client, leaf


def _profile(leaf: Environment, name: str = "Main", **changes: object) -> ConnectionProfile:
    data: dict[str, object] = {
        "id": new_profile_id(),
        "environment_id": leaf.id,
        "display_name": name,
        "method": SignInMethod.PKCE,
        "login_host": LoginHost.SANDBOX,
        "created_at": NOW,
    }
    return ConnectionProfile.model_validate(data | changes)


def test_schema_has_a_profiles_table(store: SqliteRegistry, path: Path) -> None:
    assert store.schema_version() == SCHEMA_VERSION >= 4
    with closing(sqlite3.connect(path)) as raw, raw:
        columns = [row[1] for row in raw.execute("PRAGMA table_info(connection_profiles)")]
    assert columns == [
        "id",
        "environment_id",
        "display_name",
        "name_key",
        "method",
        "login_host",
        "my_domain",
        "sf_target",
        "keychain_service",
        "keychain_account",
        "status",
        "created_at",
        "archived_at",
        "verified_user_id",
        "consumer_key",
    ]
    assert not any("password" in c or "token" in c for c in columns)


def test_profiles_round_trip(store: SqliteRegistry) -> None:
    client, leaf = _leaf(store)
    pkce = _profile(leaf)
    cli = _profile(leaf, "CLI", method=SignInMethod.SF_CLI, sf_target="acme-uat")
    domain = _profile(
        leaf, "SSO", login_host=LoginHost.MY_DOMAIN, my_domain="acme.my.salesforce.com"
    )
    for profile in (pkce, cli, domain):
        store.add_profile(profile)
    assert store.get_profile(cli.id) == cli
    assert store.get_profile(domain.id) == domain
    signed = pkce.model_copy(update={"secret_ref": keyring_ref(client.id, pkce.id)})
    store.update_profile(signed)
    assert store.get_profile(pkce.id) == signed
    assert [p.display_name for p in store.list_profiles(leaf.id, include_archived=False)] == [
        "CLI",
        "Main",
        "SSO",
    ]


def test_active_names_are_unique_per_leaf(store: SqliteRegistry) -> None:
    _, leaf = _leaf(store)
    first = _profile(leaf, "Main")
    store.add_profile(first)
    with pytest.raises(RegistryConflictError, match="profile"):
        store.add_profile(_profile(leaf, "MAIN"))
    archived = first.model_copy(update={"status": RegistryStatus.ARCHIVED, "archived_at": NOW})
    store.update_profile(archived)
    store.add_profile(_profile(leaf, "Main"))
    assert len(store.list_profiles(leaf.id, include_archived=True)) == 2
    assert len(store.list_profiles(leaf.id, include_archived=False)) == 1


def test_profile_rows_are_never_deleted(store: SqliteRegistry, path: Path) -> None:
    _, leaf = _leaf(store)
    profile = _profile(leaf)
    store.add_profile(profile)
    with closing(sqlite3.connect(path)) as raw, pytest.raises(sqlite3.IntegrityError), raw:
        raw.execute("DELETE FROM connection_profiles")


def test_unknown_leaf_and_profile(store: SqliteRegistry) -> None:
    _, leaf = _leaf(store)
    stray = _profile(leaf).model_copy(update={"environment_id": new_environment_id()})
    with pytest.raises(RegistryNotFoundError):
        store.add_profile(stray)
    with pytest.raises(RegistryNotFoundError):
        store.get_profile(new_profile_id())
    with pytest.raises(RegistryNotFoundError):
        store.update_profile(_profile(leaf))


def test_database_refuses_a_cli_profile_with_a_keychain_entry(
    store: SqliteRegistry, path: Path
) -> None:
    client, leaf = _leaf(store)
    profile = _profile(leaf, "CLI", method=SignInMethod.SF_CLI, sf_target="acme-uat")
    store.add_profile(profile)
    ref = keyring_ref(client.id, profile.id)
    with closing(sqlite3.connect(path)) as raw, pytest.raises(sqlite3.IntegrityError), raw:
        raw.execute(
            "UPDATE connection_profiles SET keychain_service = ?, keychain_account = ?",
            (ref.service, ref.account),
        )


def test_version_3_file_upgrades_and_keeps_its_rows(path: Path) -> None:
    with closing(sqlite3.connect(path)) as raw, raw:
        for statements in MIGRATIONS[:3]:
            for statement in statements:
                raw.execute(statement)
        raw.execute("PRAGMA user_version = 3")
        raw.execute(
            "INSERT INTO clients VALUES (?, 'Acme Synthetic', 'acme synthetic', 'active', "
            "'2026-12-14T10:00:00+00:00', NULL)",
            (f"client_{1:032x}",),
        )
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == SCHEMA_VERSION
        assert len(store.list_clients(include_archived=False)) == 1


CONSUMER_KEY = "3MVG9SyntheticConsumerKey.0123456789_abcdefABCDEF"  # nosecret: public client id


def test_consumer_key_round_trips_on_a_pkce_profile(store: SqliteRegistry) -> None:
    """INT-022: the External Client App's consumer key lives on the profile."""
    _, leaf = _leaf(store)
    pkce = _profile(leaf, consumer_key=CONSUMER_KEY)
    store.add_profile(pkce)
    assert store.get_profile(pkce.id).consumer_key == CONSUMER_KEY
    renamed = pkce.model_copy(update={"display_name": "Renamed"})
    store.update_profile(renamed)
    assert store.get_profile(pkce.id) == renamed


def test_registry_refuses_a_consumer_key_on_an_sf_cli_row(
    store: SqliteRegistry, path: Path
) -> None:
    _, leaf = _leaf(store)
    cli = _profile(leaf, "CLI", method=SignInMethod.SF_CLI, sf_target="acme-uat")
    store.add_profile(cli)
    with closing(sqlite3.connect(path)) as raw, pytest.raises(sqlite3.IntegrityError), raw:
        raw.execute(
            "UPDATE connection_profiles SET consumer_key = ? WHERE id = ?", (CONSUMER_KEY, cli.id)
        )


def test_version_8_production_upgrades_read_only_and_not_chosen(path: Path) -> None:
    """INT-148: a production saved read-only before stays read-only after the upgrade,
    marked as not chosen, so the Environments page offers Allow writes and Keep read-only."""
    with closing(sqlite3.connect(path)) as raw, raw:
        for statements in MIGRATIONS[:8]:
            for statement in statements:
                raw.execute(statement)
        raw.execute("PRAGMA user_version = 8")
    with SqliteRegistry.open(path) as store:
        service = RegistryService(store)
        client = service.create_client("Acme Synthetic")
        family = service.create_family(client.id, "Core")
        prod = service.create_environment(
            family.id, "Prod", ExpectedType.PRODUCTION, access_policy=AccessPolicy.READ_ONLY
        )
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute("UPDATE environments SET access_chosen = 0")
        columns = [row[1] for row in raw.execute("PRAGMA table_info(environments)")]
    assert columns[-1] == "access_chosen"
    with SqliteRegistry.open(path) as store:
        assert store.schema_version() == SCHEMA_VERSION >= 9
        kept = store.get_environment(prod.id)
        assert kept is not None
        assert kept.access_policy is AccessPolicy.READ_ONLY
        assert kept.access_chosen is False
