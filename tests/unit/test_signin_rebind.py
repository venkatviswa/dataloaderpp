"""INT-023: Test connection, rebind after a sandbox refresh, and disconnect that revokes
(CON-04, ENV-10, ENV-12)."""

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
    CheckResult,
    DuplicateOrgBindingError,
    EnvironmentNotBoundError,
    OrgIdentity,
    OrgTypeMismatchError,
    RebindNotNeededError,
    VerifiedType,
)
from dataloaderpp.core.connections import SignInMethod
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import Environment, ExpectedType
from dataloaderpp.infrastructure.registry import SqliteRegistry
from tests.unit._pkce_fakes import (
    CONSUMER_KEY,
    REFRESH_TOKEN,
    ROTATED_REFRESH,
    FakePkceOpener,
    FakePrompt,
    MemorySecrets,
)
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
        self.moment = datetime(2026, 12, 15, 2, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Estate:
    def __init__(self, store: SqliteRegistry) -> None:
        clock = Clock()
        self.store = store
        self.registry = RegistryService(store, now=clock)
        self.log = io.StringIO()
        logger = logging.getLogger("tests.signin.rebind")
        logger.handlers.clear()
        logger.propagate = False
        logger.setLevel(logging.INFO)
        configure_logging(self.log, Redactor(), level=logging.INFO, logger=logger)
        self.secrets = MemorySecrets()
        self.connections = ConnectionProfileService(
            store, store, self.secrets, now=clock, logger=logger
        )
        self.sf = FakeOpener()
        self.pkce = FakePkceOpener()
        self.service = SignInService(
            store, store, store, self.connections, self.sf, pkce=self.pkce, now=clock, logger=logger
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

    def sf_login(self, leaf: Environment) -> str:
        return self.service.login_sf_cli(leaf.id, "synthetic-uat", confirm=self.confirm).profile_id

    def browser_login(self, leaf: Environment) -> str:
        return self.service.login_pkce(
            leaf.id, CONSUMER_KEY, FakePrompt(), confirm=self.confirm
        ).profile_id

    def refreshed(self) -> None:
        """The sandbox was refreshed: a new org ID and new user IDs."""
        found = identity(org_id=OTHER_ORG_ID, user_id=OTHER_USER_ID)
        self.sf.found = found
        self.pkce.found = found


@pytest.fixture
def estate(tmp_path: Path) -> Iterator[Estate]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield Estate(store)
    finally:
        store.close()


# Test connection (CON-04)


def test_inspect_passes_and_lists_four_checks(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    test = estate.service.inspect(profile_id)
    assert test.passed is True
    assert test.rebind_needed is False
    assert [c.name for c in test.checks] == ["Org ID", "Org type", "User", "API version"]
    assert [c.result for c in test.checks] == [CheckResult.MATCH] * 4
    assert test.checks[0].expected == f"{ORG_ID} (bound)"
    assert test.checks[2].found == USER_ID


def test_inspect_reports_a_refresh_without_raising_or_writing(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    estate.refreshed()
    test = estate.service.inspect(profile_id)
    assert test.passed is False
    assert test.rebind_needed is True
    assert test.checks[0].result is CheckResult.MISMATCH
    assert test.checks[2].result is CheckResult.MISMATCH
    assert len(estate.store.list_bindings(leaf.id)) == 1


def test_inspect_reports_a_wrong_type(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    estate.sf.found = identity(verified_type=VerifiedType.PRODUCTION)
    test = estate.service.inspect(profile_id)
    assert test.passed is False
    assert test.rebind_needed is False
    assert test.checks[1].result is CheckResult.MISMATCH
    assert test.checks[1].expected == "sandbox (declared)"


def test_inspect_keeps_a_rotated_token_only_when_it_passes(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.browser_login(leaf)
    estate.pkce.rotated = ROTATED_REFRESH
    estate.refreshed()
    estate.service.inspect(profile_id)
    assert estate.connections.read_secret(profile_id) == REFRESH_TOKEN
    estate.pkce.found = identity()
    estate.service.inspect(profile_id)
    assert estate.connections.read_secret(profile_id) == ROTATED_REFRESH


# Rebind (ENV-12)


def test_rebind_adds_a_version_and_keeps_the_old_one(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    old = estate.store.latest_binding(leaf.id)
    assert old is not None
    estate.refreshed()
    outcome = estate.service.rebind(profile_id, confirm=estate.confirm)
    assert outcome.new_binding is True
    assert outcome.binding_version == 2
    assert outcome.org_id == OTHER_ORG_ID
    bindings = sorted(estate.store.list_bindings(leaf.id), key=lambda b: b.version)
    assert [b.version for b in bindings] == [1, 2]
    assert bindings[0] == old
    assert bindings[1].api_version == old.api_version
    assert bindings[1].id != old.id
    assert estate.asked[-1].org_id == OTHER_ORG_ID
    assert estate.connections.get_profile(profile_id).verified_user_id == OTHER_USER_ID
    # The same profile now verifies against the new org.
    again = estate.service.verify(profile_id, confirm=estate.confirm)
    assert again.binding_version == 2


def test_rebind_refused_confirmation_writes_nothing(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    estate.refreshed()
    estate.answer = False
    with pytest.raises(BindingNotConfirmedError):
        estate.service.rebind(profile_id, confirm=estate.confirm)
    assert len(estate.store.list_bindings(leaf.id)) == 1
    assert estate.connections.get_profile(profile_id).verified_user_id == USER_ID


def test_rebind_of_the_same_org_is_not_needed(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    with pytest.raises(RebindNotNeededError):
        estate.service.rebind(profile_id, confirm=estate.confirm)
    assert len(estate.asked) == 1


def test_rebind_refuses_a_wrong_type_before_asking(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    estate.sf.found = identity(org_id=OTHER_ORG_ID, verified_type=VerifiedType.PRODUCTION)
    with pytest.raises(OrgTypeMismatchError):
        estate.service.rebind(profile_id, confirm=estate.confirm)
    assert len(estate.asked) == 1


def test_rebind_refuses_an_org_bound_to_another_leaf(estate: Estate) -> None:
    other = estate.leaf("QA")
    estate.sf.found = identity(org_id=OTHER_ORG_ID, user_id=OTHER_USER_ID)
    estate.sf_login(other)
    estate.sf.found = identity()
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    estate.refreshed()
    with pytest.raises(DuplicateOrgBindingError):
        estate.service.rebind(profile_id, confirm=estate.confirm)
    assert len(estate.store.list_bindings(leaf.id)) == 1


def test_rebind_needs_a_binding(estate: Estate) -> None:
    leaf = estate.leaf()
    profile = estate.connections.create_profile(
        leaf.id, "Spare", SignInMethod.SF_CLI, sf_target="synthetic-uat"
    )
    with pytest.raises(EnvironmentNotBoundError):
        estate.service.rebind(profile.id, confirm=estate.confirm)
    assert estate.sf.targets == []


def test_rebind_keeps_a_browser_token_and_logs_ids_only(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.browser_login(leaf)
    estate.refreshed()
    estate.pkce.rotated = ROTATED_REFRESH
    estate.service.rebind(profile_id, confirm=estate.confirm)
    assert estate.connections.read_secret(profile_id) == ROTATED_REFRESH
    text = estate.log.getvalue()
    assert "signin.rebound" in text
    for secret in (OTHER_ORG_ID, OTHER_USER_ID, REFRESH_TOKEN, ROTATED_REFRESH, CONSUMER_KEY):
        assert secret not in text


# Disconnect revokes (ENV-10, backlog from INT-022)


def test_disconnect_revokes_then_deletes(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.browser_login(leaf)
    profile = estate.service.disconnect(profile_id)
    assert estate.pkce.revoked == [("https://test.salesforce.com", REFRESH_TOKEN)]
    assert profile.secret_ref is None
    assert profile.active is True
    assert estate.secrets.values == {}


def test_archive_profile_revokes_then_archives(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.browser_login(leaf)
    archived = estate.service.archive_profile(profile_id)
    assert archived.active is False
    assert estate.pkce.revoked == [("https://test.salesforce.com", REFRESH_TOKEN)]


def test_disconnect_of_an_sf_cli_profile_revokes_nothing(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.sf_login(leaf)
    estate.service.disconnect(profile_id)
    assert estate.pkce.revoked == []


def test_disconnect_twice_revokes_once(estate: Estate) -> None:
    leaf = estate.leaf()
    profile_id = estate.browser_login(leaf)
    estate.service.disconnect(profile_id)
    estate.service.disconnect(profile_id)
    assert len(estate.pkce.revoked) == 1


def test_profiles_and_binding_lookups(estate: Estate) -> None:
    leaf = estate.leaf()
    assert estate.service.binding(leaf.id) is None
    profile_id = estate.sf_login(leaf)
    assert [p.id for p in estate.service.profiles(leaf.id)] == [profile_id]
    binding = estate.service.binding(leaf.id)
    assert binding is not None
    assert binding.org_id == ORG_ID
