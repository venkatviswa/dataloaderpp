"""The recipe engine (INT-016, PREP-06, §7.2).

``apply_recipe`` runs a recipe's steps in order with the INT-015 engine, each step reading
the table the step before it wrote. Everything happens in ``workdir``: a step's table is
removed once the next step has read it, so what is left is the final table and the
quarantine file of each step that moved rows aside. The first step that fails stops the
recipe with ``RecipeBlockedError``, which names the step's position and its own error code.
Steps that are off are skipped (INT-018).

``preview_step`` runs the steps that are on before one step, then that step (on or off),
on the first rows, and returns what that step changed (the Prepare screen's preview).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import polars as pl

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.prepare import StepDiff
from dataloaderpp.core.recipes import (
    Recipe,
    RecipeBlockedError,
    RecipeStepNotFoundError,
    step_operation,
)
from dataloaderpp.core.transforms import FilterRows, TransformBlockedError, TransformResult
from dataloaderpp.engines.prepare import step_diff
from dataloaderpp.engines.transforms import apply_operation, condition_test, copy_rows


@dataclass(frozen=True, slots=True)
class StepOutcome:
    step_id: str
    result: TransformResult
    quarantine: Path | None


@dataclass(frozen=True, slots=True)
class RecipeOutcome:
    table: Path
    rows_in: int
    steps: tuple[StepOutcome, ...]

    @property
    def rows_out(self) -> int:
        return self.steps[-1].result.rows_out

    @property
    def rows_quarantined(self) -> int:
        return sum(step.result.rows_quarantined for step in self.steps)

    @property
    def rows_skipped(self) -> int:
        return sum(step.result.rows_skipped for step in self.steps)

    @property
    def rows_filtered(self) -> int:
        return sum(step.result.rows_filtered for step in self.steps)

    @property
    def rows_deduplicated(self) -> int:
        return sum(step.result.rows_deduplicated for step in self.steps)


def _blocked(position: int, error: DataLoaderError) -> RecipeBlockedError:
    if isinstance(error, TransformBlockedError):
        return RecipeBlockedError(position, error.code, error.count, rows=error.rows)
    return RecipeBlockedError(position, error.code, None, column=getattr(error, "column", None))


def apply_recipe(
    source: Path,
    workdir: Path,
    recipe: Recipe,
    *,
    rows: int | None = None,
    con: duckdb.DuckDBPyConnection | None = None,
) -> RecipeOutcome:
    """Run ``recipe`` on the table at ``source``, which is never changed. ``rows`` limits
    the input to its first rows, for a dry run. ``con`` is the workspace's DuckDB
    connection, for steps that spill to its ``tmp/`` (INT-053)."""
    workdir.mkdir(parents=True, exist_ok=True)
    current = source
    if rows is not None:
        current = workdir / "sample.parquet"
        copy_rows(source, current, rows)
    rows_in = pl.scan_parquet(current).select(pl.len()).collect().item()
    outcomes: list[StepOutcome] = []
    for position, step in enumerate(recipe.steps, start=1):
        if not step.enabled:
            continue
        target = workdir / f"step-{position:03d}.parquet"
        quarantine = workdir / f"step-{position:03d}-quarantine.parquet"
        try:
            result = apply_operation(current, target, quarantine, step_operation(step), con=con)
        except DataLoaderError as error:
            raise _blocked(position, error) from error
        finally:
            if current != source:
                current.unlink(missing_ok=True)
        outcomes.append(
            StepOutcome(step.id, result, quarantine if result.rows_quarantined else None)
        )
        current = target
    return RecipeOutcome(table=current, rows_in=rows_in, steps=tuple(outcomes))


def _index(recipe: Recipe, step_id: str) -> int:
    index = next((i for i, step in enumerate(recipe.steps) if step.id == step_id), None)
    if index is None:
        raise RecipeStepNotFoundError(step_id)
    return index


def table_before(
    source: Path, workdir: Path, recipe: Recipe, step_id: str, *, rows: int
) -> tuple[Path, int]:
    """Write the first ``rows`` rows of ``source`` as they stand before step ``step_id``
    (after the steps before it that are on) into ``workdir``; return the file and the
    sample's row count."""
    index = _index(recipe, step_id)
    workdir.mkdir(parents=True, exist_ok=True)
    sample = workdir / "sample.parquet"
    copy_rows(source, sample, rows)
    sample_rows = pl.scan_parquet(sample).select(pl.len()).collect().item()
    current = sample
    for position, earlier in enumerate(recipe.steps[:index], start=1):
        if not earlier.enabled:
            continue
        target = workdir / f"before-{position:03d}.parquet"
        quarantine = workdir / f"before-{position:03d}-quarantine.parquet"
        try:
            apply_operation(current, target, quarantine, step_operation(earlier))
        except DataLoaderError as error:
            raise _blocked(position, error) from error
        current = target
    return current, sample_rows


def preview_step(
    source: Path, workdir: Path, recipe: Recipe, step_id: str, *, rows: int
) -> StepDiff:
    """What the step ``step_id`` changes on the first ``rows`` rows of ``source``, after the
    steps before it that are on; the step itself runs even when off. ``workdir`` is emptied
    before returning."""
    index = _index(recipe, step_id)
    step = recipe.steps[index]
    try:
        current, sample_rows = table_before(source, workdir, recipe, step_id, rows=rows)
        after = workdir / "after.parquet"
        operation = step_operation(step)
        try:
            result = apply_operation(
                current, after, workdir / "after-quarantine.parquet", operation
            )
        except DataLoaderError as error:
            raise _blocked(index + 1, error) from error
        before = pl.read_parquet(current)
        diff = step_diff(
            step.id,
            operation,
            before,
            pl.read_parquet(after),
            quarantined=result.rows_quarantined,
            sample_rows=sample_rows,
            sample_limit=rows,
        )
        if isinstance(operation, FilterRows):
            counts = before.select(
                condition_test(c, ignore_case=operation.ignore_case).sum().alias(str(n))
                for n, c in enumerate(operation.conditions)
            ).row(0)
            diff = diff.model_copy(update={"condition_counts": tuple(int(c) for c in counts)})
        return diff
    finally:
        if workdir.exists():
            for path in workdir.iterdir():
                path.unlink(missing_ok=True)
