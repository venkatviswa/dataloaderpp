"""Every name starting ``__dlpp_`` is kept for DataLoader++'s own columns (outside review,
Dec 14): imports refuse it, and no transform can name, rename to or create such a column.
Recorded against INT-009, INT-010, INT-015, INT-017 and INT-051.

DuckDB compares column names without case, so ``__DLPP_ROW`` is refused too.
"""

from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest
from pydantic import TypeAdapter, ValidationError

from dataloaderpp.core.imports import (
    CsvOptions,
    CsvReservedColumnError,
    ParquetReservedColumnError,
    XlsxOptions,
    XlsxReservedColumnError,
)
from dataloaderpp.core.transforms import RESERVED_PREFIX, Operation, is_reserved_name
from dataloaderpp.engines.csv_import import parse_csv
from dataloaderpp.engines.parquet_import import parse_parquet
from dataloaderpp.engines.xlsx_import import parse_xlsx
from tests.unit._xlsx import workbook

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)

# Names the engines use today, a made-up one and case variants.
RESERVED = (
    "__dlpp_row",
    "__dlpp_pick",
    "__dlpp_variant:0",
    "__dlpp_duplicate_group",
    "__dlpp_anything",
    "__DLPP_ROW",
    "__Dlpp_Pick",
)
ALLOWED = ("dlpp_row", "_dlpp_row", "x__dlpp_row", "__dlp_row", "__dlpp", "Name")


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()


def test_the_prefix() -> None:
    assert RESERVED_PREFIX == "__dlpp_"


@pytest.mark.parametrize("name", RESERVED)
def test_reserved_names(name: str) -> None:
    assert is_reserved_name(name)


@pytest.mark.parametrize("name", ALLOWED)
def test_names_that_are_not_reserved(name: str) -> None:
    assert not is_reserved_name(name)


# Imports


@pytest.mark.parametrize("name", RESERVED)
def test_csv_import_refuses_a_reserved_name(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, name: str
) -> None:
    source, target = tmp_path / "in.csv", tmp_path / "out.parquet"
    source.write_text(f"A,{name}\n1,2\n", encoding="utf-8")
    with pytest.raises(CsvReservedColumnError):
        parse_csv(con, source, target, CsvOptions())
    assert not target.exists()


@pytest.mark.parametrize("name", RESERVED)
def test_xlsx_import_refuses_a_reserved_name(tmp_path: Path, name: str) -> None:
    source = workbook(tmp_path / "in.xlsx", [("S", [["A", name], [1, 2]])])
    target = tmp_path / "out.parquet"
    with pytest.raises(XlsxReservedColumnError):
        parse_xlsx(source, target, XlsxOptions())
    assert not target.exists()


@pytest.mark.parametrize("name", RESERVED)
def test_parquet_import_refuses_a_reserved_name(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, name: str
) -> None:
    source, target = tmp_path / "in.parquet", tmp_path / "out.parquet"
    pl.DataFrame({"A": ["1"], name: ["2"]}).write_parquet(source)
    with pytest.raises(ParquetReservedColumnError):
        parse_parquet(con, source, target)
    assert not target.exists()


def test_imports_still_take_names_that_only_look_alike(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    header = ",".join(ALLOWED)
    source, target = tmp_path / "in.csv", tmp_path / "out.parquet"
    source.write_text(f"{header}\n{','.join('1' * len(ALLOWED))}\n", encoding="utf-8")
    parse_csv(con, source, target, CsvOptions())
    assert set(ALLOWED) <= set(pl.read_parquet(target).columns)


def test_the_messages_name_the_prefix_not_a_value() -> None:
    for error in (
        CsvReservedColumnError(),
        XlsxReservedColumnError(),
        ParquetReservedColumnError(),
    ):
        assert RESERVED_PREFIX in str(error)


# Transforms: no step names, renames to or creates a reserved column.


def _ops(name: str) -> list[dict[str, Any]]:
    return [
        {"op": "trim", "columns": [name]},
        {"op": "rename", "mapping": {"A": name}},
        {"op": "rename", "mapping": {name: "A"}},
        {"op": "derive_copy", "column": "A", "into": name},
        {"op": "split", "column": "A", "into": ["B", name], "separator": " "},
        {"op": "concatenate", "columns": ["A", "B"], "into": name, "separator": " "},
        {"op": "deduplicate_exact", "keys": [name]},
        {"op": "deduplicate_exact", "keys": ["A"], "survivor": "latest_by", "order_by": name},
        {"op": "filter_rows", "conditions": [{"column": name, "test": "is_null"}]},
    ]


@pytest.mark.parametrize("name", RESERVED)
def test_no_transform_takes_a_reserved_name(name: str) -> None:
    for fields in _ops(name):
        with pytest.raises(ValidationError):
            ADAPTER.validate_python(fields)


def test_the_same_transforms_take_ordinary_names() -> None:
    for fields in _ops("Z"):
        ADAPTER.validate_python(fields)
