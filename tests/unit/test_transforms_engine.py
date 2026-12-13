"""INT-015: each transform operation on a small table; lineage kept; block, quarantine and
skip (PREP-01 to 03, PREP-05, §7.2)."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter, ValidationError

from dataloaderpp.core.transforms import (
    Operation,
    TransformBadPatternError,
    TransformBadZoneError,
    TransformBlockedError,
    TransformColumnExistsError,
    TransformColumnMissingError,
    TransformColumnTypeError,
    TransformFillTypeError,
    TransformResult,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import (
    FAILED_COLUMN,
    REASON_COLUMN,
    apply_operation,
)

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


def _op(op: str, **fields: Any) -> Operation:
    return ADAPTER.validate_python({"op": op, **fields})


class Run:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.source = tmp_path / "in.parquet"
        self.target = tmp_path / "out.parquet"
        self.quarantine = tmp_path / "quarantine.parquet"

    def table(self, columns: dict[str, list[Any]], schema: dict[str, Any] | None = None) -> None:
        rows = len(next(iter(columns.values())))
        types = {LINEAGE_COLUMN: pl.Int64, **(schema or dict.fromkeys(columns, pl.String))}
        pl.DataFrame(
            {LINEAGE_COLUMN: list(range(1, rows + 1)), **columns}, schema=types
        ).write_parquet(self.source)

    def apply(self, op: str, **fields: Any) -> TransformResult:
        return apply_operation(self.source, self.target, self.quarantine, _op(op, **fields))

    def out(self) -> pl.DataFrame:
        return pl.read_parquet(self.target)

    def col(self, name: str) -> list[Any]:
        return self.out()[name].to_list()

    def quarantined(self) -> pl.DataFrame:
        return pl.read_parquet(self.quarantine)


def _stamps(series: pl.Series) -> list[str | None]:
    """Zone-aware values as text, formatted by Polars: turning them into Python datetimes
    needs the ``tzdata`` package on Windows, which the app does not install."""
    return series.dt.strftime("%Y-%m-%dT%H:%M:%S%z").to_list()


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


# PREP-01 text


def test_trim_keeps_nulls_and_counts_changes(run: Run) -> None:
    run.table({"A": ["  a ", None, "b", "\tc\n"], "B": [" x ", "y", None, None]})
    result = run.apply("trim", columns=["A"])
    assert run.col("A") == ["a", None, "b", "c"]
    assert run.col("B") == [" x ", "y", None, None]
    assert run.out().columns[0] == LINEAGE_COLUMN
    assert run.col(LINEAGE_COLUMN) == [1, 2, 3, 4]
    assert result == TransformResult(
        rows_in=4, rows_out=4, rows_quarantined=0, rows_skipped=0, rows_filtered=0, cells_changed=2
    )
    assert not run.quarantine.exists()


def test_collapse_whitespace(run: Run) -> None:
    run.table({"A": [" a   b ", "c\t\td", None]})
    run.apply("collapse_whitespace", columns=["A"])
    assert run.col("A") == ["a b", "c d", None]


@pytest.mark.parametrize(
    ("case", "expected"),
    [("upper", ["ANN LEE", None]), ("lower", ["ann lee", None]), ("title", ["Ann Lee", None])],
)
def test_change_case(run: Run, case: str, expected: list[str | None]) -> None:
    run.table({"A": ["aNN lEE", None]})
    run.apply("change_case", columns=["A"], case=case)
    assert run.col("A") == expected


def test_replace_is_literal(run: Run) -> None:
    run.table({"A": ["a.b.c", "abc", None]})
    run.apply("replace", columns=["A"], find=".", replace_with="-")
    assert run.col("A") == ["a-b-c", "abc", None]


def test_regex_replace(run: Run) -> None:
    run.table({"A": ["call 555 0100", "none", None]})
    result = run.apply("regex_replace", columns=["A"], pattern=r"[0-9]+", replace_with="#")
    assert run.col("A") == ["call # #", "none", None]
    assert result.cells_changed == 1


def test_regex_the_engine_cannot_run_is_refused(run: Run) -> None:
    run.table({"A": ["x"]})
    with pytest.raises(TransformBadPatternError):
        run.apply("regex_replace", columns=["A"], pattern=r"(?=x)", replace_with="y")
    assert not run.target.exists()


def test_split_keeps_extra_pieces_in_the_last_column(run: Run) -> None:
    run.table({"A": ["a,b,c", "d", None], "Z": ["1", "2", "3"]})
    run.apply("split", column="A", into=["First", "Rest"], separator=",")
    assert run.out().columns == [LINEAGE_COLUMN, "A", "First", "Rest", "Z"]
    assert run.col("First") == ["a", "d", None]
    assert run.col("Rest") == ["b,c", None, None]


def test_concatenate_skips_or_keeps_nulls(run: Run) -> None:
    run.table({"A": ["a", None, None], "B": ["b", "y", None]})
    run.apply("concatenate", columns=["A", "B"], into="C", separator=" ")
    assert run.col("C") == ["a b", "y", None]
    run.apply("concatenate", columns=["A", "B"], into="C", separator=" ", nulls="null")
    assert run.col("C") == ["a b", None, None]


# PREP-02 columns


def test_rename_reorder_exclude_and_copy(run: Run) -> None:
    run.table({"A": ["1"], "B": ["2"], "C": ["3"]})
    run.apply("rename", mapping={"A": "Alpha"})
    assert run.out().columns == [LINEAGE_COLUMN, "Alpha", "B", "C"]
    run.apply("reorder", columns=["C", "A"])
    assert run.out().columns == [LINEAGE_COLUMN, "C", "A", "B"]
    run.apply("exclude", columns=["B"])
    assert run.out().columns == [LINEAGE_COLUMN, "A", "C"]
    run.apply("derive_copy", column="B", into="B2")
    assert run.out().columns == [LINEAGE_COLUMN, "A", "B", "B2", "C"]
    assert run.col("B2") == ["2"]


def test_missing_and_clashing_columns_refused(run: Run) -> None:
    run.table({"A": ["1"], "B": ["2"]})
    with pytest.raises(TransformColumnMissingError) as missing:
        run.apply("trim", columns=["Nope"])
    assert missing.value.column == "Nope"
    assert "Nope" not in str(missing.value)
    with pytest.raises(TransformColumnExistsError):
        run.apply("rename", mapping={"A": "B"})
    with pytest.raises(TransformColumnExistsError):
        run.apply("derive_copy", column="A", into="B")
    with pytest.raises(ValidationError):
        run.apply("rename", mapping={"A": LINEAGE_COLUMN})
    assert not run.target.exists()


def test_table_without_lineage_refused(run: Run) -> None:
    pl.DataFrame({"A": ["1"]}).write_parquet(run.source)
    with pytest.raises(TransformColumnMissingError):
        run.apply("trim", columns=["A"])


def test_cast_integer_strips_and_finds_failures(run: Run) -> None:
    run.table({"A": [" 12 ", "007", None, "", "1.5", "x"]})
    with pytest.raises(TransformBlockedError) as blocked:
        run.apply("cast", columns=["A"], to="integer")
    assert blocked.value.count == 2
    assert blocked.value.rows == [5, 6]
    assert not run.target.exists()
    result = run.apply("cast", columns=["A"], to="integer", on_error="quarantine")
    assert run.out()["A"].dtype == pl.Int64
    assert run.col("A") == [12, 7, None, None]
    assert run.col(LINEAGE_COLUMN) == [1, 2, 3, 4]
    assert result.rows_quarantined == 2
    assert result.rows_out == 4
    quarantined = run.quarantined()
    assert quarantined.columns == [LINEAGE_COLUMN, "A", FAILED_COLUMN, REASON_COLUMN]
    assert quarantined[LINEAGE_COLUMN].to_list() == [5, 6]
    assert quarantined["A"].to_list() == ["1.5", "x"]
    assert quarantined[FAILED_COLUMN].to_list() == ["A", "A"]
    assert quarantined[REASON_COLUMN].to_list() == ["cast_integer", "cast_integer"]


def test_skip_drops_failing_rows_and_counts_them(run: Run) -> None:
    run.table({"A": ["1", "x", "3"]})
    result = run.apply("cast", columns=["A"], to="integer", on_error="skip")
    assert run.col("A") == [1, 3]
    assert result.rows_skipped == 1
    assert result.rows_quarantined == 0
    assert not run.quarantine.exists()


def test_integer_overflow_is_a_failure(run: Run) -> None:
    run.table({"A": ["9223372036854775807", "9223372036854775808"]})
    result = run.apply("cast", columns=["A"], to="integer", on_error="skip")
    assert run.col("A") == [9223372036854775807]
    assert result.rows_skipped == 1


def test_cast_decimal_never_rounds(run: Run) -> None:
    run.table({"A": ["1.25", "-3", "1.256", "1,5"]})
    run.apply("cast", columns=["A"], to="decimal", scale=2, on_error="quarantine")
    assert run.col("A") == [Decimal("1.25"), Decimal("-3.00")]
    assert run.quarantined()[REASON_COLUMN].to_list() == ["cast_decimal", "cast_decimal"]


def test_cast_boolean_spellings(run: Run) -> None:
    run.table({"A": ["Yes", "no", "TRUE", "0", "maybe", None]})
    run.apply("cast", columns=["A"], to="boolean", on_error="skip")
    assert run.col("A") == [True, False, True, False, None]
    run.apply(
        "cast",
        columns=["A"],
        to="boolean",
        true_values=["si"],
        false_values=["no"],
        on_error="skip",
    )
    assert run.col("A") == [False, None]


def test_cast_to_text_from_a_typed_column(run: Run) -> None:
    run.table({"A": [1, None, 30]}, schema={"A": pl.Int64})
    run.apply("cast", columns=["A"], to="text")
    assert run.col("A") == ["1", None, "30"]


def test_two_failing_columns_name_the_first(run: Run) -> None:
    run.table({"A": ["x", "1"], "B": ["y", "z"]})
    run.apply("cast", columns=["A", "B"], to="integer", on_error="quarantine")
    quarantined = run.quarantined()
    assert quarantined[LINEAGE_COLUMN].to_list() == [1, 2]
    assert quarantined[FAILED_COLUMN].to_list() == ["A", "B"]
    assert run.out().height == 0


# PREP-03 blanks, fills and filters


def test_blank_to_null(run: Run) -> None:
    run.table({"A": ["", "  ", "a", None]})
    result = run.apply("blank_to_null", columns=["A"])
    assert run.col("A") == [None, None, "a", None]
    assert result.cells_changed == 2


def test_fill_null_on_text_and_typed_columns(run: Run) -> None:
    run.table({"A": [None, "a"], "N": [None, 2]}, schema={"A": pl.String, "N": pl.Int64})
    run.apply("fill_null", columns=["A"], value="unknown")
    assert run.col("A") == ["unknown", "a"]
    run.apply("fill_null", columns=["N"], value="0")
    assert run.col("N") == [0, 2]
    with pytest.raises(TransformFillTypeError):
        run.apply("fill_null", columns=["N"], value="zero")


def test_filter_rows_all_any_and_drop(run: Run) -> None:
    run.table({"A": ["x", "y", None, "x"], "B": ["1", None, "3", "4"]})
    result = run.apply(
        "filter_rows",
        conditions=[
            {"column": "A", "test": "equals", "value": "x"},
            {"column": "B", "test": "not_null"},
        ],
    )
    assert run.col(LINEAGE_COLUMN) == [1, 4]
    assert result.rows_filtered == 2
    run.apply(
        "filter_rows",
        join="any",
        conditions=[
            {"column": "A", "test": "is_null"},
            {"column": "B", "test": "matches", "value": "^[34]$"},
        ],
    )
    assert run.col(LINEAGE_COLUMN) == [3, 4]
    run.apply(
        "filter_rows", keep=False, conditions=[{"column": "A", "test": "not_equals", "value": "x"}]
    )
    assert run.col(LINEAGE_COLUMN) == [1, 3, 4]


# PREP-05 dates, zones, decimals, maps


def test_parse_date_tries_formats_in_order(run: Run) -> None:
    run.table({"A": ["2026-12-13", "13/12/2026", "", None, "31/02/2026"]})
    run.apply("parse_date", columns=["A"], formats=["%Y-%m-%d", "%d/%m/%Y"], on_error="quarantine")
    assert run.out()["A"].dtype == pl.Date
    assert run.col("A") == [date(2026, 12, 13), date(2026, 12, 13), None, None]
    assert run.quarantined()[REASON_COLUMN].to_list() == ["parse_date"]


def test_parse_datetime_in_a_named_zone_gives_utc(run: Run) -> None:
    run.table({"A": ["2026-07-01 09:00", "2026-03-08 02:30", "2026-11-01 01:30", "nope"]})
    run.apply(
        "parse_datetime",
        columns=["A"],
        formats=["%Y-%m-%d %H:%M"],
        source_zone="America/New_York",
        on_error="quarantine",
    )
    assert str(run.out()["A"].dtype) == "Datetime(time_unit='us', time_zone='UTC')"
    assert _stamps(run.out()["A"]) == ["2026-07-01T13:00:00+0000"]
    reasons = run.quarantined()[REASON_COLUMN].to_list()
    assert reasons == ["time_not_in_zone", "time_ambiguous_in_zone", "parse_datetime"]


def test_parse_datetime_with_an_offset(run: Run) -> None:
    run.table({"A": ["2026-01-02T03:04:05+0100"]})
    run.apply("parse_datetime", columns=["A"], formats=["%Y-%m-%dT%H:%M:%S%z"])
    assert _stamps(run.out()["A"]) == ["2026-01-02T02:04:05+0000"]


def test_unknown_zone_refused(run: Run) -> None:
    run.table({"A": ["2026-01-02 03:04"]})
    with pytest.raises(TransformBadZoneError):
        run.apply(
            "parse_datetime", columns=["A"], formats=["%Y-%m-%d %H:%M"], source_zone="Mars/Base"
        )


def test_convert_time_zone_and_wrong_type(run: Run) -> None:
    run.table({"A": ["2026-07-01 13:00"]})
    run.apply("parse_datetime", columns=["A"], formats=["%Y-%m-%d %H:%M"], source_zone="UTC")
    run.source.write_bytes(run.target.read_bytes())
    run.apply("convert_time_zone", columns=["A"], to_zone="Europe/Paris")
    assert str(run.out()["A"].dtype) == "Datetime(time_unit='us', time_zone='Europe/Paris')"
    assert _stamps(run.out()["A"]) == ["2026-07-01T15:00:00+0200"]
    run.table({"A": ["text"]})
    with pytest.raises(TransformColumnTypeError):
        run.apply("convert_time_zone", columns=["A"], to_zone="Europe/Paris")


def test_parse_decimal_with_comma_and_grouping(run: Run) -> None:
    run.table({"A": ["1.234,5", "-0,25", "12", "1,234", "abc", None]})
    result = run.apply(
        "parse_decimal",
        columns=["A"],
        decimal_separator=",",
        grouping_separator=".",
        scale=2,
        on_error="skip",
    )
    assert run.col("A") == [Decimal("1234.50"), Decimal("-0.25"), Decimal("12.00"), None]
    assert result.rows_skipped == 2


def test_map_values_keep_null_and_error(run: Run) -> None:
    run.table({"A": ["y", "n", "?", None]})
    run.apply("map_values", columns=["A"], mapping={"y": "Yes", "n": "No"})
    assert run.col("A") == ["Yes", "No", "?", None]
    run.apply("map_values", columns=["A"], mapping={"y": "Yes", "n": None}, unmapped="null")
    assert run.col("A") == ["Yes", None, None, None]
    run.apply(
        "map_values",
        columns=["A"],
        mapping={"y": "Yes", "n": "No"},
        unmapped="error",
        on_error="quarantine",
    )
    assert run.col("A") == ["Yes", "No", None]
    assert run.quarantined()[REASON_COLUMN].to_list() == ["unmapped_value"]


def test_empty_table(run: Run) -> None:
    run.table({"A": []})
    result = run.apply("cast", columns=["A"], to="integer")
    assert result.rows_in == 0
    assert run.out().height == 0
