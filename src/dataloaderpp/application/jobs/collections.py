"""Run one REST Collections job through the journal (INT-037, §11.2, §11.3, T-09).

``CollectionsRun.run`` checks everything it can before a request goes out: the job is a
REST Collections job, the target's operation is the plan's, and the requests cover every
expected row exactly once. Then ``begin_submit`` is written, so the job can never be sent
again, and the requests go out one at a time. The job stays in Submitting while they do:
a crash there is recovered as Unknown (INT-036), never as something to send again.

When every request was answered the job moves to Running (its handle is a local reference,
since Collections gives none), then Collecting; the success, failure and unprocessed rows
are kept as result files and the counts decide Succeeded, Partial or Failed.

A refusal of a whole request, or access denied, stops the run: that request's rows are
failed with the code and the rest stay unprocessed. An unknown outcome stops it too: the
job moves to Unknown, the rows already answered and the rows never sent are kept, and the
lost request's rows are in no result file, so the counts do not add up and the job stays
Unknown until it is reconciled (INT-040). Nothing is resent. The log carries IDs, request
numbers, counts and status codes only.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.core.collections import (
    CollectionsAccessDeniedError,
    CollectionsInputError,
    CollectionsOutcomeUnknownError,
    CollectionsRefusedError,
    CollectionsRequest,
    CollectionsSink,
    CollectionsTarget,
    RecordError,
    RecordOutcome,
    RecordStatus,
    result_csv,
    unprocessed_csv,
)
from dataloaderpp.core.journal import JobApi, ResultKind
from dataloaderpp.core.models import Job
from dataloaderpp.core.redaction import Safe, log_event

_LOGGER = logging.getLogger("dataloaderpp.jobs.collections")

HANDLE_PREFIX: Final = "rest-"
REFUSED_MESSAGE: Final = "Salesforce refused the whole request; none of its records were saved."


@dataclass(frozen=True, slots=True)
class CollectionsRunResult:
    """How a run ended. ``unknown`` rows are in no result file; ``stopped_by`` is the error
    code that stopped the run early, if one did."""

    job: Job
    committed: int
    failed: int
    rolled_back: int
    unprocessed: int
    unknown: int
    stopped_by: str | None


def _refused_code(error: CollectionsRefusedError | CollectionsAccessDeniedError) -> str:
    if isinstance(error, CollectionsRefusedError) and error.error_code:
        return error.error_code
    return f"HTTP_{error.status}"


class CollectionsRun:
    """Send an approved job's Collections requests, keeping the journal up to date."""

    def __init__(
        self,
        jobs: JobService,
        plans: PlanService,
        sink: CollectionsSink,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self._jobs = jobs
        self._plans = plans
        self._sink = sink
        self._logger = logger if logger is not None else _LOGGER

    def _check(
        self,
        workspace_id: str,
        job_id: str,
        target: CollectionsTarget,
        requests: Sequence[CollectionsRequest],
        active_client: str | None,
    ) -> None:
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        if record.header.api is not JobApi.REST_COLLECTIONS:
            raise CollectionsInputError("This job is not a REST Collections job.")
        view = self._plans.show(workspace_id, record.header.plan_id, active_client=active_client)
        if view.plan.operation is not target.operation:
            raise CollectionsInputError("The write operation is not the one the plan approved.")
        rows = [row for request in requests for row in request.lineage]
        if not rows or len(rows) != len(set(rows)) or len(rows) != record.header.expected:
            raise CollectionsInputError("The requests do not cover every planned row exactly once.")

    def run(
        self,
        workspace_id: str,
        job_id: str,
        target: CollectionsTarget,
        requests: Sequence[CollectionsRequest],
        *,
        active_client: str | None,
    ) -> CollectionsRunResult:
        self._check(workspace_id, job_id, target, requests, active_client)
        self._jobs.begin_submit(workspace_id, job_id, active_client=active_client)
        outcomes: list[RecordOutcome] = []
        unprocessed: list[int] = []
        unknown = 0
        stopped_by: str | None = None
        lost = False
        for number, request in enumerate(requests, start=1):
            if stopped_by is not None:
                unprocessed.extend(request.lineage)
                continue
            try:
                batch = self._sink.send(target, request)
            except CollectionsOutcomeUnknownError as error:
                lost = True
                unknown = len(request.lineage)
                stopped_by = error.code
                self._log("stopped", job_id, request=number, reason=Safe(error.code))
                continue
            except (CollectionsRefusedError, CollectionsAccessDeniedError) as error:
                code = _refused_code(error)
                problem = RecordError(status_code=code, message=REFUSED_MESSAGE)
                outcomes.extend(
                    RecordOutcome(row=row, status=RecordStatus.FAILED, errors=(problem,))
                    for row in request.lineage
                )
                stopped_by = error.code
                self._log("stopped", job_id, request=number, reason=Safe(error.code))
                continue
            except CollectionsInputError as error:
                unprocessed.extend(request.lineage)
                stopped_by = error.code
                self._log("stopped", job_id, request=number, reason=Safe(error.code))
                continue
            if tuple(outcome.row for outcome in batch.outcomes) != request.lineage:
                lost = True
                unknown = len(request.lineage)
                stopped_by = CollectionsOutcomeUnknownError.code
                self._log("stopped", job_id, request=number, reason=Safe(stopped_by))
                continue
            outcomes.extend(batch.outcomes)
            self._log(
                "answered",
                job_id,
                request=number,
                records=len(request.lineage),
                committed=batch.count(RecordStatus.COMMITTED),
                failed=batch.count(RecordStatus.FAILED),
                rolled_back=batch.count(RecordStatus.ROLLED_BACK),
            )
        return self._close(
            workspace_id, job_id, outcomes, unprocessed, unknown, stopped_by, lost, active_client
        )

    def _close(
        self,
        workspace_id: str,
        job_id: str,
        outcomes: list[RecordOutcome],
        unprocessed: list[int],
        unknown: int,
        stopped_by: str | None,
        lost: bool,
        active_client: str | None,
    ) -> CollectionsRunResult:
        if lost:
            self._jobs.response_lost(workspace_id, job_id, active_client=active_client)
        else:
            self._jobs.submitted(
                workspace_id, job_id, HANDLE_PREFIX + job_id, active_client=active_client
            )
        self._jobs.collecting(workspace_id, job_id, active_client=active_client)
        committed = [o for o in outcomes if o.status is RecordStatus.COMMITTED]
        not_saved = [o for o in outcomes if o.status is not RecordStatus.COMMITTED]
        files = (
            (ResultKind.SUCCESS, result_csv(committed), len(committed)),
            (ResultKind.FAILURE, result_csv(not_saved), len(not_saved)),
            (ResultKind.UNPROCESSED, unprocessed_csv(unprocessed), len(unprocessed)),
        )
        for kind, content, rows in files:
            if rows:
                self._jobs.store_result(
                    workspace_id, job_id, kind, content, rows=rows, active_client=active_client
                )
        record = self._jobs.finish(
            workspace_id,
            job_id,
            succeeded=len(committed),
            failed=len(not_saved),
            unprocessed=len(unprocessed),
            active_client=active_client,
        )
        rolled_back = sum(1 for o in not_saved if o.status is RecordStatus.ROLLED_BACK)
        result = CollectionsRunResult(
            job=record.job,
            committed=len(committed),
            failed=len(not_saved) - rolled_back,
            rolled_back=rolled_back,
            unprocessed=len(unprocessed),
            unknown=unknown,
            stopped_by=stopped_by,
        )
        self._log(
            "finished",
            job_id,
            state=Safe(record.job.state.value),
            committed=result.committed,
            failed=result.failed,
            rolled_back=result.rolled_back,
            unprocessed=result.unprocessed,
            unknown=result.unknown,
        )
        return result

    def _log(self, event: str, job_id: str, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"collections.{event}", job_id=Safe(job_id), **fields)


__all__ = ["HANDLE_PREFIX", "CollectionsRun", "CollectionsRunResult"]
