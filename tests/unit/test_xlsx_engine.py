"""INT-010: the XLSX engine reads one sheet with every value as text (EXP-01, T-06).

Excel date-times carry no time zone, so the tests build naive ones (DTZ001).
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.core.imports import (
    SheetInfo,
    XlsxEmptySheetError,
    XlsxOptions,
    XlsxReservedColumnError,
    XlsxSheetNotFoundError,
)
from dataloaderpp.engines.xlsx_import import LINEAGE_COLUMN, cell_text, parse_xlsx, read_sheets
from tests.unit._xlsx import rewrite, workbook

SECRETISH = "Canary Q. Personfield"


def _parse(tmp_path: Path, path: Path, **options):  # type: ignore[no-untyped-def]
    target = tmp_path / "out.parquet"
    parsed = parse_xlsx(path, target, XlsxOptions(**options))
    return parsed, pl.read_parquet(target)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("001", "001"),
        ("", ""),
        ("  spaced  ", "  spaced  "),
        (1234, "1234"),
        (-0, "0"),
        (1234.0, "1234"),
        (1.5, "1.5"),
        (0.1 + 0.2, "0.30000000000000004"),
        (1e20, "1e+20"),
        (2.0**53, "9007199254740992"),
        (2.0**53 + 2, "9007199254740994.0"),
        (float(10**16), "1e+16"),
        (True, "TRUE"),
        (False, "FALSE"),
        (datetime(2026, 1, 2), "2026-01-02"),
        (datetime(2026, 1, 2, 3, 4, 5), "2026-01-02T03:04:05"),
        (datetime(2026, 1, 2, 3, 4, 5, 600000), "2026-01-02T03:04:05.600000"),
        (date(2026, 1, 2), "2026-01-02"),
        (time(3, 4, 5), "03:04:05"),
        (time(3, 4, 5, 250000), "03:04:05.250000"),
        (timedelta(days=1, hours=2), "26:00:00"),
        (timedelta(minutes=90, seconds=5), "1:30:05"),
        (timedelta(seconds=1, microseconds=5), "0:00:01.000005"),
        (timedelta(hours=-1), "-1:00:00"),
        (Decimal("1.50"), "1.50"),
        ("#N/A", "#N/A"),
        (None, None),
    ],
)
def test_cell_text(value: object, text: str | None) -> None:
    assert cell_text(value) == text


def test_values_kept_as_text(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "in.xlsx",
        [
            (
                "Data",
                [
                    ["Id", "Zip", "Amount", "When", "Flag", "Name"],
                    ["001", 2134, 1.5, datetime(2026, 1, 2), True, SECRETISH],
                    ["0010", "02134", 3, datetime(2026, 1, 2, 9, 30), False, ""],
                ],
            )
        ],
    )
    parsed, table = _parse(tmp_path, path)
    assert parsed.rows == 2
    assert parsed.columns == ("Id", "Zip", "Amount", "When", "Flag", "Name")
    assert parsed.sheet == SheetInfo(number=1, name="Data", visible=True)
    assert table.columns == [LINEAGE_COLUMN, "Id", "Zip", "Amount", "When", "Flag", "Name"]
    assert table.schema[LINEAGE_COLUMN] == pl.Int64
    assert all(table.schema[name] == pl.String for name in parsed.columns)
    assert table[LINEAGE_COLUMN].to_list() == [1, 2]
    assert table["Id"].to_list() == ["001", "0010"]
    assert table["Zip"].to_list() == ["2134", "02134"]
    assert table["Amount"].to_list() == ["1.5", "3"]
    assert table["When"].to_list() == ["2026-01-02", "2026-01-02T09:30:00"]
    assert table["Flag"].to_list() == ["TRUE", "FALSE"]


def test_empty_cell_is_null_and_empty_text_is_empty(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [["A", "B"], [None, "x"], ["", "y"]])])
    # openpyxl writes an empty string as a cell with no text; Excel writes the text "".
    path = rewrite(
        path,
        tmp_path / "empty-text.xlsx",
        lambda name, data: (
            data.replace(
                b'<c r="A3" t="inlineStr" />', b'<c r="A3" t="inlineStr"><is><t></t></is></c>'
            )
            if name == "xl/worksheets/sheet1.xml"
            else None
        ),
    )
    _, table = _parse(tmp_path, path)
    assert table["A"].to_list() == [None, ""]


def test_used_block_is_trimmed_and_inner_empty_rows_kept(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "in.xlsx",
        [("S", [])],
        cells={"S": {"C3": "Id", "D3": "Name", "C4": "1", "C6": "3", "D6": "c"}},
    )
    parsed, table = _parse(tmp_path, path)
    assert parsed.columns == ("Id", "Name")
    assert parsed.rows == 3
    assert table["Id"].to_list() == ["1", None, "3"]
    assert table["Name"].to_list() == [None, None, "c"]
    assert table[LINEAGE_COLUMN].to_list() == [1, 2, 3]


def test_trailing_empty_rows_dropped(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "in.xlsx", [("S", [["A"], ["1"], [None], [None]])], cells={"S": {"A9": None}}
    )
    parsed, _ = _parse(tmp_path, path)
    assert parsed.rows == 1


def test_values_beyond_the_header_get_names(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [["A"], ["1", "late"]])])
    parsed, table = _parse(tmp_path, path)
    assert parsed.columns == ("A", "column1")
    assert table["column1"].to_list() == ["late"]


def test_header_off_names_columns(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [["1", "2"], ["3", "4"]])])
    parsed, table = _parse(tmp_path, path, header=False)
    assert parsed.columns == ("column0", "column1")
    assert parsed.rows == 2
    assert table["column0"].to_list() == ["1", "3"]


def test_blank_numeric_and_repeated_header_names(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [["Name", None, "Name", 2026], [1, 2, 3, 4]])])
    parsed, _ = _parse(tmp_path, path)
    assert parsed.columns == ("Name", "column1", "Name_1", "2026")


def test_sheet_by_name_number_and_first_visible(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "in.xlsx",
        [("Secret", [["H"], ["h"]]), ("Accounts", [["A"], ["a"]]), ("Contacts", [["C"], ["c"]])],
        hidden=["Secret"],
    )
    assert read_sheets(path) == (
        SheetInfo(number=1, name="Secret", visible=False),
        SheetInfo(number=2, name="Accounts", visible=True),
        SheetInfo(number=3, name="Contacts", visible=True),
    )
    parsed, _ = _parse(tmp_path, path)
    assert parsed.sheet.name == "Accounts"
    assert parsed.columns == ("A",)
    parsed, _ = _parse(tmp_path, path, sheet_name="Contacts")
    assert parsed.sheet == SheetInfo(number=3, name="Contacts", visible=True)
    parsed, _ = _parse(tmp_path, path, sheet_number=1)
    assert parsed.sheet == SheetInfo(number=1, name="Secret", visible=False)


def test_missing_sheet_refused_with_a_count_and_no_name(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [(SECRETISH[:30], [["A"]]), ("B", [["B"]])])
    with pytest.raises(XlsxSheetNotFoundError) as caught:
        _parse(tmp_path, path, sheet_name="Canary missing sheet")
    assert "2 sheets" in str(caught.value)
    assert "Canary" not in str(caught.value)
    with pytest.raises(XlsxSheetNotFoundError):
        _parse(tmp_path, path, sheet_number=3)
    assert not (tmp_path / "out.parquet").exists()


def test_no_visible_sheet_refused(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("A", [["A"]]), ("B", [["B"]])])
    path = rewrite(
        path,
        tmp_path / "hidden.xlsx",
        lambda name, data: (
            data.replace(b'state="visible"', b'state="hidden"')
            if name == "xl/workbook.xml"
            else None
        ),
    )
    with pytest.raises(XlsxSheetNotFoundError):
        _parse(tmp_path, path)


def test_empty_sheet_refused_and_header_only_gives_zero_rows(tmp_path: Path) -> None:
    empty = workbook(tmp_path / "empty.xlsx", [("S", [])])
    with pytest.raises(XlsxEmptySheetError):
        _parse(tmp_path, empty)
    header_only = workbook(tmp_path / "header.xlsx", [("S", [["A", "B"]])])
    parsed, table = _parse(tmp_path, header_only)
    assert parsed.rows == 0
    assert table.columns == [LINEAGE_COLUMN, "A", "B"]


def test_reserved_column_refused(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [[LINEAGE_COLUMN, "A"], [1, 2]])])
    with pytest.raises(XlsxReservedColumnError):
        _parse(tmp_path, path)
    assert not (tmp_path / "out.parquet").exists()


def test_formula_read_as_its_saved_value(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [["F", "G"], ["=1+1", "=NOW()"]])])
    saved = rewrite(
        path,
        tmp_path / "saved.xlsx",
        lambda name, data: (
            data.replace(b"<f>1+1</f><v />", b"<f>1+1</f><v>2</v>", 1)
            if name == "xl/worksheets/sheet1.xml"
            else None
        ),
    )
    _, table = _parse(tmp_path, saved)
    assert table["F"].to_list() == ["2"]
    assert table["G"].to_list() == [None]


def test_xlsm_reads_like_xlsx(tmp_path: Path) -> None:
    path = workbook(tmp_path / "in.xlsx", [("S", [["A"], ["1"]])])
    macro = tmp_path / "in.xlsm"
    macro.write_bytes(path.read_bytes())
    parsed, _ = _parse(tmp_path, macro)
    assert parsed.rows == 1
