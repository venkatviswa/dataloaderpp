"""Contracts for the Prepare screen (INT-018, PREP-04, PREP-06): what one step changes on
the preview sample, the duplicate groups that need a survivor, and the sample itself as
it stands before any step (INT-076).

All three hold record values only to show them on screen; neither is ever logged, stored or
written to state. Rows are lineage row numbers, so a survivor pick names no value.
"""

from __future__ import annotations

from typing import Annotated, Final, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.models import Count

#: The most rows one step preview lists; the sample is 1,000 rows by default.
MAX_DIFF_ROWS: Final = 10_000
#: The most conflicting duplicate groups listed for picking.
MAX_CONFLICT_GROUPS: Final = 200
#: The most rows offered as survivors in one group: one per version of the row.
MAX_GROUP_CHOICES: Final = 100

RowNumber = Annotated[int, Field(ge=1)]


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ConflictGroup(_Contract):
    """Rows that share a duplicate key but differ elsewhere. ``group_row`` is the row the
    survivor rule would keep, ``columns`` the columns whose values differ and ``picked``
    the row chosen by hand, if any.

    ``rows`` offers one row per version (the earliest row with those values), at most
    ``MAX_GROUP_CHOICES``, plus the picked row; identical copies are interchangeable, so a
    group of a million rows in two versions offers two. ``size`` counts every row in the
    group and ``versions`` every distinct version."""

    group_row: RowNumber
    rows: Annotated[tuple[RowNumber, ...], Field(min_length=2, max_length=MAX_GROUP_CHOICES + 1)]
    columns: tuple[str, ...]
    picked: RowNumber | None = None
    size: Annotated[int, Field(ge=2)]
    versions: Annotated[int, Field(ge=2)]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.picked is not None and self.picked not in self.rows:
            raise ValueError("the picked row must be one of the group's rows")
        if not len(self.rows) <= self.size or self.versions > self.size:
            raise ValueError("a group offers no more rows or versions than it has")
        return self


class DiffRow(_Contract):
    """One sample row: the step's columns before and after it, and per cell whether the
    step changed it or left it alone where it was expected to act (a value with no map).
    ``kept`` is false, and ``after`` all None, for a row the step removed or set aside."""

    row: RowNumber
    kept: bool = True
    before: tuple[str | None, ...]
    after: tuple[str | None, ...]
    changed: tuple[bool, ...]
    flagged: tuple[bool, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not len(self.before) == len(self.after) == len(self.changed) == len(self.flagged):
            raise ValueError("every row needs one cell per column")
        return self


class StepDiff(_Contract):
    """What one step does to the preview sample."""

    step_id: str = Field(min_length=1)
    columns: tuple[str, ...]
    rows: Annotated[tuple[DiffRow, ...], Field(max_length=MAX_DIFF_ROWS)]
    sample_rows: Count
    sample_limit: Count
    rows_changed: Count
    rows_flagged: Count
    rows_removed: Count
    rows_quarantined: Count
    #: For a filter step, how many sample rows each condition matches (INT-091).
    condition_counts: tuple[Count, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Self:
        width = len(self.columns)
        if any(len(row.before) != width for row in self.rows):
            raise ValueError("every row needs one cell per column")
        return self


class SampleRow(_Contract):
    """One row of the table as it is, by lineage row number (INT-076)."""

    row: RowNumber
    cells: tuple[str | None, ...]


class TableSample(_Contract):
    """The first rows of a table before any step, for the Prepare preview (INT-076)."""

    columns: tuple[str, ...]
    rows: Annotated[tuple[SampleRow, ...], Field(max_length=MAX_DIFF_ROWS)]
    sample_rows: Count
    sample_limit: Count

    @model_validator(mode="after")
    def _check(self) -> Self:
        width = len(self.columns)
        if any(len(row.cells) != width for row in self.rows):
            raise ValueError("every row needs one cell per column")
        return self
