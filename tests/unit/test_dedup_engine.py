"""INT-017: exact duplicates by whole row or business key; survivor rules; conflicts block,
are quarantined as a group, or keep the survivor and set the rest aside (PREP-04, §7.1)."""

from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.core.transforms import (
    Operation,
    TransformBlockedError,
    TransformColumnMissingError,
    TransformColumnTypeError,
    TransformDuplicateConflictError,
    TransformResult,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import (
    FAILED_COLUMN,
    GROUP_COLUMN,
    REASON_COLUMN,
    apply_operation,
)

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


class Run:
    def __init__(self, tmp_path: Path) -> None:
        self.source = tmp_path / "in.parquet"
        self.target = tmp_path / "out.parquet"
        self.quarantine = tmp_path / "quarantine.parquet"

    def table(self, columns: dict[str, list[Any]], schema: dict[str, Any] | None = None) -> None:
        rows = len(next(iter(columns.values())))
        types = {LINEAGE_COLUMN: pl.Int64, **(schema or dict.fromkeys(columns, pl.String))}
        pl.DataFrame(
            {LINEAGE_COLUMN: list(range(1, rows + 1)), **columns}, schema=types
        ).write_parquet(self.source)

    def dedup(self, **fields: Any) -> TransformResult:
        operation = ADAPTER.validate_python({"op": "deduplicate_exact", **fields})
        return apply_operation(self.source, self.target, self.quarantine, operation)

    def out(self) -> pl.DataFrame:
        return pl.read_parquet(self.target)

    def rows(self) -> list[int]:
        return self.out()[LINEAGE_COLUMN].to_list()

    def quarantined(self) -> pl.DataFrame:
        return pl.read_parquet(self.quarantine)


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def _counts(result: TransformResult) -> tuple[int, int, int, int]:
    return (result.rows_in, result.rows_out, result.rows_deduplicated, result.rows_quarantined)


# Identical copies


def test_whole_row_copies_are_removed_and_counted(run: Run) -> None:
    run.table({"A": ["x", "y", "x", "x", "z"], "B": ["1", "2", "1", "1", "3"]})
    result = run.dedup()
    assert run.rows() == [1, 2, 5]
    assert _counts(result) == (5, 3, 2, 0)
    assert result.cells_changed == 0
    assert not run.quarantine.exists()


def test_whole_row_mode_treats_nulls_as_equal(run: Run) -> None:
    run.table({"A": ["x", "x", None, None], "B": [None, None, "1", "1"]})
    result = run.dedup()
    assert run.rows() == [1, 3]
    assert result.rows_deduplicated == 2


def test_key_duplicates_that_agree_are_removed(run: Run) -> None:
    run.table({"Email": ["a@x", "b@x", "a@x"], "Name": ["Ann", "Bo", "Ann"]})
    result = run.dedup(keys=["Email"])
    assert run.rows() == [1, 2]
    assert result.rows_deduplicated == 1


def test_rows_with_a_null_key_never_match(run: Run) -> None:
    run.table({"Email": [None, None, "a@x", "a@x"], "Name": ["Ann", "Ann", "Bo", "Bo"]})
    result = run.dedup(keys=["Email"])
    assert run.rows() == [1, 2, 3]
    assert result.rows_deduplicated == 1


def test_no_duplicates_leaves_the_table_as_it_was(run: Run) -> None:
    run.table({"A": ["x", "y"]})
    result = run.dedup(keys=["A"], on_conflict="keep_survivor")
    assert run.out().equals(pl.read_parquet(run.source))
    assert _counts(result) == (2, 2, 0, 0)


def test_row_order_is_kept(run: Run) -> None:
    run.table({"K": ["b", "a", "b", "c", "a"], "V": ["1", "2", "1", "3", "2"]})
    run.dedup(keys=["K"], survivor="last")
    assert run.rows() == [3, 4, 5]


# Conflicts


def _conflicting(run: Run) -> None:
    run.table(
        {
            "Email": ["a@x", "b@x", "a@x", "a@x", "c@x"],
            "Name": ["Ann", "Bo", "Ann", "Anne", "Cy"],
            "Phone": ["1", "2", "1", "1", "3"],
        }
    )


def test_conflict_blocks_by_default_with_count_and_rows(run: Run) -> None:
    _conflicting(run)
    with pytest.raises(TransformDuplicateConflictError) as caught:
        run.dedup(keys=["Email"])
    assert isinstance(caught.value, TransformBlockedError)
    assert caught.value.code == "transform_duplicate_conflict"
    assert caught.value.count == 3
    assert caught.value.rows == [1, 3, 4]
    assert "Ann" not in str(caught.value)
    assert "a@x" not in str(caught.value)
    assert not run.target.exists()


def test_quarantine_sets_the_whole_group_aside(run: Run) -> None:
    _conflicting(run)
    result = run.dedup(keys=["Email"], on_conflict="quarantine")
    assert run.rows() == [2, 5]
    assert _counts(result) == (5, 2, 0, 3)
    q = run.quarantined()
    assert q.columns == [
        LINEAGE_COLUMN,
        "Email",
        "Name",
        "Phone",
        FAILED_COLUMN,
        REASON_COLUMN,
        GROUP_COLUMN,
    ]
    assert q[LINEAGE_COLUMN].to_list() == [1, 3, 4]
    assert q[REASON_COLUMN].to_list() == ["duplicate_conflict"] * 3
    assert q[FAILED_COLUMN].to_list() == ["Name"] * 3
    assert q[GROUP_COLUMN].to_list() == [1, 1, 1]


def test_keep_survivor_keeps_the_rule_row_and_sets_aside_the_ones_that_differ(run: Run) -> None:
    _conflicting(run)
    result = run.dedup(keys=["Email"], on_conflict="keep_survivor")
    # Row 3 is an identical copy of survivor 1, so it is removed and counted; row 4
    # differs, so it is set aside for review.
    assert run.rows() == [1, 2, 5]
    assert _counts(result) == (5, 3, 1, 1)
    q = run.quarantined()
    assert q[LINEAGE_COLUMN].to_list() == [4]
    assert q[REASON_COLUMN].to_list() == ["duplicate_not_survivor"]
    assert q[FAILED_COLUMN].to_list() == ["Name"]
    assert q[GROUP_COLUMN].to_list() == [1]


def test_first_differing_column_follows_table_order(run: Run) -> None:
    run.table({"K": ["a", "a"], "X": ["1", "1"], "Y": ["p", "q"], "Z": ["m", "n"]})
    run.dedup(keys=["K"], on_conflict="quarantine")
    assert run.quarantined()[FAILED_COLUMN].to_list() == ["Y", "Y"]


def test_a_null_and_a_value_are_a_conflict(run: Run) -> None:
    run.table({"K": ["a", "a"], "V": ["1", None]})
    with pytest.raises(TransformDuplicateConflictError):
        run.dedup(keys=["K"])


# Survivor rules


def _dated(run: Run) -> None:
    run.table(
        {
            "K": ["a", "a", "a", "b"],
            "When": [date(2024, 1, 2), date(2024, 3, 1), None, date(2024, 1, 1)],
            "V": ["old", "new", "none", "only"],
        },
        schema={"K": pl.String, "When": pl.Date, "V": pl.String},
    )


@pytest.mark.parametrize(
    ("survivor", "order_by", "kept"),
    [
        ("first", None, 1),
        ("last", None, 3),
        ("latest_by", "When", 2),
        ("earliest_by", "When", 1),
    ],
)
def test_survivor_rules(run: Run, survivor: str, order_by: str | None, kept: int) -> None:
    _dated(run)
    fields: dict[str, Any] = {"keys": ["K"], "survivor": survivor, "on_conflict": "keep_survivor"}
    if order_by:
        fields["order_by"] = order_by
    run.dedup(**fields)
    assert run.rows() == sorted([kept, 4])
    assert run.quarantined()[GROUP_COLUMN].to_list() == [kept, kept]


def test_null_order_by_loses_even_when_earliest(run: Run) -> None:
    run.table(
        {"K": ["a", "a"], "When": [None, date(2025, 1, 1)], "V": ["x", "y"]},
        schema={"K": pl.String, "When": pl.Date, "V": pl.String},
    )
    run.dedup(keys=["K"], survivor="earliest_by", order_by="When", on_conflict="keep_survivor")
    assert run.rows() == [2]


def test_order_by_ties_go_to_the_earliest_row(run: Run) -> None:
    run.table(
        {"K": ["a", "a", "a"], "N": [5, 9, 9], "V": ["x", "y", "z"]},
        schema={"K": pl.String, "N": pl.Int64, "V": pl.String},
    )
    run.dedup(keys=["K"], survivor="latest_by", order_by="N", on_conflict="keep_survivor")
    assert run.rows() == [2]


def test_most_complete_keeps_the_row_with_most_values(run: Run) -> None:
    run.table(
        {
            "K": ["a", "a", "a"],
            "Phone": [None, "1", "1"],
            "City": [None, None, "Oslo"],
        }
    )
    run.dedup(keys=["K"], survivor="most_complete", on_conflict="keep_survivor")
    assert run.rows() == [3]


def test_most_complete_ties_go_to_the_earliest_row(run: Run) -> None:
    run.table({"K": ["a", "a"], "Phone": ["1", None], "City": [None, "Oslo"]})
    run.dedup(keys=["K"], survivor="most_complete", on_conflict="keep_survivor")
    assert run.rows() == [1]


def test_identical_group_keeps_the_rule_row(run: Run) -> None:
    run.table({"K": ["a", "a", "a"]})
    result = run.dedup(survivor="last")
    assert run.rows() == [3]
    assert result.rows_deduplicated == 2


# Checks


def test_missing_key_column_is_refused(run: Run) -> None:
    run.table({"A": ["x"]})
    with pytest.raises(TransformColumnMissingError) as caught:
        run.dedup(keys=["Nope"])
    assert caught.value.column == "Nope"


def test_missing_order_by_column_is_refused(run: Run) -> None:
    run.table({"A": ["x"]})
    with pytest.raises(TransformColumnMissingError):
        run.dedup(keys=["A"], survivor="latest_by", order_by="When")


def test_text_order_by_is_refused(run: Run) -> None:
    run.table({"A": ["x"], "When": ["2024-01-01"]})
    with pytest.raises(TransformColumnTypeError) as caught:
        run.dedup(keys=["A"], survivor="latest_by", order_by="When")
    assert caught.value.column == "When"


def test_same_input_and_step_give_the_same_bytes(run: Run, tmp_path: Path) -> None:
    _conflicting(run)
    run.dedup(keys=["Email"], on_conflict="keep_survivor")
    first = (run.target.read_bytes(), run.quarantine.read_bytes())
    run.dedup(keys=["Email"], on_conflict="keep_survivor")
    assert (run.target.read_bytes(), run.quarantine.read_bytes()) == first
