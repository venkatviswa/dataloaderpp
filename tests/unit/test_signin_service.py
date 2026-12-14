"""INT-021: SignInService over the registry and a fake session opener (CON-04, CON-07,
CON-08, ENV-12, CLI-14)."""

import io
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import (
    ConnectionProfileService,
    RegistryService,
    SignInService,
)
from dataloaderpp.core.bindings import (
    BindingNotConfirmedError,
    DuplicateOrgBindingError,
    OrgBindingMismatchError,
    OrgIdentity,
    OrgTypeMismatchError,
    ProfileUserMismatchError,
    SignInMethodNotBuiltError,
    VerifiedType,
)
from dataloaderpp.core.connections import KeyringRef, SignInMethod
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import (
    Environment,
    ExpectedType,
    RegistryArchivedError,
    RegistryConflictError,
)
from dataloaderpp.core.signin import ConnectedAppBlockedError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from tests.unit._signin_fakes import (
    ORG_ID,
    OTHER_ORG_ID,
    OTHER_USER_ID,
    USER_ID,
    FakeOpener,
    identity,
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class NoSecrets:
    """A keyring the sf CLI path must never touch."""

    def put(self, ref: KeyringRef, value: str) -> None:
        raise AssertionError("the sf CLI path never touches the keyring")

    def get(self, ref: KeyringRef) -> str | None:
        raise AssertionError("the sf CLI path never touches the keyring")

    def delete(self, ref: KeyringRef) -> bool:
        raise AssertionError("the sf CLI path never touches the keyring")


class Estate:
    def __init__(self, store: SqliteRegistry) -> None:
        clock = Clock()
        self.store = store
        self.registry = RegistryService(store, now=clock)
        self.log = io.StringIO()
        logger = logging.getLogger("tests.signin")
        logger.handlers.clear()
        logger.propagate = False
        logger.setLevel(logging.INFO)
        configure_logging(self.log, Redactor(), level=logging.INFO, logger=logger)
        self.connections = ConnectionProfileService(
            store, store, NoSecrets(), now=clock, logger=logger
        )
        self.opener = FakeOpener()
        self.service = SignInService(
            store, store, store, self.connections, self.opener, now=clock, logger=logger
        )
        self.client = self.registry.create_client("Acme Synthetic")
        self.family = self.registry.create_family(self.client.id, "Acme Core")
        self.asked: list[OrgIdentity] = []
        self.answer = True

    def leaf(
        self, alias: str = "UAT", expected: ExpectedType = ExpectedType.SANDBOX
    ) -> Environment:
        return self.registry.create_environment(self.family.id, alias, expected)

    def confirm(self, found: OrgIdentity) -> bool:
        self.asked.append(found)
        return self.answer


@pytest.fixture
def estate(tmp_path: Path) -> Iterator[Estate]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield Estate(store)
    finally:
        store.close()


def test_login_creates_the_profile_and_the_first_binding(estate: Estate) -> None:
    leaf = estate.leaf()
    outcome = estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    assert estate.opener.targets == ["synthetic-dev"]
    assert len(estate.asked) == 1
    assert outcome.new_binding is True
    assert outcome.binding_version == 1
    assert outcome.org_id == ORG_ID
    assert outcome.verified_type is VerifiedType.SANDBOX
    profile = estate.connections.get_profile(outcome.profile_id)
    assert profile.method is SignInMethod.SF_CLI
    assert profile.sf_target == "synthetic-dev"
    assert profile.verified_user_id == USER_ID
    assert profile.secret_ref is None
    binding = estate.store.latest_binding(leaf.id)
    assert binding is not None
    assert (binding.org_id, binding.profile_id, binding.version) == (ORG_ID, profile.id, 1)
    assert binding.auth_method.value == "sf_cli_delegated"


def test_refused_confirmation_writes_nothing(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.answer = False
    with pytest.raises(BindingNotConfirmedError):
        estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    assert estate.connections.list_profiles(leaf.id) == []
    assert estate.store.latest_binding(leaf.id) is None


def test_type_mismatch_writes_nothing_and_asks_nothing(estate: Estate) -> None:
    leaf = estate.leaf("Prod", ExpectedType.PRODUCTION)
    with pytest.raises(OrgTypeMismatchError):
        estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    assert estate.asked == []
    assert estate.connections.list_profiles(leaf.id) == []
    assert estate.store.latest_binding(leaf.id) is None


def test_sign_in_failure_writes_nothing(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.opener.error = ConnectedAppBlockedError()
    with pytest.raises(ConnectedAppBlockedError):
        estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    assert estate.connections.list_profiles(leaf.id) == []


def test_name_conflict_is_found_before_signing_in(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    estate.opener.targets.clear()
    with pytest.raises(RegistryConflictError):
        estate.service.login_sf_cli(leaf.id, "other-alias", confirm=estate.confirm)
    assert estate.opener.targets == []


def test_second_profile_reuses_the_binding_without_asking(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    outcome = estate.service.login_sf_cli(
        leaf.id, "synthetic-two", display_name="Second", confirm=estate.confirm
    )
    assert outcome.new_binding is False
    assert outcome.binding_version == 1
    assert len(estate.asked) == 1
    assert len(estate.connections.list_profiles(leaf.id)) == 2


def test_verify_passes_for_the_same_org_and_user(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    outcome = estate.service.verify(first.profile_id, confirm=estate.confirm)
    assert outcome.new_binding is False
    assert outcome.org_id == ORG_ID
    assert len(estate.asked) == 1


def test_verify_blocks_a_changed_org(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    estate.opener.found = identity(org_id=OTHER_ORG_ID)
    with pytest.raises(OrgBindingMismatchError):
        estate.service.verify(first.profile_id, confirm=estate.confirm)
    binding = estate.store.latest_binding(leaf.id)
    assert binding is not None
    assert binding.org_id == ORG_ID
    assert len(estate.store.list_bindings(leaf.id)) == 1


def test_verify_blocks_a_changed_user(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    estate.opener.found = identity(user_id=OTHER_USER_ID)
    with pytest.raises(ProfileUserMismatchError):
        estate.service.verify(first.profile_id, confirm=estate.confirm)
    assert estate.connections.get_profile(first.profile_id).verified_user_id == USER_ID


def test_org_already_bound_elsewhere_blocks(estate: Estate) -> None:
    first = estate.leaf("UAT")
    estate.service.login_sf_cli(first.id, "synthetic-dev", confirm=estate.confirm)
    second = estate.leaf("QA")
    with pytest.raises(DuplicateOrgBindingError):
        estate.service.login_sf_cli(second.id, "synthetic-dev", confirm=estate.confirm)
    assert estate.connections.list_profiles(second.id) == []


def test_archived_leaf_is_refused_before_signing_in(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.registry.archive_environment(leaf.id)
    with pytest.raises(RegistryArchivedError):
        estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    assert estate.opener.targets == []


def test_browser_profile_is_not_verified_here(estate: Estate) -> None:
    leaf = estate.leaf()
    profile = estate.connections.create_profile(leaf.id, "Browser", SignInMethod.PKCE)
    with pytest.raises(SignInMethodNotBuiltError):
        estate.service.verify(profile.id, confirm=estate.confirm)
    assert estate.opener.targets == []


def test_log_lines_hold_ids_only(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm)
    text = estate.log.getvalue()
    assert "signin.bound" in text
    assert ORG_ID not in text
    assert USER_ID not in text
    assert "synthetic-dev" not in text
