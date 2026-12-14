"""INT-040: the retry engine reads a table's input row numbers and writes a table holding
only chosen rows, keeping their row numbers and the table's payload marks."""

import json
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.core.reconcile import ReconcileTableError
from dataloaderpp.core.transforms import LINEAGE_NAME
from dataloaderpp.engines.retry import select_rows, table_rows
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY, payload_excluded


def _table(path: Path, data: dict[str, list[object]], marks: list[str] | None = None) -> Path:
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(marks)} if marks else None
    pl.DataFrame(data).write_parquet(path, metadata=metadata)
    return path


def test_table_rows_are_the_input_row_numbers_in_table_order(tmp_path: Path) -> None:
    table = _table(tmp_path / "t.parquet", {LINEAGE_NAME: [3, 1, 7], "Name": ["a", "b", "c"]})
    assert table_rows(table) == (3, 1, 7)


@pytest.mark.parametrize(
    "data",
    [
        {"Name": ["a"]},
        {LINEAGE_NAME: [1, 1], "Name": ["a", "b"]},
        {LINEAGE_NAME: [1, None], "Name": ["a", "b"]},
    ],
    ids=["no lineage", "repeated", "missing"],
)
def test_a_table_without_usable_row_numbers_is_refused(
    tmp_path: Path, data: dict[str, list[object]]
) -> None:
    with pytest.raises(ReconcileTableError):
        table_rows(_table(tmp_path / "t.parquet", data))


def test_select_rows_keeps_only_the_chosen_rows_and_their_numbers(tmp_path: Path) -> None:
    source = _table(
        tmp_path / "in.parquet",
        {LINEAGE_NAME: [1, 2, 3, 4], "Name": ["a", "b", "c", "d"], "Note": ["w", "x", "y", "z"]},
        marks=["Note"],
    )
    target = tmp_path / "out.parquet"
    rows = select_rows(source, target, (4, 2, 9))
    frame = pl.read_parquet(target)
    assert rows == 2
    assert frame.columns == [LINEAGE_NAME, "Name", "Note"]
    assert frame.get_column(LINEAGE_NAME).to_list() == [2, 4]
    assert frame.get_column("Name").to_list() == ["b", "d"]
    assert payload_excluded(target) == ["Note"]


def test_select_rows_replaces_an_old_target(tmp_path: Path) -> None:
    source = _table(tmp_path / "in.parquet", {LINEAGE_NAME: [1, 2], "Name": ["a", "b"]})
    target = tmp_path / "out.parquet"
    target.write_bytes(b"old")
    assert select_rows(source, target, (1,)) == 1
    assert pl.read_parquet(target).height == 1


def test_select_rows_needs_row_numbers(tmp_path: Path) -> None:
    source = _table(tmp_path / "in.parquet", {"Name": ["a"]})
    with pytest.raises(ReconcileTableError):
        select_rows(source, tmp_path / "out.parquet", (1,))
