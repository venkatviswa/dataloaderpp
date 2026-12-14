"""INT-014: the grid engine over a parsed table, in memory (EXP-02, EXP-05)."""

import io
import time
from datetime import UTC, datetime

import polars as pl
import pytest

from dataloaderpp.core.preview import (
    ColumnFilter,
    Drill,
    DrillKind,
    FilterOp,
    GridQuery,
    SortOrder,
)
from dataloaderpp.core.profiling import InferredType
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.preview import SHAPE_LIMIT, column_formats, load_table, page


def _bytes(frame: pl.DataFrame) -> bytes:
    buffer = io.BytesIO()
    frame.write_parquet(buffer)
    return buffer.getvalue()


ROWS = {
    LINEAGE_COLUMN: [1, 2, 3, 4, 5, 6],
    "Legacy_Id": ["NW-1", "NW-2", "NW-3", "NW-3", "NW-5", "NW-6"],
    "Name": ["Harbor Lane", "pinecrest", "Bluefield", "Copper Gate", None, "Ashby"],
    "Phone": ["(555) 201-4410", "555.201.7781", "(555) 201-1022", "", None, "(555) 201-6672"],
    "Revenue": ["10", "9", "n/a", "100", "2.5", None],
}


@pytest.fixture
def table() -> bytes:
    return _bytes(pl.DataFrame(ROWS))


def _rows(content: bytes, query: GridQuery) -> list[tuple[str | None, ...]]:
    return list(page(load_table(content), query).rows)


def test_every_column_but_lineage_shows_as_text_and_nulls_stay(table: bytes) -> None:
    loaded = load_table(table)
    assert loaded.columns == ("Legacy_Id", "Name", "Phone", "Revenue")
    assert loaded.rows == 6
    first = page(loaded, GridQuery(limit=2))
    assert first.columns == ("Legacy_Id", "Name", "Phone", "Revenue")
    assert first.row_numbers == (1, 2)
    assert first.rows[0] == ("NW-1", "Harbor Lane", "(555) 201-4410", "10")
    assert page(loaded, GridQuery(offset=4, limit=1)).rows[0][1] is None
    assert (first.total_rows, first.matched_rows, first.offset) == (6, 6, 0)


def test_typed_and_zone_aware_columns_become_text_inside_polars() -> None:
    frame = pl.DataFrame(
        {
            LINEAGE_COLUMN: [1],
            "When": [datetime(2026, 12, 14, 9, 30, tzinfo=UTC)],
            "Count": [7],
            "Ok": [True],
        }
    ).with_columns(pl.col("When").dt.convert_time_zone("America/New_York"))
    row = page(load_table(_bytes(frame)), GridQuery()).rows[0]
    assert row[0] is not None
    assert row[0].startswith("2026-12-14")
    assert row[1:] == ("7", "true")


def test_a_table_without_lineage_numbers_its_rows() -> None:
    loaded = load_table(_bytes(pl.DataFrame({"A": ["x", "y"]})))
    assert page(loaded, GridQuery()).row_numbers == (1, 2)


def test_search_looks_in_visible_columns_ignoring_case(table: bytes) -> None:
    loaded = load_table(table)
    found = page(loaded, GridQuery(search="PINE"))
    assert found.row_numbers == (2,)
    assert found.matched_rows == 1
    hidden = page(loaded, GridQuery(search="pine", columns=("Legacy_Id", "Phone")))
    assert hidden.matched_rows == 0
    assert hidden.columns == ("Legacy_Id", "Phone")


@pytest.mark.parametrize(
    ("column_filter", "rows"),
    [
        (ColumnFilter(column="Phone", op=FilterOp.CONTAINS, value="(555)"), (1, 3, 6)),
        (ColumnFilter(column="Legacy_Id", op=FilterOp.EQUALS, value="nw-3"), (3, 4)),
        (ColumnFilter(column="Phone", op=FilterOp.IS_BLANK), (4, 5)),
        (ColumnFilter(column="Phone", op=FilterOp.NOT_BLANK), (1, 2, 3, 6)),
    ],
)
def test_filters(table: bytes, column_filter: ColumnFilter, rows: tuple[int, ...]) -> None:
    result = page(load_table(table), GridQuery(filters=(column_filter,)))
    assert result.row_numbers == rows


def test_filters_combine(table: bytes) -> None:
    query = GridQuery(
        filters=(
            ColumnFilter(column="Phone", op=FilterOp.NOT_BLANK),
            ColumnFilter(column="Name", op=FilterOp.CONTAINS, value="a"),
        )
    )
    assert page(load_table(table), query).row_numbers == (1, 6)


