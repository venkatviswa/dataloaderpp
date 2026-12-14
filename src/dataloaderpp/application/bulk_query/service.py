"""Bulk query service (INT-039, §9.3, EXP-01): run a query job into a workspace table.

The service refuses an archived workspace before anything is sent, creates the job, polls
it with the policy's doubling delays and aborts it in Salesforce when the wait runs out. It
then streams every result page into the CSV import: the header once, each later page
checked to carry the same header, and the page counts checked against the job's records
processed before anything is stored. The result is a restricted source and table pair,
like an imported file. Log lines carry the job ID, the operation and counts, never the
SOQL: a WHERE clause can hold client data.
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
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError

_LOGGER: Final = logging.getLogger("dataloaderpp.bulk_query")
#: Bulk 2.0 results are UTF-8 CSV with a comma and LF line endings, as the job asked.
RESULT_CSV: Final = CsvOptions()


@dataclass(frozen=True, slots=True)
class QueryExport:
    """What a query job produced. ``source`` and ``table`` are none when it found nothing."""

    job_id: str
    operation: QueryOperation
    pages: int
    rows: int
    source: Artifact | None
    table: Artifact | None


class BulkQueryService:
    def __init__(
        self,
        source: BulkQuerySource,
        workspaces: WorkspaceService,
        imports: ImportService,
        *,
        policy: QueryPolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        logger: logging.Logger | None = None,
    ) -> None:
        self._source = source
        self._workspaces = workspaces
        self._imports = imports
        self._policy = policy if policy is not None else QueryPolicy()
        self._clock = clock
        self._sleep = sleep
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, job: QueryJob, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"bulk_query.{event}", job_id=Safe(job.id), **fields)

    def _wait(self, job: QueryJob) -> QueryJob:
        started = self._clock()
        delays = poll_delays(self._policy)
        while True:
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
            self._sleep(delay)

    def _pages(self, job: QueryJob, request: QueryRequest, pages: list[int]) -> Iterator[bytes]:
        header: bytes | None = None
        records = 0
        locator: str | None = None
        while True:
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
        self, workspace_id: str, request: QueryRequest, *, active_client: str | None
    ) -> QueryExport:
        """Run ``request`` as a Bulk 2.0 query job and keep the result in the workspace."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        job = self._source.create(request)
        self._log("created", job, operation=Safe(request.operation.value))
        job = self._wait(job)
        pages = [0]
        source: Artifact | None = None
        table: Artifact | None = None
        rows = 0
        if job.records_processed:
            imported = self._imports.import_csv_stream(
                workspace.id,
                self._pages(job, request, pages),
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
        )
