"""Saving a finished job's results as files (INT-130, SPEC §11.3, LDS-06).

A user saves an ended job's successes (input row, Salesforce ID, created) or its failures
(input row, the columns that were sent, error code and Salesforce's message, with rows that
were never processed as ``UNPROCESSED``) to a file they chose, as CSV or an Excel workbook.
Both files hold record values: they go only where the user saves them. The app keeps no
copy and no path; it logs the kind, the format and the row count only.

These contracts and errors hold no value, path, column name or Salesforce message.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import PurePath
from typing import Final

from pydantic import Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count, _Contract
from dataloaderpp.core.reconcile import Reconciliation, RowOutcome

EXCEL_ROW_LIMIT: Final = 1_048_575  # an Excel sheet's rows, less the header row
UNPROCESSED_CODE: Final = "UNPROCESSED"
UNPROCESSED_MESSAGE: Final = "Not processed"
ROLLED_BACK_CODE: Final = "ROLLED_BACK"

INPUT_ROW: Final = "Input row"
SALESFORCE_ID: Final = "Salesforce ID"
CREATED: Final = "Created"
ERROR_CODE: Final = "Error code"
ERROR_MESSAGE: Final = "Error message"
SENT_SUFFIX: Final = " (sent)"


class ResultFileKind(StrEnum):
    """Which rows a saved results file holds."""

    SUCCESSES = "successes"
    FAILURES = "failures"


class ResultFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"


def result_format_for(path: str | PurePath) -> ResultFormat | None:
    """The format a file name's suffix names, or None."""
    suffix = PurePath(path).suffix.lower().removeprefix(".")
    return next((fmt for fmt in ResultFormat if fmt.value == suffix), None)


class ResultCounts(_Contract):
    """How many rows each file would hold for an ended job, and how many rows are in
    neither because their outcome is unknown."""

    successes: Count
    failures: Count
    unknown: Count = 0


class SavedResults(_Contract):
    """What was saved: the kind, the format, the rows written, the parts the job was sent
    in and the rows left out because their outcome is unknown."""

    kind: ResultFileKind
    format: ResultFormat
    rows: Count
    parts: int = Field(ge=0)
    unknown: Count = 0


SUCCESS_OUTCOMES: Final = frozenset({RowOutcome.COMMITTED})
FAILURE_OUTCOMES: Final = frozenset(
    {RowOutcome.FAILED, RowOutcome.ROLLED_BACK, RowOutcome.UNPROCESSED}
)


def result_counts(reconciliation: Reconciliation) -> ResultCounts:
    """How many rows each results file holds for this reconciliation."""
    rows = reconciliation.rows
    return ResultCounts(
        successes=sum(1 for row in rows if row.outcome in SUCCESS_OUTCOMES),
        failures=sum(1 for row in rows if row.outcome in FAILURE_OUTCOMES),
        unknown=reconciliation.count(RowOutcome.UNKNOWN),
    )


# Errors. Messages hold no value, path, column name or Salesforce message.


class ResultExportError(DataLoaderError):
    code = "result_export_failed"


class ResultExportRunningError(ResultExportError):
    code = "result_export_running"

    def __init__(self) -> None:
        super().__init__("You can save the results once the job finishes.")


class ResultExportNoResultsError(ResultExportError):
    code = "result_export_no_results"

    def __init__(self) -> None:
        super().__init__("Salesforce's results for this job aren't on this computer.")


class ResultExportArchivedError(ResultExportError):
    code = "result_export_archived"

    def __init__(self) -> None:
        super().__init__("Reopen the workspace to save its results.")


class ResultExportExistsError(ResultExportError):
    code = "result_export_exists"

    def __init__(self, name: str = "The file") -> None:
        super().__init__(f"{name} already exists. Add --force to replace it.")


class ResultExportFolderError(ResultExportError):
    code = "result_export_folder_missing"

    def __init__(self) -> None:
        super().__init__("The folder to save in does not exist; nothing was written.")


class ResultExportTooLargeError(ResultExportError):
    code = "result_export_too_large"

    def __init__(self) -> None:
        super().__init__(
            "This file has more rows than an Excel sheet holds (1,048,575). Save it as CSV."
        )


class ResultExportEmptyError(ResultExportError):
    code = "result_export_empty"

    def __init__(self, kind: ResultFileKind) -> None:
        text = "Every row went in." if kind is ResultFileKind.FAILURES else "No row went in."
        super().__init__(f"There are no {kind.value} to save. {text}")
        self.kind = kind


__all__ = [
    "CREATED",
    "ERROR_CODE",
    "ERROR_MESSAGE",
    "EXCEL_ROW_LIMIT",
    "FAILURE_OUTCOMES",
    "INPUT_ROW",
    "ROLLED_BACK_CODE",
    "SALESFORCE_ID",
    "SENT_SUFFIX",
    "SUCCESS_OUTCOMES",
    "UNPROCESSED_CODE",
    "UNPROCESSED_MESSAGE",
    "ResultCounts",
    "ResultExportArchivedError",
    "ResultExportEmptyError",
    "ResultExportError",
    "ResultExportExistsError",
    "ResultExportFolderError",
    "ResultExportNoResultsError",
    "ResultExportRunningError",
    "ResultExportTooLargeError",
    "ResultFileKind",
    "ResultFormat",
    "SavedResults",
    "result_counts",
    "result_format_for",
]
