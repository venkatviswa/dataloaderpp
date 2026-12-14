"""Read one sheet of a workbook into a Parquet table with every value as text (INT-010).

openpyxl opens the workbook read-only and values-only: a formula reads as the value Excel
last saved, macros never run (read-only mode keeps no VBA), external links are not kept,
and the standard-library XML parser resolves no external entity and refuses entity
expansion past its amplification limit (T-06). Before openpyxl sees the file, the zip's
declared uncompressed size and entry count are checked, so a zip bomb is refused unread.

The table is the sheet's used block: leading and trailing empty rows and columns are
trimmed, and an empty row inside the block stays as an all-null row. Values become text by
the fixed rules in ``cell_text``. Errors quote nothing from the file: no value, sheet name,
part name or parser message.
"""

from __future__ import annotations

import math
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Final

import polars as pl
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from dataloaderpp.core.imports import (
    MAX_XLSX_ENTRIES,
    MAX_XLSX_UNCOMPRESSED,
    ParsedXlsx,
    SheetInfo,
    XlsxEmptySheetError,
    XlsxInvalidError,
    XlsxOptions,
    XlsxReservedColumnError,
    XlsxSheetNotFoundError,
    XlsxTooLargeError,
)
from dataloaderpp.core.transforms import is_reserved_name
from dataloaderpp.engines._names import unique_names
from dataloaderpp.engines.row_groups import row_group_rows

LINEAGE_COLUMN: Final = "__dlpp_row"
_OLE_HEADER: Final = bytes.fromhex("d0cf11e0a1b11ae1")
_EXACT_WHOLE: Final = 2**53
# What a damaged or hostile workbook can raise while openpyxl opens or reads it. The XML
# parser's ParseError is a SyntaxError.
_READ_ERRORS: Final = (
    zipfile.BadZipFile,
    InvalidFileException,
    SyntaxError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    OSError,
    EOFError,
)


