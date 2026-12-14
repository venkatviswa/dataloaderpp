"""INT-053: tables are written in row groups sized by their width, so a streaming pass
over a wide table holds small pieces."""

from __future__ import annotations

from pathlib import Path

import duckdb
import polars as pl
import pytest

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.transforms import DeduplicateExact, Trim
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN, parse_csv
from dataloaderpp.engines.parquet_import import parse_parquet
from dataloaderpp.engines.row_groups import MAX_ROWS, MIN_ROWS, row_group_rows
from dataloaderpp.engines.transforms import apply_operation

WIDE = 1_000  # 1,001 columns with the lineage column: MIN_ROWS rows a group
ROWS = 5_000


@pytest.mark.parametrize(
    ("columns", "rows"),
    [(0, MAX_ROWS), (1, MAX_ROWS), (16, MAX_ROWS), (30, 65_536), (301, 6_144), (5_000, MIN_ROWS)],
)
def test_rows_per_group_follow_the_width(columns: int, rows: int) -> None:
    assert row_group_rows(columns) == rows


def _largest_group(path: Path) -> int:
    with duckdb.connect() as con:
        found = con.execute(
            "SELECT max(row_group_num_rows) FROM parquet_metadata(?)", [str(path)]
        ).fetchone()
    assert found is not None
    return int(found[0])


def _wide(path: Path) -> Path:
    names = [f"c{i:04d}" for i in range(WIDE)]
    pl.DataFrame(
        {LINEAGE_COLUMN: range(1, ROWS + 1), **{n: [" v "] * ROWS for n in names}}
    ).write_parquet(path)
    return path


def test_csv_and_parquet_imports_write_small_groups_for_a_wide_table(tmp_path: Path) -> None:
    csv = tmp_path / "wide.csv"
    header = ",".join(f"c{i:04d}" for i in range(WIDE))
    csv.write_text(header + "\n" + ("x," * (WIDE - 1) + "x\n") * ROWS, encoding="utf-8")
    source = tmp_path / "plain.parquet"  # the Parquet import refuses about 1,000 columns
    pl.DataFrame({f"c{i:04d}": ["x"] * ROWS for i in range(900)}).write_parquet(source)
    with duckdb.connect() as con:
        parse_csv(con, csv, tmp_path / "from-csv.parquet", CsvOptions())
        parse_parquet(con, source, tmp_path / "from-parquet.parquet")
    assert _largest_group(tmp_path / "from-csv.parquet") == MIN_ROWS
    assert _largest_group(tmp_path / "from-parquet.parquet") == row_group_rows(901)


def test_steps_write_small_groups_for_a_wide_table(tmp_path: Path) -> None:
    source = _wide(tmp_path / "in.parquet")
    apply_operation(
        source, tmp_path / "t.parquet", tmp_path / "tq.parquet", Trim(columns=["c0001"])
    )
    apply_operation(
        source, tmp_path / "d.parquet", tmp_path / "dq.parquet", DeduplicateExact(keys=["c0002"])
    )
    assert _largest_group(tmp_path / "t.parquet") == MIN_ROWS
    assert _largest_group(tmp_path / "d.parquet") <= MIN_ROWS
