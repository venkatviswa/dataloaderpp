"""INT-113: one visible line under the step strip says what the step is for.

Venkat, Dec 17: "Also I am not seeing the help or purpose of each step below the bar. Was
that missed ?" The tips (INT-107) only showed on hover.
"""

from __future__ import annotations

import pytest

from dataloaderpp.ui.home_view import STEPS, Step, step_line


def test_each_step_has_one_line() -> None:
    for step in STEPS:
        line = step_line(step)
        assert "\n" not in line
        assert line.startswith(f"{step.value} is ")
        assert len(line) <= 140


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (
            Step.IMPORT,
            "Import is required. Bring in a CSV, Excel or Parquet file. "
            "Every later step works on this table.",
        ),
        (
            Step.PROFILE,
            "Profile is optional. See each column's values, gaps and types. "
            "To skip it, pick Prepare or Map.",
        ),
        (
            Step.MAP,
            "Map is required and needs a connected org. Match the columns to Salesforce "
            "fields and save. Validate checks the rows against this mapping.",
        ),
        (
            Step.LOAD,
            "Load is required and needs a connected org. Plan the load, type its code to "
            "approve, then run. Nothing is sent before you approve.",
        ),
    ],
)
def test_the_line_says_required_or_optional_and_any_org(step: Step, expected: str) -> None:
    assert step_line(step) == expected
