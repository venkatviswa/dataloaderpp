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

from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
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

#: The local handle of a plan's job whose rows go out as several Bulk jobs (INT-119): the
#: prefix and the number of parts, like ``parts-3``. Each part keeps its own Salesforce job.
PARTS_HANDLE_PREFIX: Final = "parts-"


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
    #: INT-119: a part of a plan too big for one Bulk job names the plan's job, its own
    #: number from 1 and how many parts there are. Any other job is part 0 of 0.
    parent_id: EntityId | None = None
    part: Count = 0
    parts: Count = 0

    @model_validator(mode="after")
    def _check_part(self) -> Self:
        if self.parent_id is None:
            if self.part or self.parts:
                msg = "only a part names a part number"
                raise ValueError(msg)
        elif not 1 <= self.part <= self.parts or self.parent_id == self.id:
            msg = "a part is numbered from 1 up to the number of parts, under another job"
            raise ValueError(msg)
        return self

    @property
    def is_part(self) -> bool:
        return self.parent_id is not None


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


#: A fixed word Salesforce uses for how a job ran, like ``V2Ingest`` or ``Parallel``.
_RunWord = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9]{0,39}$")]


class JobDiagnosis(_Contract):
    """What Salesforce said about how a Bulk job ran (INT-124): retries, processing times
    and fixed words, kept once per job. Salesforce's own message can quote a field value,
    so it is never held here: it is a restricted artifact, linked by ID (ENC-06). A field
    Salesforce left out stays blank, never zero."""

    job_id: EntityId
    retries: Count | None = None
    total_processing_ms: Count | None = None
    api_active_processing_ms: Count | None = None
    apex_processing_ms: Count | None = None
    job_type: _RunWord | None = None
    concurrency_mode: _RunWord | None = None
    message_artifact_id: EntityId | None = None
    at: AwareDatetime


def _allowed(current: JobState, to: JobState) -> bool:
    return current not in JOB_END_STATES and to in ALLOWED_TRANSITIONS[current]


class JobPayload(_Contract):
    """What a run is about to send, bound to the job right before its first request
    (INT-066, the final checks from the Dec 15 review): the artifact's hash read from its
    bytes, a hash of the target (object, operation, external ID field and API), the number
    of rows and a hash of their identities in order, and a hash of the exact serialized
    requests. Hashes, counts and a time only (ENC-06). A job binds one payload; a second
    send of the same job must build the same one."""

    job_id: EntityId
    artifact_sha256: Sha256
    target_sha256: Sha256
    rows: Count
    rows_sha256: Sha256
    requests_sha256: Sha256
    at: AwareDatetime

    def same_as(self, other: JobPayload) -> bool:
        """Whether ``other`` binds the same rows, target and requests (the time aside)."""
        keys = ("artifact_sha256", "target_sha256", "rows", "rows_sha256", "requests_sha256")
        return all(getattr(self, key) == getattr(other, key) for key in keys)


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


#: Why a job that never got a Salesforce job ID ended Unknown (INT-127): the app stopped
#: in Submitting, the create got no answer, or Salesforce refused the create.
_NEVER_UPLOADED: Final = frozenset(
    {JobReason.INTERRUPTED, JobReason.RESPONSE_LOST, JobReason.SUBMIT_REFUSED}
)


def never_uploaded(record: JobRecord) -> bool:
    """Whether the journal proves a Bulk ingest job never sent a row (INT-127).

    The Bulk run saves Salesforce's job ID (Running, ``remote_handle_saved``) in a
    committed write before its upload starts, so a Bulk job that has no saved ID and never
    reached Running never uploaded: at most Salesforce holds an empty Open job. It must be
    Unknown for one of the reasons above, or Collecting straight after such an Unknown (a
    marking that stopped halfway). A REST Collections job is never such a job, since its
    request may have reached Salesforce."""
    if record.header.api is not JobApi.BULK_INGEST or record.job.remote_job_id is not None:
        return False
    if any(event.state in _STARTED_AT_SALESFORCE for event in record.events):
        return False
    last = record.last
    if last.state is JobState.COLLECTING and last.reason is JobReason.RECONCILE_STARTED:
        last = record.events[-2]
    return last.state is JobState.UNKNOWN and last.reason in _NEVER_UPLOADED


_STARTED_AT_SALESFORCE: Final = frozenset({JobState.RUNNING, JobState.CANCEL_REQUESTED})


