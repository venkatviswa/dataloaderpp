"""INT-018: contracts for the Prepare screen's step preview and duplicate groups."""

import pytest
from pydantic import ValidationError

from dataloaderpp.core.prepare import (
    MAX_DIFF_ROWS,
    MAX_GROUP_CHOICES,
    ConflictGroup,
    DiffRow,
    StepDiff,
)


def _diff(**changes: object) -> StepDiff:
    fields: dict[str, object] = {
        "step_id": "map-state",
        "columns": ("BillingState",),
        "rows": (DiffRow(row=3, before=("va",), after=("VA",), changed=(True,), flagged=(False,)),),
        "sample_rows": 10,
        "sample_limit": 1000,
        "rows_changed": 1,
        "rows_flagged": 0,
        "rows_removed": 0,
        "rows_quarantined": 0,
    }
    return StepDiff.model_validate(fields | changes)


def test_a_diff_is_frozen_and_counts_are_not_negative() -> None:
    diff = _diff()
    with pytest.raises(ValidationError):
        diff.rows_changed = 2  # type: ignore[misc]
    with pytest.raises(ValidationError):
        _diff(rows_changed=-1)


def test_a_diff_row_has_one_cell_per_column() -> None:
    with pytest.raises(ValidationError):
        _diff(
            rows=(
                DiffRow(row=1, before=("a", "b"), after=("a",), changed=(False,), flagged=(False,)),
            )
        )


def test_a_diff_holds_at_most_the_row_limit() -> None:
    row = DiffRow(row=1, before=("a",), after=("b",), changed=(True,), flagged=(False,))
    with pytest.raises(ValidationError):
        _diff(rows=tuple(row.model_copy(update={"row": n}) for n in range(1, MAX_DIFF_ROWS + 2)))


def test_a_conflict_group_needs_two_rows_and_a_pick_among_them() -> None:
    group = ConflictGroup(
        group_row=4, rows=(4, 9), columns=("Phone",), picked=9, size=3, versions=2
    )
    assert group.picked == 9
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=4, rows=(4,), columns=("Phone",), size=2, versions=2)
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=4, rows=(4, 9), columns=("Phone",), picked=5, size=2, versions=2)


def test_a_conflict_group_offers_at_most_the_choice_limit_and_counts_the_rest() -> None:
    """Outside review (Dec 14): one row per version, capped, with the group's real size."""
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=1, rows=(1, 2, 3), columns=("A",), size=2, versions=2)
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=1, rows=(1, 2), columns=("A",), size=5, versions=1)
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=1, rows=(1, 2), columns=("A",), size=5, versions=6)
    too_many = tuple(range(1, MAX_GROUP_CHOICES + 3))
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=1, rows=too_many, columns=("A",), size=500, versions=500)


def test_a_table_sample_needs_one_cell_per_column() -> None:
    """INT-076: the preview before any step shows the table's rows as they are."""
    from dataloaderpp.core.prepare import SampleRow, TableSample

    sample = TableSample(
        columns=("Name", "Region"),
        rows=(SampleRow(row=1, cells=("Ann", None)),),
        sample_rows=1,
        sample_limit=1000,
    )
    assert sample.rows[0].cells == ("Ann", None)
    with pytest.raises(ValidationError):
        TableSample(
            columns=("Name", "Region"),
            rows=(SampleRow(row=1, cells=("Ann",)),),
            sample_rows=1,
            sample_limit=1000,
        )
    with pytest.raises(ValidationError):
        SampleRow(row=0, cells=())
