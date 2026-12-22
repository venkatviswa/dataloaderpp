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


def test_cp1252_reads_euro_and_curly_quotes(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    content = "Name;Price\n\u201cAnn\u201d \u2013 caf\u00e9;\u20ac5\n".encode("cp1252")
    parsed, table = _parse(con, tmp_path, content, encoding="cp1252", delimiter=";")
    assert parsed.rows == 1
    assert table["Name"].to_list() == ["\u201cAnn\u201d \u2013 caf\u00e9"]
    assert table["Price"].to_list() == ["\u20ac5"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["in.csv", "out.parquet"]


def test_cp1252_header_and_rejected_lines_keep_their_numbers(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    content = "Caf\u00e9,Pr\u00eex\n\u20ac1,a\n\u20ac2,b,extra\n\u20ac3,c\n".encode("cp1252")
    parsed, table = _parse(con, tmp_path, content, encoding="cp1252", skip_malformed=True)
    assert parsed.columns == ("Caf\u00e9", "Pr\u00eex")
    assert table["Caf\u00e9"].to_list() == ["\u20ac1", "\u20ac3"]
    assert [line.line for line in parsed.rejected] == [3]


def test_windows_quotes_and_euro_need_cp1252_not_latin1(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    content = b"Price\n\x93a\x94 \x80 5\n"
    with pytest.raises(CsvEncodingError) as caught:
        _parse(con, tmp_path, content, encoding="latin-1")
    assert "cp1252" in caught.value.message
    other = tmp_path / "b"
    other.mkdir()
    _, windows = _parse(con, other, content, encoding="cp1252")
    assert windows["Price"].to_list() == ["\u201ca\u201d \u20ac 5"]


@pytest.mark.parametrize("byte", [b"\x81", b"\x8d", b"\x8f", b"\x90", b"\x9d"])
def test_bytes_cp1252_does_not_define_are_refused(con, tmp_path: Path, byte: bytes) -> None:  # type: ignore[no-untyped-def]
    content = b"Name\n" + SECRETISH.encode() + byte + b"\n"
    with pytest.raises(CsvEncodingError) as caught:
        _parse(con, tmp_path, content, encoding="cp1252")
    assert caught.value.code == "csv_encoding"
    assert SECRETISH not in caught.value.message
    assert sorted(path.name for path in tmp_path.iterdir()) == ["in.csv"]


def test_cp1252_in_a_header_with_bytes_it_does_not_define_is_refused(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CsvEncodingError):
        _parse(con, tmp_path, b"Na\x81me\nx\n", encoding="cp1252")


def test_utf8_byte_order_mark_is_not_part_of_the_first_name(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    parsed, table = _parse(con, tmp_path, "\ufeffName,City\nJos\u00e9,S\u00e3o Paulo\n".encode())
    assert parsed.columns == ("Name", "City")
    assert table["Name"].to_list() == ["Jos\u00e9"]
    assert table["City"].to_list() == ["S\u00e3o Paulo"]


def test_utf8_byte_order_mark_without_a_header(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, table = _parse(con, tmp_path, "\ufeffJos\u00e9,1\n".encode(), header=False)
    assert table["column0"].to_list() == ["Jos\u00e9"]


def test_any_language_reads_in_utf8(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    names = [
        "\u5c71\u7530",
        "\u041e\u043b\u044c\u0433\u0430",
        "\u0645\u0631\u064a\u0645",
        "\u0905\u0928\u0941",
    ]
    body = "Name\n" + "\n".join(names) + "\n"
    _, table = _parse(con, tmp_path, body.encode())
    assert table["Name"].to_list() == names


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


def test_names_that_differ_only_by_case_are_made_unique(con, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Review, Dec 22: DuckDB and Salesforce read column names without regard to case, so
    ``Name`` and ``name`` are the same name and the second one gets ``_1``."""
    parsed, table = _parse(con, tmp_path, b"Name,name,NAME\nAnn,Bob,Cy\n")
    assert parsed.columns == ("Name", "name_1", "NAME_2")
    assert table.row(0) == (1, "Ann", "Bob", "Cy")
