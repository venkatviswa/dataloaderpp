"""INT-050: `diff_tables` compares two tables row by row through the lineage column and
reports counts only (CLI-02)."""

from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.core.diffs import ColumnChange, DiffLineageError
from dataloaderpp.core.transforms import LINEAGE_NAME
from dataloaderpp.engines.diff import diff_tables


def _table(tmp_path: Path, name: str, data: dict[str, list[object]], **schema: pl.DataType) -> Path:
    path = tmp_path / f"{name}.parquet"
    pl.DataFrame(data, schema_overrides=schema or None).write_parquet(path)
    return path


BASE = {
    LINEAGE_NAME: [1, 2, 3],
    "Name": ["Ann", "Bob", None],
    "Amount": ["10", "20", "30"],
}


def test_identical_tables_report_nothing(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", BASE)
    b = _table(tmp_path, "b", BASE)
    diff = diff_tables(a, b)
    assert diff.identical
    assert (diff.rows_a, diff.rows_b, diff.rows_matched) == (3, 3, 3)


def test_changed_cells_are_counted_by_column_and_null_equals_null(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", BASE)
    b = _table(
        tmp_path,
        "b",
        {LINEAGE_NAME: [1, 2, 3], "Name": ["ANN", "Bob", None], "Amount": ["10", None, "31"]},
    )
    diff = diff_tables(a, b)
    assert diff.cells_changed == (
        ColumnChange(column="Name", cells=1),
        ColumnChange(column="Amount", cells=2),
    )
    assert diff.cells_changed_total == 3
    assert diff.rows_added == diff.rows_removed == 0


def test_rows_are_matched_by_lineage_not_position(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", BASE)
    b = _table(
        tmp_path,
        "b",
        {LINEAGE_NAME: [3, 1, 2], "Name": [None, "Ann", "Bob"], "Amount": ["30", "10", "20"]},
    )
    assert diff_tables(a, b).identical


def test_added_and_removed_rows(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", BASE)
    b = _table(
        tmp_path,
        "b",
        {
            LINEAGE_NAME: [2, 3, 7, 8],
            "Name": ["Bob", None, "Cy", "Di"],
            "Amount": ["20", "30", "1", "2"],
        },
    )
    diff = diff_tables(a, b)
    assert (diff.rows_matched, diff.rows_removed, diff.rows_added) == (2, 1, 2)
    assert diff.cells_changed == ()


def test_added_removed_and_retyped_columns(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", BASE | {"Fax": ["x", "y", "z"]})
    b = _table(
        tmp_path,
        "b",
        {
            LINEAGE_NAME: [1, 2, 3],
            "Email": ["e", "f", "g"],
            "Name": ["Ann", "Bob", None],
            "Amount": [10, 20, 30],
        },
    )
    diff = diff_tables(a, b)
    assert diff.columns_added == ("Email",)
    assert diff.columns_removed == ("Fax",)
    assert diff.columns_retyped == ("Amount",)
    # "10" cast to 10 keeps its text form, so no cell changed.
    assert diff.cells_changed == ()


def test_a_cast_that_changes_the_text_counts(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", {LINEAGE_NAME: [1, 2], "Code": ["007", "8"]})
    b = _table(tmp_path, "b", {LINEAGE_NAME: [1, 2], "Code": [7, 8]})
    assert diff_tables(a, b).cells_changed == (ColumnChange(column="Code", cells=1),)


def test_a_column_named_like_an_internal_suffix_is_compared_correctly(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", {LINEAGE_NAME: [1], "x": ["1"], "x_right": ["2"]})
    b = _table(tmp_path, "b", {LINEAGE_NAME: [1], "x": ["1"], "x_right": ["3"]})
    assert diff_tables(a, b).cells_changed == (ColumnChange(column="x_right", cells=1),)


def test_columns_follow_the_second_tables_order(tmp_path: Path) -> None:
    a = _table(tmp_path, "a", {LINEAGE_NAME: [1], "A": ["1"], "B": ["1"]})
    b = _table(tmp_path, "b", {LINEAGE_NAME: [1], "B": ["2"], "A": ["2"]})
    assert [c.column for c in diff_tables(a, b).cells_changed] == ["B", "A"]


@pytest.mark.parametrize(
    "data",
    [
        {"Name": ["Ann"]},
        {LINEAGE_NAME: [1, 1], "Name": ["Ann", "Bob"]},
        {LINEAGE_NAME: [1, None], "Name": ["Ann", "Bob"]},
    ],
)
def test_missing_or_repeated_lineage_is_refused(
    tmp_path: Path, data: dict[str, list[object]]
) -> None:
    good = _table(tmp_path, "good", {LINEAGE_NAME: [1], "Name": ["Ann"]})
    bad = _table(tmp_path, "bad", data)
    with pytest.raises(DiffLineageError):
        diff_tables(good, bad)
    with pytest.raises(DiffLineageError):
        diff_tables(bad, good)


def test_empty_tables(tmp_path: Path) -> None:
    a = _table(
        tmp_path,
        "a",
        {LINEAGE_NAME: [], "Name": []},
        **{LINEAGE_NAME: pl.Int64(), "Name": pl.String()},
    )
    b = _table(tmp_path, "b", {LINEAGE_NAME: [1], "Name": ["Ann"]})
    diff = diff_tables(a, b)
    assert (diff.rows_a, diff.rows_b, diff.rows_matched, diff.rows_added) == (0, 1, 0, 1)
