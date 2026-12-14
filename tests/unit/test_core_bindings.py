"""INT-021: org identity, binding rows and the verification rules (CON-04, CON-07, ENV-12)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from dataloaderpp.core.bindings import (
    AuthMethod,
    DuplicateOrgBindingError,
    EnvironmentBinding,
    OrgBindingMismatchError,
    OrgIdentity,
    OrgTypeMismatchError,
    ProfileUserMismatchError,
    VerifiedType,
    canonical_org_id,
    canonical_user_id,
    check_identity,
    new_binding_id,
    verified_type_of,
)
from dataloaderpp.core.registry import (
    AccessPolicy,
    Environment,
    ExpectedType,
    new_environment_id,
    new_family_id,
)
from tests.unit._signin_fakes import (
    INSTANCE_URL,
    ORG_15,
    ORG_ID,
    OTHER_ORG_ID,
    OTHER_USER_ID,
    USER_ID,
    identity,
)

NOW = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)


def _leaf(expected: ExpectedType = ExpectedType.SANDBOX) -> Environment:
    return Environment(
        id=new_environment_id(),
        org_family_id=new_family_id(),
        alias="UAT",
        expected_type=expected,
        access_policy=AccessPolicy.READ_WRITE,
        created_at=NOW,
    )


def _binding(leaf: Environment, org_id: str = ORG_ID) -> EnvironmentBinding:
    return EnvironmentBinding(
        id=new_binding_id(),
        environment_id=leaf.id,
        profile_id=f"profile_{1:032x}",
        version=1,
        org_id=org_id,
        verified_type=VerifiedType.SANDBOX,
        auth_method=AuthMethod.SF_CLI_DELEGATED,
        api_version="66.0",
        instance_url=INSTANCE_URL,
        verified_at=NOW,
    )


def test_fifteen_character_ids_get_their_checksum() -> None:
    assert canonical_org_id("00D000000000062") == "00D000000000062EAA"
    assert canonical_org_id(ORG_15) == ORG_ID
    assert len(ORG_ID) == 18
    assert canonical_org_id(ORG_ID) == ORG_ID
    assert canonical_user_id("005000000000001") == "005000000000001AAA"


@pytest.mark.parametrize(
    "bad",
    ["", "00D", "001000000000062", "00D00000000006!", "00D000000000062EAB", "00D000000000062EA"],
)
def test_bad_org_ids_are_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="org ID"):
        canonical_org_id(bad)


def test_user_id_must_be_a_user() -> None:
    with pytest.raises(ValueError, match="user ID"):
        canonical_user_id(ORG_ID)


@pytest.mark.parametrize(
    ("is_sandbox", "organization_type", "trial", "expected"),
    [
        (False, "Enterprise Edition", None, VerifiedType.PRODUCTION),
        (False, "Unlimited Edition", "2027-01-01T00:00:00.000+0000", VerifiedType.PRODUCTION),
        (False, "Developer Edition", None, VerifiedType.DEVELOPER),
        (True, "Enterprise Edition", None, VerifiedType.SANDBOX),
        (True, "Developer Edition", "2026-12-21T00:00:00.000+0000", VerifiedType.SCRATCH),
    ],
)
def test_verified_type_comes_from_the_org_fields(
    is_sandbox: bool, organization_type: str, trial: str | None, expected: VerifiedType
) -> None:
    found = verified_type_of(
        is_sandbox=is_sandbox, organization_type=organization_type, trial_expiration=trial
    )
    assert found is expected


def test_identity_keeps_canonical_ids_and_refuses_extras() -> None:
    found = OrgIdentity(
        org_id=ORG_15,
        user_id="005000000000001",
        verified_type=VerifiedType.SANDBOX,
        organization_type="Enterprise Edition",
        api_version="66.0",
        instance_url=INSTANCE_URL,
    )
    assert found.org_id == ORG_ID
    assert found.user_id == USER_ID
    with pytest.raises(ValidationError):
        OrgIdentity.model_validate(found.model_dump() | {"access_token": "x" * 30})
    with pytest.raises(ValidationError):
        OrgIdentity.model_validate(found.model_dump() | {"instance_url": "http://plain.example"})


def test_binding_rows_are_frozen() -> None:
    binding = _binding(_leaf())
    with pytest.raises(ValidationError):
        binding.version = 2  # type: ignore[misc]
    with pytest.raises(ValidationError):
        EnvironmentBinding.model_validate(binding.model_dump() | {"version": 0})


def test_matching_identity_passes() -> None:
    leaf = _leaf()
    check_identity(leaf, identity(), binding=None, profile_user_id=None, other_leaves=())
    check_identity(
        leaf, identity(), binding=_binding(leaf), profile_user_id=USER_ID, other_leaves=()
    )


@pytest.mark.parametrize(
    ("expected", "found"),
    [
        (ExpectedType.SANDBOX, VerifiedType.PRODUCTION),
        (ExpectedType.PRODUCTION, VerifiedType.SANDBOX),
        (ExpectedType.PRODUCTION, VerifiedType.DEVELOPER),
        (ExpectedType.SCRATCH, VerifiedType.SANDBOX),
    ],
)
def test_type_mismatch_blocks(expected: ExpectedType, found: VerifiedType) -> None:
    with pytest.raises(OrgTypeMismatchError) as caught:
        check_identity(
            _leaf(expected),
            identity(verified_type=found),
            binding=None,
            profile_user_id=None,
            other_leaves=(),
        )
    assert expected.value in caught.value.message
    assert found.value in caught.value.message


def test_changed_org_blocks_and_names_rebind() -> None:
    leaf = _leaf()
    with pytest.raises(OrgBindingMismatchError) as caught:
        check_identity(
            leaf,
            identity(org_id=OTHER_ORG_ID),
            binding=_binding(leaf),
            profile_user_id=None,
            other_leaves=(),
        )
    assert "rebind" in caught.value.message.lower()
    assert "nothing was changed" in caught.value.message.lower()


def test_changed_user_blocks() -> None:
    leaf = _leaf()
    with pytest.raises(ProfileUserMismatchError):
        check_identity(
            leaf,
            identity(user_id=OTHER_USER_ID),
            binding=_binding(leaf),
            profile_user_id=USER_ID,
            other_leaves=(),
        )


def test_org_bound_to_another_leaf_blocks_a_new_binding() -> None:
    other = new_environment_id()
    with pytest.raises(DuplicateOrgBindingError) as caught:
        check_identity(
            _leaf(), identity(), binding=None, profile_user_id=None, other_leaves=[other]
        )
    assert other in caught.value.message
