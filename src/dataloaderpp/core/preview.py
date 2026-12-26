"""Grid preview contracts (INT-014, EXP-02, EXP-05, GUI-03).

The Data page shows a parsed table a page at a time. A ``GridQuery`` says which page:
search, column filters, one drill-down from the profile, one sort and the visible columns.
A ``GridPage`` holds that page's values as text, with the table's own row numbers. A
``ColumnFormats`` describes a column by the shapes of its values (digits as 9, letters as
A), never by a value, so the profile panel shows no record value by default (§6).

Pages live in memory only; nothing here is written to disk or to a log.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Final, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count
from dataloaderpp.core.profiling import InferredType

#: The most rows one page can hold.
MAX_PAGE: Final = 1000


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class FilterOp(StrEnum):
    """How a column filter matches. Text matches ignore case."""

    CONTAINS = "contains"
    EQUALS = "equals"
    IS_BLANK = "is_blank"
    NOT_BLANK = "not_blank"


_VALUE_OPS: Final = frozenset({FilterOp.CONTAINS, FilterOp.EQUALS})


class ColumnFilter(_Contract):
    column: str = Field(min_length=1)
    op: FilterOp
    value: str = ""

    @model_validator(mode="after")
    def _value_matches_op(self) -> Self:
        if (self.op in _VALUE_OPS) != bool(self.value):
            msg = "Contains and equals need a value; blank filters take none."
            raise ValueError(msg)
        return self


class DrillKind(StrEnum):
    """The rows behind a profile finding."""

    BLANK = "blank"  # null or blank
    OFF_TYPE = "off_type"  # not blank and not of the named type
    REPEATED = "repeated"  # not blank and found more than once
    SHAPE = "shape"  # shaped like the named shape
    NOT_SHAPE = "not_shape"  # not blank and not shaped like the named shape


_SHAPE_KINDS: Final = frozenset({DrillKind.SHAPE, DrillKind.NOT_SHAPE})


class Drill(_Contract):
    column: str = Field(min_length=1)
    kind: DrillKind
    type: InferredType | None = None
    shape: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _details_match_kind(self) -> Self:
        if (self.kind is DrillKind.OFF_TYPE) != (self.type is not None):
            msg = "Only an off-type drill names a type, and it must."
            raise ValueError(msg)
        if (self.kind in _SHAPE_KINDS) != (self.shape is not None):
            msg = "Only a shape drill names a shape, and it must."
            raise ValueError(msg)
        return self


class SortOrder(_Contract):
    column: str = Field(min_length=1)
    descending: bool = False


class GridQuery(_Contract):
    """One page of a table: what to match, how to order it and which rows to show."""

    search: str = ""
    filters: tuple[ColumnFilter, ...] = ()
    drill: Drill | None = None
    sort: SortOrder | None = None
    columns: tuple[str, ...] | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=MAX_PAGE)


class GridPage(_Contract):
    """Values as text (``None`` is null), with each row's number in the table."""

    columns: tuple[str, ...]
    row_numbers: tuple[int, ...]
    rows: tuple[tuple[str | None, ...], ...]
    total_rows: Count
    matched_rows: Count
    offset: Count


class FormatShare(_Contract):
    shape: str
    count: Count


class ColumnFormats(_Contract):
    """The most common shapes of a column's values, then how many values are left over."""

    column: str
    shapes: tuple[FormatShare, ...]
    other: Count
    missing: Count
    values: Count
    distinct: Count


class TableKind(StrEnum):
    """Which step made a table; the workspace keeps no source file name."""

    IMPORTED = "imported"
    TRANSFORMED = "transformed"
    RECIPE = "recipe"
    RETRY = "retry"
    #: Tables kept from a validation run (INT-031): its clean rows and its issue rows.
    CLEAN = "clean"
    ISSUES = "issues"
    #: A table the privacy studio masked (INT-140, shown since INT-144).
    MASKED = "masked"


class TableChoice(_Contract):
    artifact_id: str = Field(min_length=1)
    kind: TableKind
    rows: Count | None
    created_at: datetime


class PreviewColumnMissingError(DataLoaderError):
    code = "preview_column_missing"

    def __init__(self) -> None:
        super().__init__("A column in the request is not in this table.")
