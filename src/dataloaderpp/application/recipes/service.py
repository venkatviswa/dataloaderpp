"""The recipe service (INT-016): keep recipes in the workspace and run them on a table.

Recipes are saved as ``recipes/<recipe_id>.json`` inside the workspace (§5.3), because
their parameters can be record values. A run copies the input table into the workspace's
``tmp/``, runs every step there while the workspace lock is held and stores one
``DERIVED_RESTRICTED`` table whose parent is the input (step version ``recipe/1``), plus one
quarantine artifact, whose parent is the new table, for each step that moved rows aside.
When a step stops the recipe nothing is stored. A dry run works on the first rows and
stores nothing.

``state.sqlite`` and the log get artifact IDs, the recipe's hash and counts; never the
recipe ID, a step ID, a parameter or a value (ENC-06).
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.prepare import ConflictGroup, StepDiff, TableSample
from dataloaderpp.core.recipes import (
    Recipe,
    RecipeRunRecord,
    RecipeStore,
    dump_recipe,
    parse_recipe,
    recipe_sha256,
    skips,
    step_operation,
)
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.resources import ResourceProbe, guard, recipe_needs
from dataloaderpp.core.transforms import (
    DeduplicateExact,
    TransformNotATableError,
    TransformSkipNotAuthorizedError,
)
from dataloaderpp.core.workspace import StagedArtifact, Workspace
from dataloaderpp.engines.prepare import table_sample
from dataloaderpp.engines.recipes import (
    RecipeOutcome,
    StepOutcome,
    apply_recipe,
    preview_step,
    table_before,
)
from dataloaderpp.engines.transforms import conflict_groups, schema_hash

STEP_VERSION: Final = "recipe/1"
DRY_RUN_ROWS: Final = 1000
_QUARANTINE_PREFIX: Final = "quarantine/"
_LOGGER = logging.getLogger("dataloaderpp.recipes")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class RecipeRun:
    """A stored run: the new table, each quarantine with the ID of the step that made it,
    and per-step results."""

    table: Artifact
    quarantines: tuple[tuple[str, Artifact], ...]
    steps: tuple[StepOutcome, ...]
    rows_in: int
    rows_out: int
    rows_quarantined: int
    rows_skipped: int
    rows_filtered: int
    rows_deduplicated: int


@dataclass(frozen=True, slots=True)
class RecipeDryRun:
    """A run on the first ``sample_rows`` rows (at most ``sample_limit``); nothing stored."""

    sample_limit: int
    sample_rows: int
    rows_out: int
    steps: tuple[StepOutcome, ...]


class RecipeService:
    """Save, load and run recipes in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: RecipeStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
        resources: ResourceProbe | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._resources = resources
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def _active(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def save(self, workspace_id: str, recipe: Recipe, *, active_client: str | None) -> str:
        """Save ``recipe`` as ``recipes/<recipe_id>.json``, replacing an earlier version;
        returns its hash."""
        workspace = self._active(workspace_id, active_client)
        digest = recipe_sha256(recipe)
        with self._store.database(workspace.folder):
            self._store.save_recipe(workspace.folder, recipe.recipe_id, dump_recipe(recipe))
        log_event(
            self._logger,
            logging.INFO,
            "recipe.saved",
            workspace_id=workspace.id,
            recipe_sha256=Safe(digest),
            steps=len(recipe.steps),
        )
        return digest

    def load(self, workspace_id: str, recipe_id: str, *, active_client: str | None) -> Recipe:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        return parse_recipe(self._store.load_recipe(workspace.folder, recipe_id))

    def list(self, workspace_id: str, *, active_client: str | None) -> list[Recipe]:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        return [
            parse_recipe(self._store.load_recipe(workspace.folder, recipe_id))
            for recipe_id in self._store.list_recipes(workspace.folder)
        ]

    def _table(self, workspace: Workspace, table_id: str, active_client: str | None) -> Artifact:
        table = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == table_id
            ),
            None,
        )
        if table is None or not is_table(table.step_version):
            raise TransformNotATableError
        return table

    def _execute[T](
        self,
        workspace: Workspace,
        table: Artifact,
        recipe: Recipe,
        active_client: str | None,
        rows: int | None,
        collect: Callable[[RecipeOutcome], T],
    ) -> T:
        """Run the recipe on the table read in place, writing into a scratch folder under
        the workspace lock; ``collect`` reads or stores what it needs before the folder is
        removed."""
        with self._store.database(workspace.folder) as con:
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            if rows is None:
                needs = recipe_needs(source.stat().st_size)
                guard(self._resources, needs, Path(workspace.folder), "recipe run")
            work = self._store.scratch(workspace.folder) / new_id("rcp")
            try:
                work.mkdir()
                return collect(apply_recipe(source, work / "steps", recipe, rows=rows, con=con))
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def run(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        *,
        active_client: str | None,
        authorize_skip: bool = False,
    ) -> RecipeRun:
        if skips(recipe) and not authorize_skip:
            raise TransformSkipNotAuthorizedError
        workspace = self._active(workspace_id, active_client)
        table = self._table(workspace, table_id, active_client)
        digest = recipe_sha256(recipe)
        by_id = {step.id: step for step in recipe.steps}

        def store(outcome: RecipeOutcome) -> _Stored:
            table_file = outcome.table
            if not outcome.steps:  # every step off: the output is a copy of the input
                table_file = self._store.scratch(workspace.folder) / f"{new_id('rcp')}.parquet"
                shutil.copyfile(outcome.table, table_file)
            output = self._artifact(table, table_file, outcome.rows_out, STEP_VERSION)
            staged = [StagedArtifact(output, table_file)]
            stored: list[tuple[str, Artifact]] = []
            for step_outcome in outcome.steps:
                if step_outcome.quarantine is None:
                    continue
                step = by_id[step_outcome.step_id]
                artifact = self._artifact(
                    output,
                    step_outcome.quarantine,
                    step_outcome.result.rows_quarantined,
                    f"{_QUARANTINE_PREFIX}{step.op}/{step.version}",
                )
                staged.append(StagedArtifact(artifact, step_outcome.quarantine))
                stored.append((step.id, artifact))
            record = parse_contract(
                RecipeRunRecord,
                {
                    "output_artifact_id": output.id,
                    "input_artifact_id": table.id,
                    "recipe_sha256": digest,
                    "step_count": len(recipe.steps),
                    "rows_in": outcome.rows_in,
                    "rows_out": outcome.rows_out,
                    "rows_quarantined": outcome.rows_quarantined,
                    "rows_skipped": outcome.rows_skipped,
                    "rows_filtered": outcome.rows_filtered,
                    "rows_deduplicated": outcome.rows_deduplicated,
                    "created_at": output.created_at,
                },
            )
            try:
                self._workspaces.add_artifacts(
                    workspace.id, staged, (record,), active_client=active_client
                )
            finally:
                if table_file != outcome.table:
                    table_file.unlink(missing_ok=True)
            return outcome, output, stored

        outcome, output, stored = self._execute(
            workspace, table, recipe, active_client, None, store
        )
        log_event(
            self._logger,
            logging.INFO,
            "recipe.ran",
            workspace_id=workspace.id,
            input_artifact_id=table.id,
            output_artifact_id=output.id,
            recipe_sha256=Safe(digest),
            steps=len(recipe.steps),
            quarantines=len(stored),
            rows_in=outcome.rows_in,
            rows_out=outcome.rows_out,
            rows_quarantined=outcome.rows_quarantined,
            rows_skipped=outcome.rows_skipped,
            rows_filtered=outcome.rows_filtered,
            rows_deduplicated=outcome.rows_deduplicated,
        )
        return RecipeRun(
            table=output,
            quarantines=tuple(stored),
            steps=outcome.steps,
            rows_in=outcome.rows_in,
            rows_out=outcome.rows_out,
            rows_quarantined=outcome.rows_quarantined,
            rows_skipped=outcome.rows_skipped,
            rows_filtered=outcome.rows_filtered,
            rows_deduplicated=outcome.rows_deduplicated,
        )

    def dry_run(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        *,
        active_client: str | None,
        authorize_skip: bool = False,
        rows: int = DRY_RUN_ROWS,
    ) -> RecipeDryRun:
        """Run ``recipe`` on the table's first ``rows`` rows and store nothing."""
        if skips(recipe) and not authorize_skip:
            raise TransformSkipNotAuthorizedError
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        table = self._table(workspace, table_id, active_client)
        outcome = self._execute(
            workspace, table, recipe, active_client, max(rows, 1), lambda result: result
        )
        return RecipeDryRun(
            sample_limit=rows,
            sample_rows=outcome.rows_in,
            rows_out=outcome.rows_out,
            steps=outcome.steps,
        )

    def _scratch[T](
        self,
        workspace: Workspace,
        table: Artifact,
        active_client: str | None,
        work_on: Callable[[Path, Path], T],
    ) -> T:
        """Call ``work_on(source, workdir)`` on the table read in place, with a scratch
        folder under the workspace lock, then remove the folder."""
        with self._store.database(workspace.folder):
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            work = self._store.scratch(workspace.folder) / new_id("prv")
            try:
                work.mkdir()
                return work_on(source, work / "steps")
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def sample_table(
        self,
        workspace_id: str,
        table_id: str,
        *,
        active_client: str | None,
        rows: int = DRY_RUN_ROWS,
    ) -> TableSample:
        """The table's first ``rows`` rows as they are, for the Prepare preview before any
        step (INT-076); nothing is stored and only the row count is logged."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        table = self._table(workspace, table_id, active_client)
        with self._store.database(workspace.folder):
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            sample = table_sample(source, rows=max(rows, 1))
        log_event(
            self._logger,
            logging.INFO,
            "recipe.sampled",
            workspace_id=workspace.id,
            input_artifact_id=table.id,
            sample_rows=sample.sample_rows,
        )
        return sample

    def preview_step(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        step_id: str,
        *,
        active_client: str | None,
        rows: int = DRY_RUN_ROWS,
    ) -> StepDiff:
        """What one step changes on the table's first ``rows`` rows (INT-018); nothing is
        stored."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        table = self._table(workspace, table_id, active_client)
        diff = self._scratch(
            workspace,
            table,
            active_client,
            lambda source, work: preview_step(source, work, recipe, step_id, rows=max(rows, 1)),
        )
        log_event(
            self._logger,
            logging.INFO,
            "recipe.previewed",
            workspace_id=workspace.id,
            input_artifact_id=table.id,
            recipe_sha256=Safe(recipe_sha256(recipe)),
            sample_rows=diff.sample_rows,
            rows_changed=diff.rows_changed,
            rows_flagged=diff.rows_flagged,
            rows_removed=diff.rows_removed,
            rows_quarantined=diff.rows_quarantined,
        )
        return diff

    def conflict_groups(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        step_id: str,
        *,
        active_client: str | None,
        rows: int = DRY_RUN_ROWS,
    ) -> tuple[ConflictGroup, ...]:
        """The conflicting duplicate groups a duplicate step meets on the table's first
        ``rows`` rows (INT-018); empty for any other step. Nothing is stored."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        table = self._table(workspace, table_id, active_client)
        step = next((s for s in recipe.steps if s.id == step_id), None)
        operation = None if step is None else step_operation(step)
        if not isinstance(operation, DeduplicateExact):
            return ()

        def groups(source: Path, work: Path) -> tuple[ConflictGroup, ...]:
            before, _ = table_before(source, work, recipe, step_id, rows=max(rows, 1))
            return conflict_groups(before, operation)

        found = self._scratch(workspace, table, active_client, groups)
        log_event(
            self._logger,
            logging.INFO,
            "recipe.conflicts_listed",
            workspace_id=workspace.id,
            input_artifact_id=table.id,
            groups=len(found),
        )
        return found

    def _artifact(self, parent: Artifact, path: Path, rows: int, step: str) -> Artifact:
        return parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": parent.dataset_id,
                "classification": Classification.DERIVED_RESTRICTED,
                "sha256": sha256_file(path),
                "schema_hash": schema_hash(path),
                "row_count": rows,
                "parent_id": parent.id,
                "step_version": step,
                "created_at": self._now(),
            },
        )


type _Stored = tuple[RecipeOutcome, Artifact, list[tuple[str, Artifact]]]
