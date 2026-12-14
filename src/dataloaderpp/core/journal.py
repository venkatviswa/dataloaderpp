"""The job journal (INT-036, §11.2, §11.4, T-09).

A job is opened from an approved plan and moves through the §11.2 diagram one event at a
time. Each event is written before the next action, so after a forced stop the journal
says exactly how far a job got. The current job is the fold of its events.

Nothing here ever leads back to a submission: ``Submitting`` is reachable only from the
job's first event, ``Approved``, and Succeeded, Partial and Failed are end states for the
journal (a retry is a new plan with its own approval, INT-040). Events hold IDs, states,
reasons, counts and times only, never a record value (ENC-06).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Final, Protocol, Self

from pydantic import AwareDatetime, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError, InvalidTransitionError
from dataloaderpp.core.models import (
    ALLOWED_TRANSITIONS,
    Count,
    EntityId,
    Job,
    JobState,
    Sha256,
    _Contract,
)

#: A remote handle: a Bulk job ID or a REST request reference. Pattern-checked because it
#: may later go into a request path.
RemoteJobId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]

#: States the journal never leaves. Partial and Failed lead to Draft in §11.2 only through
#: a new retry plan, never by moving this job.
JOB_END_STATES: Final[frozenset[JobState]] = frozenset(
    {JobState.SUCCEEDED, JobState.PARTIAL, JobState.FAILED}
)


class JobApi(StrEnum):
    """Which adapter runs the job."""

    REST_COLLECTIONS = "rest_collections"
    BULK_INGEST = "bulk_ingest"


class JobReason(StrEnum):
    """Why an event happened."""

    APPROVED = "approved"
    SUBMIT_STARTED = "submit_started"
    REMOTE_HANDLE_SAVED = "remote_handle_saved"
    RESPONSE_LOST = "response_lost"
    #: Salesforce refused the submission before giving a handle (INT-038).
    SUBMIT_REFUSED = "submit_refused"
    INTERRUPTED = "interrupted"
    CANCEL_REQUESTED = "cancel_requested"
    CANCEL_UNCERTAIN = "cancel_uncertain"
    REMOTE_FINISHED = "remote_finished"
    RECONCILE_STARTED = "reconcile_started"
    COUNTS_RECORDED = "counts_recorded"


class ResultKind(StrEnum):
    """Which result file Salesforce returned."""

    SUCCESS = "success"
    FAILURE = "failure"
    UNPROCESSED = "unprocessed"


class RecoveryAction(StrEnum):
    """What the app does with a job after a restart."""

    NONE = "none"
    RESUME_MONITORING = "resume_monitoring"
    RECONCILE = "reconcile"


class JobHeader(_Contract):
    """What a job runs: its plan, the approval that cleared it and how many records the
    plan's artifact holds."""

    id: EntityId
    plan_id: EntityId
    plan_hash: Sha256
    approval_id: EntityId
    api: JobApi
    expected: Count
    created_at: AwareDatetime


class JobEvent(_Contract):
    """One step of a job. Counts and the remote handle carry forward from earlier events."""

    job_id: EntityId
    seq: Annotated[int, Field(ge=1)]
    state: JobState
    reason: JobReason
    remote_job_id: RemoteJobId | None = None
    submitted: Count = 0
    succeeded: Count = 0
    failed: Count = 0
    unprocessed: Count = 0
    at: AwareDatetime


class JobResult(_Contract):
    """A result file kept as a restricted workspace artifact."""

    job_id: EntityId
    kind: ResultKind
    artifact_id: EntityId
    rows: Count


def _allowed(current: JobState, to: JobState) -> bool:
    return current not in JOB_END_STATES and to in ALLOWED_TRANSITIONS[current]


