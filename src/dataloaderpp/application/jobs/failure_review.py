"""Review a finished job's failures in the Load Advisor (INT-131, §11.8, ADV-05, ADV-07).

``FailureReviewService`` reads one ended job's reconciliation (a load sent in parts as
one job) and groups its failed, rolled-back and unprocessed rows by error code and field,
with a fix suggestion per group from the fixed rule table. It reads only the result files
the workspace keeps; it never calls Salesforce and never changes a plan, recipe or
mapping (ADV-09). A group's rows can become a retry table, through the same retry the
Jobs page uses, so the rows held back are the same.

``FailureSummaries`` keeps the optional past-failure summaries. It listens to
reconciliations; while the Advisor setting ``advisor.past_failures`` is off it keeps
nothing and gives no warnings. A summary holds codes, field names and counts, never a
value or a row number. Clear deletes them for every workspace of the active client.

Logs carry IDs and counts only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Final

from dataloaderpp.application.jobs.reconcile import (
    ENDED,
    Reconciled,
    ReconcileService,
    RetryTable,
)
from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.failure_review import (
    FailureGrouping,
    FailureReview,
    FailureReviewNotEndedError,
    FailureReviewNothingError,
    FailureReviewPartError,
    FailureSummary,
    FailureSummaryStore,
    group_failures,
    summarize,
)
from dataloaderpp.core.models import ExecutionPlan, JobState, Operation
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.result_export import ResultExportNoResultsError

_LOGGER: Final = logging.getLogger("dataloaderpp.advisor.failures")

#: Reads the object a plan's mapping writes to: (workspace ID, plan, active client).
ObjectOf = Callable[[str, ExecutionPlan, str | None], str]


class FailureReviewService:
    """Group an ended job's failures with a fix suggestion per group."""

    def __init__(
        self,
        reconciler: ReconcileService,
        jobs: JobService,
        plans: PlanService,
        workspaces: WorkspaceService,
        *,
        object_of: ObjectOf,
        logger: logging.Logger | None = None,
    ) -> None:
        self._reconciler = reconciler
        self._jobs = jobs
        self._plans = plans
        self._workspaces = workspaces
        self._object_of = object_of
        self._logger = logger if logger is not None else _LOGGER

    def check(self, workspace_id: str, job_id: str, *, active_client: str | None) -> None:
        """Refuse a job that can't be reviewed: a part of a larger load, one that hasn't
        finished, or one whose results aren't on this computer."""
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        if record.header.parent_id is not None:
            raise FailureReviewPartError(record.header.parent_id)
        if record.last.state not in ENDED:
            raise FailureReviewNotEndedError
        parts = self._jobs.parts(workspace_id, job_id, active_client=active_client)
        started = [part for part in parts if part.last.state is not JobState.APPROVED]
        kept = [result for job in (record, *started) for result in job.results]
        if not kept:
            raise ResultExportNoResultsError
        try:
            for result in kept:
                self._workspaces.artifact_path(
                    workspace_id, result.artifact_id, active_client=active_client
                )
        except DataLoaderError as error:
            raise ResultExportNoResultsError from error

    def review(
        self,
        workspace_id: str,
        job_id: str,
        *,
        grouping: FailureGrouping = FailureGrouping.CODE_AND_FIELD,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> FailureReview:
        """The job's failures in groups, largest first, each with its rule and words."""
        self.check(workspace_id, job_id, active_client=active_client)
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        shown = self._plans.show(workspace_id, record.header.plan_id, active_client=active_client)
        reconciliation = self._reconciler.reconcile(
            workspace_id, job_id, target=target, upload=upload, active_client=active_client
        )
        object_name = (
            target.object
            if target is not None
            else self._object_of(workspace_id, shown.plan, active_client)
        )
        failed, groups = group_failures(reconciliation, grouping=grouping, object_name=object_name)
        if not failed:
            raise FailureReviewNothingError
        parts = self._jobs.parts(workspace_id, job_id, active_client=active_client)
        review = FailureReview(
            job_id=job_id,
            object=object_name,
            operation=shown.plan.operation,
            environment=shown.environment.alias,
            parts=len(parts),
            rows=len(reconciliation.rows),
            failed=failed,
            grouping=grouping,
            groups=groups,
        )
        log_event(
            self._logger,
            logging.INFO,
            "advisor.failures_reviewed",
            workspace_id=workspace_id,
            job_id=job_id,
            grouping=Safe(grouping.value),
            failed=failed,
            groups=len(groups),
        )
        return review

    def retry_group(
        self,
        workspace_id: str,
        job_id: str,
        code: str,
        field: str | None,
        *,
        grouping: FailureGrouping = FailureGrouping.CODE_AND_FIELD,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> RetryTable:
        """A retry table of one group's rows, through the Jobs page's retry, so saved and
        unknown rows are held back the same way. Nothing is sent."""
        review = self.review(
            workspace_id,
            job_id,
            grouping=grouping,
            target=target,
            upload=upload,
            active_client=active_client,
        )
        group = review.group(code, field)
        return self._reconciler.create_retry(
            workspace_id,
            job_id,
            only_rows=frozenset(group.input_rows),
            target=target,
            upload=upload,
            active_client=active_client,
        )


class FailureSummaries:
    """The optional past-failure summaries: kept and read only while the setting is on."""

    def __init__(
        self,
        store: FailureSummaryStore,
        workspaces: WorkspaceService,
        *,
        enabled: Callable[[], bool],
        object_of: ObjectOf,
        logger: logging.Logger | None = None,
    ) -> None:
        self._store = store
        self._workspaces = workspaces
        self._enabled = enabled
        self._object_of = object_of
        self._logger = logger if logger is not None else _LOGGER

    @property
    def enabled(self) -> bool:
        return self._enabled()

    def keep(self, event: Reconciled) -> None:
        """Keep a summary of a reconciled job that has failures, while the setting is on.
        A summary that can't be made or kept leaves the reconciliation as it was."""
        if not self._enabled():
            return
        workspace, plan = event.workspace, event.plan
        try:
            object_name = (
                event.target.object
                if event.target is not None
                else self._object_of(workspace.id, plan, event.active_client)
            )
            failed, groups = group_failures(event.reconciliation, object_name=object_name)
            if not failed:
                return
            review = FailureReview(
                job_id=event.record.header.id,
                object=object_name,
                operation=plan.operation,
                environment=event.environment,
                rows=len(event.reconciliation.rows),
                failed=failed,
                groups=groups,
            )
            summary = summarize(review, event.record.last.at)
            self._store.record_failure_summary(workspace.folder, summary)
        except (DataLoaderError, OSError) as error:
            log_event(
                self._logger,
                logging.WARNING,
                "advisor.failure_summary_skipped",
                workspace_id=workspace.id,
                job_id=event.record.header.id,
                error=Safe(type(error).__name__),
            )
            return
        log_event(
            self._logger,
            logging.INFO,
            "advisor.failure_summary_kept",
            workspace_id=workspace.id,
            job_id=event.record.header.id,
            failed=failed,
            groups=len(summary.groups),
        )

    def for_workspace(
        self, workspace_id: str | None, *, active_client: str | None
    ) -> tuple[FailureSummary, ...]:
        """A workspace's kept summaries, newest first; none while the setting is off."""
        if workspace_id is None or not self._enabled():
            return ()
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        return tuple(self._store.failure_summaries(workspace.folder))

    def latest(
        self,
        workspace_id: str | None,
        object_name: str,
        operation: Operation,
        *,
        active_client: str | None,
    ) -> FailureSummary | None:
        for summary in self.for_workspace(workspace_id, active_client=active_client):
            if summary.object.lower() == object_name.lower() and summary.operation is operation:
                return summary
        return None

    def kept(self, active_client: str | None) -> int:
        """How many summaries the active client's workspaces keep, setting on or off."""
        return sum(
            len(self._store.failure_summaries(workspace.folder))
            for workspace in self._workspaces.list(active_client, include_archived=True)
        )

    def clear(self, active_client: str | None) -> int:
        """Delete every kept summary in the active client's workspaces."""
        cleared = sum(
            self._store.clear_failure_summaries(workspace.folder)
            for workspace in self._workspaces.list(active_client, include_archived=True)
        )
        log_event(self._logger, logging.INFO, "advisor.failure_summaries_cleared", cleared=cleared)
        return cleared


__all__ = ["FailureReviewService", "FailureSummaries", "ObjectOf"]
