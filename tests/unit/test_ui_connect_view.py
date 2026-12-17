"""INT-023: the Connect and Rebind logic without Qt (ENV-06, ENV-08, ENV-11, ENV-12, CON-04,
CON-10, CON-13)."""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.plans import TargetPlan
from dataloaderpp.core.bindings import (
    BindingNotConfirmedError,
    OrgIdentity,
    OrgTypeMismatchError,
    VerifiedType,
)
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.core.signin import ConnectedAppBlockedError, SfCliSignInExpiredError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.ui.connect_view import (
    ADMIN_NOTE,
    CANCELLED,
    METHODS,
    ORG_CHECKSUM,
    ORG_MATCHES,
    ORG_OTHER,
    ORG_SHAPE,
    UNREACHABLE,
    ConnectionBook,
    ConnectPresenter,
    Method,
    bind_explanation,
    confirm_text,
    declared_line,
    failure_state,
    failure_text,
    org_facts,
    org_match,
    rebind_text,
    same_org,
)
from dataloaderpp.ui.environments import (
    CONNECT_HINT,
    RECONNECT_HINT,
    SAVED_HINT,
    Chip,
    ConnectionState,
    EnvironmentPresenter,
    NodeKind,
    ProfileCard,
)
from tests.unit._connect_estate import FilePort
from tests.unit._pkce_fakes import CONSUMER_KEY, REFRESH_TOKEN, FakePrompt
from tests.unit._signin_fakes import ORG_15, ORG_ID, OTHER_ORG_ID, USERNAME, identity


@pytest.fixture
def port(tmp_path: Path) -> FilePort:
    return FilePort(tmp_path / "registry.sqlite")


@pytest.fixture
def presenter(port: FilePort) -> ConnectPresenter:
    return ConnectPresenter(ConnectionBook(port), port.client_of)


def _yes(_found: OrgIdentity) -> bool:
    return True


def _connect_sf(presenter: ConnectPresenter, environment_id: str) -> None:
    outcome = presenter.connect(
        environment_id, Method.SF_CLI, alias="synthetic-uat", prompt=FakePrompt(), confirm=_yes
    )
    presenter.book.connected(outcome)


# States (ENV-06)


