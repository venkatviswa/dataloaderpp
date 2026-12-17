"""INT-109: the words Home uses when a workspace opens and goes to its next step.

Venkat, Dec 17: "I created workspace ws3. But double clicking doesn't open it. Also clicking
open doesn't do anything. Is it supposed to take me to import screen ?" Then: "Yes it's
misleading. Let's fix it in a way that's very friendly."
"""

from __future__ import annotations

import pytest

from dataloaderpp.ui.home_view import (
    STEPS,
    Progress,
    Step,
    StepState,
    open_label,
    open_tip,
    opened_message,
)


def _at(step: Step | None) -> Progress:
    """Progress with every step before ``step`` done and ``step`` next (None: all done)."""
    if step is None:
        return Progress(states=tuple(StepState.DONE for _ in STEPS))
    index = STEPS.index(step)
    states = tuple(
        StepState.DONE if i < index else StepState.CURRENT if i == index else StepState.TODO
        for i in range(len(STEPS))
    )
    return Progress(states=states)


@pytest.mark.parametrize("step", list(Step))
def test_the_open_workspace_button_names_its_next_step(step: Step) -> None:
    assert open_label(_at(step), is_open=True) == f"Continue: {step.value}"


def test_the_open_workspace_with_every_step_done_goes_to_its_loads() -> None:
    assert open_label(_at(None), is_open=True) == "Continue: Review loads"


def test_another_workspace_says_open() -> None:
    assert open_label(_at(Step.MAP), is_open=False) == "Open"
    assert open_label(None, is_open=False) == "Open"


def test_the_tooltip_says_where_the_button_goes() -> None:
    assert open_tip("ws3", _at(Step.IMPORT), is_open=True) == (
        "ws3 is open. Goes on to its next step, Import."
    )
    assert open_tip("ws2", _at(Step.PROFILE), is_open=False) == (
        "Opens ws2 and goes to its next step, Profile."
    )
    assert open_tip("Done", _at(None), is_open=False) == (
        "Opens Done and goes to its loads. Every step is done."
    )


def test_the_status_line_says_what_happened_and_what_is_next() -> None:
    assert opened_message("ws3", _at(Step.IMPORT), was_open=False) == (
        "Opened ws3. Next step: Import."
    )
    assert opened_message("ws3", _at(Step.IMPORT), was_open=True) == (
        "ws3 is open. Next step: Import."
    )
    assert opened_message("Done", _at(None), was_open=False) == (
        "Opened Done. Every step is done, so here are its loads."
    )
