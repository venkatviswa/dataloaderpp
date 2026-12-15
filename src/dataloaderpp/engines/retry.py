"""The retry engine (INT-040): read a table's input row numbers and write a table holding
only chosen rows. The rows keep their input row numbers, and the table keeps its payload
marks (INT-019), so a retry table is reconciled against the same row numbers. ``read_rows``
(INT-042) reads chosen rows' values for the Jobs page's Reveal, on this computer only."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import polars as pl

from dataloaderpp.core.reconcile import ReconcileTableError
from dataloaderpp.core.transforms import LINEAGE_NAME
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY, payload_excluded


def _lineage(frame: pl.DataFrame) -> pl.Series:
    if LINEAGE_NAME not in frame.columns:
        raise ReconcileTableError
    lineage = frame.get_column(LINEAGE_NAME)
    if lineage.null_count() or lineage.n_unique() != frame.height:
        raise ReconcileTableError
    return lineage


def table_rows(table: Path) -> tuple[int, ...]:
    """The input row numbers of the table at ``table``, in table order."""
    if LINEAGE_NAME not in pl.read_parquet_schema(table):
        raise ReconcileTableError
    lineage = _lineage(pl.read_parquet(table, columns=[LINEAGE_NAME]))
    return tuple(int(row) for row in lineage.to_list())


def select_rows(source: Path, target: Path, rows: Iterable[int]) -> int:
    """Write to ``target`` the rows of the table at ``source`` whose input row number is in
    ``rows``, in table order and with the table's marks; return how many were written."""
    target.unlink(missing_ok=True)
    frame = pl.read_parquet(source)
    _lineage(frame)
    kept = frame.filter(pl.col(LINEAGE_NAME).is_in(list(set(rows))))
    marked = set(payload_excluded(source))
    present = [name for name in kept.columns if name in marked]
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(present)} if present else None
    kept.write_parquet(target, metadata=metadata)
    return kept.height


def read_rows(
    source: Path, rows: Iterable[int], *, limit: int
) -> tuple[tuple[str, ...], tuple[tuple[int, tuple[str, ...]], ...], int]:
    """The columns of the table at ``source`` (without the row-number column) and, in row
    number order, at most ``limit`` of the rows whose input row number is in ``rows``, each
    with its values as text (blank for a missing value); and how many more matched."""
    frame = pl.read_parquet(source)
    _lineage(frame)
    wanted = sorted(set(rows))
    kept = frame.filter(pl.col(LINEAGE_NAME).is_in(wanted)).sort(LINEAGE_NAME)
    columns = tuple(name for name in kept.columns if name != LINEAGE_NAME)
    shown = kept.head(limit)
    texts = shown.select(
        [pl.col(name).cast(pl.String, strict=False).fill_null("") for name in columns]
    )
    numbers = shown.get_column(LINEAGE_NAME).to_list()
    values = tuple(
        (int(number), tuple(str(value) for value in row))
        for number, row in zip(numbers, texts.iter_rows(), strict=True)
    )
    return columns, values, kept.height - shown.height


__all__ = ["read_rows", "select_rows", "table_rows"]
