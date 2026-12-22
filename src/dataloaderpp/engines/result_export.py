"""The results file engine (INT-130): write an ended job's successes or failures to a file.

``write_successes`` writes input row, Salesforce ID and created for each committed row.
``write_failures`` joins the plan's table with each failed or unprocessed row's error code
and message, and writes input row, the columns that were sent (never the lineage column or
a column marked ``exclude_from_payload``), error code and error message, in table order:
the order the rows were sent. Values are written as text: dates as ``yyyy-MM-dd``,
zoned date-times in UTC as ``yyyy-MM-ddTHH:mm:ss.SSSZ`` and naive ones without a zone, as
the send's own text form writes them, and a missing value as an empty field.

CSV is UTF-8 without a byte order mark, comma separated, quoted only where needed, and is
streamed from the table to the file. An Excel workbook has one sheet of text cells, written
row by row from batches of the table; a value that starts with ``=`` stays text, never a
formula. Neither holds the whole table in memory. The file is written beside the target under a temporary name,
then renamed into place, so a failed save never leaves a partial file at the target.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Final

import polars as pl
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from dataloaderpp.core.result_export import (
    CREATED,
    ERROR_CODE,
    ERROR_MESSAGE,
    EXCEL_ROW_LIMIT,
    INPUT_ROW,
    SALESFORCE_ID,
    SENT_SUFFIX,
    ResultExportExistsError,
    ResultExportFolderError,
    ResultExportTooLargeError,
    ResultFormat,
)
from dataloaderpp.core.transforms import LINEAGE_NAME
from dataloaderpp.engines.export import DATE_FORMAT, DATETIME_FORMAT
from dataloaderpp.engines.load_values import NAIVE_FORMAT
from dataloaderpp.engines.transforms import payload_excluded

BATCH_ROWS: Final = 20_000
BATCH_CELLS: Final = 200_000  # cells per batch written to a workbook
_PARTIAL: Final = ".dlpp-partial"
_ROW: Final = "__dlpp_export_row"
_CODE: Final = "__dlpp_export_code"
_MESSAGE: Final = "__dlpp_export_message"


def _check_target(target: Path, *, overwrite: bool) -> None:
    if not target.parent.is_dir():
        raise ResultExportFolderError
    if target.exists() and not overwrite:
        raise ResultExportExistsError(target.name)


def _as_text(name: str, dtype: pl.DataType) -> pl.Expr:
    column = pl.col(name)
    if isinstance(dtype, pl.Datetime):
        if dtype.time_zone is None:
            # The source's local time, converted from the plan's source time zone when it
            # is sent; a ``Z`` would make it read as UTC when the file is loaded again.
            return column.dt.strftime(NAIVE_FORMAT)
        return column.dt.convert_time_zone("UTC").dt.strftime(DATETIME_FORMAT)
    if isinstance(dtype, pl.Date):
        return column.dt.strftime(DATE_FORMAT)
    return column.cast(pl.String, strict=False)


def _sent_columns(source: Path) -> tuple[pl.LazyFrame, tuple[str, ...]]:
    """The plan's table as a lazy scan of its input row numbers and the columns that were
    sent, each as text, and those columns' names."""
    scan = pl.scan_parquet(source)
    schema = scan.collect_schema()
    marked = set(payload_excluded(source))
    columns = tuple(name for name in schema.names() if name != LINEAGE_NAME and name not in marked)
    selected = scan.select(
        pl.col(LINEAGE_NAME).cast(pl.Int64).alias(_ROW),
        *[_as_text(name, schema[name]).alias(name) for name in columns],
    )
    return selected, columns


def failure_header(columns: Sequence[str]) -> tuple[str, ...]:
    """A failures file's header: input row, the sent columns, error code and message. A
    sent column whose name is one of the app's own is marked as sent."""
    own = {INPUT_ROW, ERROR_CODE, ERROR_MESSAGE}
    sent = tuple(f"{name}{SENT_SUFFIX}" if name in own else name for name in columns)
    return (INPUT_ROW, *sent, ERROR_CODE, ERROR_MESSAGE)


