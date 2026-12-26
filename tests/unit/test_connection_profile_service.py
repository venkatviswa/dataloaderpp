"""INT-020: ConnectionProfileService over the registry and a fake secret store
(CON-02, CON-03, CON-07, ENV-07, ENV-09)."""

import io
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import ConnectionProfileService, RegistryService
from dataloaderpp.core.connections import (
    KeyringRef,
    LoginHost,
    ProfileNotSignedInError,
    ProfileSecretError,
    SecureStoreUnavailableError,
    SignInMethod,
    keyring_ref,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import (
    AccessPolicy,
    Environment,
    ExpectedType,
    RegistryArchivedError,
    RegistryConflictError,
    RegistryNotFoundError,
    RegistryStatus,
)
from dataloaderpp.infrastructure.registry import SqliteRegistry

TOKEN = "5Aep861synthetic.refresh.token.value.0123456789abcdef"  # nosecret: synthetic


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class FakeSecrets:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.available = True

    def _check(self) -> None:
        if not self.available:
            raise SecureStoreUnavailableError

    def put(self, ref: KeyringRef, value: str) -> None:
        self._check()
        self.items[(ref.service, ref.account)] = value

    def get(self, ref: KeyringRef) -> str | None:
        self._check()
        return self.items.get((ref.service, ref.account))

    def delete(self, ref: KeyringRef) -> bool:
        self._check()
        return self.items.pop((ref.service, ref.account), None) is not None


class Estate:
    def __init__(self, store: SqliteRegistry) -> None:
        clock = Clock()
        self.registry = RegistryService(store, now=clock)
        self.secrets = FakeSecrets()
        self.redactor = Redactor()
        self.log = io.StringIO()
        logger = logging.getLogger("tests.connections")
        logger.handlers.clear()
        logger.propagate = False
        logger.setLevel(logging.INFO)
        configure_logging(self.log, self.redactor, level=logging.INFO, logger=logger)
        self.service = ConnectionProfileService(
            store,
            store,
            self.secrets,
            now=clock,
            redactor=self.redactor,
            logger=logger,
        )
        self.client = self.registry.create_client("Acme Synthetic")
        self.family = self.registry.create_family(self.client.id, "Acme Core")

    def leaf(self, alias: str, expected: ExpectedType) -> Environment:
        return self.registry.create_environment(self.family.id, alias, expected)


@pytest.fixture
def estate(tmp_path: Path) -> Iterator[Estate]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield Estate(store)
    finally:
        store.close()


@pytest.mark.parametrize(
    ("expected", "host"),
    [
        (ExpectedType.PRODUCTION, LoginHost.PRODUCTION),
        (ExpectedType.DEVELOPER, LoginHost.PRODUCTION),
        (ExpectedType.SANDBOX, LoginHost.SANDBOX),
        (ExpectedType.SCRATCH, LoginHost.SANDBOX),
    ],
)
def test_sign_in_host_defaults_from_the_leaf(
    estate: Estate, expected: ExpectedType, host: LoginHost
) -> None:
    leaf = estate.leaf("Leaf", expected)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    assert profile.login_host is host
    assert profile.environment_id == leaf.id
    assert estate.service.get_profile(profile.id) == profile


def test_several_profiles_per_leaf_with_unique_names(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    first = estate.service.create_profile(leaf.id, "Admin", SignInMethod.PKCE)
    second = estate.service.create_profile(
        leaf.id, "Integration", SignInMethod.SF_CLI, sf_target="acme-uat"
    )
    assert [p.id for p in estate.service.list_profiles(leaf.id)] == [first.id, second.id]
    with pytest.raises(RegistryConflictError):
        estate.service.create_profile(leaf.id, "  ADMIN ", SignInMethod.PKCE)
    other = estate.leaf("QA", ExpectedType.SANDBOX)
    assert (
        estate.service.create_profile(other.id, "Admin", SignInMethod.PKCE).display_name == "Admin"
    )


def test_my_domain_profile(estate: Estate) -> None:
    leaf = estate.leaf("Prod", ExpectedType.PRODUCTION)
    profile = estate.service.create_profile(
        leaf.id,
        "SSO",
        SignInMethod.PKCE,
        login_host=LoginHost.MY_DOMAIN,
        my_domain="acme.my.salesforce.com",
    )
    assert profile.login_url == "https://acme.my.salesforce.com"


def test_archived_leaf_or_parent_takes_no_profile(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    estate.registry.archive_environment(leaf.id)
    with pytest.raises(RegistryArchivedError):
        estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    other = estate.leaf("QA", ExpectedType.SANDBOX)
    estate.registry.archive_client(estate.client.id)
    with pytest.raises(RegistryArchivedError):
        estate.service.create_profile(other.id, "Main", SignInMethod.PKCE)


def test_unknown_leaf(estate: Estate) -> None:
    with pytest.raises(RegistryNotFoundError):
        estate.service.create_profile(f"env_{9:032x}", "Main", SignInMethod.PKCE)


def test_rename_keeps_the_id(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    renamed = estate.service.rename_profile(profile.id, "Admin")
    assert renamed.id == profile.id
    assert renamed.display_name == "Admin"


def test_store_read_and_disconnect_a_refresh_token(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    with pytest.raises(ProfileNotSignedInError):
        estate.service.read_secret(profile.id)
    ref = estate.service.store_secret(profile.id, TOKEN)
    assert ref == keyring_ref(estate.client.id, profile.id)
    assert estate.secrets.items == {(ref.service, ref.account): TOKEN}
    assert estate.service.get_profile(profile.id).secret_ref == ref
    assert estate.service.read_secret(profile.id) == TOKEN
    assert estate.redactor.scrub(f"x {TOKEN} y") == "x [REDACTED] y"
    disconnected = estate.service.disconnect(profile.id)
    assert disconnected.secret_ref is None
    assert estate.secrets.items == {}
    with pytest.raises(ProfileNotSignedInError):
        estate.service.read_secret(profile.id)


def test_a_missing_keychain_entry_reads_as_not_signed_in(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    estate.service.store_secret(profile.id, TOKEN)
    estate.secrets.items.clear()
    with pytest.raises(ProfileNotSignedInError):
        estate.service.read_secret(profile.id)


def test_sf_cli_profile_keeps_no_secret(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(
        leaf.id, "CLI", SignInMethod.SF_CLI, sf_target="acme-uat"
    )
    with pytest.raises(ProfileSecretError):
        estate.service.store_secret(profile.id, TOKEN)
    assert estate.secrets.items == {}


def test_no_keychain_saves_nothing(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    estate.secrets.available = False
    with pytest.raises(SecureStoreUnavailableError):
        estate.service.store_secret(profile.id, TOKEN)
    assert estate.service.get_profile(profile.id).secret_ref is None
    assert estate.secrets.items == {}


def test_another_clients_reference_is_refused(estate: Estate, tmp_path: Path) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    other = estate.registry.create_client("Beta Synthetic")
    planted = estate.service.get_profile(profile.id).model_copy(
        update={"secret_ref": keyring_ref(other.id, profile.id)}
    )
    estate.service._profiles.update_profile(planted)
    estate.secrets.items[(planted.secret_ref.service, planted.secret_ref.account)] = TOKEN  # type: ignore[union-attr]
    with pytest.raises(ProfileSecretError):
        estate.service.read_secret(profile.id)


def test_archive_deletes_the_secret_first(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    estate.service.store_secret(profile.id, TOKEN)
    archived = estate.service.archive_profile(profile.id)
    assert archived.status is RegistryStatus.ARCHIVED
    assert archived.secret_ref is None
    assert estate.secrets.items == {}
    assert estate.service.list_profiles(leaf.id) == []
    assert estate.service.list_profiles(leaf.id, include_archived=True) == [archived]
    with pytest.raises(RegistryArchivedError):
        estate.service.store_secret(profile.id, TOKEN)
    with pytest.raises(RegistryArchivedError):
        estate.service.pin(profile.id)


def test_pin_gives_the_fixed_context(estate: Estate) -> None:
    leaf = estate.leaf("Prod", ExpectedType.PRODUCTION)
    estate.registry.edit_environment(
        leaf.id,
        alias=leaf.alias,
        expected_type=leaf.expected_type,
        access_policy=AccessPolicy.READ_ONLY,
    )
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    context = estate.service.pin(profile.id)
    assert context.client_id == estate.client.id
    assert context.family_id == estate.family.id
    assert context.environment_id == leaf.id
    assert context.profile_id == profile.id
    assert context.method is SignInMethod.PKCE
    assert context.access_policy is AccessPolicy.READ_ONLY
    assert context.read_only


def test_pin_refuses_an_archived_leaf(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(leaf.id, "Main", SignInMethod.PKCE)
    estate.registry.archive_environment(leaf.id)
    with pytest.raises(RegistryArchivedError):
        estate.service.pin(profile.id)


def test_log_lines_hold_ids_not_names_or_secrets(estate: Estate) -> None:
    leaf = estate.leaf("UAT", ExpectedType.SANDBOX)
    profile = estate.service.create_profile(
        leaf.id,
        "Very Private Name",
        SignInMethod.PKCE,
        login_host=LoginHost.MY_DOMAIN,
        my_domain="secretclient.my.salesforce.com",
    )
    estate.service.store_secret(profile.id, TOKEN)
    estate.service.read_secret(profile.id)
    estate.service.disconnect(profile.id)
    text = estate.log.getvalue()
    assert profile.id in text
    for hidden in ("Very Private Name", "secretclient", TOKEN, "Acme"):
        assert hidden not in text


def test_bootstrap_wires_the_os_keyring(tmp_path: Path) -> None:
    from dataloaderpp.bootstrap import connection_service
    from dataloaderpp.infrastructure.secrets import OsKeyringStore

    with connection_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert isinstance(service._secrets, OsKeyringStore)
        assert service.list_profiles  # the service is usable
