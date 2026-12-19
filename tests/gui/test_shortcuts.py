"""INT-083: keyboard and mouse shortcuts on every screen (GUI-01, GUI-05).

Venkat, Dec 16 (12:01Z): "let's figure out easy keyboard / mouse short cuts in each screen
and recommend". He said yes to the proposed list at 12:17Z. Ctrl is Cmd on a Mac, which
Qt does by itself. No key sends rows or approves a plan.
"""

from __future__ import annotations

from collections.abc import Iterator  # noqa: F401
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QPushButton,
    QTabBar,
    QTableWidget,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import components
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.home_view import STEP_PAGES, STEPS
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.mapping_canvas import MapCanvas
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices
from tests.gui.test_advisor_page import _make as make_advisor
from tests.gui.test_home import presenter  # noqa: F401 - a shell that can import
from tests.gui.test_jobs_page import Bench, _pick, bench  # noqa: F401 - the bench fixture
from tests.gui.test_step_strip import shell, window  # noqa: F401 - full-window fixtures

STEP_KEYS = [STEP_PAGES[step] for step in STEPS]

#: Page, button, keys. The first key is the one the button's tooltip names.
PAGE_KEYS: list[tuple[str, str, tuple[str, ...]]] = [
    ("page_data", "addFilterButton", ("Ctrl+F",)),
    ("page_data", "clearFiltersButton", ("Esc",)),
    ("page_data", "nextButton", ("Ctrl+PgDown",)),
    ("page_data", "prevButton", ("Ctrl+PgUp",)),
    ("page_prepare", "undoButton", ("Ctrl+Z",)),
    ("page_prepare", "redoButton", ("Ctrl+Shift+Z",)),
    ("page_prepare", "applyButton", ("Ctrl+Return", "Ctrl+Enter")),
    ("page_prepare", "cancelButton", ("Esc",)),
    ("page_prepare", "saveButton", ("Ctrl+S",)),
    ("page_map", "mapSave", ("Ctrl+S",)),
    ("page_validate", "valRun", ("F5",)),
    ("page_query", "runButton", ("Ctrl+Return", "Ctrl+Enter")),
    ("page_query", "cancelButton", ("Esc",)),
]


@pytest.fixture
def importing(qtbot: QtBot, presenter: ShellPresenter, fake_services: FakeServices) -> MainWindow:  # noqa: F811 - the fixture imported above
    """A window whose shell can import a file, as Home's quick import needs."""
    win = MainWindow(presenter, data=DataPresenter(fake_services.previews, fake_services.profiles))
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def pressed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record which button a shortcut presses, without running what the button does."""
    names: list[str] = []
    monkeypatch.setattr(components, "_press", lambda button: names.append(button.objectName()))
    return names


def _focus_in(widget: QWidget) -> bool:
    focused = QApplication.focusWidget()
    return focused is not None and (focused is widget or widget.isAncestorOf(focused))


def _active(qtbot: QtBot, widget: QWidget) -> None:
    """The window is active and the focus is inside it, as when someone uses the app.

    Qt matches a window's shortcuts against ``QApplication.activeWindow()``. On Windows,
    ``isActiveWindow()`` can already be true from the system's foreground window before Qt
    has made the window its active one, and a key sent then misses the shortcut (CI runs
    49800282813 and 49807212256). So the wait is on Qt's own active window."""
    widget.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is widget.window())
    if not _focus_in(widget):
        if widget.focusPolicy() == Qt.FocusPolicy.NoFocus:
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        widget.setFocus()
        qtbot.waitUntil(lambda: _focus_in(widget))


def _in(win: QWidget, page: str, name: str) -> QAbstractButton:
    host = win.findChild(QWidget, page)
    assert host is not None, page
    found = host.findChild(QAbstractButton, name)
    assert found is not None, (page, name)
    return found


def _keys(button: QWidget) -> list[str]:
    return [
        s.key().toString()
        for s in button.findChildren(QShortcut, options=Qt.FindChildOption.FindDirectChildrenOnly)
    ]


def _native(key: str) -> str:
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)


def _press(qtbot: QtBot, widget: QWidget, key: str) -> None:
    sequence = QKeySequence(key)
    combo = sequence[0]
    focused = QApplication.focusWidget()
    target = focused if focused is not None and _focus_in(widget) else widget
    qtbot.keyClick(target, combo.key(), combo.keyboardModifiers())


# The helper every page uses.