def test_a_leaf_with_no_sign_in_is_not_configured(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    assert presenter.book.state(leaf.id) is ConnectionState.NOT_CONFIGURED
    assert presenter.book.profile_text(leaf.id) == "No sign-in profiles yet. Connect to add one."


def test_connecting_with_sf_cli_verifies_the_leaf(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    presenter.book.connecting(leaf.id)
    assert presenter.book.state(leaf.id) is ConnectionState.CONNECTING
    _connect_sf(presenter, leaf.id)
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.VERIFIED
    assert state.org_id == ORG_ID
    assert state.verified_type == "sandbox"
    assert state.api_version == "66.0"
    assert state.message == f"Verified: sandbox org {ORG_ID}."
    assert presenter.book.verified() == [leaf.id]


def test_after_a_restart_a_saved_sign_in_shows_disconnected(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    fresh = ConnectionBook(port)
    state = fresh.leaf(leaf.id)
    assert state.state is ConnectionState.DISCONNECTED
    assert state.org_id == ORG_ID
    assert fresh.verified() == []


def test_a_browser_sign_in_keeps_its_token_in_the_keyring_only(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    outcome = presenter.connect(
        leaf.id, Method.BROWSER, consumer_key=CONSUMER_KEY, prompt=FakePrompt(), confirm=_yes
    )
    presenter.book.connected(outcome)
    assert presenter.book.state(leaf.id) is ConnectionState.VERIFIED
    assert REFRESH_TOKEN in port.secrets.values.values()
    assert "(browser, signed in)" in presenter.book.profile_text(leaf.id)
    shown = presenter.book.leaf(leaf.id)
    assert REFRESH_TOKEN not in repr(shown)
    assert CONSUMER_KEY not in repr(shown)


def test_why_connect_cannot_start_yet(presenter: ConnectPresenter) -> None:
    assert presenter.problem(Method.SF_CLI, alias=" ", consumer_key="") == (
        "Type the sf alias or username to use."
    )
    assert presenter.problem(Method.BROWSER, alias="", consumer_key="").startswith(
        "Paste the External Client App's consumer key"
    )
    assert presenter.problem(Method.JWT, alias="x", consumer_key="x") == (
        "Certificate sign-in arrives in V1."
    )
    assert presenter.problem(Method.SF_CLI, alias="uat", consumer_key="") is None
    assert [m.method for m in METHODS] == [Method.BROWSER, Method.SF_CLI, Method.JWT]
    assert [m.enabled for m in METHODS] == [True, True, False]


# Failures (CON-10, ENV-06)


def test_a_refused_first_binding_leaves_nothing(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    presenter.book.connecting(leaf.id)
    with pytest.raises(BindingNotConfirmedError) as caught:
        presenter.connect(
            leaf.id, Method.SF_CLI, alias="uat", prompt=FakePrompt(), confirm=lambda _f: False
        )
    presenter.book.failed(leaf.id, caught.value)
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.NOT_CONFIGURED
    assert state.message == str(caught.value)
    assert port.profiles(leaf.id) == []


def test_a_wrong_type_is_an_identity_mismatch(port: FilePort, presenter: ConnectPresenter) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    error = OrgTypeMismatchError(ExpectedType.SANDBOX, VerifiedType.PRODUCTION)
    presenter.book.failed(leaf.id, error)
    assert presenter.book.state(leaf.id) is ConnectionState.IDENTITY_MISMATCH


def test_an_expired_sign_in_shows_expired(port: FilePort, presenter: ConnectPresenter) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    presenter.book.failed(leaf.id, SfCliSignInExpiredError())
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.EXPIRED
    assert "expired or was revoked" in state.message


def test_a_network_failure_never_quotes_what_it_carried(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    secret = OSError(f"connection reset for {USERNAME} with {REFRESH_TOKEN}")
    presenter.book.failed(leaf.id, secret)
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.UNAVAILABLE
    assert state.message == UNREACHABLE
    assert failure_text(secret) == UNREACHABLE
    assert failure_state(secret) is ConnectionState.UNAVAILABLE


def test_a_blocked_app_offers_the_admin_note(port: FilePort, presenter: ConnectPresenter) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    presenter.book.failed(leaf.id, ConnectedAppBlockedError(external_client_app=True))
    state = presenter.book.leaf(leaf.id)
    assert state.blocked_app is True
    assert "won't try another app" in state.message
    assert "127.0.0.1:1717/callback" in ADMIN_NOTE


def test_a_cancelled_sign_in_that_finished_is_discarded(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    outcome = presenter.connect(
        leaf.id, Method.BROWSER, consumer_key=CONSUMER_KEY, prompt=FakePrompt(), confirm=_yes
    )
    presenter.discard(outcome.profile_id)
    presenter.book.cancelled(leaf.id)
    assert port.pkce.revoked  # the kept token was revoked at Salesforce
    assert port.secrets.values == {}
    assert presenter.book.leaf(leaf.id).message == CANCELLED


# Test connection (CON-04)


def test_test_connection_passes_with_four_checks(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    presenter.book.tested(presenter.test(leaf.id))
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.VERIFIED
    assert state.message == "Connected: every check matches."
    assert [c.name for c in state.checks] == ["Org ID", "Org type", "User", "API version"]


def test_test_connection_finds_a_refresh_and_asks_for_a_rebind(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    port.refreshed()
    presenter.book.tested(presenter.test(leaf.id))
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.IDENTITY_MISMATCH
    assert state.rebind_needed is True
    assert OTHER_ORG_ID in state.message
    assert presenter.book.needs_rebind() == [leaf.id]


def test_testing_a_leaf_with_no_sign_in_says_connect_first(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    with pytest.raises(Exception, match="Connect it first"):
        presenter.test(leaf.id)


# Rebind (ENV-12)


def _plan(binding_id: str, plan_id: str = "pln_00000000synth01") -> TargetPlan:
    plan = SimpleNamespace(
        id=plan_id, target_binding_id=binding_id, operation=SimpleNamespace(value="upsert")
    )
    return TargetPlan(cast("object", plan), "wsp_1", "Account cleanup Q1", approved=True)  # type: ignore[arg-type]


def test_rebind_adds_a_version_and_leaves_old_plans_blocked(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    old = port.binding(leaf.id)
    assert old is not None
    port.plans = [_plan(old.id)]
    assert presenter.blocked_plans(leaf.id) == []  # it matches the current binding
    port.refreshed()
    presenter.book.tested(presenter.test(leaf.id))
    profile_id = presenter.profile_choices(leaf.id)[0][0]
    outcome = presenter.rebind(profile_id, lambda found: same_org(OTHER_ORG_ID, found.org_id))
    presenter.book.rebound(outcome)
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.VERIFIED
    assert state.rebind_needed is False
    assert presenter.book.needs_rebind() == []
    assert outcome.binding_version == 2
    assert "stay blocked" in state.message
    rows = presenter.blocked_plans(leaf.id)
    assert [r.text for r in rows] == ["Account cleanup Q1: upsert plan 0synth01 (approved)"]


def test_disconnect_revokes_and_shows_disconnected(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    outcome = presenter.connect(
        leaf.id, Method.BROWSER, consumer_key=CONSUMER_KEY, prompt=FakePrompt(), confirm=_yes
    )
    presenter.book.connected(outcome)
    assert presenter.disconnect(leaf.id) == 1
    presenter.book.disconnected(leaf.id)
    assert port.pkce.revoked
    assert port.secrets.values == {}
    state = presenter.book.leaf(leaf.id)
    assert state.state is ConnectionState.DISCONNECTED
    assert "(browser, sign-in removed)" in presenter.book.profile_text(leaf.id)


# Words


def test_org_ids_match_in_either_form() -> None:
    assert same_org(ORG_15, ORG_ID)
    assert same_org(f" {ORG_ID} ", ORG_ID)
    assert not same_org(OTHER_ORG_ID, ORG_ID)
    assert not same_org("not an org", ORG_ID)


def test_typing_the_org_back_says_what_is_wrong() -> None:
    """Dec 15: a slip used to be refused with no word; now each kind of slip has its own."""
    assert org_match("", ORG_ID) == (False, "")
    assert org_match(ORG_ID, ORG_ID) == (True, ORG_MATCHES)
    assert org_match(f" {ORG_15} ", ORG_ID) == (True, ORG_MATCHES)
    slip = ORG_ID[:15] + ("AAA" if ORG_ID[15:] != "AAA" else "BBB")
    assert org_match(slip, ORG_ID) == (False, ORG_CHECKSUM)
    assert org_match(ORG_ID.lower(), ORG_ID)[0] is False
    assert org_match("001000000000001", ORG_ID) == (False, ORG_SHAPE)
    assert org_match(OTHER_ORG_ID, ORG_ID) == (False, ORG_OTHER)


def test_the_bind_question_shows_type_edition_and_host_only() -> None:
    found = identity(verified_type=VerifiedType.SANDBOX)
    facts = dict(org_facts(found))
    assert facts["Type"] == "Sandbox"
    assert facts["Edition"] == found.organization_type
    assert "://" not in facts["Instance"]
    why = bind_explanation("Acme / Core / UAT")
    assert "Acme / Core / UAT isn't bound" in why
    assert USERNAME not in why


def test_confirm_and_rebind_words_carry_ids_only() -> None:
    found = identity(verified_type=VerifiedType.SANDBOX)
    text = confirm_text(found, "Acme / Core / UAT")
    assert ORG_ID in text
    assert USERNAME not in text
    assert found.instance_url not in text
    assert "Type the org ID" in text
    assert "stay blocked" in rebind_text("Acme / Core / UAT", OTHER_ORG_ID)


def test_declared_line_names_the_login_host(port: FilePort) -> None:
    assert declared_line(port.leaf()) == "Declared type: Sandbox. Login host: test.salesforce.com"
    prod = port.leaf("PROD", ExpectedType.PRODUCTION)
    assert declared_line(prod) == "Declared type: Production. Login host: login.salesforce.com"


# The Environment Manager with a book (ENV-04, ENV-07, ENV-08)


@pytest.fixture
def environments(port: FilePort, presenter: ConnectPresenter) -> Iterator[EnvironmentPresenter]:
    store = SqliteRegistry.open(port.path)
    try:
        yield EnvironmentPresenter(RegistryService(store), presenter.book)
    finally:
        store.close()


def test_online_actions_wait_for_a_sign_in(
    port: FilePort, presenter: ConnectPresenter, environments: EnvironmentPresenter
) -> None:
    leaf = port.leaf()
    states = {a.key: a for a in environments.actions(NodeKind.ENVIRONMENT, leaf.id)}
    assert states["connect"].enabled is True
    assert states["test"].enabled is False
    assert states["disconnect"].enabled is False
    _connect_sf(presenter, leaf.id)
    states = {a.key: a for a in environments.actions(NodeKind.ENVIRONMENT, leaf.id)}
    for key in ("connect", "test", "disconnect", "view_org", "query_editor"):
        assert states[key].enabled is True, key
    assert states["refresh"].enabled is False
    assert states["scoped_workspace"].enabled is False


def test_details_show_the_verified_org_and_last_checks(
    port: FilePort, presenter: ConnectPresenter, environments: EnvironmentPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    presenter.book.tested(presenter.test(leaf.id))
    details = environments.details(NodeKind.ENVIRONMENT, leaf.id)
    rows = dict(details.rows)
    assert rows["Verified type"] == "Sandbox"
    assert rows["Org ID"] == ORG_ID
    assert rows["State"] == "✓ Verified"
    assert rows["API version"] == "66.0 (pinned)"
    assert [c[0] for c in details.checks] == ["Org ID", "Org type", "User", "API version"]
    assert details.checks[0][3] == "✓ Match"
    assert details.can_add_profile is True
    assert details.message == "Connected: every check matches."


def test_details_show_the_active_profile_and_a_verified_chip(
    port: FilePort, presenter: ConnectPresenter, environments: EnvironmentPresenter
) -> None:
    """INT-058: the concept's Active sign-in profile card and Verified chip."""
    leaf = port.leaf()
    assert environments.details(NodeKind.ENVIRONMENT, leaf.id).profile is None
    _connect_sf(presenter, leaf.id)
    details = environments.details(NodeKind.ENVIRONMENT, leaf.id)
    assert Chip("Verified", "success") in details.chips
    assert Chip("Not verified", "neutral") not in details.chips
    profile = port.profiles(leaf.id)[0]
    assert details.profile == ProfileCard(
        profile.display_name, "Salesforce CLI", "Verified", "success"
    )
    presenter.book.disconnected(leaf.id)
    card = environments.details(NodeKind.ENVIRONMENT, leaf.id).profile
    assert card is not None
    assert (card.state, card.tone) == ("Disconnected", "neutral")


def test_choosing_a_node_never_changes_source_or_target(
    port: FilePort, presenter: ConnectPresenter, environments: EnvironmentPresenter
) -> None:
    uat = port.leaf()
    prod = port.leaf("PROD", ExpectedType.PRODUCTION)
    environments.set_source(prod.id)
    environments.set_target(uat.id)
    before = (environments.source, environments.target)
    for node in (uat.id, prod.id):
        environments.details(NodeKind.ENVIRONMENT, node)
        environments.actions(NodeKind.ENVIRONMENT, node)
    assert (environments.source, environments.target) == before
    _connect_sf(presenter, uat.id)
    assert f"org {ORG_ID} ✓ Verified" in environments.target_text()


# INT-108: the main button says what it does (Venkat, Dec 17: "it just says test connection
# the button label. It doesn't mean that will be the actual connection which is what it is.")


def _main(environments: EnvironmentPresenter, leaf_id: str) -> tuple[str | None, str, str]:
    details = environments.details(NodeKind.ENVIRONMENT, leaf_id)
    labels = {b.key: b.label for b in details.buttons}
    assert "Test connection" not in labels.values()
    return details.main, labels.get(details.main or "", ""), details.main_hint


def test_before_any_sign_in_the_main_button_opens_the_sign_in(
    port: FilePort, environments: EnvironmentPresenter
) -> None:
    leaf = port.leaf()
    assert _main(environments, leaf.id) == ("connect", "Connect…", CONNECT_HINT)


def test_a_saved_sign_in_not_checked_this_session_reads_connect(
    port: FilePort, presenter: ConnectPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    store = SqliteRegistry.open(port.path)
    try:
        after_restart = EnvironmentPresenter(RegistryService(store), ConnectionBook(port))
        assert _main(after_restart, leaf.id) == ("test", "Connect", SAVED_HINT)
        labels = {a.key: a.label for a in after_restart.actions(NodeKind.ENVIRONMENT, leaf.id)}
        assert labels["connect"] == "New sign-in…"
    finally:
        store.close()


def test_once_verified_this_session_it_reads_reconnect(
    port: FilePort, presenter: ConnectPresenter, environments: EnvironmentPresenter
) -> None:
    leaf = port.leaf()
    _connect_sf(presenter, leaf.id)
    assert _main(environments, leaf.id) == ("test", "Reconnect", RECONNECT_HINT)
    presenter.book.tested(presenter.test(leaf.id))
    assert presenter.book.leaf(leaf.id).message == "Connected: every check matches."


def test_each_line_says_what_pressing_does_in_one_short_line() -> None:
    for hint in (CONNECT_HINT, SAVED_HINT, RECONNECT_HINT):
        assert hint.endswith(".")
        assert len(hint) < 80
    assert "sign-in" in CONNECT_HINT
    assert "saved sign-in" in SAVED_HINT
    assert "again" in RECONNECT_HINT
