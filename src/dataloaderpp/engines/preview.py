"""The grid engine (INT-014, EXP-02, EXP-05): page through a parsed table in memory.

A table artifact's bytes are read into a Polars frame with every column as text (typed
columns from a transform, dates with time zones included, are formatted by Polars itself, so
no time-zone database is needed). Each row keeps its number from the lineage column. A page
is matched (search, filters, drill), ordered (numbers as numbers, then text, nulls last,
ties in row order) and cut, and only that page leaves the engine.

Off-type matching mirrors the profile engine's patterns (engines/profiling.py), so a drill
from a "mixed type" finding opens the rows the profile counted.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.preview import (
    ColumnFilter,
    ColumnFormats,
    Drill,
    DrillKind,
    FilterOp,
    FormatShare,
    GridPage,
    GridQuery,
    PreviewColumnMissingError,
)
from dataloaderpp.core.profiling import InferredType
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

#: Shapes longer than this are cut and end in an ellipsis.
SHAPE_LIMIT: Final = 40
_ELLIPSIS: Final = "…"
_SHAPE: Final = "__dlpp_shape"

_INTEGER: Final = r"^[+-]?[0-9]+$"
_DECIMAL: Final = r"^[+-]?([0-9]+[.]?[0-9]*|[.][0-9]+)([eE][+-]?[0-9]+)?$"
_DATE: Final = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
_DATETIME: Final = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}([.][0-9]+)?)?$"


@dataclass(frozen=True, slots=True)
class TableFrame:
    """A parsed table held as text, with a hidden row-number column."""

    frame: pl.DataFrame
    columns: tuple[str, ...]
    row_column: str

    @property
    def rows(self) -> int:
        return self.frame.height


def _row_column(columns: list[str]) -> str:
    name = "__dlpp_preview_row"
    while name in columns:
        name += "_"
    return name


def load_table(content: bytes | Path) -> TableFrame:
    """Read a table artifact, as Parquet bytes or its file read in place (INT-052); every
    column but lineage becomes text."""
    raw = pl.read_parquet(content if isinstance(content, Path) else io.BytesIO(content))
    columns = [c for c in raw.columns if c != LINEAGE_COLUMN]
    row = _row_column(raw.columns)
    if LINEAGE_COLUMN in raw.columns:
        number = pl.col(LINEAGE_COLUMN).cast(pl.Int64).alias(row)
    else:
        number = pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias(row)
    texts = [
        (
            pl.col(name)
            if raw.schema[name] == pl.String
            else pl.col(name).cast(pl.String, strict=False)
        ).alias(name)
        for name in columns
    ]
    return TableFrame(frame=raw.select(number, *texts), columns=tuple(columns), row_column=row)


def _blank(column: str) -> pl.Expr:
    value = pl.col(column)
    return value.is_null() | (value.str.strip_chars() == "")


def _shape(column: str) -> pl.Expr:
    shaped = pl.col(column).str.replace_all(r"[0-9]", "9").str.replace_all(r"\p{L}", "A")
    return (
        pl.when(shaped.str.len_chars() > SHAPE_LIMIT)
        .then(shaped.str.slice(0, SHAPE_LIMIT) + pl.lit(_ELLIPSIS))
        .otherwise(shaped)
    )


def _typed(column: str, kind: InferredType) -> pl.Expr:
    """Whether a non-blank value looks like ``kind``, as the profile engine decides it."""
    text = pl.col(column).str.strip_chars()
    match kind:
        case InferredType.TEXT:
            return pl.lit(value=True)
        case InferredType.EMPTY:
            return pl.lit(value=False)
        case InferredType.BOOLEAN:
            return text.str.to_lowercase().is_in(["true", "false"])
        case InferredType.INTEGER:
            return text.str.contains(_INTEGER) & text.cast(pl.Int64, strict=False).is_not_null()
        case InferredType.DECIMAL:
            number = text.cast(pl.Float64, strict=False)
            return text.str.contains(_DECIMAL) & number.is_finite().fill_null(value=False)
        case InferredType.DATE:
            day = text.str.to_date("%Y-%m-%d", strict=False)
            return text.str.contains(_DATE) & day.is_not_null()
        case InferredType.DATETIME:
            day = text.str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False)
            return text.str.contains(_DATETIME) & day.is_not_null()


def _filter(item: ColumnFilter) -> pl.Expr:
    value = pl.col(item.column)
    match item.op:
        case FilterOp.CONTAINS:
            found = value.str.to_lowercase().str.contains(item.value.lower(), literal=True)
            return found.fill_null(value=False)
        case FilterOp.EQUALS:
            return (value.str.to_lowercase() == item.value.lower()).fill_null(value=False)
        case FilterOp.IS_BLANK:
            return _blank(item.column)
        case FilterOp.NOT_BLANK:
            return ~_blank(item.column)


def _drill(drill: Drill) -> pl.Expr:
    filled = ~_blank(drill.column)
    match drill.kind:
        case DrillKind.BLANK:
            return _blank(drill.column)
        case DrillKind.OFF_TYPE:
            assert drill.type is not None  # noqa: S101 - the contract requires it
            return filled & ~_typed(drill.column, drill.type).fill_null(value=False)
        case DrillKind.REPEATED:
            return filled & pl.col(drill.column).is_duplicated()
        case DrillKind.SHAPE:
            return filled & (_shape(drill.column) == pl.lit(drill.shape))
        case DrillKind.NOT_SHAPE:
            return filled & (_shape(drill.column) != pl.lit(drill.shape))


def _named(query: GridQuery, visible: tuple[str, ...]) -> set[str]:
    names = set(visible) | {f.column for f in query.filters}
    if query.sort is not None:
        names.add(query.sort.column)
    if query.drill is not None:
        names.add(query.drill.column)
    return names


def _match(query: GridQuery, visible: tuple[str, ...]) -> list[pl.Expr]:
    conditions = [_filter(item) for item in query.filters]
    if query.drill is not None:
        conditions.append(_drill(query.drill))
    needle = query.search.strip().lower()
    if needle and visible:
        conditions.append(
            pl.any_horizontal(
                pl.col(name)
                .str.to_lowercase()
                .str.contains(needle, literal=True)
                .fill_null(value=False)
                for name in visible
            )
        )
    elif needle:
        conditions.append(pl.lit(value=False))
    return conditions


def page(table: TableFrame, query: GridQuery) -> GridPage:
    """One page of ``table`` as ``query`` asks."""
    visible = table.columns if query.columns is None else query.columns
    if not _named(query, visible) <= set(table.columns):
        raise PreviewColumnMissingError
    conditions = _match(query, visible)
    matched = table.frame.filter(*conditions) if conditions else table.frame
    if query.sort is not None:
        key = pl.col(query.sort.column)
        number = key.str.strip_chars().cast(pl.Float64, strict=False)
        down = query.sort.descending
        matched = matched.sort(
            [key.is_null(), number.is_null(), number, key, pl.col(table.row_column)],
            descending=[False, down, down, down, False],
            nulls_last=True,
        )
    window = matched.slice(query.offset, query.limit)
    return GridPage(
        columns=visible,
        row_numbers=tuple(int(n) for n in window.get_column(table.row_column)),
        rows=tuple(window.select(visible).iter_rows())
        if visible
        else tuple(() for _ in range(window.height)),
        total_rows=table.rows,
        matched_rows=matched.height,
        offset=query.offset,
    )


def column_formats(table: TableFrame, column: str, *, limit: int = 5) -> ColumnFormats:
    """The ``limit`` most common shapes of ``column`` (most common first), never a value."""
    if column not in table.columns:
        raise PreviewColumnMissingError
    shapes = table.frame.filter(~_blank(column)).select(_shape(column).alias(_SHAPE))
    counts = shapes.group_by(_SHAPE).len().sort(["len", _SHAPE], descending=[True, False])
    top = counts.head(limit)
    shares = tuple(
        FormatShare(shape=str(shape), count=int(count)) for shape, count in top.iter_rows()
    )
    named = sum(share.count for share in shares)
    return ColumnFormats(
        column=column,
        shapes=shares,
        other=shapes.height - named,
        missing=table.rows - shapes.height,
        values=shapes.height,
        distinct=counts.height,
    )
