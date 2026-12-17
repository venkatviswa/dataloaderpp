"""INT-109: opening a workspace on Home takes the window to its next step.

Venkat, Dec 17: ws3 was already open, so double-clicking its row and pressing Open did
nothing on screen. "Yes it's misleading. Let's fix it in a way that's very friendly."
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QListWidget, QPushButton, QTableWidget
from pytestqt.qtbot import QtBot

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


def _recent(window: MainWindow) -> QTableWidget:
    table = window.findChild(QTableWidget, "recentTable")
    assert table is not None
    return table


def _details_button(window: MainWindow) -> QPushButton:
    button = window.findChild(QPushButton, "detailsOpenButton")
    assert button is not None
    return button


def _row_of(window: MainWindow, name: str) -> int:
    table = _recent(window)
    return next(r for r in range(table.rowCount()) if table.item(r, 0).text() == name)


def _ws3_open(window: MainWindow, presenter: ShellPresenter) -> WorkspaceRow:
    """ws2 and ws3 are recent and ws3, empty, is the open one, as in Venkat's screenshot."""
    presenter.open_workspace(presenter.create_workspace("ws2").workspace_id)
    ws3 = presenter.create_workspace("ws3")
    presenter.open_workspace(ws3.workspace_id)
    window.refresh()
    window.go("home")
    return ws3


def test_double_clicking_the_open_workspace_goes_to_its_next_step(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    ws3 = _ws3_open(window, presenter)
    table = _recent(window)
    where = table.visualItemRect(table.item(_row_of(window, "ws3"), 0)).center()
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=where)
    qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=where)
    QApplication.processEvents()
    assert window.current_page() == "data"
    assert presenter.open_workspace_id == ws3.workspace_id
    assert window.statusBar().currentMessage() == "ws3 is open. Next step: Import."


def test_enter_on_another_workspace_opens_it_at_its_next_step(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    _ws3_open(window, presenter)
    table = _recent(window)
    table.setFocus()
    table.selectRow(_row_of(window, "ws2"))
    qtbot.keyClick(table, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert presenter.open_workspace_name == "ws2"
    assert window.current_page() == "data"
    assert window.statusBar().currentMessage() == "Opened ws2. Next step: Import."


def test_the_open_workspaces_button_says_continue_and_goes_there(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    _ws3_open(window, presenter)
    _recent(window).selectRow(_row_of(window, "ws3"))
    button = _details_button(window)
    assert button.text() == "Continue: Import"
    assert button.toolTip() == "ws3 is open. Goes on to its next step, Import."
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert window.current_page() == "data"


def test_another_workspaces_button_says_open(window: MainWindow, presenter: ShellPresenter) -> None:
    _ws3_open(window, presenter)
    _recent(window).selectRow(_row_of(window, "ws2"))
    button = _details_button(window)
    assert button.text() == "Open"
    assert button.toolTip() == "Opens ws2 and goes to its next step, Import."


def test_a_new_workspace_lands_on_import(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "ask_name", lambda: "ws4")
    button = window.findChild(QPushButton, "newButton")
    assert button is not None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.current_page() == "data"
    assert window.statusBar().currentMessage() == "Opened ws4. Next step: Import."


def test_the_lists_say_opening_goes_to_the_next_step(window: MainWindow) -> None:
    hint = "Double-click a workspace or press Enter to open it at its next step."
    assert _recent(window).toolTip() == hint
    loose = window.findChild(QListWidget, "unassignedList")
    assert loose is not None
    assert loose.toolTip() == hint
