"""INT-053: recipe steps stream with Polars instead of reading the whole table.

Every operation is run through the old eager engine as well (``tests/unit/_eager_transforms``)
and must give the same table, quarantine file, counts, marks and errors, on seeded random
tables with nulls, blanks, bad values and repeated rows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.engines import transforms
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from tests.unit import _parity

SEEDS = range(6)
TEXT = ["Name", "Note"]
CASES: list[dict[str, Any]] = [
    {"op": "trim", "columns": TEXT},
    {"op": "collapse_whitespace", "columns": TEXT},
    {"op": "change_case", "columns": ["Name"], "case": "upper"},
    {"op": "change_case", "columns": TEXT, "case": "title"},
    {"op": "replace", "columns": TEXT, "find": " ", "replace_with": "_"},
    {"op": "regex_replace", "columns": TEXT, "pattern": "[aeiou]+", "replace_with": "*"},
    {"op": "regex_replace", "columns": ["Name"], "pattern": "a(?=n)", "replace_with": ""},
    {"op": "blank_to_null", "columns": ["Amount", "Name"]},
    {"op": "split", "column": "Name", "into": ["First", "Last"], "separator": " "},
    {"op": "split", "column": "Note", "into": ["P1", "P2", "P3"], "separator": ","},
    {"op": "concatenate", "columns": ["Name", "Score"], "into": "Both", "separator": "/"},
    {"op": "concatenate", "columns": ["Name", "Code"], "into": "Both", "nulls": "null"},
    {"op": "rename", "mapping": {"Name": "Full name", "Code": "Kind"}},
    {"op": "rename", "mapping": {"Name": "Code"}},
    {"op": "reorder", "columns": ["Score", "Name"]},
    {"op": "exclude", "columns": ["Note", "Flag"]},
    {"op": "derive_copy", "column": "Name", "into": "Name copy"},
    {"op": "derive_copy", "column": "Name", "into": "Note"},
    {"op": "fill_null", "columns": ["Name", "Code"], "value": "?"},
    {"op": "fill_null", "columns": ["Score"], "value": "0"},
    {"op": "fill_null", "columns": ["Score"], "value": "lots"},
    {"op": "filter_rows", "conditions": [{"column": "Name", "test": "not_null"}]},
    {
        "op": "filter_rows",
        "conditions": [
            {"column": "Code", "test": "equals", "value": "A"},
            {"column": "Score", "test": "matches", "value": "^[0-9]$"},
        ],
        "join": "any",
        "keep": False,
    },
    {
        "op": "filter_rows",
        "conditions": [{"column": "Note", "test": "not_matches", "value": "(?<=a)b"}],
    },
    {"op": "null_columns", "columns": ["Note", "Score"]},
    {"op": "exclude_from_payload", "columns": ["Note"]},
    {"op": "convert_time_zone", "columns": ["Zoned"], "to_zone": "Europe/Paris"},
    {"op": "convert_time_zone", "columns": ["Seen"], "to_zone": "Europe/Paris"},
    {"op": "convert_time_zone", "columns": ["Zoned"], "to_zone": "Mars/Base"},
    {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"},
    {"op": "cast", "columns": ["Amount"], "to": "decimal", "scale": 2, "on_error": "skip"},
    {"op": "cast", "columns": ["Amount", "Flag"], "to": "boolean", "on_error": "block"},
    {"op": "cast", "columns": ["Flag"], "to": "boolean", "on_error": "quarantine"},
    {"op": "cast", "columns": ["Score"], "to": "text"},
    {"op": "parse_date", "columns": ["Day"], "formats": ["%Y-%m-%d", "%d/%m/%Y"]},
    {
        "op": "parse_date",
        "columns": ["Day"],
        "formats": ["%Y-%m-%d"],
        "on_error": "quarantine",
    },
    {
        "op": "parse_datetime",
        "columns": ["When"],
        "formats": ["%Y-%m-%d %H:%M:%S"],
        "source_zone": "Europe/Paris",
        "on_error": "quarantine",
    },
    {
        "op": "parse_datetime",
        "columns": ["When"],
        "formats": ["%Y-%m-%d %H:%M:%S"],
        "source_zone": "UTC",
        "on_error": "skip",
    },
    {
        "op": "parse_decimal",
        "columns": ["Amount"],
        "grouping_separator": ",",
        "scale": 2,
        "on_error": "quarantine",
    },
    {"op": "map_values", "columns": ["Code"], "mapping": {"A": "Alpha", "B": None}},
    {
        "op": "map_values",
        "columns": ["Code", "Name"],
        "mapping": {"A": "Alpha"},
        "unmapped": "error",
        "on_error": "quarantine",
    },
    {"op": "map_values", "columns": ["Code"], "mapping": {"A": "x"}, "unmapped": "null"},
    {"op": "trim", "columns": ["Missing"]},
    {"op": "trim", "columns": ["Score"]},
]


def _id(case: dict[str, Any]) -> str:
    return "-".join(str(v) for k, v in case.items() if k != "columns")[:60]


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case", CASES, ids=[f"{i}-{_id(c)}" for i, c in enumerate(CASES)])
def test_same_results_as_the_eager_engine(seed: int, case: dict[str, Any], tmp_path: Path) -> None:
    source = _parity.write(_parity.table(seed), tmp_path / "in.parquet", ("Name",))
    _parity.compare(tmp_path, source, _parity.operation(case))


@pytest.mark.parametrize("case", CASES[:3] + CASES[29:31])
def test_an_empty_table_gives_the_same_results(case: dict[str, Any], tmp_path: Path) -> None:
    source = _parity.write(_parity.table(1).head(0), tmp_path / "in.parquet")
    _parity.compare(tmp_path, source, _parity.operation(case))


@pytest.mark.parametrize(
    "case",
    [
        {"op": "trim", "columns": TEXT},
        {"op": "split", "column": "Name", "into": ["First", "Last"], "separator": " "},
        {"op": "filter_rows", "conditions": [{"column": "Name", "test": "not_null"}]},
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"},
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "block"},
        {"op": "deduplicate_exact", "keys": ["Key"], "on_conflict": "quarantine"},
    ],
    ids=["trim", "split", "filter", "cast-quarantine", "cast-block", "dedupe"],
)
def test_the_table_is_never_read_into_memory_whole(
    case: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _parity.write(_parity.table(4), tmp_path / "in.parquet", ("Note",))
    expected = _parity.compare(tmp_path / "check", source, _parity.operation(case))

    def refuse(*_args: object, **_kwargs: object) -> None:
        msg = "read_parquet loads the whole table"
        raise AssertionError(msg)

    monkeypatch.setattr(pl, "read_parquet", refuse)
    monkeypatch.setattr(pl.DataFrame, "write_parquet", refuse)
    target, quarantine = tmp_path / "out.parquet", tmp_path / "q.parquet"
    if expected.error is not None:
        with pytest.raises(expected.error[0]):
            transforms.apply_operation(source, target, quarantine, _parity.operation(case))
        return
    result = transforms.apply_operation(source, target, quarantine, _parity.operation(case))
    assert result == expected.result
    monkeypatch.undo()
    assert expected.table is not None
    assert pl.read_parquet(target).equals(expected.table, null_equal=True)


def test_copy_rows_keeps_marks_without_reading_the_whole_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _parity.write(_parity.table(2, rows=50), tmp_path / "in.parquet", ("Note",))
    monkeypatch.setattr(pl, "read_parquet", lambda *_a, **_k: pytest.fail("whole read"))
    transforms.copy_rows(source, tmp_path / "head.parquet", 7)
    monkeypatch.undo()
    head = pl.read_parquet(tmp_path / "head.parquet")
    assert head[LINEAGE_COLUMN].to_list() == list(range(1, 8))
    assert transforms.payload_excluded(tmp_path / "head.parquet") == ["Note"]


def test_quarantined_rows_keep_input_order_and_lineage(tmp_path: Path) -> None:
    frame = pl.DataFrame(
        {LINEAGE_COLUMN: [5, 6, 7, 8], "Amount": ["1", "x", "3", "y"]},
    )
    source = _parity.write(frame, tmp_path / "in.parquet")
    seen = _parity.compare(
        tmp_path,
        source,
        _parity.operation(
            {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"}
        ),
    )
    assert seen.quarantine is not None
    assert seen.quarantine[LINEAGE_COLUMN].to_list() == [6, 8]
