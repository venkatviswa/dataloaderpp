"""INT-110: Prepare lists a table imported after Prepare was first shown.

Venkat's hand test, Dec 17: he imported 100 rows into the empty workspace ws3, then pressed
Open in Prepare on the profile. Prepare said "This workspace has no tables yet. Import a file
first." and its table picker was empty, because Prepare kept the table list it read while
ws3 was still empty.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices

CSV = "Name,City\nNorthwind Traders,Seattle\nContoso,Austin\n"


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
def accounts(tmp_path: Path) -> Path:
    path = tmp_path / "01_accounts_clean.csv"
    path.write_text(CSV, encoding="utf-8")
    return path


@pytest.fixture
def empty_ws3(window: MainWindow, shell: ShellPresenter) -> str:
    """ws3, empty and open, with Prepare already shown once (its list read while empty)."""
    workspace = shell.create_workspace("ws3").workspace_id
    shell.open_workspace(workspace)
    window.refresh()
    window.go("prepare")
    window.go("data")
    return workspace


def _page(window: MainWindow) -> PreparePage:
    page = window.findChild(PreparePage)
    assert page is not None
    return page


def _picker(window: MainWindow) -> QComboBox:
    picker = _page(window).findChild(QComboBox, "tableCombo")
    assert picker is not None
    return picker


def _import(
    qtbot: QtBot, window: MainWindow, accounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    button = window.findChild(QPushButton, "importFileButton")
    assert button is not None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    wait_for_import(qtbot, window)


def test_open_in_prepare_shows_the_table_just_imported(
    qtbot: QtBot,
    window: MainWindow,
    empty_ws3: str,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _import(qtbot, window, accounts, monkeypatch)
    button = window.findChild(QPushButton, "openPrepareButton")
    assert button is not None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert window.current_page() == "prepare"
    picker = _picker(window)
    assert picker.count() == 1
    assert picker.currentIndex() == 0
    assert "2 rows" in picker.currentText()
    empty = _page(window).findChild(QLabel, "emptyNote")
    assert empty is not None
    assert empty.isVisible() is False
    assert _page(window).presenter.columns() == ("Name", "City")


def test_going_to_prepare_on_the_strip_shows_the_table_just_imported(
    qtbot: QtBot,
    window: MainWindow,
    empty_ws3: str,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _import(qtbot, window, accounts, monkeypatch)
    window.go("prepare")
    assert _picker(window).count() == 1
    assert _page(window).presenter.empty_text() == ""


def test_a_second_import_keeps_the_table_prepare_has_open(
    qtbot: QtBot,
    window: MainWindow,
    empty_ws3: str,
    accounts: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _import(qtbot, window, accounts, monkeypatch)
    window.go("prepare")
    first = _page(window).presenter.table_id
    second = tmp_path / "02_contacts.csv"
    second.write_text("First,Last\nAda,Lovelace\n", encoding="utf-8")
    window.go("data")
    _import(qtbot, window, second, monkeypatch)
    window.go("prepare")
    assert _picker(window).count() == 2
    assert _page(window).presenter.table_id == first