def _whole_seconds(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def _duration(value: timedelta) -> str:
    sign = "-" if value < timedelta(0) else ""
    value = abs(value)
    text = _whole_seconds(value.days * 86400 + value.seconds)
    if value.microseconds:
        text += f".{value.microseconds:06d}"
    return sign + text


def _number(value: float) -> str:
    if value.is_integer() and abs(value) <= _EXACT_WHOLE:
        return str(int(value))
    return repr(value)


def cell_text(value: object) -> str | None:
    """A cell's value as text. Empty stays None; ``""`` stays an empty string."""
    match value:
        case None:
            return None
        case str():
            return value
        case bool():
            return "TRUE" if value else "FALSE"
        case int():
            return str(value)
        case float() if math.isfinite(value):
            return _number(value)
        case datetime():
            if value.time() == time(0):
                return value.date().isoformat()
            return value.isoformat()
        case date() | time():
            return value.isoformat()
        case timedelta():
            return _duration(value)
        case _:
            return str(value)


def _check_archive(source: Path, max_uncompressed: int) -> None:
    with source.open("rb") as raw:
        if raw.read(len(_OLE_HEADER)) == _OLE_HEADER:
            raise XlsxInvalidError
    try:
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile, OSError, ValueError:
        raise XlsxInvalidError from None
    if len(entries) > MAX_XLSX_ENTRIES:
        raise XlsxTooLargeError
    if sum(entry.file_size for entry in entries) > max_uncompressed:
        raise XlsxTooLargeError


@contextmanager
def _workbook(source: Path, max_uncompressed: int) -> Iterator[Any]:
    _check_archive(source, max_uncompressed)
    try:
        book = load_workbook(source, read_only=True, data_only=True, keep_links=False)
    except _READ_ERRORS:
        raise XlsxInvalidError from None
    try:
        yield book
    except _READ_ERRORS:
        raise XlsxInvalidError from None
    finally:
        book.close()


def _infos(book: Any) -> tuple[SheetInfo, ...]:
    return tuple(
        SheetInfo(number=number, name=str(sheet.title), visible=sheet.sheet_state == "visible")
        for number, sheet in enumerate(book.worksheets, start=1)
    )


def read_sheets(
    source: Path, *, max_uncompressed: int = MAX_XLSX_UNCOMPRESSED
) -> tuple[SheetInfo, ...]:
    """The workbook's worksheets in order, with their 1-based numbers. Chart sheets hold no
    data and are not counted."""
    with _workbook(source, max_uncompressed) as book:
        return _infos(book)


def _choose(infos: tuple[SheetInfo, ...], options: XlsxOptions) -> SheetInfo:
    if options.sheet_name is not None:
        found = [info for info in infos if info.name == options.sheet_name]
    elif options.sheet_number is not None:
        found = [info for info in infos if info.number == options.sheet_number]
    else:
        found = [info for info in infos if info.visible][:1]
    if not found:
        raise XlsxSheetNotFoundError(len(infos))
    return found[0]


def _used_block(rows: list[Sequence[object]]) -> tuple[int, list[list[object]]]:
    """The rows between the first and last non-empty ones, cut to the columns between the
    first and last non-empty ones, every row padded to the same width; with the 1-based
    sheet row the block starts on."""
    filled = [[index for index, value in enumerate(row) if value is not None] for row in rows]
    used = [index for index, cells in enumerate(filled) if cells]
    if not used:
        raise XlsxEmptySheetError
    first_row, last_row = used[0], used[-1]
    left = min(cells[0] for cells in filled if cells)
    right = max(cells[-1] for cells in filled if cells) + 1
    width = right - left
    block = []
    for row in rows[first_row : last_row + 1]:
        cut = list(row[left:right])
        block.append(cut + [None] * (width - len(cut)))
    return first_row + 1, block


def _read_rows(book: Any, sheet: SheetInfo) -> list[Sequence[object]]:
    worksheet = book.worksheets[sheet.number - 1]
    # A workbook's stated dimension can be wrong; read every row it holds instead.
    worksheet.reset_dimensions()
    return [tuple(row) for row in worksheet.iter_rows(values_only=True)]


def read_used_block(
    source: Path,
    options: XlsxOptions,
    *,
    max_uncompressed: int = MAX_XLSX_UNCOMPRESSED,
) -> tuple[SheetInfo, int, list[list[str | None]]]:
    """The chosen sheet's used block as text, read with the same guards as ``parse_xlsx``,
    with the 1-based sheet row its first row is on (INT-029 reads mapping sheets with it)."""
    with _workbook(source, max_uncompressed) as book:
        sheet = _choose(_infos(book), options)
        rows = _read_rows(book, sheet)
    first_row, block = _used_block(rows)
    return sheet, first_row, [[cell_text(value) for value in row] for row in block]


def parse_xlsx(
    source: Path,
    target: Path,
    options: XlsxOptions,
    *,
    max_uncompressed: int = MAX_XLSX_UNCOMPRESSED,
) -> ParsedXlsx:
    """Read the chosen sheet of ``source`` into the Parquet file ``target``."""
    try:
        with _workbook(source, max_uncompressed) as book:
            sheet = _choose(_infos(book), options)
            rows = _read_rows(book, sheet)
        _, block = _used_block(rows)
        texts = [[cell_text(value) for value in row] for row in block]
        if options.header:
            header, data = texts[0], texts[1:]
            columns = unique_names([name or "" for name in header])
        else:
            data = texts
            columns = tuple(f"column{index}" for index in range(len(texts[0])))
        if any(is_reserved_name(name) for name in columns):
            raise XlsxReservedColumnError
        frame = pl.DataFrame(
            {
                LINEAGE_COLUMN: pl.Series(range(1, len(data) + 1), dtype=pl.Int64),
                **{
                    name: pl.Series([row[index] for row in data], dtype=pl.String)
                    for index, name in enumerate(columns)
                },
            }
        )
        frame.write_parquet(target, row_group_size=row_group_rows(frame.width))
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return ParsedXlsx(sheet=sheet, rows=len(data), columns=columns)
