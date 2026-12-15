"""The job service (INT-036, §11.2, §11.4, T-09, §18.2).

``start`` opens a job only for a plan that ``PlanService.require_approved`` clears. Every
later step writes its event to the workspace's ``state.sqlite`` before the caller does the
next thing, so an adapter (INT-037, INT-038) calls ``begin_submit`` before it sends a
request and ``submitted`` once it holds the remote handle. ``begin_submit`` works only on
a job that has never left Approved: nothing ever submits a job twice.

``recover`` runs after the workspace opens. A job left in Submitting may or may not have
reached Salesforce, so it becomes Unknown and is listed for reconciliation; Running,
CancelRequested and Collecting jobs are listed so monitoring resumes with their handle.

Result files are kept as restricted artifacts under the interim storage rule (DEC-04
deferred, §18.2): in the client's owner-only workspace folder, read-only once written and
removed by delete-on-close. The log gets IDs, states, reasons and counts only.
"""

from __future__ import annotations

import builtins
import contextlib
import hashlib
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.journal import (
    ApprovalUsedError,
    JobAlreadySubmittedError,
    JobApi,
    JobEvent,
    JobHeader,
    JobNotFoundError,
    JobPayload,
    JobReason,
    JobRecord,
    JobResult,
    JobStore,
    PayloadChangedError,
    RecoveryAction,
    ResultKind,
    ResultNotCollectingError,
    RunLocks,
    may_submit,
    outcome,
    recovery_action,
)
from dataloaderpp.core.models import Artifact, Classification, Job, JobState, new_id
from dataloaderpp.core.plans import PlanRequest
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.workspace import ArtifactNotFoundError, Workspace

_LOGGER = logging.getLogger("dataloaderpp.jobs")

#: The step version of a result artifact.
RESULT_STEP: Final = "job-result/1"

_S = JobState


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class RecoveryItem:
    """A job found after a restart and what to do with it."""

    job: Job
    action: RecoveryAction


