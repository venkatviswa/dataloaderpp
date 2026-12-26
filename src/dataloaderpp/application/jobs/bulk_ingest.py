"""Run one Bulk API 2.0 ingest job through the journal (INT-038, §9.3, §11.2, T-09).

``BulkIngestRun.run`` checks everything it can before a request goes out: the job is a
Bulk ingest job, the target's operation is the plan's, the upload covers every expected
row once and fits the target. Then ``begin_submit`` is written, so the job can never be
sent again, and the Salesforce job is created.

Nothing is processed before the upload is marked complete, so every failure up to that
point ends the same way: the Salesforce job (if there is one) is aborted, every row is kept
as unprocessed and the job ends Failed. A refused create moves to Unknown through
``submit_refused`` and an unanswered one through ``response_lost``, because no handle was
saved; both are then reconciled at once from what is known to be saved, which is nothing.

Once the upload is marked complete the job is watched: its status is read with growing
waits until Salesforce finishes it. When the journal says Cancel requested (the Jobs page,
INT-042), for the job or, for a part (INT-119), for its plan's job, the Salesforce job is aborted once, at the next check, and then watched until it
ends; rows Salesforce already processed stay processed, and the job is collected as usual.
An abort that fails is logged and the job is simply watched to its end. When the wait runs out or a status read gets no answer
the job stays Running in the journal and the error is raised; ``resume`` picks it up later.
It is never aborted or sent again for that. An unanswered upload-complete is checked by
reading the job: still Open means it never started, so it is aborted.

When the job ends the three result files are downloaded exactly as Salesforce sends them
and kept as restricted artifacts; their record counts decide Succeeded, Partial, Failed or
Unknown. A collection that stops halfway leaves the job Collecting, and ``resume``
downloads only the files not yet kept. Logs carry IDs, states, counts and error codes only.
INT-132: after the app reopens, ``resume`` with the job's upload closes a job Salesforce still
has Open (its upload never finished) and ends it with every row not sent.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Final

from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.core.bulk_ingest import (
    BulkIngestSink,
    IngestAccessDeniedError,
    IngestError,
    IngestInputError,
    IngestJob,
    IngestJobState,
    IngestNoAnswerError,
    IngestPolicy,
    IngestRefusedError,
    IngestStillRunningError,
    IngestTarget,
    IngestUpload,
    check_upload,
    count_record_lines,
    ingest_delays,
)
from dataloaderpp.core.collections import unprocessed_csv
from dataloaderpp.core.journal import JobApi, JobRecord, ResultKind
from dataloaderpp.core.models import Job, JobState
from dataloaderpp.core.redaction import Safe, log_event

_LOGGER = logging.getLogger("dataloaderpp.jobs.bulk_ingest")
_KINDS: Final = (ResultKind.SUCCESS, ResultKind.FAILURE, ResultKind.UNPROCESSED)
_REFUSED: Final = (IngestRefusedError, IngestAccessDeniedError)
#: The journal states in which the Salesforce job is still being watched.
_WATCHED: Final = frozenset({JobState.RUNNING, JobState.CANCEL_REQUESTED})
_RESUMABLE: Final = _WATCHED | {JobState.COLLECTING}
#: After an early stop, the Salesforce job states that take a delete (INT-128).
_DELETABLE: Final = frozenset({IngestJobState.ABORTED, IngestJobState.FAILED})
#: Why a resumed job still Open at Salesforce was aborted (INT-132).
_UPLOAD_NEVER_COMPLETED: Final = "upload_never_completed"


@dataclass(frozen=True, slots=True)
class IngestRunResult:
    """How a run ended. ``remote_state`` is the last Salesforce job state seen, if any;
    ``stopped_by`` is the error code that ended the run before Salesforce processed it."""

    job: Job
    succeeded: int
    failed: int
    unprocessed: int
    remote_job_id: str | None
    remote_state: IngestJobState | None
    stopped_by: str | None
    #: INT-128: True when the ended job was deleted at Salesforce, False when the delete
    #: failed, None when it wasn't asked for.
    remote_deleted: bool | None = None


class BulkIngestRun:
    """Create, upload, close, watch and collect one approved Bulk ingest job."""

    def __init__(
        self,
        jobs: JobService,
        plans: PlanService,
        sink: BulkIngestSink,
        *,
        policy: IngestPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
        delete_after: Callable[[str, str | None], bool] | None = None,
    ) -> None:
        self._jobs = jobs
        self._plans = plans
        self._sink = sink
        self._delete_after = delete_after
        self._policy = policy if policy is not None else IngestPolicy()
        self._sleep = sleep
        self._clock = clock
        self._logger = logger if logger is not None else _LOGGER

    # Checks

    def _bulk_record(self, workspace_id: str, job_id: str, active_client: str | None) -> JobRecord:
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        if record.header.api is not JobApi.BULK_INGEST:
            raise IngestInputError("This job is not a Bulk ingest job.")
        return record

    def _check(
        self,
        workspace_id: str,
        job_id: str,
        target: IngestTarget,
        upload: IngestUpload,
        active_client: str | None,
    ) -> None:
        record = self._bulk_record(workspace_id, job_id, active_client)
        view = self._plans.show(workspace_id, record.header.plan_id, active_client=active_client)
        if view.plan.operation is not target.operation:
            raise IngestInputError("The write operation is not the one the plan approved.")
        if len(upload.lineage) != record.header.expected:
            raise IngestInputError("The upload does not cover every planned row exactly once.")
        check_upload(target, upload)

    # Run

    def run(
        self,
        workspace_id: str,
        job_id: str,
        target: IngestTarget,
        upload: IngestUpload,
        *,
        active_client: str | None,
    ) -> IngestRunResult:
        self._check(workspace_id, job_id, target, upload, active_client)
        self._jobs.begin_submit(workspace_id, job_id, active_client=active_client)
        try:
            remote = self._sink.create(target)
        except (*_REFUSED, IngestNoAnswerError) as error:
            self._log("stopped", job_id, step=Safe("create"), reason=Safe(error.code))
            if isinstance(error, IngestNoAnswerError):
                self._jobs.response_lost(workspace_id, job_id, active_client=active_client)
            else:
                self._jobs.submit_refused(workspace_id, job_id, active_client=active_client)
            return self._not_started(
                workspace_id, job_id, upload.lineage, None, None, error.code, active_client
            )
        self._jobs.submitted(workspace_id, job_id, remote.id, active_client=active_client)
        self._log("created", job_id, remote_job_id=Safe(remote.id))
        try:
            self._sink.upload(remote.id, upload.data)
        except (*_REFUSED, IngestNoAnswerError) as error:
            return self._abort(
                workspace_id, job_id, upload.lineage, remote.id, "upload", error.code, active_client
            )
        self._log("uploaded", job_id, remote_job_id=Safe(remote.id), rows=len(upload.lineage))
        try:
            closed = self._sink.close(remote.id)
        except _REFUSED as error:
            return self._abort(
                workspace_id, job_id, upload.lineage, remote.id, "close", error.code, active_client
            )
        except IngestNoAnswerError as lost:
            closed = self._sink.status(remote.id)
            if closed.state is IngestJobState.OPEN:
                return self._abort(
                    workspace_id,
                    job_id,
                    upload.lineage,
                    remote.id,
                    "close",
                    lost.code,
                    active_client,
                )
        self._log(
            "closed", job_id, remote_job_id=Safe(remote.id), remote_state=Safe(closed.state.value)
        )
        ended = self._watch(job_id, closed, self._cancel_check(workspace_id, job_id, active_client))
        self._jobs.record_diagnosis(
            workspace_id, job_id, ended.diagnostics, active_client=active_client
        )
        return self._collect(workspace_id, job_id, remote.id, target, ended.state, active_client)

    def resume(
        self,
        workspace_id: str,
        job_id: str,
        target: IngestTarget,
        *,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> IngestRunResult:
        """Continue a Running or Cancel requested job (watch, then collect) or a
        Collecting one (collect). Nothing is sent again. A job Salesforce still holds Open
        never had its upload marked complete (the app stopped during the upload or before
        upload-complete), so Salesforce processed none of it: it is aborted and every row
        of ``upload`` kept as unprocessed (INT-132)."""
        record = self._bulk_record(workspace_id, job_id, active_client)
        state = record.last.state
        if state not in _RESUMABLE:
            raise IngestInputError(
                "Only a Running or Collecting Bulk job, or one whose cancel was asked, can be "
                "resumed."
            )
        remote_id = record.job.remote_job_id
        if remote_id is None:
            raise IngestInputError("This job has no Salesforce job to resume.")
        remote_state: IngestJobState | None = None
        if state in _WATCHED:
            current = self._sink.status(remote_id)
            if current.state is IngestJobState.OPEN:
                if upload is None:
                    raise IngestInputError(
                        "This job's upload never finished, so its rows are needed to end it."
                    )
                self._check(workspace_id, job_id, target, upload, active_client)
                return self._abort(
                    workspace_id,
                    job_id,
                    upload.lineage,
                    remote_id,
                    "resume",
                    _UPLOAD_NEVER_COMPLETED,
                    active_client,
                )
            cancelled = self._cancel_check(workspace_id, job_id, active_client)
            ended = self._watch(job_id, current, cancelled)
            self._jobs.record_diagnosis(
                workspace_id, job_id, ended.diagnostics, active_client=active_client
            )
            remote_state = ended.state
        return self._collect(workspace_id, job_id, remote_id, target, remote_state, active_client)

    # Before upload-complete: nothing was processed

    def _abort(
        self,
        workspace_id: str,
        job_id: str,
        lineage: tuple[int, ...],
        remote_id: str,
        step: str,
        code: str,
        active_client: str | None,
    ) -> IngestRunResult:
        self._log("stopped", job_id, step=Safe(step), reason=Safe(code))
        remote_state: IngestJobState | None = None
        try:
            remote_state = self._sink.abort(remote_id).state
        except IngestError as abort_error:
            self._log(
                "abort_failed", job_id, remote_job_id=Safe(remote_id), reason=Safe(abort_error.code)
            )
        return self._not_started(
            workspace_id, job_id, lineage, remote_id, remote_state, code, active_client
        )

    def _not_started(
        self,
        workspace_id: str,
        job_id: str,
        lineage: tuple[int, ...],
        remote_id: str | None,
        remote_state: IngestJobState | None,
        stopped_by: str,
        active_client: str | None,
    ) -> IngestRunResult:
        self._jobs.collecting(workspace_id, job_id, active_client=active_client)
        rows = len(lineage)
        self._jobs.store_result(
            workspace_id,
            job_id,
            ResultKind.UNPROCESSED,
            unprocessed_csv(lineage),
            rows=rows,
            active_client=active_client,
        )
        counts = {ResultKind.SUCCESS: 0, ResultKind.FAILURE: 0, ResultKind.UNPROCESSED: rows}
        ended = self._finish(
            workspace_id, job_id, counts, remote_id, remote_state, stopped_by, active_client
        )
        if remote_id is None or remote_state not in _DELETABLE:
            return ended
        return self._clean_up(workspace_id, job_id, remote_id, ended, active_client)

    # Watching

    def _cancel_check(
        self, workspace_id: str, job_id: str, active_client: str | None
    ) -> Callable[[], bool]:
        def cancelled() -> bool:
            record = self._jobs.get(workspace_id, job_id, active_client=active_client)
            if record.last.state is JobState.CANCEL_REQUESTED:
                return True
            parent_id = record.header.parent_id
            if parent_id is None or record.last.state is not JobState.RUNNING:
                return False
            # A part (INT-119) is cancelled when its plan's job is: the cancel is written
            # to the part too, so its own journal says why it was aborted.
            parent = self._jobs.get(workspace_id, parent_id, active_client=active_client)
            if parent.last.state is not JobState.CANCEL_REQUESTED:
                return False
            self._jobs.request_cancel(workspace_id, job_id, active_client=active_client)
            return True

        return cancelled

    def _watch(self, job_id: str, current: IngestJob, cancelled: Callable[[], bool]) -> IngestJob:
        started = self._clock()
        delays = ingest_delays(self._policy)
        aborted = False
        while not current.state.finished:
            if not aborted and cancelled():
                aborted = True
                try:
                    current = self._sink.abort(current.id)
                except IngestError as abort_error:
                    self._log(
                        "abort_failed",
                        job_id,
                        remote_job_id=Safe(current.id),
                        reason=Safe(abort_error.code),
                    )
                else:
                    self._log(
                        "cancelled",
                        job_id,
                        remote_job_id=Safe(current.id),
                        remote_state=Safe(current.state.value),
                    )
                    continue
            delay = next(delays)
            if self._clock() - started + delay > self._policy.timeout_seconds:
                self._log("still_running", job_id, remote_job_id=Safe(current.id))
                raise IngestStillRunningError
            self._sleep(delay)
            current = self._sink.status(current.id)
        self._log(
            "ended",
            job_id,
            remote_job_id=Safe(current.id),
            remote_state=Safe(current.state.value),
            processed=current.processed,
            failed=current.failed,
        )
        return current

    # Collecting

    def _collect(
        self,
        workspace_id: str,
        job_id: str,
        remote_id: str,
        target: IngestTarget,
        remote_state: IngestJobState | None,
        active_client: str | None,
    ) -> IngestRunResult:
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        if record.last.state in _WATCHED:
            record = self._jobs.collecting(workspace_id, job_id, active_client=active_client)
        kept = {result.kind: result.rows for result in record.results}
        counts: dict[ResultKind, int] = {}
        for kind in _KINDS:
            if kind in kept:
                counts[kind] = kept[kind]
                continue
            counts[kind] = self._keep_result(
                workspace_id, job_id, remote_id, kind, target, active_client
            )
        ended = self._finish(
            workspace_id, job_id, counts, remote_id, remote_state, None, active_client
        )
        return self._clean_up(workspace_id, job_id, remote_id, ended, active_client)

    def _clean_up(
        self,
        workspace_id: str,
        job_id: str,
        remote_id: str,
        ended: IngestRunResult,
        active_client: str | None,
    ) -> IngestRunResult:
        """INT-128: with the setting on, or in a strict privacy workspace, delete the ended
        job at Salesforce, only now that every result file is kept and the counts are in
        the journal. A failed delete is a warning; the run's outcome stands."""
        if self._delete_after is None or not self._delete_after(workspace_id, active_client):
            return ended
        try:
            self._sink.delete(remote_id)
        except IngestError as error:
            log_event(
                self._logger,
                logging.WARNING,
                "bulk_ingest.delete_failed",
                job_id=Safe(job_id),
                remote_job_id=Safe(remote_id),
                reason=Safe(error.code),
            )
            return replace(ended, remote_deleted=False)
        self._log("deleted_at_salesforce", job_id, remote_job_id=Safe(remote_id))
        return replace(ended, remote_deleted=True)

    def _keep_result(
        self,
        workspace_id: str,
        job_id: str,
        remote_id: str,
        kind: ResultKind,
        target: IngestTarget,
        active_client: str | None,
    ) -> int:
        """Stream one result file to the workspace's ``tmp/`` folder, count its records
        from the file and store it when it has any (INT-122): no result file is held whole
        in memory on the way in."""
        with self._jobs.result_file(workspace_id, job_id, active_client=active_client) as path:
            self._sink.results(remote_id, kind, path)
            with path.open(encoding="utf-8", newline="") as lines:
                rows = count_record_lines(lines, target)
            if rows:
                self._jobs.store_result_file(
                    workspace_id, job_id, kind, path, rows=rows, active_client=active_client
                )
        return rows

    def _finish(
        self,
        workspace_id: str,
        job_id: str,
        counts: dict[ResultKind, int],
        remote_id: str | None,
        remote_state: IngestJobState | None,
        stopped_by: str | None,
        active_client: str | None,
    ) -> IngestRunResult:
        record = self._jobs.finish(
            workspace_id,
            job_id,
            succeeded=counts[ResultKind.SUCCESS],
            failed=counts[ResultKind.FAILURE],
            unprocessed=counts[ResultKind.UNPROCESSED],
            active_client=active_client,
        )
        result = IngestRunResult(
            job=record.job,
            succeeded=counts[ResultKind.SUCCESS],
            failed=counts[ResultKind.FAILURE],
            unprocessed=counts[ResultKind.UNPROCESSED],
            remote_job_id=remote_id,
            remote_state=remote_state,
            stopped_by=stopped_by,
        )
        self._log(
            "finished",
            job_id,
            remote_job_id=Safe(remote_id) if remote_id else None,
            state=Safe(record.job.state.value),
            succeeded=result.succeeded,
            failed=result.failed,
            unprocessed=result.unprocessed,
        )
        return result

    def _log(self, event: str, job_id: str, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"bulk_ingest.{event}", job_id=Safe(job_id), **fields)


__all__ = ["BulkIngestRun", "IngestRunResult"]
