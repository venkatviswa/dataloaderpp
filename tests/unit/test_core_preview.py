"""INT-014: grid request and page contracts (EXP-02, EXP-05)."""

import pytest
from pydantic import ValidationError

from dataloaderpp.core.preview import (
    MAX_PAGE,
    ColumnFilter,
    Drill,
    DrillKind,
    FilterOp,
    GridQuery,
    SortOrder,
)
from dataloaderpp.core.profiling import InferredType


def test_defaults_show_the_first_hundred_rows_of_every_column() -> None:
    query = GridQuery()
    assert (query.offset, query.limit, query.columns, query.search) == (0, 100, None, "")


@pytest.mark.parametrize("limit", [0, MAX_PAGE + 1])
def test_page_size_is_one_to_a_thousand(limit: int) -> None:
    with pytest.raises(ValidationError):
        GridQuery(limit=limit)


def test_offset_is_never_negative() -> None:
    with pytest.raises(ValidationError):
        GridQuery(offset=-1)


@pytest.mark.parametrize("op", [FilterOp.CONTAINS, FilterOp.EQUALS])
def test_a_value_filter_needs_a_value(op: FilterOp) -> None:
    with pytest.raises(ValidationError):
        ColumnFilter(column="Phone", op=op)


def test_a_blank_filter_takes_no_value() -> None:
    assert ColumnFilter(column="Fax", op=FilterOp.IS_BLANK).value == ""
    with pytest.raises(ValidationError):
        ColumnFilter(column="Fax", op=FilterOp.IS_BLANK, value="x")


def test_an_off_type_drill_names_the_type_and_a_shape_drill_names_the_shape() -> None:
    assert Drill(column="Amount", kind=DrillKind.OFF_TYPE, type=InferredType.DECIMAL).type
    with pytest.raises(ValidationError):
        Drill(column="Amount", kind=DrillKind.OFF_TYPE)
    assert Drill(column="Phone", kind=DrillKind.SHAPE, shape="(999) 999-9999").shape
    with pytest.raises(ValidationError):
        Drill(column="Phone", kind=DrillKind.SHAPE)
    with pytest.raises(ValidationError):
        Drill(column="Phone", kind=DrillKind.NOT_SHAPE)
    with pytest.raises(ValidationError):
        Drill(column="Phone", kind=DrillKind.BLANK, shape="9")


def test_contracts_are_frozen_and_need_a_column() -> None:
    query = GridQuery(sort=SortOrder(column="Name", descending=True))
    with pytest.raises(ValidationError):
        query.offset = 5  # type: ignore[misc]
    with pytest.raises(ValidationError):
        SortOrder(column="")
