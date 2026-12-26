"""Settle a Bulk job after the app was closed or stopped while it ran (INT-127, INT-132).

``BulkRecovery.mark_not_sent`` (INT-127) ends a Bulk job the journal proves never sent a
row (``never_uploaded``): the Bulk run saves Salesforce's job ID in a committed write
before its upload starts, so a job with no saved ID has none of its rows at Salesforce.
Its rows are rebuilt from its plan, checked against the payload it bound, kept as its
unprocessed file, and the job ends Failed with every row not sent, ready to retry. No
request goes to Salesforce and nothing is read there. A REST Collections job is never
marked: its request may have reached Salesforce.

``BulkRecovery.keep_watching`` (INT-132) picks up a reopened Bulk job that has its
Salesforce job ID: it is watched to its end and collected, over the sink of a session the
caller verified for the plan's org. Nothing is ever sent again: a job Salesforce still
holds Open never had its upload marked complete, so Salesforce processed none of it, and
it is aborted with every row not sent (as the run does when upload-complete gets no
answer).

A load sent in parts (INT-119) is settled part by part, in order. A part that never
uploaded is marked not sent, a part Salesforce has is watched, a part never started stays
never started, and the plan's job is finished from its parts once none of them is still at
Salesforce, with the rows of parts never started as its own unprocessed file. A plan's job
that stopped before its first part keeps every row as not sent.

Both hold the run lock of the plan's job (a part's parent), so a send or a second
recovery of the same load, here or in a terminal, is refused. Logs carry IDs, states and
counts only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Final

from dataloaderpp.application.jobs.bulk_ingest import BulkIngestRun
from dataloaderpp.application.jobs.send import SendService
from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.core.bulk_ingest import BulkIngestSink, IngestInputError, IngestPolicy
from dataloaderpp.core.collections import unprocessed_csv
from dataloaderpp.core.journal import (
    JobApi,
    JobNotSendableError,
    JobRecord,
    ResultKind,
    RowsMayHaveGoneError,
    SendRefusal,
    never_uploaded,
)
from dataloaderpp.core.models import JobState
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.schema import ObjectDescribe

_LOGGER = logging.getLogger("dataloaderpp.jobs.recovery")
_ENDED: Final = frozenset({JobState.SUCCEEDED, JobState.PARTIAL, JobState.FAILED})
_AT_SALESFORCE: Final = frozenset(
    {JobState.RUNNING, JobState.CANCEL_REQUESTED, JobState.COLLECTING}
)

DescribeOf = Callable[[str], ObjectDescribe]


class BulkRecovery:
    """Mark a lost Bulk job's rows as not sent, or keep watching a reopened one."""

    def __init__(
        self,
        jobs: JobService,
        sender: SendService,
        *,
        policy: IngestPolicy | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._jobs = jobs
        self._sender = sender
        self._policy = policy
        self._logger = logger if logger is not None else _LOGGER

    # Which jobs

    def unsent(self, workspace_id: str, *, active_client: str | None) -> tuple[str, ...]:
        """The Bulk jobs, parts included, whose rows can be marked as not sent now."""
        found: list[str] = []
        for record in self._jobs.list(workspace_id, active_client=active_client):
            if record.header.api is not JobApi.BULK_INGEST:
                continue
            parts = self._jobs.parts(workspace_id, record.header.id, active_client=active_client)
            if self._markable(record, parts):
                found.append(record.header.id)
            found.extend(part.header.id for part in parts if never_uploaded(part))
        return tuple(found)

    @staticmethod
    def _markable(record: JobRecord, parts: tuple[JobRecord, ...]) -> bool:
        return never_uploaded(record) and all(
            part.last.state is JobState.APPROVED for part in parts
        )

    # INT-127

    def mark_not_sent(
        self,
        workspace_id: str,
        job_id: str,
        describe_of: DescribeOf,
        *,
        active_client: str | None,
    ) -> JobRecord:
        """End a Bulk job that never uploaded with every row not sent. Refused, and the job
        left as it was, unless the journal proves no row of it went to Salesforce."""
        scope = {"active_client": active_client}
        first = self._jobs.get(workspace_id, job_id, **scope)
        parent_id = first.header.parent_id
        with self._jobs.running(workspace_id, parent_id or job_id, **scope):
            record = self._jobs.get(workspace_id, job_id, **scope)
            parts = self._jobs.parts(workspace_id, job_id, **scope)
            if not self._markable(record, parts):
                raise RowsMayHaveGoneError
            _, upload = self._sender.rebuild_bulk(workspace_id, job_id, describe_of, **scope)
            done = self._end_not_sent(workspace_id, job_id, upload.lineage, active_client)
            if parent_id is not None:
                self._finish_plan_job(workspace_id, parent_id, describe_of, active_client)
        return done

    def _end_not_sent(
        self,
        workspace_id: str,
        job_id: str,
        lineage: tuple[int, ...],
        active_client: str | None,
    ) -> JobRecord:
        """Collect a never-uploaded job from what is known, which is that nothing went: a
        marking that stopped halfway finishes without a second file."""
        scope = {"active_client": active_client}
        record = self._jobs.get(workspace_id, job_id, **scope)
        if record.last.state is JobState.UNKNOWN:
            record = self._jobs.collecting(workspace_id, job_id, **scope)
        if ResultKind.UNPROCESSED not in {result.kind for result in record.results}:
            self._jobs.store_result(
                workspace_id,
                job_id,
                ResultKind.UNPROCESSED,
                unprocessed_csv(lineage),
                rows=len(lineage),
                **scope,
            )
        done = self._jobs.finish(
            workspace_id, job_id, succeeded=0, failed=0, unprocessed=len(lineage), **scope
        )
        self._log("marked_not_sent", job_id, rows=len(lineage), state=done.last.state)
        return done

    def _finish_plan_job(
        self,
        workspace_id: str,
        job_id: str,
        describe_of: DescribeOf,
        active_client: str | None,
    ) -> JobRecord | None:
        """Finish a plan's job from its parts once every part that started has ended:
        their counts added up, and the rows of parts never started kept as its own
        unprocessed file. Left as it is while a part is still at Salesforce or Unknown."""
        scope = {"active_client": active_client}
        record = self._jobs.get(workspace_id, job_id, **scope)
        if record.last.state not in _AT_SALESFORCE:
            return None
        parts = self._jobs.parts(workspace_id, job_id, **scope)
        started = [part for part in parts if part.last.state is not JobState.APPROVED]
        if not parts or any(part.last.state not in _ENDED for part in started):
            return None
        if started != list(parts[: len(started)]):
            return None
        _, whole = self._sender.rebuild_bulk(workspace_id, job_id, describe_of, **scope)
        ran = sum(part.header.expected for part in started)
        left = whole.lineage[ran:]
        if record.last.state is not JobState.COLLECTING:
            record = self._jobs.collecting(workspace_id, job_id, **scope)
        if left and ResultKind.UNPROCESSED not in {result.kind for result in record.results}:
            self._jobs.store_result(
                workspace_id,
                job_id,
                ResultKind.UNPROCESSED,
                unprocessed_csv(left),
                rows=len(left),
                **scope,
            )
        done = self._jobs.finish(
            workspace_id,
            job_id,
            succeeded=sum(part.job.succeeded for part in started),
            failed=sum(part.job.failed for part in started),
            unprocessed=sum(part.job.unprocessed for part in started) + len(left),
            **scope,
        )
        self._log("plan_job_finished", job_id, parts=len(parts), state=done.last.state)
        return done

    # INT-132

    def keep_watching(
        self,
        workspace_id: str,
        job_id: str,
        describe_of: DescribeOf,
        sink: BulkIngestSink,
        *,
        active_client: str | None,
        sleep: Callable[[float], None] | None = None,
    ) -> JobRecord:
        """Watch a reopened Bulk job, or a plan's job sent in parts, to its end and collect
        it, over ``sink``. Nothing is sent again and no part that never started is
        started. A part is watched through its plan's job."""
        scope = {"active_client": active_client}
        first = self._jobs.get(workspace_id, job_id, **scope)
        if first.header.api is not JobApi.BULK_INGEST:
            raise IngestInputError("This job is not a Bulk ingest job.")
        if first.header.parent_id is not None:
            raise JobNotSendableError(SendRefusal.PART)
        with self._jobs.running(workspace_id, job_id, **scope):
            parts = self._jobs.parts(workspace_id, job_id, **scope)
            runner = self._runner(sink, sleep)
            if not parts:
                self._watch_one(workspace_id, job_id, runner, describe_of, active_client)
            else:
                for part in parts:
                    current = self._jobs.get(workspace_id, part.header.id, **scope)
                    if current.last.state is JobState.APPROVED:
                        break
                    self._watch_one(
                        workspace_id, part.header.id, runner, describe_of, active_client
                    )
                    ended = self._jobs.get(workspace_id, part.header.id, **scope).last.state
                    if ended not in _ENDED:
                        break
                self._finish_plan_job(workspace_id, job_id, describe_of, active_client)
        return self._jobs.get(workspace_id, job_id, **scope)

    def _watch_one(
        self,
        workspace_id: str,
        job_id: str,
        runner: BulkIngestRun,
        describe_of: DescribeOf,
        active_client: str | None,
    ) -> None:
        scope = {"active_client": active_client}
        record = self._jobs.get(workspace_id, job_id, **scope)
        if record.last.state in _ENDED:
            return
        if never_uploaded(record):
            _, upload = self._sender.rebuild_bulk(workspace_id, job_id, describe_of, **scope)
            self._end_not_sent(workspace_id, job_id, upload.lineage, active_client)
            return
        if record.last.state not in _AT_SALESFORCE or record.job.remote_job_id is None:
            raise RowsMayHaveGoneError
        target, upload = self._sender.rebuild_bulk(workspace_id, job_id, describe_of, **scope)
        runner.resume(workspace_id, job_id, target, upload=upload, **scope)

    def _runner(self, sink: BulkIngestSink, sleep: Callable[[float], None] | None) -> BulkIngestRun:
        return self._sender.bulk_runner(sink, policy=self._policy, sleep=sleep)

    def _log(self, event: str, job_id: str, **fields: object) -> None:
        state = fields.pop("state", None)
        if isinstance(state, JobState):
            fields["state"] = Safe(state.value)
        log_event(self._logger, logging.INFO, f"recovery.{event}", job_id=Safe(job_id), **fields)


__all__ = ["BulkRecovery", "DescribeOf"]
