"""INT-051: the Parquet engine imports every value as text by fixed rules (EXP-07, T-06).

Fixtures are written with DuckDB and Polars; the zone-less date-times are naive on purpose.
"""

from pathlib import Path

import duckdb
import polars as pl
import pytest

from dataloaderpp.core.imports import (
    ParquetInvalidError,
    ParquetReservedColumnError,
    ParquetTooLargeError,
    ParquetUnsupportedColumnError,
)
from dataloaderpp.engines.parquet_import import LINEAGE_COLUMN, parse_parquet

SECRETISH = "Canary Q. Personfield"


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()


def _write(con, tmp_path: Path, select: str, name: str = "in.parquet") -> Path:  # type: ignore[no-untyped-def]
    path = tmp_path / name
    con.execute(f"COPY ({select}) TO '{path}' (FORMAT parquet)")
    return path


def _parse(con, tmp_path: Path, source: Path, **kwargs):  # type: ignore[no-untyped-def]
    target = tmp_path / "out.parquet"
    parsed = parse_parquet(con, source, target, **kwargs)
    return parsed, pl.read_parquet(target)


@pytest.mark.parametrize(
    ("expression", "text"),
    [
        ("'001'", "001"),
        ("''", ""),
        ("'  spaced  '", "  spaced  "),
        ("true", "TRUE"),
        ("false", "FALSE"),
        ("42::TINYINT", "42"),
        ("-7::SMALLINT", "-7"),
        ("123456::INTEGER", "123456"),
        ("9007199254740993::BIGINT", "9007199254740993"),
        ("'-9223372036854775808'::BIGINT", "-9223372036854775808"),
        ("255::UTINYINT", "255"),
        ("18446744073709551615::UBIGINT", "18446744073709551615"),
        ("1.50::DECIMAL(5,2)", "1.50"),
        ("12345678901234567890.123::DECIMAL(38,3)", "12345678901234567890.123"),
        ("2.0::DOUBLE", "2.0"),
        ("0.1::DOUBLE", "0.1"),
        ("1e20::DOUBLE", "1e+20"),
        ("'nan'::DOUBLE", "nan"),
        ("'inf'::DOUBLE", "inf"),
        ("0.1::FLOAT", "0.1"),
        ("DATE '2026-01-02'", "2026-01-02"),
        ("TIME '03:04:05'", "03:04:05"),
        ("TIME '03:04:05.25'", "03:04:05.25"),
        ("TIMESTAMP '2026-01-02 03:04:05'", "2026-01-02T03:04:05"),
        ("TIMESTAMP '2026-01-02 03:04:05.6'", "2026-01-02T03:04:05.6"),
        ("TIMESTAMP_MS '2026-01-02 03:04:05.123'", "2026-01-02T03:04:05.123"),
        ("TIMESTAMP_NS '2026-01-02 03:04:05.123456789'", "2026-01-02T03:04:05.123456789"),
        ("TIMESTAMPTZ '2026-01-02 03:04:05+02'", "2026-01-02T01:04:05Z"),
        ("TIMESTAMPTZ '2026-07-01 23:30:00-05'", "2026-07-02T04:30:00Z"),
        ("INTERVAL 26 HOUR", "26:00:00"),
        ("INTERVAL '1 day 2 hours'", "1 day 02:00:00"),
        ("'8a3b6c2e-0f4d-4e8a-9b1c-2d3e4f5a6b7c'::UUID", "8a3b6c2e-0f4d-4e8a-9b1c-2d3e4f5a6b7c"),
    ],
)
def test_value_as_text(con, tmp_path: Path, expression: str, text: str) -> None:  # type: ignore[no-untyped-def]
    source = _write(con, tmp_path, f"SELECT {expression} AS v")
    parsed, table = _parse(con, tmp_path, source)
    assert parsed.columns == ("v",)
    assert table.schema == pl.Schema({LINEAGE_COLUMN: pl.Int64, "v": pl.String})
    assert table["v"].to_list() == [text]


