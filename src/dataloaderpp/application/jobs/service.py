"""The job service (INT-036, §11.2, §11.4, T-09, §18.2).

``start`` opens a job only for a plan that ``PlanService.require_approved`` clears. Every
later step writes its event to the workspace's ``state.sqlite`` before the caller does the
next thing, so an adapter (INT-037, INT-038) calls ``begin_submit`` before it sends a
request and ``submitted`` once it holds the remote handle. ``begin_submit`` works only on
a job that has never left Approved: nothing ever submits a job twice.

A Bulk plan too big for one Bulk job (INT-119) keeps its own job as the parent and
opens one job per part with ``open_parts`` while the parent is still Approved. Each part
has its own journal, payload and result files and is sent like any Bulk job; ``list``
shows the parents only and ``parts`` gives a parent's parts in order.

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
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_ingest import IngestInputError
from dataloaderpp.core.bulk_query import JobDiagnostics
from dataloaderpp.core.journal import (
    ApprovalUsedError,
    JobAlreadySubmittedError,
    JobApi,
    JobConflictError,
    JobDiagnosis,
    JobEvent,
    JobHeader,
    JobNotFoundError,
    JobNotSendableError,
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
    SendRefusal,
    may_submit,
    outcome,
    recovery_action,
)
from dataloaderpp.core.models import Artifact, Classification, Job, JobState, new_id
from dataloaderpp.core.plans import PlanRequest
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.workspace import ArtifactNotFoundError, StagedArtifact, Workspace

_LOGGER = logging.getLogger("dataloaderpp.jobs")

#: The step version of a result artifact.
RESULT_STEP: Final = "job-result/1"
#: The step version of the file that keeps Salesforce's message about a job (INT-124).
MESSAGE_STEP: Final = "job-message/1"
_HASH_PIECE_BYTES: Final = 1024 * 1024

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

    def open_parts(
        self,
        workspace_id: str,
        job_id: str,
        part_rows: Sequence[int],
        *,
        active_client: str | None,
    ) -> tuple[JobRecord, ...]:
        """Open one job per part under a plan's job that has never left Approved (INT-119).
        ``part_rows`` holds each part's row count in order; together they are every row the
        job expects. The parts share the parent's plan and approval, so the one approval
        covers them all. Opening again returns the parts already opened, which must have
        the same row counts."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, job_id)
        if record.header.is_part:
            raise JobNotSendableError(SendRefusal.PART)
        if not may_submit(record):
            raise JobAlreadySubmittedError
        rows = tuple(part_rows)
        opened = self._parts(workspace, job_id)
        if opened:
            if tuple(part.header.expected for part in opened) != rows:
                raise PayloadChangedError
            return opened
        if len(rows) < 2 or min(rows) < 1 or sum(rows) != record.header.expected:
            raise IngestInputError("The parts do not cover every planned row exactly once.")
        at = self._now()
        made: builtins.list[JobRecord] = []
        for number, count in enumerate(rows, start=1):
            header = record.header.model_copy(
                update={
                    "id": new_id("job"),
                    "expected": count,
                    "created_at": at,
                    "parent_id": job_id,
                    "part": number,
                    "parts": len(rows),
                }
            )
            header = JobHeader.model_validate(header.model_dump())
            first = JobEvent(
                job_id=header.id, seq=1, state=_S.APPROVED, reason=JobReason.APPROVED, at=at
            )
            self._store.create_job(workspace.folder, header, first)
            made.append(JobRecord(header=header, events=(first,)))
        log_event(
            self._logger,
            logging.INFO,
            "job.parts_opened",
            workspace_id=workspace.id,
            job_id=job_id,
            parts=len(rows),
        )
        return tuple(made)

    def _parts(self, workspace: Workspace, job_id: str) -> tuple[JobRecord, ...]:
        found = [
            record
            for record in self._store.list_jobs(workspace.folder)
            if record.header.parent_id == job_id
        ]
        return tuple(sorted(found, key=lambda record: record.header.part))

    def parts(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[JobRecord, ...]:
        """A plan's job's parts in order (INT-119); none for a job sent as one Bulk job."""
        workspace = self._workspace(workspace_id, active_client)
        self._record(workspace, job_id)
        return self._parts(workspace, job_id)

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
        header_line = content.split(b"\n", 1)[0].rstrip(b"\r")
        artifact = self._result_artifact(
            workspace, job_id, hashlib.sha256(content).hexdigest(), header_line, rows, active_client
        )
        self._workspaces.add_artifact(
            workspace.id,
            artifact,
            content,
            active_client=active_client,
            records=(JobResult(job_id=job_id, kind=kind, artifact_id=artifact.id, rows=rows),),
        )
        return self._stored(workspace, job_id, kind, artifact, rows)

    @contextlib.contextmanager
    def result_file(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> Iterator[Path]:
        """A new path in the workspace's ``tmp/`` folder for one result file (INT-122). The
        file is removed afterwards unless ``store_result_file`` kept it."""
        workspace = self._active(workspace_id, active_client)
        self._record(workspace, job_id)
        path = self._store.scratch(workspace.folder) / f"{new_id('res')}.csv"
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)

    def store_result_file(
        self,
        workspace_id: str,
        job_id: str,
        kind: ResultKind,
        path: Path,
        *,
        rows: int,
        active_client: str | None,
    ) -> Artifact:
        """Keep a result file written to the workspace's ``tmp/`` folder as a restricted
        artifact, moved, not read into memory (INT-122)."""
        workspace = self._active(workspace_id, active_client)
        digest = hashlib.sha256()
        with path.open("rb") as source:
            header_line = source.readline().rstrip(b"\n").rstrip(b"\r")
            source.seek(0)
            while piece := source.read(_HASH_PIECE_BYTES):
                digest.update(piece)
        artifact = self._result_artifact(
            workspace, job_id, digest.hexdigest(), header_line, rows, active_client
        )
        self._workspaces.add_artifacts(
            workspace.id,
            (StagedArtifact(artifact, path),),
            (JobResult(job_id=job_id, kind=kind, artifact_id=artifact.id, rows=rows),),
            active_client=active_client,
        )
        return self._stored(workspace, job_id, kind, artifact, rows)

    def _result_artifact(
        self,
        workspace: Workspace,
        job_id: str,
        sha256: str,
        header_line: bytes,
        rows: int,
        active_client: str | None,
    ) -> Artifact:
        record = self._record(workspace, job_id)
        if record.last.state is not _S.COLLECTING:
            raise ResultNotCollectingError
        plan = self._plans.show(workspace.id, record.header.plan_id, active_client=active_client)
        return Artifact(
            id=new_id("art"),
            dataset_id=new_id("ds"),
            classification=Classification.RAW_RESTRICTED,
            sha256=sha256,
            schema_hash=hashlib.sha256(header_line).hexdigest(),
            row_count=rows,
            parent_id=plan.plan.artifact_id,
            step_version=RESULT_STEP,
            created_at=self._now(),
        )

    def _stored(
        self, workspace: Workspace, job_id: str, kind: ResultKind, artifact: Artifact, rows: int
    ) -> Artifact:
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

    def record_diagnosis(
        self,
        workspace_id: str,
        job_id: str,
        diagnostics: JobDiagnostics,
        *,
        active_client: str | None,
    ) -> JobDiagnosis:
        """Keep what Salesforce said about how a job ran (INT-124). A job keeps the first
        one: a resumed run that reads the job again changes nothing. Salesforce's message
        can quote a field value, so it goes into a restricted file in the workspace, never
        into the workspace state or the log (ENC-06)."""
        workspace = self._active(workspace_id, active_client)
        record = self._record(workspace, job_id)
        kept = self._store.get_diagnosis(workspace.folder, job_id)
        if kept is not None:
            return kept
        message = diagnostics.error_message
        artifact = (
            None
            if message is None
            else self._message_artifact(workspace, record, message.encode(), active_client)
        )
        diagnosis = JobDiagnosis(
            job_id=job_id,
            retries=diagnostics.retries,
            total_processing_ms=diagnostics.total_processing_ms,
            api_active_processing_ms=diagnostics.api_active_processing_ms,
            apex_processing_ms=diagnostics.apex_processing_ms,
            job_type=diagnostics.job_type,
            concurrency_mode=diagnostics.concurrency_mode,
            message_artifact_id=None if artifact is None else artifact.id,
            at=self._now(),
        )
        try:
            if artifact is None or message is None:
                self._store.record_diagnosis(workspace.folder, diagnosis)
            else:
                self._workspaces.add_artifact(
                    workspace.id,
                    artifact,
                    message.encode(),
                    active_client=active_client,
                    records=(diagnosis,),
                )
        except JobConflictError:
            found = self._store.get_diagnosis(workspace.folder, job_id)
            if found is None:
                raise
            return found
        log_event(
            self._logger,
            logging.INFO,
            "job.diagnosis_kept",
            workspace_id=workspace.id,
            job_id=job_id,
            retries=diagnosis.retries,
            has_message=artifact is not None,
        )
        return diagnosis

    def _message_artifact(
        self, workspace: Workspace, record: JobRecord, content: bytes, active_client: str | None
    ) -> Artifact:
        plan = self._plans.show(workspace.id, record.header.plan_id, active_client=active_client)
        return Artifact(
            id=new_id("art"),
            dataset_id=new_id("ds"),
            classification=Classification.RAW_RESTRICTED,
            sha256=hashlib.sha256(content).hexdigest(),
            schema_hash=hashlib.sha256(MESSAGE_STEP.encode()).hexdigest(),
            row_count=1,
            parent_id=plan.plan.artifact_id,
            step_version=MESSAGE_STEP,
            created_at=self._now(),
        )

    def diagnosis(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobDiagnosis | None:
        """What Salesforce said about how the job ran, if a run read it (INT-124)."""
        workspace = self._workspace(workspace_id, active_client)
        self._record(workspace, job_id)
        return self._store.get_diagnosis(workspace.folder, job_id)

    def diagnosis_message(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> str | None:
        """Salesforce's message about the job, read from its restricted file, for the user
        to see. It can quote a field value: never write it to the log (INT-124)."""
        found = self.diagnosis(workspace_id, job_id, active_client=active_client)
        if found is None or found.message_artifact_id is None:
            return None
        content = self._workspaces.read_artifact(
            workspace_id, found.message_artifact_id, active_client=active_client
        )
        return content.decode("utf-8", errors="replace")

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
            if self._locks is not None and any(
                self._locks.held(workspace.folder, held)
                for held in (record.header.id, record.header.parent_id)
                if held is not None
            ):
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
        """The workspace's jobs; a part is shown under its plan's job (``parts``), not here."""
        found = self._store.list_jobs(self._workspace(workspace_id, active_client).folder)
        return [record for record in found if not record.header.is_part]


__all__ = ["MESSAGE_STEP", "RESULT_STEP", "JobService", "RecoveryItem"]
