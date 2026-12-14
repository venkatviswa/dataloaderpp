"""The retry engine (INT-040): read a table's input row numbers and write a table holding
only chosen rows. The rows keep their input row numbers, and the table keeps its payload
marks (INT-019), so a retry table is reconciled against the same row numbers."""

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


__all__ = ["select_rows", "table_rows"]
