"""INT-022: SignInService with browser PKCE (CON-01, CON-03, CON-04, CON-07, ENV-12, AC-36).

Sign in and check first, then write: the refresh token reaches the keyring only after
every check and the confirmation pass, and is revoked whenever it is not kept.
"""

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
from dataloaderpp.application.environments.signin import DEFAULT_PKCE_NAME
from dataloaderpp.core.bindings import (
    BindingNotConfirmedError,
    DuplicateOrgBindingError,
    EnvironmentNotBoundError,
    OrgBindingMismatchError,
    OrgIdentity,
    OrgTypeMismatchError,
    ProfileUserMismatchError,
    SignInMethodNotBuiltError,
    VerifiedType,
)
from dataloaderpp.core.connections import (
    LoginHost,
    ProfileNotSignedInError,
    ProfileSecretError,
    SignInMethod,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import Environment, ExpectedType, RegistryConflictError
from dataloaderpp.core.signin import (
    BrowserSignInExpiredError,
    NoConsumerKeyError,
    SignInRefusedError,
)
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
        self.moment = datetime(2026, 12, 15, 1, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Estate:
    def __init__(self, store: SqliteRegistry, *, secrets: MemorySecrets | None = None) -> None:
        clock = Clock()
        self.store = store
        self.registry = RegistryService(store, now=clock)
        self.log = io.StringIO()
        logger = logging.getLogger("tests.signin.pkce")
        logger.handlers.clear()
        logger.propagate = False
        logger.setLevel(logging.INFO)
        configure_logging(self.log, Redactor(), level=logging.INFO, logger=logger)
        self.secrets = secrets or MemorySecrets()
        self.connections = ConnectionProfileService(
            store, store, self.secrets, now=clock, logger=logger
        )
        self.sf = FakeOpener()
        self.pkce = FakePkceOpener()
        self.service = SignInService(
            store,
            store,
            store,
            self.connections,
            self.sf,
            pkce=self.pkce,
            now=clock,
            logger=logger,
        )
        self.client = self.registry.create_client("Acme Synthetic")
        self.family = self.registry.create_family(self.client.id, "Acme Core")
        self.asked: list[OrgIdentity] = []
        self.answer = True
        self.prompt = FakePrompt()

    def leaf(
        self, alias: str = "UAT", expected: ExpectedType = ExpectedType.SANDBOX
    ) -> Environment:
        return self.registry.create_environment(self.family.id, alias, expected)

    def confirm(self, found: OrgIdentity) -> bool:
        self.asked.append(found)
        return self.answer

    def login(self, leaf: Environment, **kwargs: object):  # type: ignore[no-untyped-def]
        return self.service.login_pkce(
            leaf.id, CONSUMER_KEY, self.prompt, confirm=self.confirm, **kwargs
        )


@pytest.fixture
def estate(tmp_path: Path) -> Iterator[Estate]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield Estate(store)
    finally:
        store.close()


def test_login_binds_and_keeps_only_a_keyring_reference(estate: Estate) -> None:
    leaf = estate.leaf()
    outcome = estate.login(leaf)
    assert estate.pkce.sign_ins == [("https://test.salesforce.com", CONSUMER_KEY)]
    assert estate.prompt.shown
    assert outcome.new_binding is True
    assert outcome.org_id == ORG_ID
    profile = estate.connections.get_profile(outcome.profile_id)
    assert profile.method is SignInMethod.PKCE
    assert profile.display_name == DEFAULT_PKCE_NAME
    assert profile.consumer_key == CONSUMER_KEY
    assert profile.login_host is LoginHost.SANDBOX
    assert profile.verified_user_id == USER_ID
    assert profile.secret_ref is not None
    assert profile.secret_ref.profile_id == profile.id
    assert estate.connections.read_secret(profile.id) == REFRESH_TOKEN
    binding = estate.store.latest_binding(leaf.id)
    assert binding is not None
    assert binding.auth_method.value == "eca_pkce"
    assert estate.pkce.revoked == []


def test_production_and_my_domain_hosts(estate: Estate) -> None:
    prod = estate.leaf("Prod", ExpectedType.PRODUCTION)
    estate.pkce.found = identity(verified_type=VerifiedType.PRODUCTION)
    estate.login(prod)
    assert estate.pkce.sign_ins[-1][0] == "https://login.salesforce.com"
    dev = estate.leaf("Dev", ExpectedType.DEVELOPER)
    estate.pkce.found = identity(org_id=OTHER_ORG_ID, verified_type=VerifiedType.DEVELOPER)
    outcome = estate.login(dev, my_domain="Acme-Dev-Ed.My.Salesforce.com", display_name="Dev app")
    assert estate.pkce.sign_ins[-1][0] == "https://acme-dev-ed.my.salesforce.com"
    profile = estate.connections.get_profile(outcome.profile_id)
    assert profile.login_host is LoginHost.MY_DOMAIN
    assert profile.display_name == "Dev app"


def test_refused_confirmation_writes_nothing_and_revokes(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.answer = False
    with pytest.raises(BindingNotConfirmedError):
        estate.login(leaf)
    assert estate.connections.list_profiles(leaf.id, include_archived=True) == []
    assert estate.store.latest_binding(leaf.id) is None
    assert estate.secrets.values == {}
    assert estate.pkce.revoked == [("https://test.salesforce.com", REFRESH_TOKEN)]


@pytest.mark.parametrize(
    ("found", "error"),
    [
        (identity(verified_type=VerifiedType.PRODUCTION), OrgTypeMismatchError),
        (identity(org_id=OTHER_ORG_ID), OrgBindingMismatchError),
    ],
)
def test_mismatch_writes_nothing_and_revokes(
    estate: Estate, found: OrgIdentity, error: type[Exception]
) -> None:
    leaf = estate.leaf()
    if error is OrgBindingMismatchError:
        estate.login(leaf)
        estate.pkce.revoked.clear()
    before = estate.connections.list_profiles(leaf.id, include_archived=True)
    estate.pkce.found = found
    with pytest.raises(error):
        estate.login(leaf, display_name="Second")
    assert estate.connections.list_profiles(leaf.id, include_archived=True) == before
    assert estate.pkce.revoked == [("https://test.salesforce.com", REFRESH_TOKEN)]


def test_duplicate_org_is_refused(estate: Estate) -> None:
    estate.login(estate.leaf("UAT"))
    other = estate.leaf("QA")
    with pytest.raises(DuplicateOrgBindingError):
        estate.login(other)
    assert estate.connections.list_profiles(other.id, include_archived=True) == []


def test_keyring_refusal_archives_the_profile_and_revokes(tmp_path: Path) -> None:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        estate = Estate(store, secrets=MemorySecrets(refuse=True))
        leaf = estate.leaf()
        with pytest.raises(ProfileSecretError):
            estate.login(leaf)
        assert estate.connections.list_profiles(leaf.id) == []
        assert store.latest_binding(leaf.id) is None
        assert estate.pkce.revoked == [("https://test.salesforce.com", REFRESH_TOKEN)]
    finally:
        store.close()


def test_sign_in_failure_before_a_token_writes_nothing(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.pkce.error = SignInRefusedError("access_denied", "end-user denied")
    with pytest.raises(SignInRefusedError):
        estate.login(leaf)
    assert estate.connections.list_profiles(leaf.id, include_archived=True) == []
    assert estate.pkce.revoked == []


def test_name_taken_is_refused_before_the_browser(estate: Estate) -> None:
    leaf = estate.leaf()
    estate.login(leaf)
    with pytest.raises(RegistryConflictError):
        estate.login(leaf)
    assert len(estate.pkce.sign_ins) == 1


def test_bad_consumer_key_is_refused_before_the_browser(estate: Estate) -> None:
    leaf = estate.leaf()
    with pytest.raises(ValueError, match="consumer key"):
        estate.service.login_pkce(leaf.id, "bad key!", estate.prompt, confirm=estate.confirm)
    assert estate.pkce.sign_ins == []


def test_verify_resumes_from_the_keyring(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    again = estate.service.verify(first.profile_id, confirm=estate.confirm)
    assert again.new_binding is False
    assert estate.pkce.resumes == [("https://test.salesforce.com", CONSUMER_KEY, REFRESH_TOKEN)]
    assert estate.sf.targets == []


def test_verify_keeps_a_rotated_refresh_token(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    estate.pkce.rotated = ROTATED_REFRESH
    estate.service.verify(first.profile_id, confirm=estate.confirm)
    assert estate.connections.read_secret(first.profile_id) == ROTATED_REFRESH


def test_a_token_rotated_later_in_the_session_is_saved(estate: Estate) -> None:
    """Review, Dec 22: a long load outlives the access token; the refresh grant then
    rotates the refresh token, and the new one must reach the keyring, or the next
    launch resumes from a dead token."""
    leaf = estate.leaf()
    first = estate.login(leaf)
    connected = estate.service.connect(first.profile_id)
    connected.session.rotate(ROTATED_REFRESH)
    assert estate.connections.read_secret(first.profile_id) == ROTATED_REFRESH


def test_a_token_rotated_after_a_disconnect_is_not_saved(estate: Estate) -> None:
    """Saving a rotated token must never undo a Disconnect made while a session ran."""
    leaf = estate.leaf()
    first = estate.login(leaf)
    connected = estate.service.connect(first.profile_id)
    estate.connections.disconnect(first.profile_id)
    connected.session.rotate(ROTATED_REFRESH)
    assert estate.secrets.values == {}
    assert estate.connections.get_profile(first.profile_id).secret_ref is None


def test_a_rotated_token_that_cannot_be_saved_does_not_stop_the_session(
    estate: Estate,
) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    connected = estate.service.connect(first.profile_id)
    estate.secrets.refuse = True
    connected.session.rotate(ROTATED_REFRESH)
    estate.secrets.refuse = False
    assert estate.connections.read_secret(first.profile_id) == REFRESH_TOKEN
    assert "refresh_rotation_not_saved" in estate.log.getvalue()


def test_verify_blocks_a_changed_user_and_writes_nothing(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    estate.pkce.found = identity(user_id=OTHER_USER_ID)
    estate.pkce.rotated = ROTATED_REFRESH
    with pytest.raises(ProfileUserMismatchError):
        estate.service.verify(first.profile_id, confirm=estate.confirm)
    assert estate.connections.read_secret(first.profile_id) == REFRESH_TOKEN


def test_verify_without_a_saved_sign_in(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    estate.connections.disconnect(first.profile_id)
    with pytest.raises(ProfileNotSignedInError):
        estate.service.verify(first.profile_id, confirm=estate.confirm)
    assert estate.pkce.resumes == []


def test_verify_with_an_expired_sign_in(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    estate.pkce.resume_error = BrowserSignInExpiredError()
    with pytest.raises(BrowserSignInExpiredError):
        estate.service.verify(first.profile_id, confirm=estate.confirm)


def test_profile_with_no_consumer_key(estate: Estate) -> None:
    leaf = estate.leaf()
    bare = estate.connections.create_profile(leaf.id, "Bare", SignInMethod.PKCE)
    with pytest.raises(NoConsumerKeyError):
        estate.service.verify(bare.id, confirm=estate.confirm)
    with pytest.raises(NoConsumerKeyError):
        estate.service.connect(bare.id)


def test_connect_resumes_and_never_binds(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    connected = estate.service.connect(first.profile_id)
    assert connected.identity.user_id == USER_ID
    assert connected.binding.auth_method.value == "eca_pkce"
    unbound = estate.leaf("QA")
    bare = estate.connections.create_profile(unbound.id, "Bare", SignInMethod.PKCE)
    with pytest.raises((EnvironmentNotBoundError, NoConsumerKeyError)):
        estate.service.connect(bare.id)


def test_without_a_pkce_opener_browser_sign_in_is_not_built(tmp_path: Path) -> None:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        estate = Estate(store)
        service = SignInService(store, store, store, estate.connections, estate.sf)
        with pytest.raises(SignInMethodNotBuiltError):
            service.login_pkce(
                estate.leaf().id, CONSUMER_KEY, estate.prompt, confirm=estate.confirm
            )
    finally:
        store.close()


def test_log_lines_hold_ids_only(estate: Estate) -> None:
    leaf = estate.leaf()
    first = estate.login(leaf)
    estate.service.verify(first.profile_id, confirm=estate.confirm)
    text = estate.log.getvalue()
    assert "signin.bound" in text
    for value in (ORG_ID, USER_ID, CONSUMER_KEY, REFRESH_TOKEN):
        assert value not in text
