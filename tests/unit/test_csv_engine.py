"""INT-009: the CSV engine keeps every value as written (EXP-01, §5.2)."""

from pathlib import Path

import duckdb
import polars as pl
import pytest

from dataloaderpp.core.imports import (
    CsvEmptyError,
    CsvEncodingError,
    CsvMalformedError,
    CsvOptions,
    CsvReservedColumnError,
    RejectReason,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN, parse_csv

SECRETISH = "Canary Q. Personfield"


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()


def _write(tmp_path: Path, content: bytes, name: str = "in.csv") -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def _parse(con, tmp_path: Path, content: bytes, **options):  # type: ignore[no-untyped-def]
    source = _write(tmp_path, content)
    target = tmp_path / "out.parquet"
    parsed = parse_csv(con, source, target, CsvOptions(**options))
    return parsed, pl.read_parquet(target)


def test_values_kept_as_written(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    parsed, table = _parse(
        con,
        tmp_path,
        b'Id,Zip,Amount,Name\n001,02134,1.50,"Ann"\n0010,00000,-0,"Bob, Jr"\n',
    )
    assert parsed.rows == 2
    assert parsed.columns == ("Id", "Zip", "Amount", "Name")
    assert table.columns == [LINEAGE_COLUMN, "Id", "Zip", "Amount", "Name"]
    assert table["Id"].to_list() == ["001", "0010"]
    assert table["Zip"].to_list() == ["02134", "00000"]
    assert table["Amount"].to_list() == ["1.50", "-0"]
    assert table["Name"].to_list() == ["Ann", "Bob, Jr"]
    assert all(dtype == pl.String for dtype in table.select(pl.exclude(LINEAGE_COLUMN)).dtypes)


def test_null_and_empty_string_stay_different(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, table = _parse(con, tmp_path, b'A,B\n,""\n"",\n')
    assert table["A"].to_list() == [None, ""]
    assert table["B"].to_list() == ["", None]


def test_quoted_newline_and_custom_delimiter(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, table = _parse(con, tmp_path, b"A;B\n'x;y';'two\nlines'\n", delimiter=";", quote="'")
    assert table["A"].to_list() == ["x;y"]
    assert table["B"].to_list() == ["two\nlines"]


def test_header_off_names_columns(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    parsed, table = _parse(con, tmp_path, b"001,x\n002,y\n", header=False)
    assert parsed.rows == 2
    assert len(parsed.columns) == 2
    assert table[parsed.columns[0]].to_list() == ["001", "002"]


def test_lineage_column_in_file_order(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    body = "N\n" + "\n".join(str(n) for n in range(5000, 0, -1)) + "\n"
    _, table = _parse(con, tmp_path, body.encode())
    assert table[LINEAGE_COLUMN].to_list() == list(range(1, 5001))
    assert table["N"].to_list()[:3] == ["5000", "4999", "4998"]


def test_latin1_and_utf16(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, latin = _parse(con, tmp_path, "Name\nRené\n".encode("latin-1"), encoding="latin-1")
    assert latin["Name"].to_list() == ["René"]
    utf16 = tmp_path / "b"
    utf16.mkdir()
    _, wide = _parse(con, utf16, "Name\nZoë\n".encode("utf-16"), encoding="utf-16")
    assert wide["Name"].to_list() == ["Zoë"]


def test_wrong_encoding_is_refused_without_values(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises((CsvEncodingError, CsvMalformedError)) as caught:
        _parse(con, tmp_path, f"Name\n{SECRETISH}é\n".encode("latin-1"))
    assert SECRETISH not in str(caught.value)
    assert SECRETISH not in caught.value.message


@pytest.mark.parametrize(
    ("content", "line", "reason"),
    [
        (f"A,B\n1,2\n3,4,{SECRETISH}\n".encode(), 3, RejectReason.TOO_MANY_COLUMNS),
        (b"A,B\n1,2\n3\n", 3, RejectReason.MISSING_COLUMNS),
        (f'A,B\n1,2\n3,"{SECRETISH}\n5,6\n'.encode(), 3, None),
    ],
)
def test_malformed_lines_refuse_the_import(  # type: ignore[no-untyped-def]
    con, tmp_path: Path, content: bytes, line: int, reason: RejectReason | None
) -> None:
    with pytest.raises(CsvMalformedError) as caught:
        _parse(con, tmp_path, content)
    error = caught.value
    assert error.lines
    assert error.lines[0].line == line
    if reason is not None:
        assert error.lines[0].reason is reason
    assert SECRETISH not in str(error)
    assert not (tmp_path / "out.parquet").exists()


def test_skip_malformed_keeps_good_lines(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    parsed, table = _parse(
        con, tmp_path, f"A,B\n1,2\n3,4,{SECRETISH}\n5,6\n7\n".encode(), skip_malformed=True
    )
    assert parsed.rows == 2
    assert table["A"].to_list() == ["1", "5"]
    assert [r.line for r in parsed.rejected] == [3, 5]
    assert {r.reason for r in parsed.rejected} == {
        RejectReason.TOO_MANY_COLUMNS,
        RejectReason.MISSING_COLUMNS,
    }
    assert SECRETISH not in repr(parsed)


def test_reserved_column_refused(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CsvReservedColumnError):
        _parse(con, tmp_path, f"{LINEAGE_COLUMN},B\n1,2\n".encode())


def test_empty_file_refused(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CsvEmptyError):
        _parse(con, tmp_path, b"")


def test_header_only_gives_zero_rows(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    parsed, table = _parse(con, tmp_path, b"A,B\n")
    assert parsed.rows == 0
    assert parsed.columns == ("A", "B")
    assert table.height == 0
