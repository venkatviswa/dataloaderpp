"""CSV, XLSX and Parquet import contracts (INT-009, INT-010, INT-051, EXP-01, EXP-07, SPEC
§5.2, T-06).

A CSV becomes two immutable artifacts: the source bytes and a parsed table in which every
value stays text exactly as written. An unquoted empty field is null, a quoted empty field
is an empty string. Errors and results name line numbers and reason codes, never a line,
a value, a column name or the file name (§13 Logging).

An XLSX import reads one sheet of a workbook into the same two artifacts. Nothing in a
workbook runs, and ``state.sqlite`` keeps the sheet's number, never its name.

A Parquet import reads every column as text by fixed rules. A CSV's delimiter can be guessed
from its first lines; the guess holds no value.

``ImportStore`` is the port to the workspace's database, scratch folder and import records;
only ``infrastructure`` implements it.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Literal, Protocol, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Artifact, Count, EntityId, Sha256

Encoding = Literal["utf-8", "utf-16", "cp1252", "latin-1"]
MAX_XLSX_UNCOMPRESSED: Final = 1024 * 1024 * 1024
MAX_XLSX_ENTRIES: Final = 10_000
MAX_PARQUET_UNCOMPRESSED: Final = 1024 * 1024 * 1024
DELIMITER_CANDIDATES: Final = (",", "\t", ";", "|", "~", "^")
GUESS_SAMPLE_BYTES: Final = 64 * 1024
GUESS_MAX_RECORDS: Final = 100
_SHEET_NAME = 31
_ONE_CHAR = Field(min_length=1, max_length=1)
_LINE_BREAKS = frozenset("\r\n")
_SHOWN_LINES = 5


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class CsvOptions(_Contract):
    """How to read one CSV. Every value is read as text, so no locale applies."""

    encoding: Encoding = "utf-8"
    delimiter: str = Field(default=",", min_length=1, max_length=1)
    quote: str = Field(default='"', min_length=1, max_length=1)
    header: bool = True
    skip_malformed: bool = False

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if self.delimiter == self.quote:
            msg = "The delimiter and the quote must differ."
            raise ValueError(msg)
        if {self.delimiter, self.quote} & _LINE_BREAKS:
            msg = "The delimiter and the quote cannot be a line break."
            raise ValueError(msg)
        return self


class RejectReason(StrEnum):
    TOO_MANY_COLUMNS = "too_many_columns"
    MISSING_COLUMNS = "missing_columns"
    UNQUOTED_VALUE = "unquoted_value"
    INVALID_UNICODE = "invalid_unicode"
    LINE_TOO_LONG = "line_too_long"
    OTHER = "other"


class RejectedLine(_Contract):
    """A malformed line: its number in the file and why, never its content."""

    line: int = Field(ge=1)
    reason: RejectReason


class ParsedCsv(_Contract):
    """What the engine read: row count, column names and rejected lines."""

    rows: Count
    columns: tuple[str, ...]
    rejected: tuple[RejectedLine, ...] = ()


class CsvImport(_Contract):
    """The result of one import."""

    dataset_id: EntityId
    source: Artifact
    table: Artifact
    rows: Count
    columns: tuple[str, ...]
    rejected: tuple[RejectedLine, ...] = ()


class ImportRecord(_Contract):
    """What ``state.sqlite`` keeps about an import: no file name, column name or value."""

    source_artifact_id: EntityId
    table_artifact_id: EntityId
    source_sha256: Sha256
    encoding: Encoding
    delimiter: str = _ONE_CHAR
    quote: str = _ONE_CHAR
    header: bool
    skip_malformed: bool
    column_count: Count
    rejected_count: Count
    step_version: str = Field(min_length=1, max_length=64)
    created_at: AwareDatetime


# Errors


class CsvMalformedError(DataLoaderError):
    code = "csv_malformed"

    def __init__(self, lines: tuple[RejectedLine, ...]) -> None:
        self.lines = lines
        shown = ", ".join(str(item.line) for item in lines[:_SHOWN_LINES])
        count = len(lines)
        noun = "line" if count == 1 else "lines"
        more = ", and more" if count > _SHOWN_LINES else ""
        first = lines[0].line if lines else 0
        super().__init__(
            f"The CSV has {count} malformed {noun}, first at line {first} "
            f"(lines {shown}{more}). Nothing was imported."
        )


class CsvEncodingError(DataLoaderError):
    code = "csv_encoding"

    def __init__(self, encoding: str) -> None:
        self.encoding = encoding
        super().__init__(
            f"The file is not valid {encoding}; choose another encoding. "
            "Files saved as CSV by Excel on Windows are often cp1252."
        )


class ImportCancelledError(DataLoaderError):
    """The person cancelled the import before it was stored; nothing was kept (INT-121)."""

    code = "import_cancelled"

    def __init__(self) -> None:
        super().__init__("Import cancelled. Nothing was imported.")


class CsvEmptyError(DataLoaderError):
    code = "csv_empty"

    def __init__(self) -> None:
        super().__init__("The file is empty.")


class CsvReservedColumnError(DataLoaderError):
    code = "csv_reserved_column"

    def __init__(self) -> None:
        super().__init__(
            "A column name starts with __dlpp_, which DataLoader++ keeps for its own columns."
        )


# XLSX (INT-010)


class XlsxOptions(_Contract):
    """Which sheet to read, by name or 1-based number (hidden sheets counted), never both;
    neither means the first visible sheet. Every value is read as text."""

    sheet_name: str | None = Field(default=None, min_length=1, max_length=_SHEET_NAME)
    sheet_number: int | None = Field(default=None, ge=1)
    header: bool = True

    @model_validator(mode="after")
    def _one_sheet(self) -> Self:
        if self.sheet_name is not None and self.sheet_number is not None:
            msg = "Choose a sheet by name or by number, not both."
            raise ValueError(msg)
        return self


class SheetInfo(_Contract):
    """One sheet of a workbook: its 1-based position, name and whether it is visible."""

    number: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=_SHEET_NAME)
    visible: bool


class ParsedXlsx(_Contract):
    """What the engine read: the sheet, row count and column names."""

    sheet: SheetInfo
    rows: Count
    columns: tuple[str, ...]


class XlsxImport(_Contract):
    """The result of one XLSX import."""

    dataset_id: EntityId
    source: Artifact
    table: Artifact
    sheet: SheetInfo
    rows: Count
    columns: tuple[str, ...]


class XlsxImportRecord(_Contract):
    """What ``state.sqlite`` keeps about an XLSX import: no file, sheet or column name."""

    source_artifact_id: EntityId
    table_artifact_id: EntityId
    source_sha256: Sha256
    sheet_number: int = Field(ge=1)
    header: bool
    column_count: Count
    step_version: str = Field(min_length=1, max_length=64)
    created_at: AwareDatetime


class XlsxInvalidError(DataLoaderError):
    code = "xlsx_invalid"

    def __init__(self) -> None:
        super().__init__(
            "The file is not a workbook DataLoader++ can read. Excel 97-2003 (.xls) and "
            "password-protected workbooks are not supported; save the file as .xlsx "
            "without a password."
        )


class XlsxTooLargeError(DataLoaderError):
    code = "xlsx_too_large"

    def __init__(self) -> None:
        super().__init__(
            f"The workbook unpacks to more than {MAX_XLSX_UNCOMPRESSED // (1024 * 1024)} MiB "
            f"or holds more than {MAX_XLSX_ENTRIES} parts; nothing was read."
        )


class XlsxSheetNotFoundError(DataLoaderError):
    code = "xlsx_sheet_not_found"

    def __init__(self, sheet_count: int) -> None:
        self.sheet_count = sheet_count
        noun = "sheet" if sheet_count == 1 else "sheets"
        super().__init__(
            f"The workbook has no such sheet; it has {sheet_count} {noun}. "
            "Run dlpp sheets to list them."
        )


class XlsxEmptySheetError(DataLoaderError):
    code = "xlsx_empty_sheet"

    def __init__(self) -> None:
        super().__init__("The sheet is empty.")


class XlsxReservedColumnError(DataLoaderError):
    code = "xlsx_reserved_column"

    def __init__(self) -> None:
        super().__init__(
            "A column name starts with __dlpp_, which DataLoader++ keeps for its own columns."
        )


# Delimiter guess and Parquet (INT-051)


class DelimiterGuess(_Contract):
    """The delimiter picked from a CSV's first lines: whether every record checked split into
    the same number of fields, and how many records were checked. Never a value."""

    delimiter: str = _ONE_CHAR
    consistent: bool
    records_checked: Count


class ParsedParquet(_Contract):
    """What the engine read: row count and column names."""

    rows: Count
    columns: tuple[str, ...]


class ParquetImport(_Contract):
    """The result of one Parquet import."""

    dataset_id: EntityId
    source: Artifact
    table: Artifact
    rows: Count
    columns: tuple[str, ...]


class ParquetImportRecord(_Contract):
    """What ``state.sqlite`` keeps about a Parquet import: no file or column name."""

    source_artifact_id: EntityId
    table_artifact_id: EntityId
    source_sha256: Sha256
    column_count: Count
    step_version: str = Field(min_length=1, max_length=64)
    created_at: AwareDatetime


class ParquetInvalidError(DataLoaderError):
    code = "parquet_invalid"

    def __init__(self) -> None:
        super().__init__(
            "The file is not a Parquet file DataLoader++ can read. Encrypted Parquet, "
            "partitioned datasets and files with no columns are not supported."
        )


class ParquetTooLargeError(DataLoaderError):
    code = "parquet_too_large"

    def __init__(self) -> None:
        super().__init__(
            f"The Parquet file unpacks to more than {MAX_PARQUET_UNCOMPRESSED // (1024 * 1024)} "
            "MiB; nothing was read."
        )


class ParquetUnsupportedColumnError(DataLoaderError):
    code = "parquet_unsupported_column"

    def __init__(self, positions: tuple[int, ...]) -> None:
        self.positions = positions
        numbers = [str(position) for position in positions]
        if len(numbers) == 1:
            named = f"Column {numbers[0]} holds"
        else:
            named = f"Columns {', '.join(numbers[:-1])} and {numbers[-1]} hold"
        super().__init__(f"{named} binary or nested values, which can't be imported as text.")


class ParquetReservedColumnError(DataLoaderError):
    code = "parquet_reserved_column"

    def __init__(self) -> None:
        super().__init__(
            "A column name starts with __dlpp_, which DataLoader++ keeps for its own columns."
        )


# Port


class ImportStore(Protocol):
    """The workspace's locked database, its scratch folder and its import records."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...
    def record_import(self, folder: str, record: ImportRecord) -> None: ...
    def list_imports(self, folder: str) -> list[ImportRecord]: ...
    def record_xlsx_import(self, folder: str, record: XlsxImportRecord) -> None: ...
    def list_xlsx_imports(self, folder: str) -> list[XlsxImportRecord]: ...
    def record_parquet_import(self, folder: str, record: ParquetImportRecord) -> None: ...
    def list_parquet_imports(self, folder: str) -> list[ParquetImportRecord]: ...