class JobService:
    """Keep the journal for jobs in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        plans: PlanService,
        store: JobStore,
        *,
        locks: RunLocks | None = None,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._plans = plans
        self._store = store
        self._locks = locks
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    # Lookups

    def _workspace(self, workspace_id: str, active_client: str | None) -> Workspace:
        return self._workspaces.get(workspace_id, active_client=active_client)

    def _active(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._workspace(workspace_id, active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def _record(self, workspace: Workspace, job_id: str) -> JobRecord:
        record = self._store.get_job(workspace.folder, job_id)
        if record is None:
            raise JobNotFoundError
        return record

    def _move(
        self,
        workspace: Workspace,
        record: JobRecord,
        to: JobState,
        reason: JobReason,
        **changes: int | str | None,
    ) -> JobRecord:
        event = record.next_event(to, reason, at=self._now(), **changes)  # type: ignore[arg-type]
        self._store.append_event(workspace.folder, event)
        log_event(
            self._logger,
            logging.INFO,
            "job.moved",
            workspace_id=workspace.id,
            job_id=record.header.id,
            from_state=Safe(record.last.state.value),
            to_state=Safe(to.value),
            reason=Safe(reason.value),
            seq=event.seq,
            submitted=event.submitted,
            succeeded=event.succeeded,
            failed=event.failed,
            unprocessed=event.unprocessed,
        )
        return record.with_event(event)

    def _step(
        self,
        workspace_id: str,
        job_id: str,
        active_client: str | None,
        to: JobState,
        reason: JobReason,
        **changes: int | str | None,
    ) -> JobRecord:
        workspace = self._active(workspace_id, active_client)
        return self._move(workspace, self._record(workspace, job_id), to, reason, **changes)

    # Commands

    def start(
        self,
        workspace_id: str,
        plan_id: str,
        current: PlanRequest,
        api: JobApi,
        *,
        active_client: str | None,
    ) -> JobRecord:
        """Open a job for a plan whose approval still covers what is current now. One
        approval opens one job (INT-066): sending the plan again needs a new approval."""
        workspace = self._active(workspace_id, active_client)
        plan, approval = self._plans.require_approved(
            workspace_id, plan_id, current, active_client=active_client
        )
        if self._approval_used(workspace, approval.id):
            raise ApprovalUsedError
        artifact = self._artifact(workspace, plan.artifact_id, active_client)
        at = self._now()
        header = JobHeader(
            id=new_id("job"),
            plan_id=plan.id,
            plan_hash=plan.plan_hash,
            approval_id=approval.id,
            api=api,
            expected=artifact.row_count,
            created_at=at,
        )
        first = JobEvent(
            job_id=header.id, seq=1, state=_S.APPROVED, reason=JobReason.APPROVED, at=at
        )
        self._store.create_job(workspace.folder, header, first)
        log_event(
            self._logger,
            logging.INFO,
            "job.started",
            workspace_id=workspace.id,
            job_id=header.id,
            plan_id=plan.id,
            approval_id=approval.id,
            api=Safe(api.value),
            expected=header.expected,
        )
        return JobRecord(header=header, events=(first,))

    def _artifact(
        self, workspace: Workspace, artifact_id: str, active_client: str | None
    ) -> Artifact:
        for artifact in self._workspaces.list_artifacts(workspace.id, active_client=active_client):
            if artifact.id == artifact_id:
                return artifact
        raise ArtifactNotFoundError

    def begin_submit(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        """Write Submitting before any request goes out. Only once per job, ever."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, job_id)
        if not may_submit(record):
            raise JobAlreadySubmittedError
        return self._move(
            workspace,
            record,
            _S.SUBMITTING,
            JobReason.SUBMIT_STARTED,
            submitted=record.header.expected,
        )

    def submitted(
        self, workspace_id: str, job_id: str, remote_job_id: str, *, active_client: str | None
    ) -> JobRecord:
        """Salesforce accepted the submission; keep its handle."""
        return self._step(
            workspace_id,
            job_id,
            active_client,
            _S.RUNNING,
            JobReason.REMOTE_HANDLE_SAVED,
            remote_job_id=remote_job_id,
        )

    def response_lost(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        """No answer came back, so nobody knows whether Salesforce has the records."""
        return self._step(workspace_id, job_id, active_client, _S.UNKNOWN, JobReason.RESPONSE_LOST)

    def submit_refused(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        """Salesforce refused the submission before giving a handle (INT-038). The job is
        reconciled from what the run knows was saved, which is nothing."""
        return self._step(workspace_id, job_id, active_client, _S.UNKNOWN, JobReason.SUBMIT_REFUSED)

    def request_cancel(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        return self._step(
            workspace_id, job_id, active_client, _S.CANCEL_REQUESTED, JobReason.CANCEL_REQUESTED
        )

    def cancel_uncertain(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        return self._step(
            workspace_id, job_id, active_client, _S.UNKNOWN, JobReason.CANCEL_UNCERTAIN
        )

    def collecting(self, workspace_id: str, job_id: str, *, active_client: str | None) -> JobRecord:
        """Start collecting results: after Salesforce finished, or to reconcile an Unknown
        job."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, job_id)
        reason = (
            JobReason.RECONCILE_STARTED
            if record.last.state is _S.UNKNOWN
            else JobReason.REMOTE_FINISHED
        )
        return self._move(workspace, record, _S.COLLECTING, reason)

    def finish(
        self,
        workspace_id: str,
        job_id: str,
        *,
        succeeded: int,
        failed: int,
        unprocessed: int,
        active_client: str | None,
    ) -> JobRecord:
        """Record the counts; they decide Succeeded, Partial, Failed or Unknown."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, job_id)
        to = outcome(record.header.expected, succeeded, failed, unprocessed)
        return self._move(
            workspace,
            record,
            to,
            JobReason.COUNTS_RECORDED,
            succeeded=succeeded,
            failed=failed,
            unprocessed=unprocessed,
        )

    def store_result(
        self,
        workspace_id: str,
        job_id: str,
        kind: ResultKind,
        content: bytes,
        *,
        rows: int,
        active_client: str | None,
    ) -> Artifact:
        """Keep a result file as a restricted artifact, linked to the job."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, job_id)
        if record.last.state is not _S.COLLECTING:
            raise ResultNotCollectingError
        plan = self._plans.show(workspace_id, record.header.plan_id, active_client=active_client)
        header_line = content.split(b"\n", 1)[0].rstrip(b"\r")
        artifact = Artifact(
            id=new_id("art"),
            dataset_id=new_id("ds"),
            classification=Classification.RAW_RESTRICTED,
            sha256=hashlib.sha256(content).hexdigest(),
            schema_hash=hashlib.sha256(header_line).hexdigest(),
            row_count=rows,
            parent_id=plan.plan.artifact_id,
            step_version=RESULT_STEP,
            created_at=self._now(),
        )
        self._workspaces.add_artifact(
            workspace.id,
            artifact,
            content,
            active_client=active_client,
            records=(JobResult(job_id=job_id, kind=kind, artifact_id=artifact.id, rows=rows),),
        )
        log_event(
            self._logger,
            logging.INFO,
            "job.result_stored",
            workspace_id=workspace.id,
            job_id=job_id,
            artifact_id=artifact.id,
            kind=Safe(kind.value),
            rows=rows,
        )
        return artifact

    @contextlib.contextmanager
    def running(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> Iterator[None]:
        """Hold the job's run lock while a run sends it (INT-066). Another run, here or in
        another process, is refused; recovery leaves the job alone while it is held."""
        workspace = self._active(workspace_id, active_client)
        self._record(workspace, job_id)
        if self._locks is None:
            yield
            return
        with self._locks.hold(workspace.folder, job_id):
            yield

    def bind_payload(
        self, workspace_id: str, payload: JobPayload, *, active_client: str | None
    ) -> JobPayload:
        """Bind what a run is about to send to an Approved job, right before its first
        request (INT-066). A job binds one payload: a later send of the same job must build
        the same one, or it is refused and nothing is sent."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, payload.job_id)
        if record.last.state is not _S.APPROVED:
            raise JobAlreadySubmittedError
        bound = self._store.get_payload(workspace.folder, payload.job_id)
        if bound is None:
            self._store.bind_payload(workspace.folder, payload)
            bound = payload
        elif not bound.same_as(payload):
            log_event(
                self._logger,
                logging.WARNING,
                "job.payload_changed",
                workspace_id=workspace.id,
                job_id=payload.job_id,
            )
            raise PayloadChangedError
        log_event(
            self._logger,
            logging.INFO,
            "job.payload_bound",
            workspace_id=workspace.id,
            job_id=payload.job_id,
            rows=payload.rows,
        )
        return bound

    def payload(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobPayload | None:
        """The payload bound to the job, if a run got that far."""
        workspace = self._workspace(workspace_id, active_client)
        self._record(workspace, job_id)
        return self._store.get_payload(workspace.folder, job_id)

    def recover(self, workspace_id: str, *, active_client: str | None) -> tuple[RecoveryItem, ...]:
        """After a restart: Submitting becomes Unknown; list what to resume and reconcile.
        A job another run is sending now (its run lock is held) is left alone."""
        workspace = self._workspace(workspace_id, active_client)
        items: builtins.list[RecoveryItem] = []
        for found in self._store.list_jobs(workspace.folder):
            record = found
            if self._locks is not None and self._locks.held(workspace.folder, record.header.id):
                continue
            if record.last.state is _S.SUBMITTING:
                record = self._move(workspace, record, _S.UNKNOWN, JobReason.INTERRUPTED)
            action = recovery_action(record.last.state)
            if action is RecoveryAction.NONE:
                continue
            items.append(RecoveryItem(record.job, action))
            log_event(
                self._logger,
                logging.INFO,
                "job.recovered",
                workspace_id=workspace.id,
                job_id=record.header.id,
                state=Safe(record.last.state.value),
                action=Safe(action.value),
            )
        return tuple(items)

    # Queries

    def _approval_used(self, workspace: Workspace, approval_id: str) -> bool:
        return any(
            record.header.approval_id == approval_id
            for record in self._store.list_jobs(workspace.folder)
        )

    def approval_used(
        self, workspace_id: str, approval_id: str, *, active_client: str | None
    ) -> bool:
        """Whether a job was already started on this approval."""
        return self._approval_used(self._workspace(workspace_id, active_client), approval_id)

    def get(self, workspace_id: str, job_id: str, *, active_client: str | None) -> JobRecord:
        return self._record(self._workspace(workspace_id, active_client), job_id)

    def list(self, workspace_id: str, *, active_client: str | None) -> builtins.list[JobRecord]:
        return self._store.list_jobs(self._workspace(workspace_id, active_client).folder)


__all__ = ["RESULT_STEP", "JobService", "RecoveryItem"]
