"""Export contracts (INT-019, PREP-09, SQL-09, LDS-04).

An export writes a table to a file the user chose, without the lineage column or the
columns marked ``exclude_from_payload``, and writes a manifest beside it. ``state.sqlite``
keeps an ``ExportRecord``: IDs, format, counts and the file's checksum. Neither holds the
export path, which can name a client (STO-09), nor any record value. The manifest also
lists the column names written, which are schema, not data.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path, PurePath
from typing import Annotated, Any, Final, Literal, Protocol

from pydantic import AwareDatetime, Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Classification, Count, EntityId, Sha256, _Contract
from dataloaderpp.core.soql import QuerySource

UTC_NOTE: Final = "Date-time values are UTC."
_NAME = Annotated[str, Field(min_length=1, max_length=255)]
ColumnNames = Annotated[list[_NAME], Field(min_length=1, max_length=10_000)]


class ExportFormat(StrEnum):
    CSV = "csv"
    PARQUET = "parquet"


class ExportWarning(StrEnum):
    """What the user is told with every export of this kind."""

    UNMASKED = "unmasked"  # 0.2.0 has no masking: the file holds the table's real values


def format_for(path: str | PurePath) -> ExportFormat | None:
    """The format a file name's suffix names, or None."""
    suffix = PurePath(path).suffix.lower().removeprefix(".")
    return next((fmt for fmt in ExportFormat if fmt.value == suffix), None)


class ExportResult(_Contract):
    """What the engine wrote: rows, the column names in order, how many marked columns
    were left out, and the file's checksum."""

    rows: Count
    columns: ColumnNames
    columns_excluded: Count
    sha256: Sha256


class ExportManifest(_Contract):
    """Written beside the export as ``<file>.manifest.json``."""

    manifest_version: Literal[1] = 1
    export_id: EntityId
    artifact_id: EntityId
    artifact_sha256: Sha256
    classification: Classification
    format: ExportFormat
    file_sha256: Sha256
    rows: Count
    columns: ColumnNames
    columns_excluded: Count
    datetime_note: Literal["Date-time values are UTC."] = UTC_NOTE
    warnings: tuple[ExportWarning, ...] = (ExportWarning.UNMASKED,)
    created_at: AwareDatetime
    #: Where the table came from, for a SOQL workbench export (INT-025); left out otherwise.
    source: QuerySource | None = None


class ExportRecord(_Contract):
    """What ``state.sqlite`` keeps about an export: no path, column name or value."""

    export_id: EntityId
    artifact_id: EntityId
    artifact_sha256: Sha256
    format: ExportFormat
    rows: Count
    column_count: int = Field(ge=1)
    columns_excluded: Count
    file_sha256: Sha256
    created_at: AwareDatetime


class ExportStore(Protocol):
    """The workspace's lock, its scratch folder and its export records."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...
    def record_export(self, folder: str, record: ExportRecord) -> None: ...
    def list_exports(self, folder: str) -> list[ExportRecord]: ...


# Errors. Messages hold no path, value or column name; a column name is kept on the error
# as ``column`` for the caller to show.


class ExportNotATableError(DataLoaderError):
    code = "export_not_a_table"

    def __init__(self) -> None:
        super().__init__("Only a parsed or transformed table can be exported.")


class ExportExistsError(DataLoaderError):
    code = "export_target_exists"

    def __init__(self) -> None:
        super().__init__("A file with that name already exists; nothing was written.")


class ExportFolderMissingError(DataLoaderError):
    code = "export_folder_missing"

    def __init__(self) -> None:
        super().__init__("The folder for the export does not exist; nothing was written.")


class ExportNoColumnsError(DataLoaderError):
    code = "export_no_columns"

    def __init__(self) -> None:
        super().__init__("Every column is left out of exports, so there is nothing to write.")


class ExportColumnTypeError(DataLoaderError):
    code = "export_column_type"

    def __init__(self, column: str) -> None:
        super().__init__("A date-time column has no time zone, so it can't be written in UTC.")
        self.column = column