def _cells(sheet: WriteOnlyWorksheet, row: Sequence[str | None]) -> list[object]:
    """A row for the sheet, with every value that would read as a formula kept as text."""
    cells: list[object] = []
    for value in row:
        if value and value.startswith("="):
            cell = WriteOnlyCell(sheet, value=value)
            cell.data_type = "s"
            cells.append(cell)
        else:
            cells.append(value or None)
    return cells


def _write(
    target: Path,
    fmt: ResultFormat,
    header: Sequence[str],
    batches: Iterable[Iterable[Sequence[str | None]]],
    rows: int,
    *,
    overwrite: bool,
) -> None:
    _check_target(target, overwrite=overwrite)
    if fmt is ResultFormat.XLSX and rows > EXCEL_ROW_LIMIT:
        raise ResultExportTooLargeError
    partial = target.with_name(f".{target.name}{_PARTIAL}")
    try:
        if fmt is ResultFormat.CSV:
            with partial.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow(header)
                for batch in batches:
                    writer.writerows(batch)
        else:
            book = Workbook(write_only=True)
            sheet = book.create_sheet("Results")
            sheet.append(list(header))
            for batch in batches:
                for row in batch:
                    sheet.append(_cells(sheet, row))
            book.save(partial)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def write_successes(
    rows: Sequence[tuple[int, str, bool | None]],
    target: Path,
    fmt: ResultFormat,
    *,
    overwrite: bool = False,
) -> int:
    """Write ``rows`` (input row, Salesforce ID, created or None when Salesforce didn't
    say) to ``target`` in input row order; return how many rows were written."""
    ordered = sorted(rows)

    def batches() -> Iterator[list[tuple[str, str, str]]]:
        for start in range(0, len(ordered), BATCH_ROWS):
            yield [
                (str(row), record_id, "" if created is None else str(created).lower())
                for row, record_id, created in ordered[start : start + BATCH_ROWS]
            ]

    header = (INPUT_ROW, SALESFORCE_ID, CREATED)
    _write(target, fmt, header, batches(), len(ordered), overwrite=overwrite)
    return len(ordered)


def write_failures(
    source: Path,
    errors: Sequence[tuple[int, str, str]],
    target: Path,
    fmt: ResultFormat,
    *,
    overwrite: bool = False,
) -> int:
    """Write the rows of the table at ``source`` named in ``errors`` (input row, error
    code, error message), each with the columns that were sent and its error, in table
    order; return how many rows were written."""
    scan, columns = _sent_columns(source)
    found = pl.LazyFrame(
        {
            _ROW: [row for row, _, _ in errors],
            _CODE: [code for _, code, _ in errors],
            _MESSAGE: [message for _, _, message in errors],
        },
        schema={_ROW: pl.Int64, _CODE: pl.String, _MESSAGE: pl.String},
    )
    header = failure_header(columns)
    joined = scan.join(found, on=_ROW, how="inner", maintain_order="left").select(
        pl.col(_ROW).cast(pl.String).alias(header[0]),
        *[pl.col(name).alias(alias) for name, alias in zip(columns, header[1:-2], strict=True)],
        pl.col(_CODE).alias(header[-2]),
        pl.col(_MESSAGE).alias(header[-1]),
    )
    count = int(joined.select(pl.len()).collect().item())
    if fmt is ResultFormat.CSV:
        _check_target(target, overwrite=overwrite)
        partial = target.with_name(f".{target.name}{_PARTIAL}")
        try:
            joined.sink_csv(
                partial,
                include_bom=False,
                include_header=True,
                separator=",",
                line_terminator="\n",
                quote_style="necessary",
                null_value="",
            )
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return count
    chunk = max(1, BATCH_CELLS // len(header))

    def batches() -> Iterator[Iterable[tuple[str | None, ...]]]:
        for batch in joined.collect_batches(chunk_size=chunk):
            yield batch.iter_rows()

    _write(target, fmt, header, batches(), count, overwrite=overwrite)
    return count


__all__ = ["BATCH_CELLS", "BATCH_ROWS", "failure_header", "write_failures", "write_successes"]
