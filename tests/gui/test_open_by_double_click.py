"""INT-082: open a workspace on Home by double-clicking its row or pressing Enter.

Venkat, Dec 16: "Can we double click on a workspace to open it. It's easier option than going
all the way to right and clicking open. Clicking open can still be there but a back up."
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QPushButton, QTableWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import components
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.presenter import ShellPresenter, WorkspaceRow
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices


@pytest.fixture
def presenter(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    registry = fake_services.registry
    acme = registry.create_client("Acme Synthetic")
    shell = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(acme.id)
    yield shell
    shell.shutdown()


@pytest.fixture
def window(qtbot: QtBot, presenter: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    win = MainWindow(presenter, data=DataPresenter(fake_services.previews, fake_services.profiles))
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    return win


def _two_recent(window: MainWindow, presenter: ShellPresenter) -> tuple[WorkspaceRow, int]:
    """Open First, then Second, so both are recent and Second is open. Return First's row."""
    first = presenter.create_workspace("First")
    second = presenter.create_workspace("Second")
    presenter.open_workspace(first.workspace_id)
    presenter.open_workspace(second.workspace_id)
    window.refresh()
    table = _recent(window)
    rows = [table.item(r, 0).text() for r in range(table.rowCount())]
    return first, rows.index("First")


def _recent(window: MainWindow) -> QTableWidget:
    table = window.findChild(QTableWidget, "recentTable")
    assert table is not None
    return table


def _loose(window: MainWindow) -> QListWidget:
    loose = window.findChild(QListWidget, "unassignedList")
    assert loose is not None
    return loose


def _unassigned(window: MainWindow, presenter: ShellPresenter) -> WorkspaceRow:
    acme = presenter.active_client
    presenter.select_client(None)
    loose = presenter.create_workspace("Loose import")
    presenter.select_client(acme)
    window.refresh()
    return loose


def test_double_clicking_a_recent_row_opens_it(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    first, row = _two_recent(window, presenter)
    table = _recent(window)
    where = table.visualItemRect(table.item(row, 0)).center()
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=where)
    qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=where)
    assert presenter.open_workspace_id == first.workspace_id


def test_enter_on_a_recent_row_opens_it(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    first, row = _two_recent(window, presenter)
    table = _recent(window)
    table.setFocus()
    table.selectRow(row)
    qtbot.keyClick(table, Qt.Key.Key_Return)
    assert presenter.open_workspace_id == first.workspace_id


def test_double_clicking_an_unassigned_workspace_opens_it(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    loose_row = _unassigned(window, presenter)
    loose = _loose(window)
    item = loose.item(0)
    assert item is not None
    where = loose.visualItemRect(item).center()
    qtbot.mouseClick(loose.viewport(), Qt.MouseButton.LeftButton, pos=where)
    qtbot.mouseDClick(loose.viewport(), Qt.MouseButton.LeftButton, pos=where)
    assert presenter.open_workspace_id == loose_row.workspace_id


def test_enter_on_an_unassigned_workspace_opens_it(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    loose_row = _unassigned(window, presenter)
    loose = _loose(window)
    loose.setFocus()
    loose.setCurrentRow(0)
    qtbot.keyClick(loose, Qt.Key.Key_Enter)
    assert presenter.open_workspace_id == loose_row.workspace_id


def test_opening_says_which_workspace_opened(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    _first, row = _two_recent(window, presenter)
    table = _recent(window)
    table.setFocus()
    table.selectRow(row)
    qtbot.keyClick(table, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert window.statusBar().currentMessage() == "Opened First. Next step: Import."


def test_the_lists_say_how_to_open(window: MainWindow, presenter: ShellPresenter) -> None:
    _two_recent(window, presenter)
    _unassigned(window, presenter)
    hint = "Double-click a workspace or press Enter to open it at its next step."
    assert _recent(window).toolTip() == hint
    assert _loose(window).toolTip() == hint


def test_the_open_button_still_opens(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    first, row = _two_recent(window, presenter)
    _recent(window).selectRow(row)
    name = window.findChild(QLabel, "detailsName")
    assert name is not None
    assert name.text() == "First"
    button = window.findChild(QPushButton, "detailsOpenButton")
    assert button is not None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert presenter.open_workspace_id == first.workspace_id


class _CountsKeys(QListWidget):
    """A list that counts the Enter presses that reach its own key handling."""

    def __init__(self) -> None:
        super().__init__()
        self.enters = 0

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.enters += 1
        super().keyPressEvent(event)


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_opens_a_row_on_every_platform(qtbot: QtBot, key: Qt.Key) -> None:
    """A Mac's list views don't treat Enter as "open" (CI run 49800282813 on macOS), so the
    app handles Enter itself and Qt's own handling never sees it: once, on every platform."""
    view = _CountsKeys()
    qtbot.addWidget(view)
    view.addItems(["First", "Second"])
    components.open_on_enter(view)
    opened: list[str] = []
    view.itemActivated.connect(lambda item: opened.append(item.text()))
    view.show()
    qtbot.waitExposed(view)
    view.setCurrentRow(1)
    view.setFocus()
    qtbot.keyClick(view, key)
    assert opened == ["Second"]
    assert view.enters == 0
    view.setCurrentRow(-1)
    qtbot.keyClick(view, key)
    assert opened == ["Second"]
