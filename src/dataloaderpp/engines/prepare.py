"""One step's change on the preview sample, as rows by row number (INT-018, PREP-06).

``step_diff`` compares the table before a step with the table after it. It lists the
step's own columns only (renamed columns under their new names), marks each cell the step
changed and, for a value map that leaves unmapped values as they are, each value it left
alone. Values are compared as text, as the grid shows them. Nothing here is logged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl

from dataloaderpp.core.prepare import MAX_DIFF_ROWS, DiffRow, SampleRow, StepDiff, TableSample
from dataloaderpp.core.transforms import MapValues, Operation, Rename
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN


def _unique(names: list[str]) -> list[str]:
    return list(dict.fromkeys(names))


def step_columns(operation: Operation, before: list[str]) -> tuple[list[str], list[str]]:
    """The columns a step's preview shows: their names before the step and after it."""
    if isinstance(operation, Rename):
        return list(operation.mapping), list(operation.mapping.values())
    fields: dict[str, Any] = operation.model_dump()
    names: list[str] = []
    if fields.get("column"):
        names.append(fields["column"])
    if fields.get("columns"):
        names.extend(fields["columns"])
    if fields.get("keys"):
        names.extend(fields["keys"])
    if fields.get("conditions"):
        names.extend(condition["column"] for condition in fields["conditions"])
    into = fields.get("into")
    if isinstance(into, str):
        names.append(into)
    elif isinstance(into, list):
        names.extend(into)
    if not names:
        names = [name for name in before if name != LINEAGE_COLUMN]
    names = _unique(names)
    return names, names


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _flagged(operation: Operation, value: str | None) -> bool:
    if not isinstance(operation, MapValues) or operation.unmapped != "keep" or value is None:
        return False
    return bool(value.strip()) and value not in operation.mapping


def step_diff(
    step_id: str,
    operation: Operation,
    before: pl.DataFrame,
    after: pl.DataFrame,
    *,
    quarantined: int,
    sample_rows: int,
    sample_limit: int,
) -> StepDiff:
    old_names, new_names = step_columns(operation, before.columns)
    left = before.select(
        LINEAGE_COLUMN,
        *[
            (pl.col(n) if n in before.columns else pl.lit(None)).cast(pl.String).alias(f"b{i}")
            for i, n in enumerate(old_names)
        ],
    )
    right = after.select(
        LINEAGE_COLUMN,
        *[
            (pl.col(n) if n in after.columns else pl.lit(None)).cast(pl.String).alias(f"a{i}")
            for i, n in enumerate(new_names)
        ],
        pl.lit(value=True).alias("kept"),
    )
    joined = left.join(right, on=LINEAGE_COLUMN, how="left").sort(LINEAGE_COLUMN)
    width = len(new_names)
    rows: list[DiffRow] = []
    changed_count = flagged_count = 0
    for record in joined.iter_rows(named=True):
        kept = bool(record["kept"])
        before_cells = tuple(_text(record[f"b{i}"]) for i in range(width))
        after_cells = tuple(_text(record[f"a{i}"]) if kept else None for i in range(width))
        changed = tuple(kept and b != a for b, a in zip(before_cells, after_cells, strict=True))
        flagged = tuple(
            kept and not c and _flagged(operation, b)
            for b, c in zip(before_cells, changed, strict=True)
        )
        changed_count += any(changed)
        flagged_count += any(flagged)
        if len(rows) < MAX_DIFF_ROWS:
            rows.append(
                DiffRow(
                    row=int(record[LINEAGE_COLUMN]),
                    kept=kept,
                    before=before_cells,
                    after=after_cells,
                    changed=changed,
                    flagged=flagged,
                )
            )
    return StepDiff(
        step_id=step_id,
        columns=tuple(new_names),
        rows=tuple(rows),
        sample_rows=sample_rows,
        sample_limit=sample_limit,
        rows_changed=changed_count,
        rows_flagged=flagged_count,
        rows_removed=max(before.height - after.height - quarantined, 0),
        rows_quarantined=quarantined,
    )


def table_sample(source: Path, *, rows: int) -> TableSample:
    """The first ``rows`` rows of the table at ``source`` as text, numbered by lineage row,
    for the Prepare preview before any step (INT-076). Nothing is written or logged."""
    frame = pl.scan_parquet(source, glob=False).head(min(rows, MAX_DIFF_ROWS)).collect()
    names = [name for name in frame.columns if name != LINEAGE_COLUMN]
    numbers = (
        frame.get_column(LINEAGE_COLUMN).to_list()
        if LINEAGE_COLUMN in frame.columns
        else list(range(1, frame.height + 1))
    )
    text = frame.select(pl.col(name).cast(pl.String) for name in names)
    sample = tuple(
        SampleRow(row=int(number), cells=tuple(_text(value) for value in values))
        for number, values in zip(numbers, text.iter_rows(), strict=True)
    )
    return TableSample(
        columns=tuple(names), rows=sample, sample_rows=frame.height, sample_limit=rows
    )
