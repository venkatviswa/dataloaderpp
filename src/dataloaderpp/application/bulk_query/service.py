"""Bulk query service (INT-039, §9.3, EXP-01): run a query job into a workspace table.

The service refuses an archived workspace before anything is sent, creates the job, polls
it with the policy's doubling delays and aborts it in Salesforce when the wait runs out. It
then streams every result page into the CSV import: the header once, each later page
checked to carry the same header, and the page counts checked against the job's records
processed before anything is stored. The result is a restricted source and table pair,
like an imported file. Log lines carry the job ID, the operation and counts, never the
SOQL: a WHERE clause can hold client data.

INT-123: the Query tool and `dlpp query --bulk` start it. The Bulk gate refuses what a
query job can't run before anything else, so a refused query costs no job. Progress is
reported after the create, each status and each page; a cancel while the job runs aborts it
in Salesforce, and a cancel while its pages are read stops before the next page. Either
way nothing is kept.

Board 44 (Venkat's yes, Dec 26): in a strict privacy workspace the ended job is deleted at
Salesforce, only once every result page is kept in the workspace. A failed delete is a
warning in the result; the query's outcome stands. Nothing else on the query side changes
anything at Salesforce.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Final

from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_query import (
    BulkQuerySource,
    QueryIncompleteError,
    QueryJob,
    QueryJobAbortedError,
    QueryJobFailedError,
    QueryJobState,
    QueryOperation,
    QueryPolicy,
    QueryRequest,
    QueryResponseInvalidError,
    QueryTimeoutError,
    poll_delays,
)
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.soql import check_bulk
from dataloaderpp.core.workspace import check_environment_scope

_LOGGER: Final = logging.getLogger("dataloaderpp.bulk_query")
#: Bulk 2.0 results are UTF-8 CSV with a comma and LF line endings, as the job asked.
RESULT_CSV: Final = CsvOptions()
#: The longest wait between two cancel checks while a cancellable job is polled.
CANCEL_SLICE_SECONDS: Final = 0.5
CANCELLED_RUNNING: Final = (
    "You cancelled the query job, so it was stopped in Salesforce. Nothing was kept."
)
CANCELLED_READING: Final = "You cancelled while the result files were read. Nothing was kept."


def _never() -> bool:
    return False


@dataclass(frozen=True, slots=True)
class QueryProgress:
    """Where a running query job stands (INT-123): its last status and the result pages
    read so far. ``next_check`` is the wait before the next status, while it runs."""

    job: QueryJob
    pages: int
    next_check: float | None = None


@dataclass(frozen=True, slots=True)
class QueryExport:
    """What a query job produced. ``source`` and ``table`` are none when it found nothing."""

    job_id: str
    operation: QueryOperation
    pages: int
    rows: int
    source: Artifact | None
    table: Artifact | None
    #: Whether Salesforce split the job into chunks, when its last status said (INT-123).
    pk_chunking: bool | None = None
    #: Board 44: True when the job was deleted at Salesforce after its results were kept,
    #: False when that delete failed, none when no delete was asked (not a strict workspace).
    remote_deleted: bool | None = None


class BulkQueryService:
    def __init__(
        self,
        source: BulkQuerySource,
        workspaces: WorkspaceService,
        imports: ImportService,
        *,
        client_id: str,
        policy: QueryPolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        logger: logging.Logger | None = None,
    ) -> None:
        self._source = source
        self._workspaces = workspaces
        self._imports = imports
        self._client_id = client_id
        self._policy = policy if policy is not None else QueryPolicy()
        self._clock = clock
        self._sleep = sleep
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, job: QueryJob, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"bulk_query.{event}", job_id=Safe(job.id), **fields)

    def _cancel(self, job: QueryJob) -> QueryJobAbortedError:
        self._source.abort(job.id)
        self._log("cancelled", job, state=Safe(job.state.value))
        return QueryJobAbortedError(CANCELLED_RUNNING)

    def _pause(self, delay: float, cancelled: Callable[[], bool]) -> bool:
        """Sleep ``delay``; with a cancel check, in slices, and true once it is cancelled."""
        if cancelled is _never:
            self._sleep(delay)
            return False
        left = delay
        while left > 0:
            if cancelled():
                return True
            step = min(left, CANCEL_SLICE_SECONDS)
            self._sleep(step)
            left -= step
        return cancelled()

    def _wait(
        self,
        job: QueryJob,
        progress: Callable[[QueryProgress], None],
        cancelled: Callable[[], bool],
    ) -> QueryJob:
        started = self._clock()
        delays = poll_delays(self._policy)
        while True:
            if cancelled():
                raise self._cancel(job)
            job = self._source.status(job.id)
            if job.state is QueryJobState.JOB_COMPLETE:
                return job
            if job.state is QueryJobState.FAILED:
                self._log("ended", job, state=Safe(job.state.value))
                raise QueryJobFailedError("Salesforce reports that the query job failed.")
            if job.state is QueryJobState.ABORTED:
                self._log("ended", job, state=Safe(job.state.value))
                raise QueryJobAbortedError("The query job was aborted in Salesforce.")
            delay = next(delays)
            if self._clock() - started + delay > self._policy.timeout_seconds:
                self._source.abort(job.id)
                self._log("timed_out", job, state=Safe(job.state.value))
                raise QueryTimeoutError(
                    "The query job did not finish in time, so it was aborted in Salesforce."
                )
            progress(QueryProgress(job=job, pages=0, next_check=delay))
            if self._pause(delay, cancelled):
                raise self._cancel(job)

    def _pages(
        self,
        job: QueryJob,
        request: QueryRequest,
        pages: list[int],
        progress: Callable[[QueryProgress], None],
        cancelled: Callable[[], bool],
    ) -> Iterator[bytes]:
        header: bytes | None = None
        records = 0
        locator: str | None = None
        while True:
            if cancelled():
                self._log("cancelled", job, state=Safe("reading"), pages=pages[0])
                raise QueryJobAbortedError(CANCELLED_READING)
            if pages[0] >= self._policy.max_pages:
                raise QueryIncompleteError(
                    f"The result has more than {self._policy.max_pages} pages; nothing was kept."
                )
            page = self._source.page(job.id, locator, request.page_size)
            pages[0] += 1
            if len(page.body) > self._policy.max_page_bytes:
                raise QueryResponseInvalidError(
                    f"A result page is larger than {self._policy.max_page_bytes} bytes."
                )
            first, _, rest = page.body.partition(b"\n")
            if header is None:
                header, chunk = first, page.body
            elif first != header:
                raise QueryResponseInvalidError(
                    "A result page has other columns than the first page; nothing was kept."
                )
            else:
                chunk = rest
            if chunk and not chunk.endswith(b"\n"):
                chunk += b"\n"
            yield chunk
            progress(QueryProgress(job=job, pages=pages[0]))
            records += page.records
            locator = page.locator
            if locator is None:
                break
        if records != job.records_processed:
            raise QueryIncompleteError(
                f"The result pages hold {records} records but the job processed "
                f"{job.records_processed}; nothing was kept."
            )

    def run(
        self,
        workspace_id: str,
        request: QueryRequest,
        *,
        active_client: str | None,
        compound_fields: frozenset[str] = frozenset(),
        on_progress: Callable[[QueryProgress], None] | None = None,
        cancelled: Callable[[], bool] = _never,
    ) -> QueryExport:
        """Run ``request`` as a Bulk 2.0 query job and keep the result in the workspace,
        which must be one of the environment's client's (ENV-09). ``compound_fields`` are the FROM object's address and location fields, casefolded,
        for the Bulk gate."""
        check_bulk(request.soql, compound_fields)
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        check_environment_scope(workspace.client_id, self._client_id)
        if not workspace.active:
            raise RegistryArchivedError("workspace")

        def progress(update: QueryProgress) -> None:
            if on_progress is not None:
                on_progress(update)

        job = self._source.create(request)
        self._log("created", job, operation=Safe(request.operation.value))
        progress(QueryProgress(job=job, pages=0))
        job = self._wait(job, progress, cancelled)
        progress(QueryProgress(job=job, pages=0))
        pages = [0]
        source: Artifact | None = None
        table: Artifact | None = None
        rows = 0
        if job.records_processed:
            imported = self._imports.import_csv_stream(
                workspace.id,
                self._pages(job, request, pages, progress, cancelled),
                RESULT_CSV,
                active_client=active_client,
            )
            source, table, rows = imported.source, imported.table, imported.rows
        self._log(
            "stored",
            job,
            operation=Safe(request.operation.value),
            pages=pages[0],
            rows=rows,
            table_artifact_id=Safe(table.id) if table is not None else None,
        )
        return QueryExport(
            job_id=job.id,
            operation=request.operation,
            pages=pages[0],
            rows=rows,
            source=source,
            table=table,
            pk_chunking=job.pk_chunking,
            remote_deleted=self._clean_up(job, workspace.id, active_client),
        )

    def _clean_up(self, job: QueryJob, workspace_id: str, active_client: str | None) -> bool | None:
        """Board 44: in a strict privacy workspace, delete the ended job at Salesforce now
        that every result page is kept. Returns none when no delete was asked."""
        if not self._workspaces.strict(workspace_id, active_client=active_client):
            return None
        try:
            self._source.delete(job.id)
        except (DataLoaderError, OSError) as error:
            log_event(
                self._logger,
                logging.WARNING,
                "bulk_query.delete_failed",
                job_id=Safe(job.id),
                reason=Safe(getattr(error, "code", type(error).__name__)),
            )
            return False
        self._log("deleted_at_salesforce", job)
        return True
