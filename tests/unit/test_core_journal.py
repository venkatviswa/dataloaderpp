"""INT-036: the job journal's contracts, its fold to the current job, the outcome rules,
recovery actions and the absence of any path back to a submission (§11.2, §11.4, T-09)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from dataloaderpp.core.errors import ContractError, InvalidTransitionError, parse_contract
from dataloaderpp.core.journal import (
    JOB_END_STATES,
    JobApi,
    JobEvent,
    JobHeader,
    JobReason,
    JobRecord,
    JobResult,
    JobStore,
    RecoveryAction,
    ResultKind,
    may_submit,
    outcome,
    recovery_action,
)
from dataloaderpp.core.models import JobState, new_id

S = JobState
T0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
JOB = new_id("job")


def header(**changes: Any) -> JobHeader:
    fields: dict[str, Any] = {
        "id": JOB,
        "plan_id": new_id("plan"),
        "plan_hash": "a" * 64,
        "approval_id": new_id("apr"),
        "api": JobApi.BULK_INGEST,
        "expected": 5,
        "created_at": T0,
    }
    fields.update(changes)
    return parse_contract(JobHeader, fields)


def first() -> JobEvent:
    return JobEvent(job_id=JOB, seq=1, state=S.APPROVED, reason=JobReason.APPROVED, at=T0)


def record(*moves: tuple[JobState, JobReason], **event: Any) -> JobRecord:
    current = JobRecord(header=header(), events=(first(),))
    for step, (state, reason) in enumerate(moves, start=1):
        extra = event if step == len(moves) else {}
        current = current.with_event(
            current.next_event(state, reason, at=T0 + timedelta(seconds=step), **extra)
        )
    return current


SUBMITTED = (S.SUBMITTING, JobReason.SUBMIT_STARTED)
RUNNING = (S.RUNNING, JobReason.REMOTE_HANDLE_SAVED)


def test_header_and_event_hold_ids_counts_and_times_only() -> None:
    fields = set(JobHeader.model_fields) | set(JobEvent.model_fields) | set(JobResult.model_fields)
    assert fields == {
        "id", "plan_id", "plan_hash", "approval_id", "api", "expected", "created_at",
        "job_id", "seq", "state", "reason", "remote_job_id", "submitted", "succeeded",
        "failed", "unprocessed", "at", "kind", "artifact_id", "rows",
        "parent_id", "part", "parts",
    }  # fmt: skip


def test_header_refuses_a_bad_hash_and_negative_count() -> None:
    with pytest.raises(ContractError):
        header(plan_hash="nothex")
    with pytest.raises(ContractError):
        header(expected=-1)


@pytest.mark.parametrize("remote", ["", "a" * 65, "750 x", "750/../x", "abc\n"])
def test_remote_job_id_is_pattern_checked(remote: str) -> None:
    with pytest.raises(ValueError, match="JobEvent"):
        JobEvent(
            job_id=JOB,
            seq=2,
            state=S.RUNNING,
            reason=JobReason.REMOTE_HANDLE_SAVED,
            remote_job_id=remote,
            at=T0,
        )


def test_new_record_is_an_approved_job_that_may_submit() -> None:
    current = record()
    assert current.job.state is S.APPROVED
    assert current.job.plan_id == current.header.plan_id
    assert current.job.updated_at == T0
    assert may_submit(current)


def test_record_must_start_approved_with_seq_one() -> None:
    late = JobEvent(job_id=JOB, seq=2, state=S.APPROVED, reason=JobReason.APPROVED, at=T0)
    with pytest.raises(ValueError, match="JobRecord"):
        JobRecord(header=header(), events=(late,))
    running = JobEvent(
        job_id=JOB, seq=1, state=S.RUNNING, reason=JobReason.REMOTE_HANDLE_SAVED, at=T0
    )
    with pytest.raises(ValueError, match="JobRecord"):
        JobRecord(header=header(), events=(running,))
    with pytest.raises(ValueError, match="JobRecord"):
        JobRecord(header=header(), events=())


def test_record_refuses_a_gap_another_job_or_an_illegal_move() -> None:
    good = record()
    gap = JobEvent(job_id=JOB, seq=3, state=S.SUBMITTING, reason=JobReason.SUBMIT_STARTED, at=T0)
    with pytest.raises(ValueError, match="JobRecord"):
        good.with_event(gap)
    other = JobEvent(
        job_id=new_id("job"), seq=2, state=S.SUBMITTING, reason=JobReason.SUBMIT_STARTED, at=T0
    )
    with pytest.raises(ValueError, match="JobRecord"):
        good.with_event(other)
    jump = JobEvent(job_id=JOB, seq=2, state=S.RUNNING, reason=JobReason.SUBMIT_STARTED, at=T0)
    with pytest.raises(ValueError, match="JobRecord"):
        good.with_event(jump)


def test_fold_carries_remote_id_and_counts_forward() -> None:
    current = record(
        SUBMITTED, (S.RUNNING, JobReason.REMOTE_HANDLE_SAVED), remote_job_id="7505g0000ABCDEF"
    )
    current = current.with_event(
        current.next_event(S.COLLECTING, JobReason.REMOTE_FINISHED, at=T0 + timedelta(minutes=1))
    )
    assert current.job.state is S.COLLECTING
    assert current.job.remote_job_id == "7505g0000ABCDEF"
    assert current.last.seq == 4


def test_submitting_event_records_the_expected_count() -> None:
    current = record(SUBMITTED, submitted=5)
    assert current.job.submitted == 5
    assert not may_submit(current)


def test_illegal_move_raises_the_transition_error() -> None:
    with pytest.raises(InvalidTransitionError):
        record().next_event(S.RUNNING, JobReason.REMOTE_HANDLE_SAVED, at=T0)


@pytest.mark.parametrize("end", sorted(JOB_END_STATES))
def test_end_states_have_no_next_step_in_the_journal(end: JobState) -> None:
    assert end in {S.SUCCEEDED, S.PARTIAL, S.FAILED}
    current = record(
        SUBMITTED,
        RUNNING,
        (S.COLLECTING, JobReason.REMOTE_FINISHED),
        (end, JobReason.COUNTS_RECORDED),
    )
    for target in JobState:
        with pytest.raises(InvalidTransitionError):
            current.next_event(target, JobReason.APPROVED, at=T0)


@pytest.mark.parametrize(
    ("counts", "state"),
    [
        ((5, 0, 0), S.SUCCEEDED),
        ((3, 2, 0), S.PARTIAL),
        ((1, 0, 4), S.PARTIAL),
        ((0, 5, 0), S.FAILED),
        ((0, 2, 3), S.FAILED),
        ((4, 0, 0), S.UNKNOWN),
        ((5, 1, 0), S.UNKNOWN),
        ((0, 0, 0), S.UNKNOWN),
    ],
)
def test_outcome_rules(counts: tuple[int, int, int], state: JobState) -> None:
    assert outcome(5, *counts) is state


def test_outcome_of_an_empty_job_is_success_only_with_nothing_expected() -> None:
    assert outcome(0, 0, 0, 0) is S.SUCCEEDED


def test_outcome_refuses_negative_counts() -> None:
    with pytest.raises(ValueError, match="count"):
        outcome(5, -1, 6, 0)


@pytest.mark.parametrize(
    ("state", "action"),
    [
        (S.APPROVED, RecoveryAction.NONE),
        (S.SUBMITTING, RecoveryAction.RECONCILE),
        (S.RUNNING, RecoveryAction.RESUME_MONITORING),
        (S.CANCEL_REQUESTED, RecoveryAction.RESUME_MONITORING),
        (S.COLLECTING, RecoveryAction.RESUME_MONITORING),
        (S.UNKNOWN, RecoveryAction.RECONCILE),
        (S.SUCCEEDED, RecoveryAction.NONE),
        (S.PARTIAL, RecoveryAction.NONE),
        (S.FAILED, RecoveryAction.NONE),
    ],
)
def test_recovery_action(state: JobState, action: RecoveryAction) -> None:
    assert recovery_action(state) is action


def _reachable_after_submit() -> set[JobState]:
    """Every state the journal can reach once Submitting was written, by its own moves."""
    seen: set[JobState] = set()
    frontier = [S.SUBMITTING]
    while frontier:
        state = frontier.pop()
        if state in seen:
            continue
        seen.add(state)
        frontier.extend(JournalProbe.moves(state))
    return seen


class JournalProbe:
    """Asks the journal which moves it accepts from a state, by trying every target."""

    @staticmethod
    def moves(state: JobState) -> list[JobState]:
        path = {
            S.SUBMITTING: [SUBMITTED],
            S.RUNNING: [SUBMITTED, RUNNING],
            S.UNKNOWN: [SUBMITTED, (S.UNKNOWN, JobReason.RESPONSE_LOST)],
            S.CANCEL_REQUESTED: [
                SUBMITTED,
                RUNNING,
                (S.CANCEL_REQUESTED, JobReason.CANCEL_REQUESTED),
            ],
            S.COLLECTING: [SUBMITTED, RUNNING, (S.COLLECTING, JobReason.REMOTE_FINISHED)],
        }.get(state)
        if path is None:
            return []
        current = record(*path)
        accepted = []
        for target in JobState:
            try:
                current.next_event(target, JobReason.COUNTS_RECORDED, at=T0)
            except InvalidTransitionError:
                continue
            accepted.append(target)
        return accepted


def test_no_journal_path_leads_back_to_a_submission() -> None:
    reachable = _reachable_after_submit()
    assert S.UNKNOWN in reachable
    assert S.COLLECTING in reachable
    for state in reachable - {S.SUBMITTING}:
        assert S.SUBMITTING not in JournalProbe.moves(state)
        assert S.APPROVED not in JournalProbe.moves(state)
        assert S.DRAFT not in JournalProbe.moves(state)


def test_journal_never_moves_to_draft_or_preflighted() -> None:
    for target in (S.DRAFT, S.PREFLIGHTED):
        with pytest.raises(InvalidTransitionError):
            record().next_event(target, JobReason.APPROVED, at=T0)


def test_result_contract() -> None:
    result = JobResult(job_id=JOB, kind=ResultKind.FAILURE, artifact_id=new_id("art"), rows=2)
    assert result.kind.value == "failure"
    with pytest.raises(ValueError, match="JobResult"):
        JobResult(job_id=JOB, kind=ResultKind.SUCCESS, artifact_id="x", rows=1)


def test_store_port_shape() -> None:
    assert {"create_job", "append_event", "record_result", "get_job", "list_jobs"} <= set(
        dir(JobStore)
    )


def test_record_refuses_another_jobs_result() -> None:
    other = JobResult(
        job_id=new_id("job"), kind=ResultKind.SUCCESS, artifact_id=new_id("art"), rows=0
    )
    with pytest.raises(ValueError, match="JobRecord"):
        JobRecord(header=header(), events=(first(),), results=(other,))


# INT-119: parts of a load too big for one Bulk job


@pytest.mark.parametrize(
    "changes",
    [
        {"part": 1, "parts": 2},
        {"parent_id": new_id("job"), "part": 0, "parts": 2},
        {"parent_id": new_id("job"), "part": 3, "parts": 2},
        {"parent_id": JOB, "part": 1, "parts": 2},
    ],
)
def test_a_part_names_its_parent_and_a_number_within_its_parts(changes: dict[str, Any]) -> None:
    with pytest.raises(ContractError):
        header(**changes)


def test_a_part_header_is_a_part_and_any_other_job_is_not() -> None:
    assert not header().is_part
    assert header(parent_id=new_id("job"), part=2, parts=2).is_part
