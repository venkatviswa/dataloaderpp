"""INT-033: the plan request, freezing it into a plan, and the typed confirmation (CLI-05,
CLI-06, XREF-05, CON-04)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from dataloaderpp.core.errors import ContractError, DataLoaderError, parse_contract
from dataloaderpp.core.models import ExecutionPlan, Operation, new_id
from dataloaderpp.core.plans import (
    CONFIRMATION_CHARS,
    ConfirmationMismatchError,
    EnvironmentReadOnlyError,
    PlanChangedError,
    PlanIntegrityError,
    PlanNotATableError,
    PlanNotFoundError,
    PlanRequest,
    PlanTargetMismatchError,
    confirmation_matches,
    confirmation_phrase,
    freeze,
    needs_production_acknowledgement,
)
from dataloaderpp.core.registry import (
    AccessPolicy,
    Environment,
    ExpectedType,
    new_environment_id,
    new_family_id,
)

NOW = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
ART_SHA = "a" * 64
MAP_SHA = "b" * 64
ENV_ID = new_environment_id()


def _request(**changes: Any) -> PlanRequest:
    fields: dict[str, Any] = {
        "artifact_id": new_id("art"),
        "mapping_sha256": MAP_SHA,
        "target_environment_id": ENV_ID,
        "target_org_id": "00D5g00000ABCDE",
        "target_binding_id": new_id("bind"),
        "target_profile_id": new_id("prof"),
        "operation": Operation.INSERT,
        "api_version": "66.0",
        "settings": {"assignment_rules": "off", "time_zone": "UTC"},
        "translation_version": None,
        "policy_version": None,
    }
    fields.update(changes)
    return parse_contract(PlanRequest, fields)


def _freeze(request: PlanRequest, **changes: Any) -> ExecutionPlan:
    values: dict[str, Any] = {
        "plan_id": new_id("plan"),
        "artifact_sha256": ART_SHA,
        "created_at": NOW,
    }
    values.update(changes)
    return freeze(request, **values)


def _environment(expected_type: ExpectedType, alias: str = "Acme Prod") -> Environment:
    return Environment(
        id=ENV_ID,
        org_family_id=new_family_id(),
        alias=alias,
        expected_type=expected_type,
        access_policy=AccessPolicy.READ_WRITE,
        created_at=NOW,
    )


def test_request_refuses_unknown_fields() -> None:
    with pytest.raises(ContractError):
        _request(approved=True)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mapping_sha256", "not-a-hash"),
        ("translation_version", ""),
        ("translation_version", "has space"),
        ("translation_version", "x" * 65),
        ("translation_version", "-starts-with-dash"),
        ("operation", "merge"),
        ("target_environment_id", "env_short"),
    ],
)
def test_request_refuses_bad_values(field: str, value: str) -> None:
    with pytest.raises(ContractError):
        _request(**{field: value})


def test_request_has_no_artifact_checksum_field() -> None:
    """The artifact checksum comes from the workspace, never from the caller."""
    assert "artifact_sha256" not in PlanRequest.model_fields
    with pytest.raises(ContractError):
        _request(artifact_sha256=ART_SHA)


def test_freeze_copies_every_field() -> None:
    request = _request(translation_version="xref-3", policy_version="p1")
    plan = _freeze(request)
    assert plan.artifact_id == request.artifact_id
    assert plan.artifact_sha256 == ART_SHA
    assert plan.mapping_sha256 == MAP_SHA
    assert plan.translation_version == "xref-3"
    assert plan.policy_version == "p1"
    assert plan.target_binding_id == request.target_binding_id
    assert plan.target_profile_id == request.target_profile_id
    assert plan.target_environment_id == ENV_ID
    assert plan.settings == (("assignment_rules", "off"), ("time_zone", "UTC"))
    assert plan.created_at == NOW


def test_same_request_same_hash_whatever_the_id_time_or_settings_order() -> None:
    request = _request()
    reordered = _request(
        **{
            **request.model_dump(exclude={"settings"}),
            "settings": {"time_zone": "UTC", "assignment_rules": "off"},
        }
    )
    one = _freeze(request)
    two = _freeze(reordered, plan_id=new_id("plan"), created_at=datetime.now(UTC))
    assert one.plan_hash == two.plan_hash


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("artifact_id", new_id("art")),
        ("mapping_sha256", "c" * 64),
        ("settings", {"assignment_rules": "on", "time_zone": "UTC"}),
        ("settings", {"assignment_rules": "off"}),
        ("translation_version", "xref-1"),
        ("target_binding_id", new_id("bind")),
        ("target_profile_id", new_id("prof")),
        ("target_environment_id", new_environment_id()),
        ("target_org_id", "00D5g00000ZZZZZ"),
        ("operation", Operation.UPDATE),
        ("api_version", "65.0"),
        ("policy_version", "p2"),
    ],
)
def test_any_bound_field_changes_the_hash(field: str, value: object) -> None:
    request = _request()
    base = _freeze(request)
    changed = _freeze(_request(**{**request.model_dump(), field: value}))
    assert changed.plan_hash != base.plan_hash


def test_artifact_checksum_changes_the_hash() -> None:
    request = _request()
    assert _freeze(request).plan_hash != _freeze(request, artifact_sha256="d" * 64).plan_hash


def test_translation_version_change_changes_the_hash() -> None:
    request = _request(translation_version="xref-1")
    other = _request(**{**request.model_dump(), "translation_version": "xref-2"})
    assert _freeze(request).plan_hash != _freeze(other).plan_hash


@pytest.mark.parametrize(
    "expected_type", [ExpectedType.SANDBOX, ExpectedType.DEVELOPER, ExpectedType.SCRATCH]
)
def test_phrase_is_the_hash_start_outside_production(expected_type: ExpectedType) -> None:
    plan = _freeze(_request())
    phrase = confirmation_phrase(plan, _environment(expected_type))
    assert phrase == plan.plan_hash[:CONFIRMATION_CHARS]
    assert CONFIRMATION_CHARS == 8


def test_phrase_in_production_is_the_short_code_alone() -> None:
    """INT-148: the tick box replaced typing the environment's name."""
    plan = _freeze(_request())
    phrase = confirmation_phrase(plan, _environment(ExpectedType.PRODUCTION, "Acme Prod"))
    assert phrase == plan.plan_hash[:8]


