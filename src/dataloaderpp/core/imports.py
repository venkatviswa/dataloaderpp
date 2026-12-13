"""CSV import contracts (INT-009, EXP-01, SPEC §5.2).

A CSV becomes two immutable artifacts: the source bytes and a parsed table in which every
value stays text exactly as written. An unquoted empty field is null, a quoted empty field
is an empty string. Errors and results name line numbers and reason codes, never a line,
a value, a column name or the file name (§13 Logging).

``ImportStore`` is the port to the workspace's database, scratch folder and import records;
only ``infrastructure`` implements it.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Protocol, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Artifact, Count, EntityId, Sha256

Encoding = Literal["utf-8", "utf-16", "latin-1"]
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
        super().__init__(f"The file is not valid {encoding}; choose another encoding.")


class CsvEmptyError(DataLoaderError):
    code = "csv_empty"

    def __init__(self) -> None:
        super().__init__("The file is empty.")


class CsvReservedColumnError(DataLoaderError):
    code = "csv_reserved_column"

    def __init__(self) -> None:
        super().__init__("A column uses the name DataLoader++ keeps for row lineage.")


# Port


class ImportStore(Protocol):
    """The workspace's locked database, its scratch folder and its import records."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...
    def record_import(self, folder: str, record: ImportRecord) -> None: ...
    def list_imports(self, folder: str) -> list[ImportRecord]: ...