def test_null_stays_null_in_every_type(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    select = (
        "SELECT NULL::VARCHAR a, NULL::BOOLEAN b, NULL::INTEGER c, NULL::DOUBLE d, "
        "NULL::DATE e, NULL::TIMESTAMP f, NULL::TIMESTAMPTZ g, NULL::DECIMAL(5,2) h"
    )
    _, table = _parse(con, tmp_path, _write(con, tmp_path, select))
    assert table.drop(LINEAGE_COLUMN).row(0) == (None,) * 8


def test_enum_from_polars_reads_as_text(tmp_path: Path, con) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "enum.parquet"
    pl.DataFrame({"s": pl.Series(["ok", "bad", None], dtype=pl.Enum(["ok", "bad"]))}).write_parquet(
        source
    )
    _, table = _parse(con, tmp_path, source)
    assert table["s"].to_list() == ["ok", "bad", None]


def test_lineage_in_file_order_over_row_groups(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "groups.parquet"
    pl.DataFrame({"n": [f"r{i}" for i in range(5000)]}).write_parquet(source, row_group_size=700)
    parsed, table = _parse(con, tmp_path, source)
    assert parsed.rows == 5000
    assert table[LINEAGE_COLUMN].to_list() == list(range(1, 5001))
    assert table["n"].to_list() == [f"r{i}" for i in range(5000)]


def test_zero_rows_give_zero_rows(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = _write(con, tmp_path, "SELECT 1 AS a, 'x' AS b WHERE false")
    parsed, table = _parse(con, tmp_path, source)
    assert parsed.rows == 0
    assert parsed.columns == ("a", "b")
    assert table.height == 0


def test_blank_name_gets_a_position_name(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "blank.parquet"
    pl.DataFrame({"": ["a"], "Name": ["b"], " ": ["c"]}).write_parquet(source)
    parsed, table = _parse(con, tmp_path, source)
    assert parsed.columns == ("column0", "Name", "column2")
    assert table.columns == [LINEAGE_COLUMN, "column0", "Name", "column2"]


def test_names_kept_as_written(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "names.parquet"
    pl.DataFrame({"Account Name": ["a"], "a'b\"c": ["b"], "Ünïcode": ["c"]}).write_parquet(source)
    parsed, _ = _parse(con, tmp_path, source)
    assert parsed.columns == ("Account Name", "a'b\"c", "Ünïcode")


def test_reserved_column_refused(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = _write(con, tmp_path, f'SELECT 1 AS "{LINEAGE_COLUMN}"')
    target = tmp_path / "out.parquet"
    with pytest.raises(ParquetReservedColumnError):
        parse_parquet(con, source, target)
    assert not target.exists()


def test_binary_and_nested_columns_refused_by_position(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    select = (
        f"SELECT '{SECRETISH}' AS ok, '{SECRETISH}'::BLOB AS CanaryBinColumn, [1, 2] AS list, "
        "'x' AS ok2, {'a': 1} AS struct, MAP([1], [2]) AS m"
    )
    source = _write(con, tmp_path, select)
    target = tmp_path / "out.parquet"
    with pytest.raises(ParquetUnsupportedColumnError) as caught:
        parse_parquet(con, source, target)
    assert caught.value.positions == (2, 3, 5, 6)
    assert caught.value.code == "parquet_unsupported_column"
    assert "2, 3, 5 and 6" in str(caught.value)
    assert SECRETISH not in str(caught.value)
    assert "CanaryBinColumn" not in str(caught.value)
    assert not target.exists()


@pytest.mark.parametrize(
    "content",
    [b"", b"not a parquet file at all", b"PAR1" + b"\x00" * 64 + b"PAR1", SECRETISH.encode()],
)
def test_not_a_parquet_file_refused(con, tmp_path: Path, content: bytes) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "bad.parquet"
    source.write_bytes(content)
    target = tmp_path / "out.parquet"
    with pytest.raises(ParquetInvalidError) as caught:
        parse_parquet(con, source, target)
    assert caught.value.code == "parquet_invalid"
    assert SECRETISH not in str(caught.value)
    assert not target.exists()


def test_truncated_file_refused(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    whole = _write(con, tmp_path, f"SELECT '{SECRETISH}' AS v FROM range(1000)")
    cut = tmp_path / "cut.parquet"
    cut.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    with pytest.raises(ParquetInvalidError):
        parse_parquet(con, cut, tmp_path / "out.parquet")


def test_zero_columns_refused_as_invalid(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "none.parquet"
    pl.DataFrame().write_parquet(source)
    with pytest.raises(ParquetInvalidError):
        parse_parquet(con, source, tmp_path / "out.parquet")


def test_declared_size_over_the_limit_refused_before_reading(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    source = _write(con, tmp_path, "SELECT repeat('x', 1000) AS v FROM range(2000)")
    target = tmp_path / "out.parquet"
    with pytest.raises(ParquetTooLargeError) as caught:
        parse_parquet(con, source, target, max_uncompressed=1024)
    assert caught.value.code == "parquet_too_large"
    assert not target.exists()


def test_round_trip_of_an_export(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    exported = tmp_path / "export.parquet"
    pl.DataFrame({"Phone": ["001", None, ""], "Name": [SECRETISH, "b", "c"]}).write_parquet(
        exported
    )
    _, table = _parse(con, tmp_path, exported)
    assert table["Phone"].to_list() == ["001", None, ""]
    assert table["Name"].to_list() == [SECRETISH, "b", "c"]


def test_repeated_long_value_counted_as_the_text_it_unpacks_to(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Dictionary encoding stores one long value once however many rows repeat it, so the
    declared size stays small; the text size check catches it before anything is written."""
    source = tmp_path / "dictionary.parquet"
    pl.DataFrame({"v": ["x" * 2000] * 5000}).write_parquet(source, use_pyarrow=False)
    declared = con.execute(
        f"SELECT sum(total_uncompressed_size) FROM parquet_metadata('{source}')"
    ).fetchone()
    assert declared is not None
    assert int(declared[0]) < 1_000_000 < 2000 * 5000
    target = tmp_path / "out.parquet"
    with pytest.raises(ParquetTooLargeError):
        parse_parquet(con, source, target, max_uncompressed=1_000_000)
    assert not target.exists()
    parsed, _ = _parse(con, tmp_path, source, max_uncompressed=2000 * 5000)
    assert parsed.rows == 5000


def test_a_file_wider_than_the_expression_limit_imports(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """INT-067: the text size check sums each column on its own, so a file of more columns
    than DuckDB's expression depth limit (1,000) imports, and Windows' smaller stack never
    has to parse a 1,000-term sum."""
    width = 1_200
    columns = ", ".join(f"'v{i}' AS c{i}" for i in range(width))
    source = _write(con, tmp_path, f"SELECT {columns} FROM range(2)")
    parsed, table = _parse(con, tmp_path, source)
    assert parsed.rows == 2
    assert len(parsed.columns) == width
    assert table["c1199"].to_list() == ["v1199", "v1199"]


def test_the_text_size_still_counts_every_column_of_a_wide_file(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    width = 1_200
    columns = ", ".join(f"'{'x' * 10}' AS c{i}" for i in range(width))
    source = _write(con, tmp_path, f"SELECT {columns} FROM range(100)")
    with pytest.raises(ParquetTooLargeError):
        parse_parquet(con, source, tmp_path / "out.parquet", max_uncompressed=width * 100 * 10 - 1)


def test_names_that_differ_only_by_case_match_the_stored_table(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Review, Dec 22: the names reported (and hashed) are the ones the stored table holds."""
    source = tmp_path / "in.parquet"
    pl.DataFrame({"Name": ["Ann"], "name": ["Bob"]}).write_parquet(source)
    parsed, table = _parse(con, tmp_path, source)
    assert parsed.columns == ("Name", "name_1")
    assert table.columns[1:] == ["Name", "name_1"]
    assert table.row(0)[1:] == ("Ann", "Bob")
