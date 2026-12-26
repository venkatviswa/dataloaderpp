"""The transform service (INT-015): apply one operation to a table and keep the result.

The input table is read in place, after the workspace service checks its checksum; the
engine writes the new table in the workspace's ``tmp/`` while the workspace lock is held,
and the new files and their record are stored in one commit (INT-052). The new table is a ``DERIVED_RESTRICTED`` artifact whose parent is
the input, so each run is a step of lineage and the input is never changed. Rows moved
aside under ``quarantine`` become a second artifact whose parent is the new table.

``state.sqlite`` and the log get IDs, the operation's name and version, a hash of its JSON,
the strategy and counts; never its parameters, which can be record values (ENC-06).
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.application.imports import (
    PARQUET_STEP_VERSION,
    XLSX_STEP_VERSION,
)
from dataloaderpp.application.imports import STEP_VERSION as IMPORT_STEP
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.transforms import (
    ErrorStrategy,
    Operation,
    TransformNotATableError,
    TransformRecord,
    TransformResult,
    TransformSkipNotAuthorizedError,
    TransformStore,
)
from dataloaderpp.core.workspace import StagedArtifact
from dataloaderpp.engines.transforms import apply_operation, schema_hash

STEP_PREFIX: Final = "transform/"
RECIPE_PREFIX: Final = "recipe/"
#: A retry table's step (INT-040, ``core.reconcile.RETRY_STEP``).
RETRY_PREFIX: Final = "retry/"
#: A table kept from a validation run (INT-031, ``core.validation_runs.VALIDATED_PREFIX``).
VALIDATED_PREFIX: Final = "validated/"
#: A masked table (INT-140, ``application.privacy.masking.MASK_STEP``).
MASK_PREFIX: Final = "privacy-mask/"
_QUARANTINE_PREFIX: Final = "quarantine/"
#: Every import step makes a table of the same shape (CSV, XLSX and Parquet, INT-051).
IMPORT_STEPS: Final = frozenset({IMPORT_STEP, XLSX_STEP_VERSION, PARQUET_STEP_VERSION})
_LOGGER = logging.getLogger("dataloaderpp.transforms")


def is_table(step_version: str | None) -> bool:
    """Whether an artifact made by this step is a table: an import (CSV, XLSX or Parquet),
    a transform, a recipe run, a retry table, a table kept from a validation run or a
    masked table."""
    step = step_version or ""
    return step in IMPORT_STEPS or step.startswith(
        (STEP_PREFIX, RECIPE_PREFIX, RETRY_PREFIX, VALIDATED_PREFIX, MASK_PREFIX)
    )


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class TransformRun:
    table: Artifact
    quarantine: Artifact | None
    result: TransformResult


class TransformService:
    """Apply transform operations to tables in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: TransformStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def apply(
        self,
        workspace_id: str,
        artifact_id: str,
        operation: Operation,
        *,
        active_client: str | None,
        authorize_skip: bool = False,
    ) -> TransformRun:
        strategy = getattr(operation, "on_error", None)
        if strategy is ErrorStrategy.SKIP and not authorize_skip:
            raise TransformSkipNotAuthorizedError
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        table = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == artifact_id
            ),
            None,
        )
        if table is None or not is_table(table.step_version):
            raise TransformNotATableError
        run_id = new_id("trf")
        step = f"{operation.op}/{operation.version}"
        with self._store.database(workspace.folder) as con:
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            scratch = self._store.scratch(workspace.folder)
            paths = [scratch / f"{run_id}-{part}.parquet" for part in ("out", "q")]
            target, quarantine = paths
            try:
                result = apply_operation(source, target, quarantine, operation, con=con)
                output = self._artifact(
                    table, target, schema_hash(target), result.rows_out, f"{STEP_PREFIX}{step}"
                )
                staged = [StagedArtifact(output, target)]
                quarantined: Artifact | None = None
                if result.rows_quarantined:
                    quarantined = self._artifact(
                        output,
                        quarantine,
                        schema_hash(quarantine),
                        result.rows_quarantined,
                        f"{_QUARANTINE_PREFIX}{step}",
                    )
                    staged.append(StagedArtifact(quarantined, quarantine))
                record = parse_contract(
                    TransformRecord,
                    {
                        "output_artifact_id": output.id,
                        "input_artifact_id": table.id,
                        "quarantine_artifact_id": quarantined.id if quarantined else None,
                        "operation": operation.op,
                        "operation_version": operation.version,
                        "operation_sha256": hashlib.sha256(
                            operation.model_dump_json().encode("utf-8")
                        ).hexdigest(),
                        "on_error": strategy,
                        "rows_in": result.rows_in,
                        "rows_out": result.rows_out,
                        "rows_quarantined": result.rows_quarantined,
                        "rows_skipped": result.rows_skipped,
                        "rows_filtered": result.rows_filtered,
                        "rows_deduplicated": result.rows_deduplicated,
                        "created_at": output.created_at,
                    },
                )
                self._workspaces.add_artifacts(
                    workspace.id, staged, (record,), active_client=active_client
                )
            finally:
                for path in paths:
                    path.unlink(missing_ok=True)
        log_event(
            self._logger,
            logging.INFO,
            "transform.applied",
            workspace_id=workspace.id,
            input_artifact_id=table.id,
            output_artifact_id=output.id,
            quarantine_artifact_id=quarantined.id if quarantined else None,
            operation=Safe(operation.op),
            on_error=strategy,
            rows_in=result.rows_in,
            rows_out=result.rows_out,
            rows_quarantined=result.rows_quarantined,
            rows_skipped=result.rows_skipped,
            rows_filtered=result.rows_filtered,
            rows_deduplicated=result.rows_deduplicated,
        )
        return TransformRun(table=output, quarantine=quarantined, result=result)

    def _artifact(
        self, parent: Artifact, path: Path, schema: str, rows: int, step: str
    ) -> Artifact:
        return parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": parent.dataset_id,
                "classification": Classification.DERIVED_RESTRICTED,
                "sha256": sha256_file(path),
                "schema_hash": schema,
                "row_count": rows,
                "parent_id": parent.id,
                "step_version": step,
                "created_at": self._now(),
            },
        )