def test_a_shortcut_presses_its_button_and_names_its_key(qtbot: QtBot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    button = components.button("Save mapping", "saveIt")
    button.setParent(host)
    clicks: list[bool] = []
    button.clicked.connect(lambda: clicks.append(True))
    components.add_shortcut(button, "Ctrl+S")
    host.show()
    _active(qtbot, host)
    _press(qtbot, host, "Ctrl+S")
    assert clicks == [True]
    assert button.toolTip() == f"Save mapping ({_native('Ctrl+S')})"


def test_a_hidden_or_disabled_button_ignores_its_key(qtbot: QtBot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    button = components.button("Run", "runIt")
    button.setParent(host)
    clicks: list[bool] = []
    button.clicked.connect(lambda: clicks.append(True))
    components.add_shortcut(button, "F5")
    host.show()
    _active(qtbot, host)
    button.setEnabled(False)
    _press(qtbot, host, "F5")
    button.setEnabled(True)
    button.hide()
    _press(qtbot, host, "F5")
    assert clicks == []


def test_a_tooltip_keeps_its_words_and_adds_the_key() -> None:
    button = components.button("Run checks", "valRunCopy")
    button.setToolTip("Checks every row against the org.")
    components.add_shortcut(button, "F5")
    assert button.toolTip() == "Checks every row against the org. (F5)"


# Everywhere: steps, Home, Settings, new workspace, import.


def test_ctrl_and_a_number_opens_that_step(qtbot: QtBot, window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    _active(qtbot, window)
    for number, key in enumerate(STEP_KEYS, start=1):
        _press(qtbot, window, f"Ctrl+{number}")
        assert window.current_page() == key, number
    _press(qtbot, window, "Ctrl+0")
    assert window.current_page() == "home"


def test_ctrl_brackets_move_to_the_next_and_previous_step(qtbot: QtBot, window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    _active(qtbot, window)
    window.go("home")
    _press(qtbot, window, "Ctrl+]")
    assert window.current_page() == STEP_KEYS[0]
    _press(qtbot, window, "Ctrl+]")
    assert window.current_page() == STEP_KEYS[1]
    _press(qtbot, window, "Ctrl+[")
    assert window.current_page() == STEP_KEYS[0]
    _press(qtbot, window, "Ctrl+[")
    assert window.current_page() == "home"
    window.go(STEP_KEYS[-1])
    _press(qtbot, window, "Ctrl+]")
    assert window.current_page() == STEP_KEYS[-1]


def test_ctrl_comma_opens_settings(qtbot: QtBot, window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    _active(qtbot, window)
    _press(qtbot, window, "Ctrl+,")
    assert window.current_page() == "settings"


def test_the_rail_names_each_key(window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    for number, key in enumerate(STEP_KEYS, start=1):
        if key == "profile":
            continue  # Profile shares Import's page; its button names its own key too.
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None
        assert f"({_native(f'Ctrl+{number}')})" in button.toolTip(), key
    home = window.findChild(QToolButton, "nav_home")
    settings = window.findChild(QToolButton, "nav_settings")
    assert home is not None
    assert settings is not None
    assert home.toolTip().endswith(f"({_native('Ctrl+0')})")
    assert settings.toolTip().endswith(f"({_native('Ctrl+,')})")


def test_ctrl_n_makes_a_new_workspace(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    shell: ShellPresenter,  # noqa: F811 - the fixture imported above
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_name", lambda: "Made by keyboard")
    _active(qtbot, window)
    _press(qtbot, window, "Ctrl+N")
    opened = shell.open_workspace_id
    assert opened is not None
    assert any(r.name == "Made by keyboard" for r in shell.recents())


def test_ctrl_i_starts_a_quick_import(
    qtbot: QtBot, importing: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    win = importing
    asked: list[bool] = []

    def ask() -> None:
        asked.append(True)

    monkeypatch.setattr(win, "ask_file", ask)
    _active(qtbot, win)
    _press(qtbot, win, "Ctrl+I")
    assert asked == [True]


#: Qt marks the only QDragEnterEvent constructor as deprecated; a real drag builds the same event.
_DRAG_EVENT = pytest.mark.filterwarnings("ignore:Function.*QDragEnterEvent:DeprecationWarning")


def _drop_data(path: Path) -> QMimeData:
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(path))])
    return data


@_DRAG_EVENT
def test_dropping_a_data_file_on_the_window_imports_it(
    qtbot: QtBot,
    importing: MainWindow,
    presenter: ShellPresenter,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
) -> None:
    win = importing
    source = tmp_path / "dropped.csv"
    source.write_bytes(b"Legacy Key,Company\nD-1,Dropped Co\n")
    data = _drop_data(source)
    enter = QDragEnterEvent(
        QPoint(200, 200),
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    win.dragEnterEvent(enter)
    assert enter.isAccepted()
    before = presenter.open_workspace_id
    drop = QDropEvent(
        QPointF(200, 200),
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    win.dropEvent(drop)
    wait_for_import(qtbot, win)
    assert presenter.open_workspace_id not in (None, before)
    assert win.current_page() == "data"


@_DRAG_EVENT
def test_a_file_that_isnt_data_is_not_taken(importing: MainWindow, tmp_path: Path) -> None:
    win = importing
    other = tmp_path / "notes.pdf"
    other.write_bytes(b"%PDF-1.7")
    data = _drop_data(other)  # the event doesn't own its data, so keep it alive
    enter = QDragEnterEvent(
        QPoint(200, 200),
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    enter.ignore()
    win.dragEnterEvent(enter)
    assert not enter.isAccepted()


# Each screen's buttons.


@pytest.mark.parametrize(("page", "name", "keys"), PAGE_KEYS)
def test_each_screen_button_has_its_keys(
    window: MainWindow,  # noqa: F811 - the fixture imported above
    page: str,
    name: str,
    keys: tuple[str, ...],
) -> None:
    button = _in(window, page, name)
    assert sorted(_keys(button)) == sorted(QKeySequence(k).toString() for k in keys)
    assert f"({_native(keys[0])})" in button.toolTip()


@pytest.mark.parametrize(("page", "name", "keys"), PAGE_KEYS)
def test_each_key_presses_its_button_only_on_its_screen(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    pressed: list[str],
    page: str,
    name: str,
    keys: tuple[str, ...],
) -> None:
    # INT-112: with a table in, the Data page's grid tools are on Profile; Import shows
    # the current file.
    window.go("profile" if page == "page_data" else page.removeprefix("page_"))
    button = _in(window, page, name)
    button.setVisible(True)
    button.setEnabled(True)
    _active(qtbot, window)
    window.setFocus()
    for key in keys:
        _press(qtbot, window, key)
    assert pressed == [name] * len(keys)


def test_enter_on_a_mapping_row_keeps_the_suggestion(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    pressed: list[str],
) -> None:
    window.go("map")
    # INT-105: the canvas shows once an object is picked.
    mapping = window._mapping
    assert mapping is not None
    mapping.set_object("Account", "insert")
    window.refresh()
    accept = _in(window, "page_map", "mapAccept")
    accept.setVisible(True)
    accept.setEnabled(True)
    assert f"({_native('Return')})" in accept.toolTip()
    canvas = window.findChild(MapCanvas, "mapCanvas")
    assert canvas is not None
    _active(qtbot, window)
    canvas.sources.setFocus()
    qtbot.keyClick(canvas.sources, Qt.Key.Key_Return)
    assert pressed == ["mapAccept"]
    canvas.source_search.setFocus()
    qtbot.keyClick(canvas.source_search, Qt.Key.Key_Return)
    assert pressed == ["mapAccept"]  # Enter in the search box only searches.


def test_ctrl_enter_asks_the_advisor(qtbot: QtBot, pressed: list[str]) -> None:
    page, _messages = make_advisor(qtbot)
    go = page.findChild(QPushButton, "advGo")
    assert go is not None
    assert f"({_native('Ctrl+Return')})" in go.toolTip()
    go.setEnabled(True)
    _active(qtbot, page)
    _press(qtbot, page, "Ctrl+Return")
    assert pressed == ["advGo"]


def _jobs(qtbot: QtBot, rig: Bench) -> JobsPage:
    page = JobsPage(rig.presenter())
    qtbot.addWidget(page)
    page.resize(1200, 800)
    page.show_workspace(rig.workspace.id, rig.client.id)
    page.show()
    qtbot.waitExposed(page)
    return page


def test_enter_or_double_click_on_a_job_shows_its_errors(qtbot: QtBot, bench: Bench) -> None:  # noqa: F811 - the fixture imported above
    job_id = bench.mixed()
    page = _jobs(qtbot, bench)
    _pick(page, job_id)
    tabs = page.findChild(QTabBar, "jobTabs")
    assert tabs is not None
    tabs.setCurrentIndex(0)
    jobs = page.findChild(QTableWidget, "jobsList")
    assert jobs is not None
    _active(qtbot, page)
    jobs.setFocus()
    qtbot.keyClick(jobs, Qt.Key.Key_Return)
    assert tabs.currentIndex() == 1
    tabs.setCurrentIndex(0)
    item = jobs.item(jobs.currentRow(), 0)
    assert item is not None
    where = jobs.visualItemRect(item).center()
    qtbot.mouseClick(jobs.viewport(), Qt.MouseButton.LeftButton, pos=where)
    qtbot.mouseDClick(jobs.viewport(), Qt.MouseButton.LeftButton, pos=where)
    assert tabs.currentIndex() == 1
    assert "Double-click" in jobs.toolTip()


def test_f5_refreshes_the_load_page(
    qtbot: QtBot,
    bench: Bench,  # noqa: F811 - the fixture imported above
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = _jobs(qtbot, bench)
    refreshed: list[bool] = []
    monkeypatch.setattr(page, "refresh", lambda: refreshed.append(True))
    _active(qtbot, page)
    _press(qtbot, page, "F5")
    assert refreshed == [True]


def test_no_key_sends_rows_or_approves(window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    """Sending and approving stay a deliberate click and a typed phrase (§11.4)."""
    guarded = ("qlRun", "qlNext", "stepContinue", "advDraft", "jobRetry", "jobCancel")
    for name in guarded:
        for button in window.findChildren(QAbstractButton, name):
            assert _keys(button) == [], name
