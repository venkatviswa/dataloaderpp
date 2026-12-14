"""INT-053: the duplicate step runs in DuckDB and spills to disk, with INT-017's results.

Every case is run through the old eager engine as well (``tests/unit/_eager_transforms``)
and must give the same table, quarantine file, counts, marks and errors.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from dataloaderpp.core.transforms import (
    DeduplicateExact,
    TransformDuplicateCheckError,
    TransformDuplicateConflictError,
)
from dataloaderpp.engines import dedup
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import apply_operation
from tests.unit import _parity

SEEDS = range(12)
CASES: list[dict[str, Any]] = [
    {"op": "deduplicate_exact"},
    {"op": "deduplicate_exact", "keys": ["Key"], "on_conflict": "quarantine"},
    {"op": "deduplicate_exact", "keys": ["Key"], "on_conflict": "keep_survivor"},
    {"op": "deduplicate_exact", "keys": ["Key"]},
    {"op": "deduplicate_exact", "keys": ["Key", "Code"], "on_conflict": "quarantine"},
    {
        "op": "deduplicate_exact",
        "keys": ["Code"],
        "survivor": "last",
        "on_conflict": "keep_survivor",
    },
    {
        "op": "deduplicate_exact",
        "keys": ["Key"],
        "survivor": "latest_by",
        "order_by": "Score",
        "on_conflict": "quarantine",
    },
    {
        "op": "deduplicate_exact",
        "keys": ["Key"],
        "survivor": "earliest_by",
        "order_by": "Seen",
        "on_conflict": "keep_survivor",
    },
    {
        "op": "deduplicate_exact",
        "keys": ["Code"],
        "survivor": "most_complete",
        "on_conflict": "quarantine",
    },
    {
        "op": "deduplicate_exact",
        "keys": ["Key"],
        "on_conflict": "quarantine",
        "keep_rows": [3, 7, 11, 19, 30, 41],
    },
    {
        "op": "deduplicate_exact",
        "keys": ["Code"],
        "on_conflict": "keep_survivor",
        "keep_rows": [2, 5, 9],
    },
    {"op": "deduplicate_exact", "keys": ["Key"], "on_conflict": "block", "keep_rows": [4]},
    {"op": "deduplicate_exact", "keys": ["Missing"]},
    {"op": "deduplicate_exact", "keys": ["Key"], "survivor": "latest_by", "order_by": "Name"},
]


def _id(case: dict[str, Any]) -> str:
    return "-".join(f"{k}={v}" for k, v in case.items() if k != "op") or "whole-row"


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case", CASES, ids=[_id(c) for c in CASES])
def test_same_results_as_the_eager_engine(seed: int, case: dict[str, Any], tmp_path: Path) -> None:
    source = _parity.write(_parity.table(seed), tmp_path / "in.parquet")
    _parity.compare(tmp_path, source, _parity.operation(case))


@pytest.mark.parametrize("case", CASES[:3], ids=[_id(c) for c in CASES[:3]])
def test_marks_follow_the_table_and_the_quarantine_file(
    case: dict[str, Any], tmp_path: Path
) -> None:
    source = _parity.write(_parity.table(5), tmp_path / "in.parquet", ("Note", "Name"))
    seen = _parity.compare(tmp_path, source, _parity.operation(case))
    assert seen.marks == ["Name", "Note"]


def test_empty_table_and_lineage_only_table(tmp_path: Path) -> None:
    empty = _parity.table(1).head(0)
    source = _parity.write(empty, tmp_path / "empty.parquet")
    _parity.compare(tmp_path / "a", source, _parity.operation(CASES[1]))
    only = pl.DataFrame({LINEAGE_COLUMN: [1, 2, 3]})
    source = _parity.write(only, tmp_path / "only.parquet")
    _parity.compare(tmp_path / "b", source, _parity.operation(CASES[0]))


def test_runs_on_a_caller_connection_with_a_memory_cap(tmp_path: Path) -> None:
    """A connection like the workspace's: spill folder set, memory capped, then locked."""
    source = _parity.write(_parity.table(3, rows=400), tmp_path / "in.parquet")
    spill = tmp_path / "spill"
    spill.mkdir()
    con = duckdb.connect(config={"temp_directory": str(spill), "memory_limit": "256MB"})
    con.execute("SET lock_configuration = true")
    for i, case in enumerate(CASES[:10]):
        folder = tmp_path / f"case{i}"
        folder.mkdir()
        _parity.compare(folder, source, _parity.operation(case), con=con)
    names = [r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()]
    assert names == []  # its work tables are dropped


