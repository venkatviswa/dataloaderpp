"""Reconcile an ended job, group its errors and make a retry table (INT-040, §11.3, AC-12).

The job must have ended: Succeeded, Partial, Failed or Unknown. Its result files are read
through the workspace service, which checks their checksums, and the planned rows are the
input row numbers of the plan's table. A Collections job is reconciled from its own files.
A Bulk job also needs the target and the upload rebuilt from the same frozen plan, because
Salesforce's files are matched to input rows by key; the upload's rows must be the plan
table's rows and its operation the plan's. A load sent in parts (INT-119) is reconciled
as one job: each part's files are matched to that part's rows, and the rows of parts never
started come from the plan's job's own unprocessed file.

A retry makes a table, never a plan or a job: a new ``DERIVED_RESTRICTED`` artifact whose
parent is the plan's table, holding only the rows certainly not in Salesforce, with their
input row numbers. The user can correct it with a recipe and then makes and approves a new
plan for it, so every plan check runs again on the new bytes. Nothing is sent from here.

Reveal (INT-042) reads chosen rows' values from the plan's table for the Jobs page, on this
computer only; its log line carries the job ID and a row count, never a value.

``detailed`` (INT-130) gives the same reconciliation with each row's created flag and
error texts, and the path of the plan's table, for saving results as files; the texts stay
in memory for that one save.

Logs carry IDs, counts and error codes only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.journal import JobApi, JobRecord, ResultKind
from dataloaderpp.core.models import (
    Artifact,
    Classification,
    ExecutionPlan,
    JobState,
    new_id,
    sha256_file,
)
from dataloaderpp.core.reconcile import (
    RETRY_STEP,
    BulkPartFiles,
    ErrorGroup,
    ReconcileFileError,
    ReconcileInputError,
    ReconcileNotEndedError,
    ReconcileNothingToRetryError,
    Reconciliation,
    ResultDetail,
    RetrySelection,
    RetryStore,
    RowOutcome,
    group_errors,
    reconcile_bulk,
    reconcile_bulk_parts,
    reconcile_collections,
    retry_rows,
)
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.workspace import ArtifactNotFoundError, StagedArtifact, Workspace
from dataloaderpp.engines.retry import read_rows, select_rows, table_rows
from dataloaderpp.engines.transforms import schema_hash

_LOGGER: Final = logging.getLogger("dataloaderpp.jobs.reconcile")
#: The job states a reconciliation reads.
ENDED: Final = frozenset({JobState.SUCCEEDED, JobState.PARTIAL, JobState.FAILED, JobState.UNKNOWN})


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class RetryTable:
    """The retry table and which rows went in or were held back."""

    table: Artifact
    selection: RetrySelection


@dataclass(frozen=True, slots=True)
class RevealedRows:
    """Chosen rows' values, for this computer's screen only: the columns, each row's input
    row number with its values, and how many more rows matched past the limit."""

    columns: tuple[str, ...]
    rows: tuple[tuple[int, tuple[str, ...]], ...]
    more: int


#: The most rows Reveal shows at once.
REVEAL_LIMIT: Final = 200


@dataclass(frozen=True, slots=True)
class DetailedRows:
    """An ended job's reconciliation with each row's created flag and error texts (INT-130),
    the job, its workspace and the path of its plan's table. The texts can quote values:
    this is for one save of results on this computer and is never logged."""

    workspace: Workspace
    record: JobRecord
    table: Path
    reconciliation: Reconciliation
    detail: ResultDetail
    parts: int

    def __repr__(self) -> str:
        return f"DetailedRows(job={self.record.header.id}, rows={len(self.reconciliation.rows)})"


@dataclass(frozen=True, slots=True)
class Reconciled:
    """An ended job just reconciled, for a listener such as the optional past-failure
    summaries (INT-131): the job, its plan, its workspace, the Bulk target when it has one,
    and one outcome per row. It holds no value and no message text."""

    workspace: Workspace
    record: JobRecord
    plan: ExecutionPlan
    environment: str
    target: IngestTarget | None
    reconciliation: Reconciliation
    active_client: str | None


@dataclass(frozen=True, slots=True)
class _Loaded:
    workspace: Workspace
    record: JobRecord
    table: Artifact
    reconciliation: Reconciliation


class ReconcileService:
    """Reconcile ended jobs in a workspace of the active client."""

    def __init__(
        self,
        jobs: JobService,
        plans: PlanService,
        workspaces: WorkspaceService,
        store: RetryStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
        on_reconciled: Callable[[Reconciled], None] | None = None,
    ) -> None:
        self._jobs = jobs
        self._plans = plans
        self._workspaces = workspaces
        self._store = store
        self._now = now
        self._logger = logger if logger is not None else _LOGGER
        self._on_reconciled = on_reconciled

    # Reading

    def _table(self, workspace: Workspace, artifact_id: str, active_client: str | None) -> Artifact:
        for artifact in self._workspaces.list_artifacts(workspace.id, active_client=active_client):
            if artifact.id == artifact_id:
                return artifact
        raise ArtifactNotFoundError

    def _planned_rows(
        self, workspace: Workspace, table: Artifact, active_client: str | None
    ) -> tuple[int, ...]:
        return table_rows(
            self._workspaces.artifact_path(workspace.id, table.id, active_client=active_client)
        )

    def _files(
        self, workspace: Workspace, record: JobRecord, active_client: str | None
    ) -> dict[ResultKind, bytes]:
        files: dict[ResultKind, bytes] = {}
        for result in record.results:
            if result.kind in files:
                raise ReconcileFileError("The job keeps more than one result file of one kind.")
            files[result.kind] = self._workspaces.read_artifact(
                workspace.id, result.artifact_id, active_client=active_client
            )
        return files

    def _part_files(
        self,
        workspace: Workspace,
        split: tuple[JobRecord, ...],
        upload: IngestUpload,
        own: dict[ResultKind, bytes],
        active_client: str | None,
    ) -> tuple[BulkPartFiles, ...]:
        """Each part's rows and files for a load sent in parts (INT-119). The joined upload
        holds the parts in order, so each part's rows are its slice of the upload; the
        rows of parts never started are in the plan's job's own unprocessed file."""
        if sum(part.header.expected for part in split) != len(upload.lineage):
            raise ReconcileInputError("The upload's rows are not the rows of the job's parts.")
        found: list[BulkPartFiles] = []
        never: list[int] = []
        start = 0
        for part in split:
            rows = upload.lineage[start : start + part.header.expected]
            start += part.header.expected
            if part.last.state is JobState.APPROVED:
                never.extend(rows)
                continue
            files = self._files(workspace, part, active_client)
            found.append(
                BulkPartFiles(
                    rows=rows,
                    success=files.get(ResultKind.SUCCESS),
                    failure=files.get(ResultKind.FAILURE),
                    unprocessed=files.get(ResultKind.UNPROCESSED),
                )
            )
        if never:
            unprocessed = own.get(ResultKind.UNPROCESSED)
            found.append(BulkPartFiles(rows=tuple(never), unprocessed=unprocessed))
        return tuple(found)

    def _load(
        self,
        workspace_id: str,
        job_id: str,
        target: IngestTarget | None,
        upload: IngestUpload | None,
        active_client: str | None,
        detail: ResultDetail | None = None,
    ) -> _Loaded:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        record = self._jobs.get(workspace.id, job_id, active_client=active_client)
        if record.last.state not in ENDED:
            raise ReconcileNotEndedError
        plan = self._plans.show(workspace.id, record.header.plan_id, active_client=active_client)
        table = self._table(workspace, plan.plan.artifact_id, active_client)
        planned = self._planned_rows(workspace, table, active_client)
        files = self._files(workspace, record, active_client)
        parts = (
            files.get(ResultKind.SUCCESS),
            files.get(ResultKind.FAILURE),
            files.get(ResultKind.UNPROCESSED),
        )
        if record.header.api is JobApi.REST_COLLECTIONS:
            if target is not None or upload is not None:
                raise ReconcileInputError(
                    "A Collections job is reconciled from its own result files; it takes no "
                    "target or upload."
                )
            reconciliation = reconcile_collections(planned, *parts, detail=detail)
        else:
            if target is None or upload is None:
                raise ReconcileInputError(
                    "A Bulk job needs the target and the upload rebuilt from its plan."
                )
            if target.operation is not plan.plan.operation:
                raise ReconcileInputError("The write operation is not the one the plan approved.")
            if sorted(upload.lineage) != sorted(planned):
                raise ReconcileInputError("The upload's rows are not the rows of the plan's table.")
            split = self._jobs.parts(workspace.id, job_id, active_client=active_client)
            if split:
                reconciliation = reconcile_bulk_parts(
                    target,
                    upload,
                    self._part_files(workspace, split, upload, files, active_client),
                    detail=detail,
                )
            else:
                reconciliation = reconcile_bulk(target, upload, *parts, detail=detail)
        self._log_done(workspace, record, reconciliation)
        if self._on_reconciled is not None and not record.header.is_part:
            self._on_reconciled(
                Reconciled(
                    workspace=workspace,
                    record=record,
                    plan=plan.plan,
                    environment=plan.environment.alias,
                    target=target,
                    reconciliation=reconciliation,
                    active_client=active_client,
                )
            )
        return _Loaded(workspace, record, table, reconciliation)

    def _log_done(self, workspace: Workspace, record: JobRecord, rec: Reconciliation) -> None:
        log_event(
            self._logger,
            logging.INFO,
            "reconcile.done",
            workspace_id=workspace.id,
            job_id=record.header.id,
            api=Safe(record.header.api.value),
            state=Safe(record.last.state.value),
            committed=rec.count(RowOutcome.COMMITTED),
            failed=rec.count(RowOutcome.FAILED),
            rolled_back=rec.count(RowOutcome.ROLLED_BACK),
            unprocessed=rec.count(RowOutcome.UNPROCESSED),
            unknown=rec.count(RowOutcome.UNKNOWN),
            ambiguous=rec.ambiguous,
            unmatched=rec.unmatched,
        )

    # Queries

    def reconcile(
        self,
        workspace_id: str,
        job_id: str,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> Reconciliation:
        """One outcome per planned row of an ended job."""
        return self._load(workspace_id, job_id, target, upload, active_client).reconciliation

    def errors(
        self,
        workspace_id: str,
        job_id: str,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> tuple[ErrorGroup, ...]:
        """The job's failed and rolled-back rows grouped by field and error code."""
        return group_errors(
            self.reconcile(
                workspace_id, job_id, target=target, upload=upload, active_client=active_client
            )
        )

    def detailed(
        self,
        workspace_id: str,
        job_id: str,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> DetailedRows:
        """An ended job's rows with their created flags and error texts and its plan's
        table (INT-130), for saving results as files on this computer."""
        detail = ResultDetail()
        loaded = self._load(workspace_id, job_id, target, upload, active_client, detail)
        source = self._workspaces.artifact_path(
            loaded.workspace.id, loaded.table.id, active_client=active_client
        )
        split = self._jobs.parts(loaded.workspace.id, job_id, active_client=active_client)
        return DetailedRows(
            workspace=loaded.workspace,
            record=loaded.record,
            table=source,
            reconciliation=loaded.reconciliation,
            detail=detail,
            parts=len(split),
        )

    def reveal(
        self,
        workspace_id: str,
        job_id: str,
        rows: tuple[int, ...],
        *,
        limit: int = REVEAL_LIMIT,
        active_client: str | None,
    ) -> RevealedRows:
        """The values of an ended job's chosen rows, read from its plan's table. Nothing
        leaves this computer; the log names the job and counts the rows."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        record = self._jobs.get(workspace.id, job_id, active_client=active_client)
        if record.last.state not in ENDED:
            raise ReconcileNotEndedError
        plan = self._plans.show(workspace.id, record.header.plan_id, active_client=active_client)
        table = self._table(workspace, plan.plan.artifact_id, active_client)
        source = self._workspaces.artifact_path(workspace.id, table.id, active_client=active_client)
        columns, values, more = read_rows(source, rows, limit=limit)
        log_event(
            self._logger,
            logging.INFO,
            "reconcile.revealed",
            workspace_id=workspace.id,
            job_id=job_id,
            rows=len(values),
            more=more,
        )
        return RevealedRows(columns=columns, rows=values, more=more)

    # Commands

    def create_retry(
        self,
        workspace_id: str,
        job_id: str,
        *,
        codes: frozenset[str] | None = None,
        only_rows: frozenset[int] | None = None,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        active_client: str | None,
    ) -> RetryTable:
        """A new table of the rows certainly not in Salesforce (failed with one of
        ``codes`` when given, rolled back or unprocessed), or only those of ``only_rows``, one
        group of the Advisor's failure review (INT-131). Nothing is sent."""
        loaded = self._load(workspace_id, job_id, target, upload, active_client)
        workspace = loaded.workspace
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        selection = retry_rows(loaded.reconciliation, codes, rows=only_rows)
        if not selection.rows:
            raise ReconcileNothingToRetryError
        token = new_id("rty")
        with self._store.database(workspace.folder):
            source = self._workspaces.artifact_path(
                workspace.id, loaded.table.id, active_client=active_client
            )
            output = self._store.scratch(workspace.folder) / f"{token}-out.parquet"
            try:
                rows = select_rows(source, output, selection.rows)
                table = parse_contract(
                    Artifact,
                    {
                        "id": new_id("art"),
                        "dataset_id": loaded.table.dataset_id,
                        "classification": Classification.DERIVED_RESTRICTED,
                        "sha256": sha256_file(output),
                        "schema_hash": schema_hash(output),
                        "row_count": rows,
                        "parent_id": loaded.table.id,
                        "step_version": RETRY_STEP,
                        "created_at": self._now(),
                    },
                )
                self._workspaces.add_artifacts(
                    workspace.id, (StagedArtifact(table, output),), active_client=active_client
                )
            finally:
                output.unlink(missing_ok=True)
        log_event(
            self._logger,
            logging.INFO,
            "reconcile.retry_created",
            workspace_id=workspace.id,
            job_id=job_id,
            plan_id=loaded.record.header.plan_id,
            artifact_id=table.id,
            parent_id=loaded.table.id,
            rows=rows,
            held=len(selection.held),
            codes=Safe(",".join(sorted(codes))) if codes else None,
        )
        return RetryTable(table=table, selection=selection)


__all__ = [
    "ENDED",
    "REVEAL_LIMIT",
    "DetailedRows",
    "ReconcileService",
    "RetryTable",
    "RevealedRows",
]