def marked_not_sent(record: JobRecord) -> bool:
    """Whether a Bulk ingest job ended with every row not sent because it never uploaded
    (INT-127): Failed with nothing committed or failed, after an Unknown for one of the
    reasons above, with no Salesforce job ID."""
    if record.header.api is not JobApi.BULK_INGEST or record.job.remote_job_id is not None:
        return False
    last = record.last
    if last.state is not JobState.FAILED or last.succeeded or last.failed:
        return False
    if any(event.state in _STARTED_AT_SALESFORCE for event in record.events):
        return False
    return any(
        event.state is JobState.UNKNOWN and event.reason in _NEVER_UPLOADED
        for event in record.events
    )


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
    def bind_payload(self, folder: str, payload: JobPayload) -> None: ...
    def get_payload(self, folder: str, job_id: str) -> JobPayload | None: ...
    def record_diagnosis(self, folder: str, diagnosis: JobDiagnosis) -> None: ...
    def get_diagnosis(self, folder: str, job_id: str) -> JobDiagnosis | None: ...
    def scratch(self, folder: str) -> Path:
        """The workspace's ``tmp/`` folder, where a result file is written before it is
        stored (INT-122)."""
        ...


class RunLocks(Protocol):
    """One lock per job while a run sends it (INT-066). A run in another process holds it
    as much as one in this process, and the lock goes when its holder ends."""

    def hold(self, folder: str, job_id: str) -> AbstractContextManager[None]:
        """Hold the job's lock for the ``with`` block; refuse when another holds it."""
        ...

    def held(self, folder: str, job_id: str) -> bool:
        """Whether a run, here or in another process, holds the job's lock now."""
        ...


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


class PayloadChangedError(DataLoaderError):
    code = "payload_changed"

    def __init__(self) -> None:
        super().__init__(
            "What this job would send is no longer what it was bound to send (the rows, "
            "the target or the requests changed). Nothing was sent. Make a new plan and "
            "approve it."
        )


class ApprovalUsedError(DataLoaderError):
    code = "approval_used"

    def __init__(self) -> None:
        super().__init__(
            "This approval already started a job, and one approval sends a plan once. "
            "Look at that job, or approve the plan again to send it again."
        )


class JobRunningError(DataLoaderError):
    code = "job_running"

    def __init__(self) -> None:
        super().__init__(
            "Another run is sending this job now, in this window or in a terminal. "
            "Wait for it to end, then look at the job."
        )


class SendRefusal(StrEnum):
    """Why a started job can't be sent; each has fixed words (INT-066)."""

    NOT_APPROVED = "not_approved"
    OPERATION = "operation"
    NO_ROUTE = "no_route"
    MAPPING_MISSING = "mapping_missing"
    DESCRIBE = "describe"
    NO_BULK_ROWS = "no_bulk_rows"
    OWNERS_CHANGED = "owners_changed"
    PART = "part"


_SEND_REFUSALS: Final = {
    SendRefusal.NOT_APPROVED: (
        "Only a job that was approved and never sent can be sent. Look at the job instead."
    ),
    SendRefusal.OPERATION: "Only insert, update and upsert are sent in this release.",
    SendRefusal.NO_ROUTE: "The plan has no API route this job can use. Create the plan again.",
    SendRefusal.MAPPING_MISSING: (
        "The mapping this plan approved is no longer saved in the workspace. Create the "
        "plan again from the saved mapping."
    ),
    SendRefusal.DESCRIBE: "The object's description is not for the mapping's object.",
    SendRefusal.NO_BULK_ROWS: "The plan's table has no rows to send by Bulk.",
    SendRefusal.OWNERS_CHANGED: (
        "The owner matches this plan approved are no longer saved, or owners were checked "
        "again since. Validate again and create the plan again."
    ),
    SendRefusal.PART: (
        "This job is one part of a larger load. Parts are sent with the plan's own job, "
        "in order; look at that job instead."
    ),
}


class RowsMayHaveGoneError(DataLoaderError):
    code = "rows_may_have_gone"

    def __init__(self) -> None:
        super().__init__(
            "This job may have sent rows to Salesforce, so its rows can't be marked as not "
            "sent. Its results come from Salesforce: keep watching it, or look at it there."
        )


class JobNotSendableError(DataLoaderError):
    code = "job_not_sendable"

    def __init__(self, reason: SendRefusal) -> None:
        super().__init__(_SEND_REFUSALS[reason])
        self.reason = reason


__all__ = [
    "JOB_END_STATES",
    "PARTS_HANDLE_PREFIX",
    "ApprovalUsedError",
    "JobAlreadySubmittedError",
    "JobApi",
    "JobConflictError",
    "JobDiagnosis",
    "JobEvent",
    "JobHeader",
    "JobNotFoundError",
    "JobNotSendableError",
    "JobPayload",
    "JobReason",
    "JobRecord",
    "JobRecordInvalidError",
    "JobResult",
    "JobRunningError",
    "JobStore",
    "PayloadChangedError",
    "RecoveryAction",
    "RemoteJobId",
    "ResultKind",
    "ResultNotCollectingError",
    "RowsMayHaveGoneError",
    "RunLocks",
    "SendRefusal",
    "marked_not_sent",
    "may_submit",
    "never_uploaded",
    "outcome",
    "recovery_action",
]