def test_sort_numbers_as_numbers_text_after_and_nulls_last(table: bytes) -> None:
    loaded = load_table(table)
    up = page(loaded, GridQuery(sort=SortOrder(column="Revenue")))
    assert up.row_numbers == (5, 2, 1, 4, 3, 6)
    down = page(loaded, GridQuery(sort=SortOrder(column="Revenue", descending=True)))
    assert down.row_numbers == (3, 4, 1, 2, 5, 6)


def test_sort_ties_keep_row_order(table: bytes) -> None:
    result = page(load_table(table), GridQuery(sort=SortOrder(column="Legacy_Id")))
    assert result.row_numbers == (1, 2, 3, 4, 5, 6)


@pytest.mark.parametrize(
    ("drill", "rows"),
    [
        (Drill(column="Phone", kind=DrillKind.BLANK), (4, 5)),
        (Drill(column="Revenue", kind=DrillKind.OFF_TYPE, type=InferredType.DECIMAL), (3,)),
        (Drill(column="Revenue", kind=DrillKind.OFF_TYPE, type=InferredType.INTEGER), (3, 5)),
        (Drill(column="Name", kind=DrillKind.OFF_TYPE, type=InferredType.TEXT), ()),
        (Drill(column="Legacy_Id", kind=DrillKind.REPEATED), (3, 4)),
        (Drill(column="Phone", kind=DrillKind.SHAPE, shape="(999) 999-9999"), (1, 3, 6)),
        (Drill(column="Phone", kind=DrillKind.NOT_SHAPE, shape="(999) 999-9999"), (2,)),
    ],
)
def test_drill_opens_the_rows_behind_an_issue(
    table: bytes, drill: Drill, rows: tuple[int, ...]
) -> None:
    assert page(load_table(table), GridQuery(drill=drill)).row_numbers == rows


def test_a_page_past_the_end_is_empty(table: bytes) -> None:
    result = page(load_table(table), GridQuery(offset=50))
    assert result.rows == ()
    assert result.matched_rows == 6


def test_unknown_columns_are_refused_without_naming_them(table: bytes) -> None:
    from dataloaderpp.core.preview import PreviewColumnMissingError

    with pytest.raises(PreviewColumnMissingError) as caught:
        page(load_table(table), GridQuery(columns=("Secret_Column",)))
    assert "Secret_Column" not in str(caught.value)


def test_formats_are_shapes_with_counts_never_values(table: bytes) -> None:
    formats = column_formats(load_table(table), "Phone")
    assert formats.values == 4
    assert formats.missing == 2
    assert [(s.shape, s.count) for s in formats.shapes] == [
        ("(999) 999-9999", 3),
        ("999.999.9999", 1),
    ]
    assert formats.distinct == 2
    assert formats.other == 0
    names = column_formats(load_table(table), "Name")
    assert all(set(s.shape) <= {"A", " "} for s in names.shapes)


def test_long_shapes_are_cut_and_still_drill() -> None:
    long = "x" * (SHAPE_LIMIT + 10)
    loaded = load_table(_bytes(pl.DataFrame({LINEAGE_COLUMN: [1, 2], "Note": [long, "ok"]})))
    shapes = [s.shape for s in column_formats(loaded, "Note").shapes]
    assert shapes[0] == "AA"
    shape = shapes[1]
    assert shape.endswith("…")
    assert len(shape) == SHAPE_LIMIT + 1
    drill = Drill(column="Note", kind=DrillKind.SHAPE, shape=shape)
    assert page(loaded, GridQuery(drill=drill)).row_numbers == (1,)


def test_only_the_top_shapes_are_named() -> None:
    values = ["1", "22", "333", "4444", "55555", "666666", "666666"]
    loaded = load_table(_bytes(pl.DataFrame({"Code": values})))
    formats = column_formats(loaded, "Code", limit=3)
    assert formats.shapes[0].shape == "999999"
    assert len(formats.shapes) == 3
    assert formats.other == 3
    assert formats.distinct == 6


@pytest.mark.slow
def test_first_page_of_100k_rows_within_three_seconds() -> None:
    count = 100_000
    frame = pl.DataFrame(
        {LINEAGE_COLUMN: range(1, count + 1)}
        | {f"Field_{n:02d}": [f"value {i % 977} {n}" for i in range(count)] for n in range(24)}
    )
    content = _bytes(frame)
    started = time.perf_counter()
    result = page(load_table(content), GridQuery(sort=SortOrder(column="Field_03")))
    elapsed = time.perf_counter() - started
    assert len(result.rows) == 100
    assert elapsed < 3.0