class JobRecord(_Contract):
    """A job's header, its events in order and its result files."""

    header: JobHeader
    events: tuple[JobEvent, ...]
    results: tuple[JobResult, ...] = ()

    @model_validator(mode="after")
    def _check_events(self) -> Self:
        if not self.events:
            msg = "a job has at least one event"
            raise ValueError(msg)
        if self.events[0].state is not JobState.APPROVED:
            msg = "a job starts in Approved"
            raise ValueError(msg)
        for number, event in enumerate(self.events, start=1):
            if event.seq != number or event.job_id != self.header.id:
                msg = "events are numbered from 1 with no gap, all for this job"
                raise ValueError(msg)
        for before, after in zip(self.events, self.events[1:], strict=False):
            if not _allowed(before.state, after.state):
                msg = "an event moves the job in a way the journal does not allow"
                raise ValueError(msg)
        if any(result.job_id != self.header.id for result in self.results):
            msg = "results belong to this job"
            raise ValueError(msg)
        return self

    @property
    def last(self) -> JobEvent:
        return self.events[-1]

    @property
    def job(self) -> Job:
        """The current job: the fold of its events."""
        last = self.last
        return Job(
            id=self.header.id,
            plan_id=self.header.plan_id,
            state=last.state,
            remote_job_id=last.remote_job_id,
            submitted=last.submitted,
            succeeded=last.succeeded,
            failed=last.failed,
            unprocessed=last.unprocessed,
            updated_at=last.at,
        )

    def next_event(
        self,
        to: JobState,
        reason: JobReason,
        *,
        at: AwareDatetime,
        remote_job_id: str | None = None,
        submitted: int | None = None,
        succeeded: int | None = None,
        failed: int | None = None,
        unprocessed: int | None = None,
    ) -> JobEvent:
        """The event that moves this job to ``to``, or InvalidTransitionError."""
        last = self.last
        if not _allowed(last.state, to):
            raise InvalidTransitionError(last.state.value, to.value)

        def keep(value: int | None, old: int) -> int:
            return old if value is None else value

        return JobEvent(
            job_id=self.header.id,
            seq=last.seq + 1,
            state=to,
            reason=reason,
            remote_job_id=last.remote_job_id if remote_job_id is None else remote_job_id,
            submitted=keep(submitted, last.submitted),
            succeeded=keep(succeeded, last.succeeded),
            failed=keep(failed, last.failed),
            unprocessed=keep(unprocessed, last.unprocessed),
            at=at,
        )

    def with_event(self, event: JobEvent) -> JobRecord:
        """This record with ``event`` added, checked again."""
        return JobRecord.model_validate(
            {"header": self.header, "events": (*self.events, event), "results": self.results}
        )


def may_submit(record: JobRecord) -> bool:
    """True only for a job that has never left Approved."""
    return len(record.events) == 1 and record.last.state is JobState.APPROVED


def outcome(expected: int, succeeded: int, failed: int, unprocessed: int) -> JobState:
    """How a job ended, from its counts: Unknown whenever they do not add up."""
    if min(expected, succeeded, failed, unprocessed) < 0:
        msg = "A count cannot be negative."
        raise ValueError(msg)
    if succeeded + failed + unprocessed != expected:
        return JobState.UNKNOWN
    if succeeded == expected:
        return JobState.SUCCEEDED
    return JobState.PARTIAL if succeeded else JobState.FAILED


_RECOVERY: Final[dict[JobState, RecoveryAction]] = {
    JobState.SUBMITTING: RecoveryAction.RECONCILE,
    JobState.UNKNOWN: RecoveryAction.RECONCILE,
    JobState.RUNNING: RecoveryAction.RESUME_MONITORING,
    JobState.CANCEL_REQUESTED: RecoveryAction.RESUME_MONITORING,
    JobState.COLLECTING: RecoveryAction.RESUME_MONITORING,
}


def recovery_action(state: JobState) -> RecoveryAction:
    """What to do with a job found in ``state`` after a restart."""
    return _RECOVERY.get(state, RecoveryAction.NONE)


class JobStore(Protocol):
    """The journal in a workspace's state. Rows are never deleted or updated."""

    def create_job(self, folder: str, header: JobHeader, first: JobEvent) -> None: ...
    def append_event(self, folder: str, event: JobEvent) -> None: ...
    def record_result(self, folder: str, result: JobResult) -> None: ...
    def get_job(self, folder: str, job_id: str) -> JobRecord | None: ...
    def list_jobs(self, folder: str) -> list[JobRecord]: ...


# Errors. Messages hold no value, name or path.


class JobNotFoundError(DataLoaderError):
    code = "job_not_found"

    def __init__(self) -> None:
        super().__init__("No job with that ID in this workspace.")


class JobAlreadySubmittedError(DataLoaderError):
    code = "job_already_submitted"

    def __init__(self) -> None:
        super().__init__(
            "This job was already submitted once, so it is never sent again. Reconcile it, "
            "then make a retry plan for anything left."
        )


class JobConflictError(DataLoaderError):
    code = "job_conflict"

    def __init__(self) -> None:
        super().__init__(
            "Another process moved this job at the same time; nothing was written. Reload "
            "the job and check its state."
        )


class JobRecordInvalidError(DataLoaderError):
    code = "job_record_invalid"

    def __init__(self) -> None:
        super().__init__("A stored job record is no longer consistent; it cannot be used.")


class ResultNotCollectingError(DataLoaderError):
    code = "job_result_not_collecting"

    def __init__(self) -> None:
        super().__init__("Result files are kept only while a job is collecting its results.")


__all__ = [
    "JOB_END_STATES",
    "JobAlreadySubmittedError",
    "JobApi",
    "JobConflictError",
    "JobEvent",
    "JobHeader",
    "JobNotFoundError",
    "JobReason",
    "JobRecord",
    "JobRecordInvalidError",
    "JobResult",
    "JobStore",
    "RecoveryAction",
    "RemoteJobId",
    "ResultKind",
    "ResultNotCollectingError",
    "may_submit",
    "outcome",
    "recovery_action",
]
