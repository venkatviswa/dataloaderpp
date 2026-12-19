"""INT-116: Quick Load's mapping table gets a Match parent by box on lookup rows.

Every name and value is made up.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QPushButton, QTableWidget, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.mapping import Lookup
from dataloaderpp.ui.quick_load_page import QuickLoadPage
from tests.unit.test_ui_quick_load_view import Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def find[W: QWidget](root: QWidget, kind: type[W], name: str) -> W:
    found = root.findChild(kind, name)
    assert found is not None, name
    return found


def _at_mapping(qtbot: QtBot, setup: Setup) -> QuickLoadPage:
    page = QuickLoadPage(setup.presenter())
    qtbot.addWidget(page)
    page.pick_file = lambda: str(setup.clean)  # type: ignore[method-assign]
    page.resize(1440, 900)
    page.show()
    qtbot.waitExposed(page)
    find(page, QComboBox, "qlObject").setCurrentText("Account")
    for _ in range(2):
        find(page, QPushButton, "qlNext").click()
        qtbot.waitUntil(lambda: not page.busy, timeout=10000)
    return page


def test_a_lookup_row_gets_a_match_parent_by_box(qtbot: QtBot, setup: Setup) -> None:
    page = _at_mapping(qtbot, setup)
    table = find(page, QTableWidget, "qlMap")
    assert table.horizontalHeaderItem(2).text() == "Match parent by"
    rows = [table.item(r, 0).text() for r in range(table.rowCount())]
    notes = rows.index("Notes")
    find(page, QComboBox, f"qlField_{notes}").setCurrentText("ParentId")
    box = find(page, QComboBox, f"qlParent_{notes}")
    assert [box.itemText(i) for i in range(box.count())] == [
        "Record ID",
        "Account: Legacy Key · Advisor suggests",
        "Account: Name",
    ]
    assert box.currentText() == "Record ID"
    assert table.item(rows.index("Name"), 2).text() == "\u2013"
    box.setCurrentIndex(box.findData("Account.Legacy_Key__c"))
    mapping = page.presenter._s.mapping
    assert mapping is not None
    entry = next(e for e in mapping.fields if e.source == "Notes")
    assert entry.lookup == Lookup(object="Account", field="Legacy_Key__c")
    again = find(page, QComboBox, f"qlParent_{notes}")
    assert again.currentText() == "Account: Legacy Key · Advisor suggests"