def test_only_production_needs_the_acknowledgement() -> None:
    assert needs_production_acknowledgement(_environment(ExpectedType.PRODUCTION, "Acme Prod"))
    assert not needs_production_acknowledgement(_environment(ExpectedType.SANDBOX))


def test_phrase_refuses_another_environment() -> None:
    plan = _freeze(_request())
    other = _environment(ExpectedType.SANDBOX).model_copy(update={"id": new_environment_id()})
    with pytest.raises(PlanTargetMismatchError):
        confirmation_phrase(plan, other)


def test_confirmation_matches_trims_and_ignores_hash_case() -> None:
    assert confirmation_matches("  abc123ef ", "abc123ef")
    assert confirmation_matches("ABC123EF", "abc123ef")
    assert confirmation_matches("Acme Prod ABC123EF", "Acme Prod abc123ef")


@pytest.mark.parametrize(
    "typed",
    ["", " ", "abc123e", "abc123eff", "acme prod abc123ef", "Acme  Prod abc123ef", "yes", "y"],
)
def test_confirmation_refuses_anything_else(typed: str) -> None:
    assert not confirmation_matches(typed, "Acme Prod abc123ef")
    assert not confirmation_matches(typed, "abc123ef")


def test_confirmation_alias_case_matters() -> None:
    assert not confirmation_matches("acme prod abc123ef", "Acme Prod abc123ef")


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (EnvironmentReadOnlyError(), "environment_read_only"),
        (PlanNotFoundError(), "plan_not_found"),
        (PlanTargetMismatchError(), "plan_target_mismatch"),
        (ConfirmationMismatchError(), "confirmation_mismatch"),
        (PlanChangedError(), "plan_changed"),
        (PlanNotATableError(), "plan_not_a_table"),
        (PlanIntegrityError(), "plan_integrity"),
    ],
)
def test_error_codes(error: DataLoaderError, code: str) -> None:
    assert error.code == code
    assert str(error)
