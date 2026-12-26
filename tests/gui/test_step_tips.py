"""INT-107: each step's tip says what the step is for and whether it is required (GUI-01,
GUI-05).

Venkat, Dec 17: "Can we add hover or one or two lines of text over the horizontal bar to
briefly explain intent of each step and if it's mandatory or optional."
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QToolTip

from dataloaderpp.ui.home_view import STEPS, Step, step_need, step_needs_org, step_tip
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.step_strip import StepStrip
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_step_strip import shell, window  # noqa: F401 - the window fixtures

#: What the app enforces today (ui/step_flow.py): Map needs only an imported table, and
#: Prepare with no steps hands the imported table on (INT-094).
ENFORCED = {
    Step.IMPORT: "Required",
    Step.PROFILE: "Optional",
    Step.PREPARE: "Optional",
    Step.MASK: "Optional",
    Step.MAP: "Required",
    Step.VALIDATE: "Required",
    Step.LOAD: "Required",
}


#: INT-108: Map reads the object's fields from a connected org and Load sends the rows to
#: it; Validate checks the rows on this computer from the fields Map saved.
NEEDS_ORG = {Step.MAP, Step.LOAD}


def test_each_step_says_whether_it_is_required() -> None:
    for number, step in enumerate(STEPS, start=1):
        first = step_tip(step).splitlines()[0]
        org = " · Needs a connected org" if step in NEEDS_ORG else ""
        assert first == f"Step {number} of 7: {step.value} · {ENFORCED[step]}{org}", step
        assert step_need(step) == ENFORCED[step]


def test_map_and_load_say_they_need_a_connected_org() -> None:
    """INT-108, Venkat, Dec 17: "Also mention which step required them to connect." """
    assert {step for step in STEPS if step_needs_org(step)} == NEEDS_ORG
    for step in STEPS:
        assert ("connected org" in step_tip(step)) is (step in NEEDS_ORG), step


def test_profile_prepare_and_mask_are_the_optional_steps() -> None:
    optional = {step for step in STEPS if step_need(step) == "Optional"}
    assert optional == {Step.PROFILE, Step.PREPARE, Step.MASK}
    # Mask is optional only without strict privacy (INT-144); its tip says so.
    assert "Required when strict privacy is on" in step_tip(Step.MASK)


def test_each_tip_is_short() -> None:
    for step in STEPS:
        lines = step_tip(step).splitlines()
        assert len(lines) == 3, step
        assert all(0 < len(line) < 70 for line in lines), lines


def test_the_optional_steps_say_how_to_skip() -> None:
    assert "Prepare or Map" in step_tip(Step.PROFILE)
    assert "as is" in step_tip(Step.PREPARE)


def test_hovering_a_pill_shows_its_tip(window: MainWindow) -> None:  # noqa: F811
    window.go("map")
    strip = window.findChild(StepStrip, "stepStrip")
    assert strip is not None
    for step in STEPS:
        centre = strip.pill_rect(step).center()
        event = QHelpEvent(QEvent.Type.ToolTip, centre, strip.mapToGlobal(centre))
        QApplication.sendEvent(strip, event)
        assert QToolTip.text() == step_tip(step), step
    QToolTip.hideText()
    assert strip.tip_at(QPoint(-50, -50)) is None
