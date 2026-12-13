"""INT-005: the core contracts are frozen, strict, hashed and follow the §11.2 state table."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from dataloaderpp.core.errors import ApprovalMismatchError, InvalidTransitionError
from dataloaderpp.core.models import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    Approval,
    ApprovalMethod,
    Artifact,
    Classification,
    Dataset,
    ExecutionPlan,
    Job,
    JobState,
    Operation,
    new_id,
    require_approval,
)

NOW = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
SHA = "a" * 64


def _plan(**changes: Any) -> ExecutionPlan:
    fields: dict[str, Any] = {
        "id": new_id("plan"),
        "artifact_id": new_id("art"),
        "artifact_sha256": SHA,
        "mapping_sha256": "b" * 64,
        "target_org_id": "00D5g00000ABCDE",
        "target_environment_id": new_id("env"),
        "target_binding_id": new_id("bind"),
        "target_profile_id": new_id("prof"),
        "operation": Operation.INSERT,
        "api_version": "66.0",
        "settings": {"assignment_rules": "off", "time_zone": "UTC"},
        "policy_version": None,
        "created_at": NOW,
    }
    fields.update(changes)
    return ExecutionPlan(**fields)


def _job(state: JobState = JobState.DRAFT) -> Job:
    return Job(id=new_id("job"), plan_id=new_id("plan"), state=state, updated_at=NOW)


def test_new_id_has_prefix_and_is_unique() -> None:
    first, second = new_id("art"), new_id("art")
    assert first.startswith("art_")
    assert len(first) == len("art_") + 32
    assert first != second


@pytest.mark.parametrize("prefix", ["", "A", "toolongprefix", "a-b"])
def test_new_id_refuses_bad_prefix(prefix: str) -> None:
    with pytest.raises(ValueError, match="prefix"):
        new_id(prefix)


def test_classification_labels_match_spec() -> None:
    assert [c.value for c in Classification] == [
        "RAW_RESTRICTED",
        "DERIVED_RESTRICTED",
        "MASKED_UNVERIFIED",
        "MASKED_APPROVED",
    ]


def test_dataset_and_artifact_are_frozen() -> None:
    dataset = Dataset(id=new_id("ds"), workspace_id=new_id("ws"), name="Accounts", created_at=NOW)
    artifact = Artifact(
        id=new_id("art"),
        dataset_id=dataset.id,
        classification=Classification.RAW_RESTRICTED,
        sha256=SHA,
        schema_hash="b" * 64,
        row_count=3,
        created_at=NOW,
    )
    assert artifact.parent_id is None
    with pytest.raises(ValidationError):
        dataset.name = "Other"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        artifact.row_count = 4  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sha256", "not-a-hash"),
        ("sha256", "A" * 64),
        ("row_count", -1),
        ("id", "art_short"),
        ("created_at", datetime(2026, 12, 13, 14, 0)),  # noqa: DTZ001 - naive on purpose
        ("unknown_field", "x"),
    ],
)
def test_artifact_refuses_bad_values(field: str, value: object) -> None:
    fields: dict[str, Any] = {
        "id": new_id("art"),
        "dataset_id": new_id("ds"),
        "classification": Classification.RAW_RESTRICTED,
        "sha256": SHA,
        "schema_hash": "b" * 64,
        "row_count": 3,
        "created_at": NOW,
    }
    fields[field] = value
    with pytest.raises(ValidationError):
        Artifact(**fields)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("target_org_id", "001000000000001"),
        ("target_org_id", "00D5g00000ABC"),
        ("api_version", "66"),
        ("api_version", "v66.0"),
        ("operation", "merge"),
    ],
)
def test_plan_refuses_bad_values(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        _plan(**{field: value})


def test_plan_accepts_18_character_org_id() -> None:
    assert _plan(target_org_id="00D5g00000ABCDEFGH").target_org_id == "00D5g00000ABCDEFGH"


def test_plan_settings_are_sorted_and_read_only() -> None:
    plan = _plan(settings={"z": "1", "a": "2"})
    assert plan.settings == (("a", "2"), ("z", "1"))
    assert plan.setting("z") == "1"
    assert plan.setting("missing") is None


def test_plan_hash_ignores_id_time_and_settings_order() -> None:
    base = _plan()
    same = base.model_copy(update={"id": new_id("plan"), "created_at": datetime.now(UTC)})
    reordered = _plan(
        **{
            **base.model_dump(exclude={"settings", "plan_hash"}),
            "settings": {"time_zone": "UTC", "assignment_rules": "off"},
        }
    )
    assert len(base.plan_hash) == 64
    assert base.plan_hash == same.plan_hash == reordered.plan_hash


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("artifact_sha256", "c" * 64),
        ("target_org_id", "00D5g00000ZZZZZ"),
        ("operation", Operation.UPSERT),
        ("api_version", "65.0"),
        ("settings", {"assignment_rules": "on", "time_zone": "UTC"}),
        ("policy_version", "privacy-3"),
    ],
)
def test_plan_hash_changes_with_any_bound_field(field: str, value: object) -> None:
    base = _plan()
    changed = _plan(**{**base.model_dump(exclude={"plan_hash"}), field: value})
    assert changed.plan_hash != base.plan_hash


def test_state_table_matches_spec() -> None:
    s = JobState
    assert {
        s.DRAFT: {s.PREFLIGHTED},
        s.PREFLIGHTED: {s.APPROVED},
        s.APPROVED: {s.SUBMITTING},
        s.SUBMITTING: {s.RUNNING, s.UNKNOWN},
        s.RUNNING: {s.COLLECTING, s.CANCEL_REQUESTED},
        s.CANCEL_REQUESTED: {s.COLLECTING, s.UNKNOWN},
        s.UNKNOWN: {s.COLLECTING},
        s.COLLECTING: {s.SUCCEEDED, s.PARTIAL, s.FAILED, s.UNKNOWN},
        s.PARTIAL: {s.DRAFT},
        s.FAILED: {s.DRAFT},
        s.SUCCEEDED: set(),
    } == ALLOWED_TRANSITIONS
    assert {s.SUCCEEDED} == TERMINAL_STATES


@pytest.mark.parametrize(
    ("start", "end"),
    [(start, end) for start, ends in ALLOWED_TRANSITIONS.items() for end in ends],
)
def test_every_allowed_transition_works(start: JobState, end: JobState) -> None:
    later = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
    moved = _job(start).transition(end, now=later)
    assert moved.state is end
    assert moved.updated_at == later


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (start, end)
        for start in JobState
        for end in JobState
        if end not in ALLOWED_TRANSITIONS[start]
    ],
)
def test_every_other_transition_is_refused(start: JobState, end: JobState) -> None:
    job = _job(start)
    with pytest.raises(InvalidTransitionError) as caught:
        job.transition(end, now=NOW)
    assert caught.value.code == "job_transition_invalid"
    assert start.value in str(caught.value)
    assert job.state is start


def test_job_counts_must_not_be_negative() -> None:
    with pytest.raises(ValidationError):
        Job(
            id=new_id("job"),
            plan_id=new_id("plan"),
            state=JobState.DRAFT,
            updated_at=NOW,
            failed=-1,
        )


def test_job_carries_counts_only() -> None:
    assert set(Job.model_fields) == {
        "id",
        "plan_id",
        "state",
        "remote_job_id",
        "submitted",
        "succeeded",
        "failed",
        "unprocessed",
        "updated_at",
    }


def _approval(plan: ExecutionPlan, **changes: Any) -> Approval:
    fields: dict[str, Any] = {
        "id": new_id("apr"),
        "plan_id": plan.id,
        "plan_hash": plan.plan_hash,
        "approved_by": "local-user",
        "method": ApprovalMethod.TERMINAL,
        "approved_at": NOW,
    }
    fields.update(changes)
    return Approval(**fields)


def test_approval_covers_its_own_plan() -> None:
    plan = _plan()
    approval = _approval(plan)
    assert approval.covers(plan)
    require_approval(plan, approval)


def test_approval_does_not_cover_a_changed_plan() -> None:
    plan = _plan()
    approval = _approval(plan)
    changed = plan.model_copy(update={"api_version": "65.0"})
    assert not approval.covers(changed)
    with pytest.raises(ApprovalMismatchError) as caught:
        require_approval(changed, approval)
    assert caught.value.code == "approval_mismatch"


def test_approval_does_not_cover_another_plan_with_the_same_hash() -> None:
    plan = _plan()
    approval = _approval(plan, plan_id=new_id("plan"))
    assert not approval.covers(plan)


def test_missing_approval_is_refused() -> None:
    with pytest.raises(ApprovalMismatchError):
        require_approval(_plan(), None)


def test_approval_methods_are_ui_and_terminal_only() -> None:
    assert {m.value for m in ApprovalMethod} == {"ui", "terminal"}
