"""INT-032: a verified session for reads (CON-04, AC-25 read)."""

import pytest

from dataloaderpp.application.environments import EnvironmentNotBoundError
from dataloaderpp.core.bindings import (
    OrgBindingMismatchError,
    OrgIdentity,
    OrgTypeMismatchError,
    ProfileUserMismatchError,
    VerifiedType,
)
from dataloaderpp.core.connections import SignInMethod
from tests.unit._signin_fakes import (
    ORG_ID,
    OTHER_ORG_ID,
    OTHER_USER_ID,
    USER_ID,
    FakeSession,
    identity,
)
from tests.unit.test_signin_service import Estate, estate  # noqa: F401 - the fixture


def _bound(estate: Estate) -> str:  # noqa: F811
    leaf = estate.leaf()
    return estate.service.login_sf_cli(leaf.id, "synthetic-dev", confirm=estate.confirm).profile_id


def test_connect_returns_the_verified_session(estate: Estate) -> None:  # noqa: F811
    profile_id = _bound(estate)
    connected = estate.service.connect(profile_id)
    assert isinstance(connected.session, FakeSession)
    assert connected.identity.org_id == ORG_ID
    assert connected.identity.user_id == USER_ID
    assert connected.binding.org_id == ORG_ID
    assert connected.outcome.verified_type is VerifiedType.SANDBOX
    assert connected.outcome.new_binding is False
    assert estate.opener.targets == ["synthetic-dev", "synthetic-dev"]
    assert len(estate.asked) == 1


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        (identity(org_id=OTHER_ORG_ID), OrgBindingMismatchError),
        (identity(user_id=OTHER_USER_ID), ProfileUserMismatchError),
        (identity(verified_type=VerifiedType.PRODUCTION), OrgTypeMismatchError),
    ],
    ids=["org", "user", "type"],
)
def test_a_changed_identity_blocks(
    estate: Estate,  # noqa: F811
    changed: OrgIdentity,
    error: type[Exception],
) -> None:
    profile_id = _bound(estate)
    estate.opener.found = changed
    with pytest.raises(error):
        estate.service.connect(profile_id)


def test_an_unbound_leaf_is_refused(estate: Estate) -> None:  # noqa: F811
    leaf = estate.leaf()
    profile = estate.connections.create_profile(
        leaf.id, "sf CLI", SignInMethod.SF_CLI, sf_target="synthetic-dev"
    )
    with pytest.raises(EnvironmentNotBoundError):
        estate.service.connect(profile.id)
    assert estate.store.latest_binding(leaf.id) is None
    assert estate.asked == []
