"""INT-103: the Import screen before a table is in (board 20, "Good with mockups").

Venkat's hand test, Dec 17 (02:01Z): "Looks blank", then "Can you clean this screen make it
look more aesthetic too." With no table the page drew the search box, Filter, Sort, Columns
and More greyed out with nothing behind them, and the step mark sat above the title.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import components
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices
from tests.gui.test_home import presenter, window  # noqa: F401 - Home with imports
from tests.gui.test_import_into_workspace import _tables, accounts, opened  # noqa: F401

#: Every table tool that showed greyed out with no table.
TABLE_TOOLS = (
    "searchBox",
    "addFilterButton",
    "sortButton",
    "columnsButton",
    "moreButton",
    "dataGrid",
    "prevButton",
    "nextButton",
    "openPrepareButton",
    "tableCombo",
)


def _find[W: QWidget](root: QWidget, kind: type[W], name: str) -> W:
    child = root.findChild(kind, name)
    assert child is not None, name
    return child


def _shown(root: QWidget, name: str) -> bool:
    child = root.findChild(QWidget, name)
    assert child is not None, name
    return child.isVisible()


def test_the_drop_area_says_how_to_import(window: MainWindow, opened: str) -> None:  # noqa: F811
    area = _find(window, QFrame, "importDropArea")
    assert area.isVisible()
    assert _find(area, QLabel, "dropTitle").text() == "Drop a file here to import it"
    choose = _find(area, QPushButton, "chooseFileButton")
    assert choose.text() == "Choose a file"
    assert choose.property("primary") is True
    assert components.key_text("Ctrl+I") in _find(area, QLabel, "dropShortcut").text()
    types = [
        label.text()
        for label in _find(area, QWidget, "dropFileTypes").findChildren(QLabel)
        if label.property("chip")
    ]
    assert types == ["CSV", "Excel .xlsx", "Parquet"]
    assert _find(window, QFrame, "afterImportStrip").isVisible()


def test_the_table_tools_wait_for_a_table(window: MainWindow, opened: str) -> None:  # noqa: F811
    shown = [name for name in TABLE_TOOLS if _shown(window, name)]
    assert shown == []
    assert _shown(window, "inspectorOverline") is False
    assert _find(window, QLabel, "tableMeta").text() == "No tables yet"


def test_choose_a_file_adds_a_table_and_the_tools_show(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    opened: str,  # noqa: F811
    accounts: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    qtbot.mouseClick(_find(window, QPushButton, "chooseFileButton"), Qt.MouseButton.LeftButton)
    wait_for_import(qtbot, window)
    assert _tables(fake_services, presenter, opened) == 1
    assert _shown(window, "importDropArea") is False
    assert _shown(window, "afterImportStrip") is False
    # Open in Prepare waits for the profile (INT-104).
    for name in ("searchBox", "addFilterButton", "dataGrid", "titleProfileButton"):
        assert _shown(window, name), name
    assert _find(window, QPushButton, "chooseFileButton").property("primary") is False


def test_a_drop_on_the_drop_area_reaches_the_window(window: MainWindow, opened: str) -> None:  # noqa: F811
    """The window imports a dropped file (INT-083, INT-093); the drop area must not take
    the drop for itself."""
    area = _find(window, QFrame, "importDropArea")
    assert area.acceptDrops() is False
    assert window.acceptDrops() is True


def test_the_step_mark_sits_beside_the_title(window: MainWindow, opened: str) -> None:  # noqa: F811
    mark = _find(window, QLabel, "tableIcon")
    title = _find(window, QLabel, "tableTitle")
    meta = _find(window, QLabel, "tableMeta")
    page = window.findChild(QWidget, "page_data")
    assert page is not None

    def top(w: QWidget) -> int:
        return w.mapTo(page, QPoint(0, 0)).y()

    block_middle = (top(title) + top(meta) + meta.height()) / 2
    mark_middle = top(mark) + mark.height() / 2
    assert abs(mark_middle - block_middle) <= 4
    assert mark.mapTo(page, QPoint(0, 0)).x() + mark.width() <= title.mapTo(page, QPoint(0, 0)).x()
