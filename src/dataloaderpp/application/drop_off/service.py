"""Trace a table, or the table a job loaded, back to its import (INT-133, §5, §11.3).

The trace reads only what the workspace already keeps: the import records, the transform
and recipe run records, the manifests of tables kept from a validation run and, for an
ended job, its reconciliation (INT-040). It walks from the table up its parents to the
import, then turns each step into a stage step, oldest first. A retry table starts a new
trace: rows before it belong to the earlier job. A step with no record is shown with its
row counts and no reason, so its rows count as unexplained.

Nothing is written and nothing is sent. Logs carry IDs and counts only.
"""

from __future__ import annotations

import logging
from itertools import pairwise
from typing import Final, Protocol

from dataloaderpp.application.jobs.reconcile import ENDED, ReconcileService
from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.transforms import RECIPE_PREFIX, STEP_PREFIX, is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.drop_off import (
    Drop,
    DropOffTrace,
    DropReason,
    Stage,
    StageStep,
    build_trace,
    load_step,
)
from dataloaderpp.core.imports import ImportRecord, ParquetImportRecord, XlsxImportRecord
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.recipes import RecipeRunRecord
from dataloaderpp.core.reconcile import RETRY_STEP, Reconciliation
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.transforms import TransformRecord
from dataloaderpp.core.validation_runs import EXCLUDED_BY_USER, VALIDATED_PREFIX, ValidationManifest
from dataloaderpp.core.workspace import ArtifactNotFoundError, Workspace

_LOGGER: Final = logging.getLogger("dataloaderpp.drop_off")
_QUARANTINE_PREFIX: Final = "quarantine/"

#: Notes a trace can carry, in plain words.
RETRY_NOTE: Final = (
    "This trace starts at a retry table, so rows dropped before the earlier job are not shown."
)
NOT_ENDED_NOTE: Final = "The load hasn't ended, so the trace has no load stage yet."
NO_RECORD_NOTE: Final = (
    "One step left no record of why rows left, so its rows count as unexplained."
)
NOT_IMPORT_NOTE: Final = (
    "The trace doesn't start at an import, so rows dropped before its first table are not shown."
)


class DropOffStore(Protocol):
    """The workspace records a trace reads."""

    def list_imports(self, folder: str) -> list[ImportRecord]: ...
    def list_xlsx_imports(self, folder: str) -> list[XlsxImportRecord]: ...
    def list_parquet_imports(self, folder: str) -> list[ParquetImportRecord]: ...
    def list_transforms(self, folder: str) -> list[TransformRecord]: ...
    def list_recipe_runs(self, folder: str) -> list[RecipeRunRecord]: ...
    def load_manifest(self, folder: str, artifact_id: str) -> str | None: ...


def _prepare_drops(
    record: TransformRecord | RecipeRunRecord, quarantines: tuple[str, ...]
) -> tuple[Drop, ...]:
    counts = (
        (DropReason.QUARANTINED, record.rows_quarantined, quarantines),
        (DropReason.SKIPPED, record.rows_skipped, ()),
        (DropReason.FILTERED, record.rows_filtered, ()),
        (DropReason.DEDUPLICATED, record.rows_deduplicated, ()),
    )
    return tuple(
        Drop(reason=reason, rows=rows, artifact_ids=tables)
        for reason, rows, tables in counts
        if rows
    )