def test_a_large_table_spills_instead_of_running_out_of_memory(tmp_path: Path) -> None:
    rows = 400_000
    wide = pl.DataFrame(
        {
            LINEAGE_COLUMN: pl.int_range(1, rows + 1, eager=True),
            **{
                f"c{i}": pl.int_range(0, rows, eager=True).cast(pl.String) + f"-{i}-padding-text"
                for i in range(12)
            },
        }
    )
    wide = pl.concat([wide, wide.head(1000).with_columns(pl.col(LINEAGE_COLUMN) + rows)])
    source = tmp_path / "wide.parquet"
    wide.write_parquet(source)
    spill = tmp_path / "spill"
    spill.mkdir()
    con = duckdb.connect(config={"temp_directory": str(spill), "memory_limit": "100MB"})
    counts = dedup.deduplicate(
        source,
        tmp_path / "out.parquet",
        tmp_path / "q.parquet",
        DeduplicateExact(),
        None,
        con=con,
    )
    assert counts == dedup.DedupCounts(rows + 1000, rows, 0, 1000)
    out = pl.read_parquet(tmp_path / "out.parquet")
    assert out[LINEAGE_COLUMN].to_list() == list(range(1, rows + 1))


def test_helper_files_are_removed_after_success_and_after_a_block(tmp_path: Path) -> None:
    source = _parity.write(_parity.table(2), tmp_path / "in.parquet")
    work = tmp_path / "work"
    work.mkdir()
    apply_operation(source, work / "out.parquet", work / "q.parquet", _parity.operation(CASES[1]))
    assert sorted(p.name for p in work.iterdir()) == ["out.parquet", "q.parquet"]
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    with pytest.raises(TransformDuplicateConflictError):
        apply_operation(
            source,
            blocked / "out.parquet",
            blocked / "q.parquet",
            _parity.operation({"op": "deduplicate_exact", "keys": ["Key"]}),
        )
    assert list(blocked.iterdir()) == []


@pytest.mark.parametrize("keys", [None, ["Key"]])
def test_rows_that_only_look_alike_are_never_dropped(
    keys: list[str] | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copies are found by a hash of the row; every copy is then compared value by value
    with the row kept, so a hash collision stops the run instead of losing a row."""
    monkeypatch.setattr(dedup, "_version", lambda _data: "0::UBIGINT")
    frame = pl.DataFrame({LINEAGE_COLUMN: [1, 2], "Key": [1, 1], "Name": ["a", "b"]})
    source = _parity.write(frame, tmp_path / "in.parquet")
    with pytest.raises(TransformDuplicateCheckError):
        dedup.deduplicate(
            source,
            tmp_path / "out.parquet",
            tmp_path / "q.parquet",
            DeduplicateExact(keys=keys),
            None,
        )
    assert not (tmp_path / "out.parquet").exists()


def test_a_null_beside_a_value_names_the_column_that_differs(tmp_path: Path) -> None:
    """A null beside a value counts as a difference, two nulls don't, and the first column
    in table order that differs is named."""
    frame = pl.DataFrame(
        {
            LINEAGE_COLUMN: [1, 2, 3, 4, 5, 6],
            "Key": ["a", "a", "b", "b", "c", "c"],
            "Same": ["x", "x", None, None, "y", "y"],
            "Odd": ["p", None, None, None, "r", "s"],
            "Late": ["u", "u", "v", "w", None, None],
        }
    )
    source = _parity.write(frame, tmp_path / "in.parquet")
    op = _parity.operation(
        {"op": "deduplicate_exact", "keys": ["Key"], "on_conflict": "quarantine"}
    )
    _parity.compare(tmp_path / "run", source, op)
    out = tmp_path / "run2"
    out.mkdir()
    apply_operation(source, out / "t.parquet", out / "q.parquet", op)
    failed = pl.read_parquet(out / "q.parquet").get_column(dedup.FAILED_COLUMN).to_list()
    assert failed == ["Odd", "Odd", "Late", "Late", "Odd", "Odd"]
