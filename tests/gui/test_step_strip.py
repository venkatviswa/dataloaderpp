"""INT-080: the rail, the step strip and the page titles name the same six steps in the same
order (GUI-01, GUI-02, GUI-05).

Venkat, Dec 16 04:10Z: the rail's order isn't the workflow's, Mask isn't built, a built
page still says it's coming in 0.2, Query is for ad hoc queries, and one place says
Prepare where another says Data. 04:14Z: the workspace wizard shows the steps and should
match the rail, and could carry on to every page so you know which step you're on.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QToolButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.home_view import STEP_PAGES, STEPS, Step
from dataloaderpp.ui.home_widgets import StepTracker
from dataloaderpp.ui.mapping_view import MappingPresenter
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_view import QueryPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.harness.services import FakeServices
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_query_page import Opened

CSV = b"Legacy Key,Company\nA-1,Acme\nA-2,Globex\n"

#: The rail from top to bottom: Home, the six steps, the tools, then Settings.
RAIL = [
    "home",
    "data",
    "profile",
    "prepare",
    "mask",
    "map",
    "validate",
    "jobs",
    "quick_load",
    "query",
    "advisor",
    "settings",
]
STEP_KEYS = ["data", "profile", "prepare", "mask", "map", "validate", "jobs"]


@pytest.fixture
def shell(fake_services: FakeServices, tmp_path: Path) -> Iterator[ShellPresenter]:
    client = fake_services.registry.create_client("Acme Synthetic")
    presenter = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    presenter.select_client(client.id)
    workspace = presenter.create_workspace("Q4").workspace_id
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace, source, CsvOptions(), active_client=client.id)
    presenter.open_workspace(workspace)
    yield presenter
    presenter.shutdown()


def _no_target(_environment_id: str, _sign_in: bool) -> None:
    return None


@pytest.fixture
def window(qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    s = fake_services
    win = MainWindow(
        shell,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
        query=QueryPresenter(Opened(s, 250)),
        mapping=MappingPresenter(s.mappings, s.previews, _no_target),
        validation=ValidationPresenter(s.validation, s.mappings, s.previews, _no_target, s.exports),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


def _rail(window: MainWindow) -> list[QToolButton]:
    found = [
        b
        for b in window.findChildren(QToolButton)
        if b.objectName().startswith("nav_") and b.isVisibleTo(window)
    ]
    return sorted(found, key=lambda b: b.mapTo(window, b.rect().topLeft()).y())


def _strip(window: MainWindow) -> StepTracker:
    strip = window.findChild(StepTracker, "stepStrip")
    assert strip is not None
    return strip


def test_the_rail_runs_home_then_the_seven_steps_then_the_tools(window: MainWindow) -> None:
    assert [b.objectName().removeprefix("nav_") for b in _rail(window)] == RAIL


def test_mask_is_step_four_on_the_rail(window: MainWindow) -> None:
    mask = window.findChild(QToolButton, "nav_mask")
    assert mask is not None
    assert mask.accessibleName() == "Step 4 of 7: Mask"
    assert window.findChild(QToolButton, "nav_privacy") is None


def test_each_step_on_the_rail_has_the_strip_name_and_number(window: MainWindow) -> None:
    for number, (key, step) in enumerate(zip(STEP_KEYS, STEPS, strict=True), start=1):
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None
        assert button.accessibleName() == f"Step {number} of 7: {step.value}"
        # The window here has no Load services, so Load's tip adds when it arrives.
        assert button.toolTip().startswith(f"Step {number} of 7: {step.value}")
        assert STEP_PAGES[step] == key


def test_each_step_on_the_rail_shows_its_number(window: MainWindow) -> None:
    # The approved Dec 16 mockups put a small number on each step's rail icon.
    for number, key in enumerate(STEP_KEYS, start=1):
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None
        assert button.property("stepNumber") == number
        assert not button.grab().isNull()
    for key in ("home", "quick_load", "query", "advisor", "settings"):
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None
        assert button.property("stepNumber") is None


def test_the_steps_are_import_to_load() -> None:
    assert [s.value for s in STEPS] == [
        "Import",
        "Profile",
        "Prepare",
        "Mask",
        "Map",
        "Validate",
        "Load",
    ]


def test_no_built_page_says_it_is_still_coming(window: MainWindow) -> None:
    # Every page this window was given its services for, Prepare included.
    for key in ("data", "profile", "prepare", "map", "validate", "query"):
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None
        assert "arrives in" not in button.toolTip(), key


def test_the_tools_say_they_are_not_steps(window: MainWindow) -> None:
    query = window.findChild(QToolButton, "nav_query")
    assert query is not None
    assert query.toolTip() == "Query: ad hoc SOQL, not a step"


def test_the_strip_shows_on_the_steps_and_marks_the_page(qtbot: QtBot, window: MainWindow) -> None:
    strip = _strip(window)
    for key, step in zip(STEP_KEYS, STEPS, strict=True):
        window.go(key)
        QApplication.processEvents()
        assert strip.isVisibleTo(window), key
        # INT-112: Import stays the Import step with a table open (replace or add a table).
        assert strip.here() is step, key
    for key in ("home", "settings", "query", "environments"):
        window.go(key)
        QApplication.processEvents()
        assert not strip.isVisibleTo(window), key


def test_the_strip_shows_the_open_workspace_progress(window: MainWindow) -> None:
    window.go("prepare")
    states = _strip(window).states()
    assert states[0].value == "done"  # the CSV was imported
    assert states[1].value == "is next"


def test_pressing_a_step_on_the_strip_opens_its_page(qtbot: QtBot, window: MainWindow) -> None:
    window.go("data")
    strip = _strip(window)
    qtbot.mouseClick(strip, Qt.MouseButton.LeftButton, pos=strip.step_center(Step.MAP))
    assert window.current_page() == "map"
    assert strip.here() is Step.MAP


def test_the_strip_takes_the_keyboard(qtbot: QtBot, window: MainWindow) -> None:
    window.go("prepare")
    strip = _strip(window)
    assert strip.focusPolicy() == Qt.FocusPolicy.StrongFocus
    strip.setFocus()
    qtbot.keyClick(strip, Qt.Key.Key_Right)
    qtbot.keyClick(strip, Qt.Key.Key_Return)
    assert window.current_page() == "mask"


@pytest.fixture
def closed(qtbot: QtBot, fake_services: FakeServices) -> Iterator[MainWindow]:
    """A window with no workspace open."""
    s = fake_services
    client = s.registry.create_client("Globex Synthetic")
    presenter = ShellPresenter(
        s.registry, s.workspaces, s.preferences, loaded=s.preferences.load().preferences, environ={}
    )
    presenter.select_client(client.id)
    win = MainWindow(
        presenter,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    yield win
    presenter.shutdown()


def test_the_strip_hides_with_no_workspace_open(closed: MainWindow) -> None:
    closed.go("data")
    QApplication.processEvents()
    assert not _strip(closed).isVisibleTo(closed)


def test_the_import_page_is_titled_import(closed: MainWindow) -> None:
    closed.go("data")
    title = closed.findChild(QLabel, "tableTitle")
    assert title is not None
    assert title.text() == "Import"


def test_the_load_page_is_titled_load(
    qtbot: QtBot,
    bench: Bench,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
) -> None:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        bench.registry, bench.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(bench.client.id)
    shell.open_workspace(bench.workspace.id)
    win = MainWindow(shell, jobs=bench.presenter())
    qtbot.addWidget(win)
    title = win.findChild(QLabel, "jobsPageTitle")
    assert title is not None
    assert title.text() == "Load"
    shell.shutdown()
