"""Compare two tables (INT-050, CLI-02).

Rows are matched by the lineage column, so a table after a recipe is compared with the
table it came from row for row, whatever the order. A cell is changed when its text form
differs, null equal to null: the rule ``cells_changed`` uses in INT-015, so a cast that
keeps the text is not a change. Only counts and column names come back.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from dataloaderpp.core.diffs import ColumnChange, DiffLineageError, TableDiff
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.transforms import LINEAGE_NAME

_KEY = "k"


def _read(path: Path) -> pl.DataFrame:
    frame = pl.read_parquet(path)
    if LINEAGE_NAME not in frame.columns:
        raise DiffLineageError
    lineage = frame.get_column(LINEAGE_NAME)
    if lineage.null_count() or lineage.n_unique() != frame.height:
        raise DiffLineageError
    return frame


def _side(frame: pl.DataFrame, columns: list[str], prefix: str) -> pl.DataFrame:
    # Positional names, so a user column can never collide with a join suffix.
    return frame.select(
        pl.col(LINEAGE_NAME).alias(_KEY),
        *(pl.col(name).cast(pl.String).alias(f"{prefix}{i}") for i, name in enumerate(columns)),
    )


def diff_tables(first: Path, second: Path) -> TableDiff:
    """Compare the table at ``first`` with the table at ``second``."""
    a, b = _read(first), _read(second)
    columns_a = [c for c in a.columns if c != LINEAGE_NAME]
    columns_b = [c for c in b.columns if c != LINEAGE_NAME]
    shared = [c for c in columns_b if c in columns_a]
    joined = _side(a, shared, "a").join(_side(b, shared, "b"), on=_KEY, how="inner")
    counts = (
        joined.select(
            pl.col(f"a{i}").ne_missing(pl.col(f"b{i}")).sum().alias(str(i))
            for i in range(len(shared))
        ).row(0)
        if shared
        else ()
    )
    matched = joined.height
    return parse_contract(
        TableDiff,
        {
            "rows_a": a.height,
            "rows_b": b.height,
            "rows_matched": matched,
            "rows_added": b.height - matched,
            "rows_removed": a.height - matched,
            "columns_added": [c for c in columns_b if c not in columns_a],
            "columns_removed": [c for c in columns_a if c not in columns_b],
            "columns_retyped": [c for c in shared if a.schema[c] != b.schema[c]],
            "cells_changed": [
                ColumnChange(column=name, cells=int(count))
                for name, count in zip(shared, counts, strict=True)
                if count
            ],
        },
    )
