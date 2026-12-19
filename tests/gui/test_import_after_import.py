"""INT-112: the rail marks the step on screen, and Import stays reachable after an import.

Venkat's hand test, Dec 17: "So I imported a file it took me to profile. But in the left side
it is showin as 1. Also once I am in profile I am not able to go back to import. Is that
intended ? What if I want to swap out the file."
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QToolButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.data_page import DataPage
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.home_view import Step
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices

FIRST = "Name,City\nNorthwind Traders,Seattle\nContoso,Austin\n"
SECOND = "Name,City\nFabrikam,Denver\n"


@pytest.fixture
def shell(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    registry = fake_services.registry
    client = registry.create_client("Acme Synthetic")
    presenter = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
        tables=fake_services.mappings,
        imports=fake_services.imports,
    )
    presenter.select_client(client.id)
    yield presenter
    presenter.shutdown()


@pytest.fixture
def window(qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    s = fake_services
    win = MainWindow(
        shell,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def imported(
    qtbot: QtBot,
    window: MainWindow,
    shell: ShellPresenter,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> str:
    """ws3 with one table imported through the Import page, as in Venkat's test."""
    workspace = shell.create_workspace("ws3").workspace_id
    shell.open_workspace(workspace)
    window.refresh()
    window.go("data")
    first = tmp_path / "01_accounts.csv"
    first.write_text(FIRST, encoding="utf-8")
    monkeypatch.setattr(window, "ask_file", lambda: first)
    _click(qtbot, window, "importFileButton")
    return workspace


def _click(qtbot: QtBot, window: MainWindow, name: str) -> None:
    button = window.findChild(QPushButton, name)
    assert button is not None, name
    assert button.isVisible(), name
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    # INT-121: an import reads on the worker; other buttons return at once.
    wait_for_import(qtbot, window)


def _rail(window: MainWindow, key: str) -> QToolButton:
    button = window.findChild(QToolButton, f"nav_{key}")
    assert button is not None, key
    return button


def _page(window: MainWindow) -> DataPage:
    page = window.findChild(DataPage)
    assert page is not None
    return page


def _card(window: MainWindow) -> QFrame:
    card = window.findChild(QFrame, "currentFileCard")
    assert card is not None
    return card


def test_after_an_import_the_rail_marks_profile(window: MainWindow, imported: str) -> None:
    assert _page(window).showing_table is True
    assert _rail(window, "profile").isChecked() is True
    assert _rail(window, "data").isChecked() is False


def test_import_on_the_strip_shows_the_current_file_with_replace(
    window: MainWindow, imported: str
) -> None:
    window._step_chosen(Step.IMPORT)
    page = _page(window)
    assert page.showing_table is False
    assert _rail(window, "data").isChecked() is True
    assert _rail(window, "profile").isChecked() is False
    assert _card(window).isVisible() is True
    name = window.findChild(QLabel, "currentFileName")
    assert name is not None
    assert "2 rows" in name.text()
    note = window.findChild(QLabel, "currentFileNote")
    assert note is not None
    assert "recipe and mapping" in note.text()
    assert "old table" in note.text()
    replace = window.findChild(QPushButton, "replaceFileButton")
    assert replace is not None
    assert replace.text() == "Replace this file…"
    assert replace.property("primary") is True
    add = window.findChild(QPushButton, "addTableButton")
    assert add is not None
    assert add.text() == "Add another table…"
    grid = window.findChild(QWidget, "dataGrid")
    assert grid is None or grid.isVisible() is False


def test_the_rail_import_button_also_reaches_the_current_file(
    window: MainWindow, imported: str
) -> None:
    window.go("data")
    assert _card(window).isVisible() is True
    window.go("profile")
    assert _card(window).isVisible() is False
    assert _page(window).showing_table is True
    assert _rail(window, "profile").isChecked() is True


def test_replace_this_file_brings_the_new_file_in_and_moves_prepare_to_it(
    qtbot: QtBot,
    window: MainWindow,
    shell: ShellPresenter,
    fake_services: FakeServices,
    imported: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window.go("prepare")
    old = window.findChild(PreparePage)
    assert old is not None
    first_table = old.presenter.table_id
    second = tmp_path / "02_accounts_fixed.csv"
    second.write_text(SECOND, encoding="utf-8")
    window._step_chosen(Step.IMPORT)
    monkeypatch.setattr(window, "ask_file", lambda: second)
    _click(qtbot, window, "replaceFileButton")
    tables = fake_services.previews.tables(imported, active_client=shell.active_client)
    assert len(tables) == 2
    assert window.current_page() == "profile"
    assert _page(window).showing_table is True
    assert _page(window).presenter.table_id == tables[0].artifact_id
    message = window.statusBar().currentMessage()
    assert message.startswith("Replaced the file: 1 row is in ws3.")
    assert "check your recipe and mapping" in message
    window.go("prepare")
    assert old.presenter.table_id == tables[0].artifact_id
    assert old.presenter.table_id != first_table


def test_add_another_table_keeps_its_own_words(
    qtbot: QtBot,
    window: MainWindow,
    imported: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title_button = window.findChild(QPushButton, "importFileButton")
    assert title_button is not None
    assert title_button.text() == "Add another table"
    assert "second table" in title_button.toolTip()
    second = tmp_path / "02_contacts.csv"
    second.write_text(SECOND, encoding="utf-8")
    window._step_chosen(Step.IMPORT)
    monkeypatch.setattr(window, "ask_file", lambda: second)
    _click(qtbot, window, "addTableButton")
    assert window.statusBar().currentMessage() == "Imported 1 row into ws3."
    assert window.current_page() == "profile"
