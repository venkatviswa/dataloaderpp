"""Save a finished job's results as files (INT-130, SPEC §11.3, LDS-06).

``ResultExport`` saves an ended job's successes (input row, Salesforce ID, created) or its
failures (input row, the columns that were sent, error code and Salesforce's message; rows
never processed as ``UNPROCESSED``) to a file the user chose, as CSV or an Excel workbook.
Rows come from the job's reconciliation (INT-040), so a Bulk job's results are matched to
input rows the way the Jobs page and ``dlpp job errors`` match them, across every part
(INT-119). Rows whose outcome is unknown go in neither file and are counted.

Both files hold record values. They go only where the user saves them: the app keeps no
copy, records no path, and logs the job, the kind, the format and the counts only.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Final

from dataloaderpp.application.jobs.reconcile import ENDED, DetailedRows, ReconcileService
from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import ReconcileNotEndedError, RowOutcome
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.result_export import (
    ROLLED_BACK_CODE,
    UNPROCESSED_CODE,
    UNPROCESSED_MESSAGE,
    ResultCounts,
    ResultExportArchivedError,
    ResultExportEmptyError,
    ResultExportNoResultsError,
    ResultExportRunningError,
    ResultFileKind,
    ResultFormat,
    SavedResults,
    result_counts,
)
from dataloaderpp.engines.result_export import write_failures, write_successes

_LOGGER: Final = logging.getLogger("dataloaderpp.jobs.export")


def failure_rows(found: DetailedRows) -> list[tuple[int, str, str]]:
    """Each failed, rolled-back or unprocessed row with its error codes and Salesforce's
    messages, in row order."""
    rows: list[tuple[int, str, str]] = []
    for result in found.reconciliation.rows:
        if result.outcome is RowOutcome.UNPROCESSED:
            rows.append((result.row, UNPROCESSED_CODE, UNPROCESSED_MESSAGE))
        elif result.outcome in (RowOutcome.FAILED, RowOutcome.ROLLED_BACK):
            codes = "; ".join(error.code for error in result.errors)
            if not codes and result.outcome is RowOutcome.ROLLED_BACK:
                codes = ROLLED_BACK_CODE
            messages = " | ".join(found.detail.messages.get(result.row, ()))
            rows.append((result.row, codes, messages))
    return rows


def success_rows(found: DetailedRows) -> list[tuple[int, str, bool | None]]:
    """Each committed row with its Salesforce ID and whether it was created, in row order."""
    return [
        (result.row, result.record_id, found.detail.created.get(result.row))
        for result in found.reconciliation.rows
        if result.outcome is RowOutcome.COMMITTED and result.record_id is not None
    ]


class ResultExport:
    """Save an ended job's successes or failures to a file on this computer."""

    def __init__(
        self,
        reconciler: ReconcileService,
        jobs: JobService,
        workspaces: WorkspaceService,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self._reconciler = reconciler
        self._jobs = jobs
        self._workspaces = workspaces
        self._logger = logger if logger is not None else _LOGGER

    def check(self, workspace_id: str, job_id: str, *, active_client: str | None) -> None:
        """Refuse a job whose results can't be saved: its workspace is archived, it hasn't
        finished, or Salesforce's results aren't on this computer."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise ResultExportArchivedError
        record = self._jobs.get(workspace.id, job_id, active_client=active_client)
        if record.last.state not in ENDED:
            raise ResultExportRunningError
        parts = self._jobs.parts(workspace.id, job_id, active_client=active_client)
        started = [part for part in parts if part.last.state is not JobState.APPROVED]
        kept = [result for job in (record, *started) for result in job.results]
        if not kept:
            raise ResultExportNoResultsError
        try:
            for result in kept:
                self._workspaces.artifact_path(
                    workspace.id, result.artifact_id, active_client=active_client
                )
        except DataLoaderError as error:
            raise ResultExportNoResultsError from error

    def _detailed(
        self,
        workspace_id: str,
        job_id: str,
        target: IngestTarget | None,
        upload: IngestUpload | None,
        active_client: str | None,
    ) -> DetailedRows:
        self.check(workspace_id, job_id, active_client=active_client)
        try:
            return self._reconciler.detailed(
                workspace_id, job_id, target=target, upload=upload, active_client=active_client
            )
        except ReconcileNotEndedError as error:
            raise ResultExportRunningError from error

    def counts(
        self,
        workspace_id: str,
        job_id: str,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> ResultCounts:
        """How many rows each results file would hold."""
        found = self._detailed(workspace_id, job_id, target, upload, active_client)
        return result_counts(found.reconciliation)

    def save(
        self,
        workspace_id: str,
        job_id: str,
        kind: ResultFileKind,
        out: Path,
        fmt: ResultFormat,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        overwrite: bool = False,
        active_client: str | None,
    ) -> SavedResults:
        """Write the job's ``kind`` rows to ``out`` as ``fmt``."""
        found = self._detailed(workspace_id, job_id, target, upload, active_client)
        if kind is ResultFileKind.SUCCESSES:
            successes = success_rows(found)
            if not successes:
                raise ResultExportEmptyError(kind)
            rows = write_successes(successes, out, fmt, overwrite=overwrite)
        else:
            failures = failure_rows(found)
            if not failures:
                raise ResultExportEmptyError(kind)
            rows = write_failures(found.table, failures, out, fmt, overwrite=overwrite)
        saved = SavedResults(
            kind=kind,
            format=fmt,
            rows=rows,
            parts=found.parts,
            unknown=found.reconciliation.count(RowOutcome.UNKNOWN),
        )
        log_event(
            self._logger,
            logging.INFO,
            "results.saved",
            workspace_id=found.workspace.id,
            job_id=found.record.header.id,
            kind=Safe(kind.value),
            format=Safe(fmt.value),
            rows=rows,
            unknown=saved.unknown,
        )
        return saved


__all__ = ["ResultExport", "failure_rows", "success_rows"]