class DropOffService:
    """Build drop-off traces in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: DropOffStore,
        *,
        jobs: JobService | None = None,
        plans: PlanService | None = None,
        reconciler: ReconcileService | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._jobs = jobs
        self._plans = plans
        self._reconciler = reconciler
        self._logger = logger if logger is not None else _LOGGER

    # Public

    def for_table(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> DropOffTrace:
        """Trace a table back to its import, with no load stage."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        steps, notes = self._steps(workspace, artifact_id, active_client)
        trace = build_trace(artifact_id, steps, notes=notes)
        self._log(workspace, trace)
        return trace

    def for_job(
        self,
        workspace_id: str,
        job_id: str,
        *,
        target: IngestTarget | None = None,
        upload: IngestUpload | None = None,
        reconciliation: Reconciliation | None = None,
        active_client: str | None,
    ) -> DropOffTrace:
        """Trace the table a job loaded, with a load stage once the job has ended. A caller
        that already holds the job's reconciliation (the Jobs page) passes it, so the
        results are not read twice."""
        if self._jobs is None or self._plans is None or self._reconciler is None:
            msg = "A job trace needs the job, plan and reconcile services."
            raise RuntimeError(msg)
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        record = self._jobs.get(workspace.id, job_id, active_client=active_client)
        plan = self._plans.show(workspace.id, record.header.plan_id, active_client=active_client)
        table_id = plan.plan.artifact_id
        steps, notes = self._steps(workspace, table_id, active_client)
        if record.last.state in ENDED:
            if reconciliation is None:
                reconciliation = self._reconciler.reconcile(
                    workspace.id, job_id, target=target, upload=upload, active_client=active_client
                )
            steps.append(load_step(reconciliation))
        else:
            notes.append(NOT_ENDED_NOTE)
        trace = build_trace(table_id, steps, job_id=job_id, notes=notes)
        self._log(workspace, trace)
        return trace

    # Walking

    def _chain(
        self, workspace: Workspace, artifact_id: str, active_client: str | None
    ) -> tuple[list[Artifact], dict[str, Artifact]]:
        """The table and its table ancestors, oldest first, stopping at a retry table."""
        artifacts = {
            a.id: a
            for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
        }
        table = artifacts.get(artifact_id)
        if table is None or not is_table(table.step_version):
            raise ArtifactNotFoundError
        chain = [table]
        while chain[-1].step_version != RETRY_STEP and chain[-1].parent_id is not None:
            parent = artifacts.get(chain[-1].parent_id)
            if parent is None or not is_table(parent.step_version):
                break
            chain.append(parent)
        chain.reverse()
        return chain, artifacts

    def _steps(
        self, workspace: Workspace, artifact_id: str, active_client: str | None
    ) -> tuple[list[StageStep], list[str]]:
        chain, artifacts = self._chain(workspace, artifact_id, active_client)
        folder = workspace.folder
        notes: list[str] = []
        steps: list[StageStep] = []
        root = chain[0]
        imported = self._import_step(folder, root)
        if imported is not None:
            steps.append(imported)
        elif root.step_version == RETRY_STEP:
            notes.append(RETRY_NOTE)
        else:
            notes.append(NOT_IMPORT_NOTE)
        transforms = {r.output_artifact_id: r for r in self._store.list_transforms(folder)}
        recipes = {r.output_artifact_id: r for r in self._store.list_recipe_runs(folder)}
        for parent, child in pairwise(chain):
            step = self._step(folder, parent, child, transforms, recipes, artifacts)
            if step is None:
                if NO_RECORD_NOTE not in notes:
                    notes.append(NO_RECORD_NOTE)
                stage = (
                    Stage.VALIDATE
                    if (child.step_version or "").startswith(VALIDATED_PREFIX)
                    else Stage.PREPARE
                )
                step = StageStep(stage=stage, rows_in=parent.row_count, rows_out=child.row_count)
            steps.append(step)
        if not steps:
            # A retry table or a table with no known steps: one step with its own rows.
            steps.append(
                StageStep(stage=Stage.PREPARE, rows_in=root.row_count, rows_out=root.row_count)
            )
        return steps, notes

    def _import_step(self, folder: str, root: Artifact) -> StageStep | None:
        for record in self._store.list_imports(folder):
            if record.table_artifact_id == root.id:
                drops = (
                    (Drop(reason=DropReason.MALFORMED, rows=record.rejected_count),)
                    if record.rejected_count
                    else ()
                )
                return StageStep(
                    stage=Stage.IMPORT,
                    rows_in=root.row_count + record.rejected_count,
                    rows_out=root.row_count,
                    drops=drops,
                )
        others: list[XlsxImportRecord | ParquetImportRecord] = [
            *self._store.list_xlsx_imports(folder),
            *self._store.list_parquet_imports(folder),
        ]
        if any(other.table_artifact_id == root.id for other in others):
            return StageStep(stage=Stage.IMPORT, rows_in=root.row_count, rows_out=root.row_count)
        return None

    def _step(
        self,
        folder: str,
        parent: Artifact,
        child: Artifact,
        transforms: dict[str, TransformRecord],
        recipes: dict[str, RecipeRunRecord],
        artifacts: dict[str, Artifact],
    ) -> StageStep | None:
        step = child.step_version or ""
        if step.startswith(STEP_PREFIX) and (record := transforms.get(child.id)) is not None:
            tables = (record.quarantine_artifact_id,) if record.quarantine_artifact_id else ()
            return StageStep(
                stage=Stage.PREPARE,
                rows_in=record.rows_in,
                rows_out=record.rows_out,
                drops=_prepare_drops(record, tables),
            )
        if step.startswith(RECIPE_PREFIX) and (run := recipes.get(child.id)) is not None:
            held = tuple(
                a.id
                for a in artifacts.values()
                if a.parent_id == child.id and (a.step_version or "").startswith(_QUARANTINE_PREFIX)
            )
            return StageStep(
                stage=Stage.PREPARE,
                rows_in=run.rows_in,
                rows_out=run.rows_out,
                drops=_prepare_drops(run, held),
            )
        if step.startswith(VALIDATED_PREFIX):
            text = self._store.load_manifest(folder, child.id)
            if text is None:
                return None
            manifest = ValidationManifest.model_validate_json(text)
            drops = tuple(
                Drop(reason=DropReason.EXCLUDED, rows=len(group.lineage))
                if group.reason == EXCLUDED_BY_USER
                else Drop(reason=DropReason.BLOCKED, rows=len(group.lineage), code=group.reason)
                for group in manifest.left_out
                if group.lineage
            )
            return StageStep(
                stage=Stage.VALIDATE,
                rows_in=parent.row_count,
                rows_out=manifest.rows,
                drops=drops,
            )
        return None

    def _log(self, workspace: Workspace, trace: DropOffTrace) -> None:
        log_event(
            self._logger,
            logging.INFO,
            "drop_off.traced",
            workspace_id=workspace.id,
            table_artifact_id=trace.table_artifact_id,
            stages=len(trace.stages),
            rows_start=trace.rows_start,
            rows_end=trace.rows_end,
            accounted=trace.accounted,
        )


__all__ = [
    "NOT_ENDED_NOTE",
    "NOT_IMPORT_NOTE",
    "NO_RECORD_NOTE",
    "RETRY_NOTE",
    "DropOffService",
    "DropOffStore",
]
