"""INT-087: one name, one icon and one tooltip per step on the rail, the step strip, the page
mark and Continue; the strip shows each step's icon and number and one "here" mark
(§3.2, GUI-01, GUI-05).

Venkat, Dec 16 15:29Z: "can you tighten up the screens and transition clearly with respect
to the icons , tool tips and the wizard should all be consistent." The look is the approved
Step flow (Dec 16) mockups' strip.
"""

from __future__ import annotations

import itertools
from pathlib import Path

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QToolButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui import components, icons
from dataloaderpp.ui.home_view import STEP_ICONS, STEP_PAGES, STEPS, Step, step_tip
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.step_strip import StepStrip
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_step_strip import shell, window  # noqa: F401 - the window fixtures

#: The approved mockup's icons, all from the bundled Lucide set.
APPROVED = {
    Step.IMPORT: "file-text",
    Step.PROFILE: "chart-column",
    Step.PREPARE: "wand-sparkles",
    Step.MASK: "shield",
    Step.MAP: "arrow-left-right",
    Step.VALIDATE: "circle-check",
    Step.LOAD: "upload",
}

#: Each page's mark, by object name.
MARKS = {
    Step.PREPARE: "prepareMark",
    Step.MAP: "mapMark",
    Step.VALIDATE: "valMark",
}


def _strip(main: MainWindow) -> StepStrip:
    strip = main.findChild(StepStrip, "stepStrip")
    assert strip is not None
    return strip


def test_each_step_has_one_bundled_icon() -> None:
    assert STEP_ICONS == APPROVED
    for name in STEP_ICONS.values():
        assert name in icons.NAMES


def test_the_rail_uses_the_step_icon() -> None:
    for step in STEPS:
        assert icons.RAIL[STEP_PAGES[step]] == STEP_ICONS[step], step


def test_every_step_tooltip_names_its_place_and_what_it_does() -> None:
    # INT-107: the first line now ends with Required or Optional, on its own line.
    assert step_tip(Step.IMPORT).startswith("Step 1 of 7: Import · ")
    assert step_tip(Step.LOAD).startswith("Step 7 of 7: Load · ")
    assert len({step_tip(s) for s in STEPS}) == len(STEPS)


def test_the_rail_says_the_same_as_the_strip(window: MainWindow) -> None:  # noqa: F811
    strip = _strip(window)
    for number, step in enumerate(STEPS, start=1):
        button = window.findChild(QToolButton, f"nav_{STEP_PAGES[step]}")
        assert button is not None
        assert button.accessibleName() == f"Step {number} of 7: {step.value}"
        assert button.toolTip().startswith(step_tip(step)), step
        assert strip.tip_for(step) == step_tip(step)


def test_the_strip_shows_icons_numbers_and_one_here_mark(window: MainWindow) -> None:  # noqa: F811
    window.go("prepare")
    QApplication.processEvents()
    strip = _strip(window)
    assert strip.icon_for(Step.MAP) == "arrow-left-right"
    assert strip.badge(Step.IMPORT) == "✓"  # imported, so done
    assert strip.badge(Step.MAP) == "5"
    assert strip.badge(Step.LOAD) == "7"
    assert strip.marked_here() == (Step.PREPARE,)
    window.go("map")
    QApplication.processEvents()
    assert strip.marked_here() == (Step.MAP,)


def test_the_strip_pills_sit_in_order_and_open_their_step(window: MainWindow) -> None:  # noqa: F811
    window.go("data")
    QApplication.processEvents()
    strip = _strip(window)
    rects = [strip.pill_rect(step) for step in STEPS]
    assert all(a.right() < b.left() for a, b in itertools.pairwise(rects))
    for step in STEPS:
        assert strip.step_at(strip.step_center(step)) is step
        assert strip.tip_at(strip.step_center(step)) == step_tip(step)
    assert strip.step_at(QPoint(strip.width() - 2, 2)) is None
    assert strip.grab().width() > 0


def test_each_step_page_wears_the_step_icon(window: MainWindow) -> None:  # noqa: F811
    for step, name in MARKS.items():
        window.go(STEP_PAGES[step])
        mark = window.findChild(QLabel, name)
        assert mark is not None
        assert mark.property(components.ICON_PROPERTY) == STEP_ICONS[step], step
    # INT-112: with a table open, the Import key shows the Import step and Profile the table.
    window.go("data")
    table = window.findChild(QLabel, "tableIcon")
    assert table is not None
    assert table.property(components.ICON_PROPERTY) == STEP_ICONS[Step.IMPORT]
    window.go("profile")
    assert table.toolTip() == step_tip(Step.PROFILE)
    assert table.property(components.ICON_PROPERTY) == "chart-column"
    assert table.toolTip() == step_tip(Step.PROFILE)


def test_home_quick_import_wears_the_import_icon(window: MainWindow) -> None:  # noqa: F811
    mark = window.findChild(QLabel, "quickImportIcon")
    assert mark is not None
    assert mark.property(components.ICON_PROPERTY) == STEP_ICONS[Step.IMPORT]


def test_continue_names_the_step_it_opens(window: MainWindow) -> None:  # noqa: F811
    window.go("map")
    button = window.findChild(QPushButton, "stepContinue")
    assert button is not None
    assert button.text() == f"Continue to {Step.VALIDATE.value}"
    footer = window.findChild(QWidget, "stepFooter")
    assert footer is not None
    assert footer.isVisible()


def test_the_load_page_wears_the_load_icon(
    qtbot: QtBot,
    bench: Bench,  # noqa: F811
    tmp_path: Path,
) -> None:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    presenter = ShellPresenter(
        bench.registry, bench.workspaces, store, loaded=store.load().preferences, environ={}
    )
    presenter.select_client(bench.client.id)
    presenter.open_workspace(bench.workspace.id)
    win = MainWindow(presenter, jobs=bench.presenter())
    qtbot.addWidget(win)
    mark = win.findChild(QLabel, "jobsMark")
    assert mark is not None
    assert mark.property(components.ICON_PROPERTY) == STEP_ICONS[Step.LOAD]
    presenter.shutdown()
