"""INT-010, INT-051, T-06: hostile workbooks and Parquet files are refused, and nothing in
a workbook runs.

Every refusal is a typed error that quotes nothing from the file: no value, sheet name,
part name or parser message.
"""

import io
import zipfile
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.imports import (
    MAX_XLSX_ENTRIES,
    XlsxInvalidError,
    XlsxOptions,
    XlsxTooLargeError,
)
from dataloaderpp.engines.xlsx_import import parse_xlsx, read_sheets
from tests.unit._xlsx import rewrite, sheet_xml_with_doctype, with_extra_parts, workbook

CANARY = "CanaryHostileMarker7731"
OLE_HEADER = bytes.fromhex("d0cf11e0a1b11ae1")


def _base(tmp_path: Path) -> Path:
    return workbook(tmp_path / "base.xlsx", [("S", [["A", "B"], ["1", "x"]])])


def _refused(tmp_path: Path, path: Path, error: type[DataLoaderError]) -> DataLoaderError:
    target = tmp_path / "out.parquet"
    with pytest.raises(error) as caught:
        parse_xlsx(path, target, XlsxOptions())
    assert not target.exists()
    message = str(caught.value)
    assert CANARY not in message
    assert "S" not in message.split()
    assert str(path) not in message
    return caught.value


def test_not_a_zip_refused(tmp_path: Path) -> None:
    path = tmp_path / "in.xlsx"
    path.write_bytes(f"Id,Name\n1,{CANARY}\n".encode())
    _refused(tmp_path, path, XlsxInvalidError)
    with pytest.raises(XlsxInvalidError):
        read_sheets(path)


@pytest.mark.parametrize("suffix", [".xls", ".xlsx"])
def test_excel_97_or_password_protected_refused_with_advice(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"in{suffix}"
    path.write_bytes(OLE_HEADER + CANARY.encode() + bytes(512))
    error = _refused(tmp_path, path, XlsxInvalidError)
    assert ".xlsx" in str(error)
    assert "password" in str(error)


def test_zip_without_a_workbook_refused(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        out.writestr("hello.txt", CANARY)
    path = tmp_path / "in.xlsx"
    path.write_bytes(buffer.getvalue())
    _refused(tmp_path, path, XlsxInvalidError)


def test_zip_bomb_refused_before_parsing(tmp_path: Path) -> None:
    path = with_extra_parts(
        _base(tmp_path), tmp_path / "bomb.xlsx", {"xl/media/bomb.bin": b"\0" * (2 * 1024 * 1024)}
    )
    target = tmp_path / "out.parquet"
    with pytest.raises(XlsxTooLargeError):
        parse_xlsx(path, target, XlsxOptions(), max_uncompressed=1024 * 1024)
    assert not target.exists()


def test_too_many_entries_refused(tmp_path: Path) -> None:
    parts = {f"xl/media/p{index}.bin": b"" for index in range(MAX_XLSX_ENTRIES)}
    path = with_extra_parts(_base(tmp_path), tmp_path / "many.xlsx", parts)
    _refused(tmp_path, path, XlsxTooLargeError)


def test_external_entity_never_resolved(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text(CANARY)
    doctype = f'<!DOCTYPE w [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
    path = rewrite(
        _base(tmp_path),
        tmp_path / "xxe.xlsx",
        lambda name, data: (
            sheet_xml_with_doctype(data, doctype, "<t>x</t>", "<t>&x;</t>")
            if name == "xl/worksheets/sheet1.xml"
            else None
        ),
    )
    _refused(tmp_path, path, XlsxInvalidError)


def test_entity_expansion_refused(tmp_path: Path) -> None:
    entities = '<!ENTITY a "aaaaaaaaaa">' + "".join(
        f'<!ENTITY {chr(98 + i)} "{("&" + chr(97 + i) + ";") * 10}">' for i in range(9)
    )
    path = rewrite(
        _base(tmp_path),
        tmp_path / "lol.xlsx",
        lambda name, data: (
            sheet_xml_with_doctype(data, f"<!DOCTYPE w [{entities}]>", "<t>x</t>", "<t>&j;</t>")
            if name == "xl/worksheets/sheet1.xml"
            else None
        ),
    )
    _refused(tmp_path, path, XlsxInvalidError)


def test_broken_sheet_xml_refused(tmp_path: Path) -> None:
    path = rewrite(
        _base(tmp_path),
        tmp_path / "broken.xlsx",
        lambda name, data: (
            data[: len(data) // 2] + CANARY.encode() if name == "xl/worksheets/sheet1.xml" else None
        ),
    )
    _refused(tmp_path, path, XlsxInvalidError)


def test_macro_part_never_reaches_the_table(tmp_path: Path) -> None:
    path = with_extra_parts(
        _base(tmp_path),
        tmp_path / "macro.xlsm",
        {"xl/vbaProject.bin": b"Attribute VB_Name " + CANARY.encode()},
    )
    target = tmp_path / "out.parquet"
    parsed = parse_xlsx(path, target, XlsxOptions())
    assert parsed.rows == 1
    assert CANARY.encode() not in target.read_bytes()
    assert pl.read_parquet(target)["A"].to_list() == ["1"]


# INT-051: hostile Parquet files


def _refused_parquet(
    tmp_path: Path, source: Path, error: type[DataLoaderError], **kwargs: int
) -> DataLoaderError:
    import duckdb

    from dataloaderpp.engines.parquet_import import parse_parquet

    target = tmp_path / "out.parquet"
    with pytest.raises(error) as caught:
        parse_parquet(duckdb.connect(), source, target, **kwargs)
    assert not target.exists()
    message = str(caught.value)
    assert CANARY not in message
    assert str(source) not in message
    return caught.value


def _canary_parquet(tmp_path: Path) -> Path:
    path = tmp_path / "base.parquet"
    pl.DataFrame({CANARY: [CANARY * 50] * 2000}).write_parquet(path)
    return path


def test_parquet_that_is_not_parquet_refused(tmp_path: Path) -> None:
    from dataloaderpp.core.imports import ParquetInvalidError

    path = tmp_path / "in.parquet"
    path.write_bytes(b"PAR1" + CANARY.encode() + b"PAR1")
    _refused_parquet(tmp_path, path, ParquetInvalidError)


def test_truncated_parquet_refused(tmp_path: Path) -> None:
    from dataloaderpp.core.imports import ParquetInvalidError

    whole = _canary_parquet(tmp_path)
    cut = tmp_path / "cut.parquet"
    cut.write_bytes(whole.read_bytes()[:-100])
    _refused_parquet(tmp_path, cut, ParquetInvalidError)


def test_corrupted_footer_refused(tmp_path: Path) -> None:
    from dataloaderpp.core.imports import ParquetInvalidError

    data = bytearray(_canary_parquet(tmp_path).read_bytes())
    length = int.from_bytes(data[-8:-4], "little")
    for offset in range(len(data) - 8 - length, len(data) - 8, 7):
        data[offset] ^= 0xFF
    bad = tmp_path / "footer.parquet"
    bad.write_bytes(bytes(data))
    _refused_parquet(tmp_path, bad, ParquetInvalidError)


def test_parquet_size_bomb_refused_before_writing(tmp_path: Path) -> None:
    from dataloaderpp.core.imports import ParquetTooLargeError

    _refused_parquet(
        tmp_path, _canary_parquet(tmp_path), ParquetTooLargeError, max_uncompressed=64 * 1024
    )
