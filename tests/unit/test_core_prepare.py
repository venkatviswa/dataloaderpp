"""INT-018: contracts for the Prepare screen's step preview and duplicate groups."""

import pytest
from pydantic import ValidationError

from dataloaderpp.core.prepare import MAX_DIFF_ROWS, ConflictGroup, DiffRow, StepDiff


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
    group = ConflictGroup(group_row=4, rows=(4, 9), columns=("Phone",), picked=9)
    assert group.picked == 9
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=4, rows=(4,), columns=("Phone",))
    with pytest.raises(ValidationError):
        ConflictGroup(group_row=4, rows=(4, 9), columns=("Phone",), picked=5)
