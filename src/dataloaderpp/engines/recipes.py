"""The recipe engine (INT-016, PREP-06, §7.2).

``apply_recipe`` runs a recipe's steps in order with the INT-015 engine, each step reading
the table the step before it wrote. Everything happens in ``workdir``: a step's table is
removed once the next step has read it, so what is left is the final table and the
quarantine file of each step that moved rows aside. The first step that fails stops the
recipe with ``RecipeBlockedError``, which names the step's position and its own error code.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import polars as pl

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.recipes import Recipe, RecipeBlockedError, step_operation
from dataloaderpp.core.transforms import TransformBlockedError, TransformResult
from dataloaderpp.engines.transforms import apply_operation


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
    source: Path, workdir: Path, recipe: Recipe, *, rows: int | None = None
) -> RecipeOutcome:
    """Run ``recipe`` on the table at ``source``, which is never changed. ``rows`` limits
    the input to its first rows, for a dry run."""
    workdir.mkdir(parents=True, exist_ok=True)
    current = source
    if rows is not None:
        current = workdir / "sample.parquet"
        pl.read_parquet(source, n_rows=rows).write_parquet(current)
    rows_in = pl.scan_parquet(current).select(pl.len()).collect().item()
    outcomes: list[StepOutcome] = []
    for position, step in enumerate(recipe.steps, start=1):
        target = workdir / f"step-{position:03d}.parquet"
        quarantine = workdir / f"step-{position:03d}-quarantine.parquet"
        try:
            result = apply_operation(current, target, quarantine, step_operation(step))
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
