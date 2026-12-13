"""INT-019: whole-field handling. `null_columns` blanks a column; `exclude_from_payload`
marks a column so every export leaves it out, and the mark follows the column through
every later operation (§2 privacy row, PRV-06, §7.2)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.core.transforms import Operation, TransformColumnMissingError, TransformResult
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import (
    PAYLOAD_EXCLUDED_KEY,
    apply_operation,
    payload_excluded,
)

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


class Run:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.source = tmp_path / "in.parquet"
        self.steps = 0

    def table(self, columns: dict[str, list[Any]], schema: dict[str, Any] | None = None) -> None:
        rows = len(next(iter(columns.values())))
        types = {LINEAGE_COLUMN: pl.Int64, **(schema or dict.fromkeys(columns, pl.String))}
        pl.DataFrame(
            {LINEAGE_COLUMN: list(range(1, rows + 1)), **columns}, schema=types
        ).write_parquet(self.source)

    def apply(self, **fields: Any) -> TransformResult:
        """Apply one operation; its output becomes the next step's input."""
        self.steps += 1
        target = self.tmp / f"out-{self.steps}.parquet"
        self.quarantine = self.tmp / f"q-{self.steps}.parquet"
        result = apply_operation(
            self.source, target, self.quarantine, ADAPTER.validate_python(fields)
        )
        self.source = target
        return result

    def out(self) -> pl.DataFrame:
        return pl.read_parquet(self.source)

    def marks(self) -> list[str]:
        return payload_excluded(self.source)


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


# null_columns


def test_null_columns_blanks_every_value_and_keeps_the_type(run: Run) -> None:
    run.table(
        {"Note": ["a", None, "c"], "Amount": [1, 2, None]}, {"Note": pl.String, "Amount": pl.Int64}
    )
    result = run.apply(op="null_columns", columns=["Note", "Amount"])
    out = run.out()
    assert out.columns == [LINEAGE_COLUMN, "Note", "Amount"]
    assert out["Note"].to_list() == [None, None, None]
    assert out["Amount"].to_list() == [None, None, None]
    assert out.schema["Amount"] == pl.Int64
    assert out[LINEAGE_COLUMN].to_list() == [1, 2, 3]
    assert (result.rows_in, result.rows_out) == (3, 3)
    assert result.cells_changed == 4


def test_null_columns_refuses_an_unknown_column(run: Run) -> None:
    run.table({"Note": ["a"]})
    with pytest.raises(TransformColumnMissingError):
        run.apply(op="null_columns", columns=["Missing"])


# exclude_from_payload


def test_exclude_from_payload_marks_and_leaves_the_data(run: Run) -> None:
    run.table({"Key": ["k1", "k2"], "Audit": ["x", "y"], "Name": ["Ann", "Bob"]})
    before = run.out()
    result = run.apply(op="exclude_from_payload", columns=["Audit", "Key"])
    assert run.out().equals(before)
    assert run.marks() == ["Key", "Audit"]
    assert result.cells_changed == 0


def test_marks_are_file_metadata_in_table_order(run: Run) -> None:
    run.table({"A": ["1"], "B": ["2"]})
    run.apply(op="exclude_from_payload", columns=["B"])
    metadata = pl.read_parquet_metadata(run.source)
    assert metadata[PAYLOAD_EXCLUDED_KEY] == '["B"]'


def test_marking_twice_keeps_one_mark(run: Run) -> None:
    run.table({"A": ["1"], "B": ["2"]})
    run.apply(op="exclude_from_payload", columns=["A"])
    run.apply(op="exclude_from_payload", columns=["B", "A"])
    assert run.marks() == ["A", "B"]


def test_unmarked_table_has_no_marks(run: Run) -> None:
    run.table({"A": ["1"]})
    assert run.marks() == []
    run.apply(op="trim", columns=["A"])
    assert run.marks() == []


def test_exclude_from_payload_refuses_an_unknown_column(run: Run) -> None:
    run.table({"A": ["1"]})
    with pytest.raises(TransformColumnMissingError):
        run.apply(op="exclude_from_payload", columns=["Nope"])


# Marks follow the column


def test_mark_follows_a_rename(run: Run) -> None:
    run.table({"Audit": ["x"], "Name": ["Ann"]})
    run.apply(op="exclude_from_payload", columns=["Audit"])
    run.apply(op="rename", mapping={"Audit": "AuditNote", "Name": "FullName"})
    assert run.marks() == ["AuditNote"]


def test_mark_is_dropped_with_its_column(run: Run) -> None:
    run.table({"Audit": ["x"], "Name": ["Ann"]})
    run.apply(op="exclude_from_payload", columns=["Audit", "Name"])
    run.apply(op="exclude", columns=["Audit"])
    assert run.marks() == ["Name"]


def test_mark_follows_reorder_into_table_order(run: Run) -> None:
    run.table({"A": ["1"], "B": ["2"], "C": ["3"]})
    run.apply(op="exclude_from_payload", columns=["A", "C"])
    run.apply(op="reorder", columns=["C", "B"])
    assert run.marks() == ["C", "A"]


def test_copies_of_a_marked_column_are_marked(run: Run) -> None:
    run.table({"Secret": ["a b"], "Name": ["Ann"]})
    run.apply(op="exclude_from_payload", columns=["Secret"])
    run.apply(op="derive_copy", column="Secret", into="SecretCopy")
    run.apply(op="split", column="Secret", separator=" ", into=["S1", "S2"])
    run.apply(op="concatenate", columns=["Name", "SecretCopy"], separator="-", into="Joined")
    run.apply(op="derive_copy", column="Name", into="NameCopy")
    assert set(run.marks()) == {"Secret", "SecretCopy", "S1", "S2", "Joined"}
    assert "NameCopy" not in run.marks()


def test_marks_survive_value_operations(run: Run) -> None:
    run.table({"Key": [" a ", "b"], "Amount": ["1", "x"]})
    run.apply(op="exclude_from_payload", columns=["Key"])
    run.apply(op="trim", columns=["Key"])
    run.apply(op="filter_rows", conditions=[{"column": "Key", "test": "not_null"}])
    run.apply(op="null_columns", columns=["Key"])
    run.apply(op="cast", columns=["Amount"], to="integer", on_error="quarantine")
    assert run.marks() == ["Key"]
    assert payload_excluded(run.quarantine) == ["Key"]


def test_marks_survive_dedup_and_its_quarantine(run: Run) -> None:
    run.table({"Key": ["k", "k"], "Name": ["Ann", "Bob"]})
    run.apply(op="exclude_from_payload", columns=["Name"])
    run.apply(op="deduplicate_exact", keys=["Key"], on_conflict="quarantine")
    assert run.marks() == ["Name"]
    assert payload_excluded(run.quarantine) == ["Name"]


def test_marks_survive_time_zone_conversion(run: Run) -> None:
    moment = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
    run.table({"At": [moment]}, {"At": pl.Datetime("us", "UTC")})
    run.apply(op="exclude_from_payload", columns=["At"])
    run.apply(op="convert_time_zone", columns=["At"], to_zone="Europe/Paris")
    assert run.marks() == ["At"]


def test_same_input_and_steps_give_identical_bytes(tmp_path: Path) -> None:
    outputs = []
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        run = Run(folder)
        run.table({"A": ["x", "y"], "B": ["1", "2"]})
        run.apply(op="exclude_from_payload", columns=["B"])
        run.apply(op="null_columns", columns=["A"])
        outputs.append(run.source.read_bytes())
    assert outputs[0] == outputs[1]
