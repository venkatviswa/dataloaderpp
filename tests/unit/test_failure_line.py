"""INT-098: a failed run names its top error and field, so the reason shows without
`dlpp job errors`. Every name and code here is made up."""

from __future__ import annotations

from dataloaderpp.core.reconcile import ErrorGroup
from dataloaderpp.ui.quick_load_view import failure_line


def _group(field: str | None, code: str | None, rows: int) -> ErrorGroup:
    return ErrorGroup(field=field, code=code, rows=rows, first_rows=(1,))


def test_one_error_for_every_failed_row() -> None:
    groups = (_group("BillingState", "FIELD_INTEGRITY_EXCEPTION", 100),)
    assert failure_line(groups, 100) == (
        "All 100 failed with FIELD_INTEGRITY_EXCEPTION on BillingState. "
        "Review errors in Job history shows each row."
    )


def test_the_largest_group_when_errors_differ() -> None:
    groups = (
        _group("Phone", "INVALID_FIELD", 60),
        _group(None, "REQUIRED_FIELD_MISSING", 40),
    )
    assert failure_line(groups, 100) == (
        "Most failed with INVALID_FIELD on Phone (60 rows). "
        "Review errors in Job history shows each row."
    )


def test_an_error_with_no_field_or_code() -> None:
    assert failure_line((_group(None, None, 3),), 3) == (
        "All 3 failed with no error code. Review errors in Job history shows each row."
    )


def test_nothing_failed_says_nothing() -> None:
    assert failure_line((), 0) == ""
    assert failure_line((), 5) == "Review errors in Job history shows each row."


def test_no_group_holds_most_of_them() -> None:
    groups = (_group("Phone", "INVALID_FIELD", 30), _group("Name", "STRING_TOO_LONG", 25))
    assert failure_line(groups, 100) == (
        "30 of 100 failed with INVALID_FIELD on Phone, the largest group. "
        "Review errors in Job history shows each row."
    )
