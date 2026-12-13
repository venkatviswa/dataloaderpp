"""Diff contracts (INT-050, CLI-02).

A diff compares two tables of one workspace, matching rows by the lineage column. It holds
counts and column names, never a record value, and nothing of it is stored.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Annotated, Any, Protocol, Self

from pydantic import Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count, _Contract

_NAME = Annotated[str, Field(min_length=1, max_length=255)]


class ColumnChange(_Contract):
    """A shared column and how many matched rows hold a different value in it."""

    column: _NAME
    cells: Annotated[int, Field(ge=1)]


class TableDiff(_Contract):
    """Rows in each table, how they match, and what changed. ``cells_changed`` lists only
    columns with a change, in the second table's column order."""

    rows_a: Count
    rows_b: Count
    rows_matched: Count
    rows_added: Count
    rows_removed: Count
    columns_added: tuple[_NAME, ...] = ()
    columns_removed: tuple[_NAME, ...] = ()
    columns_retyped: tuple[_NAME, ...] = ()
    cells_changed: tuple[ColumnChange, ...] = ()

    @model_validator(mode="after")
    def _adds_up(self) -> Self:
        if self.rows_a != self.rows_matched + self.rows_removed:
            msg = "rows_a must equal rows_matched plus rows_removed."
            raise ValueError(msg)
        if self.rows_b != self.rows_matched + self.rows_added:
            msg = "rows_b must equal rows_matched plus rows_added."
            raise ValueError(msg)
        columns = [change.column for change in self.cells_changed]
        if len(set(columns)) != len(columns):
            msg = "A column is listed once in cells_changed."
            raise ValueError(msg)
        return self

    @property
    def cells_changed_total(self) -> int:
        return sum(change.cells for change in self.cells_changed)

    @property
    def identical(self) -> bool:
        return (
            self.rows_added == self.rows_removed == 0
            and not self.columns_added
            and not self.columns_removed
            and not self.columns_retyped
            and not self.cells_changed
        )


class DiffStore(Protocol):
    """The workspace's lock and its scratch folder."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...


# Errors. Messages hold no value or column name.


class DiffNotATableError(DataLoaderError):
    code = "diff_not_a_table"

    def __init__(self) -> None:
        super().__init__(
            "Only parsed or transformed tables can be compared; import the file first."
        )


class DiffLineageError(DataLoaderError):
    code = "diff_lineage"

    def __init__(self) -> None:
        super().__init__(
            "A table without its own row lineage, or with a row number repeated or missing, "
            "cannot be compared."
        )
