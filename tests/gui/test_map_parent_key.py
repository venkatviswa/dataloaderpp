"""INT-116, board 24: Map's Match parent by column and the inspector's parent picker.

Every name and value is made up: the workbench table holds keys like P-1 in Parent Key.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.mapping import Lookup
from dataloaderpp.ui.mapping_page import NO_PARENT, PARENT_COLUMN, TONE_ROLE, MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


@pytest.fixture
def page(qtbot: QtBot, bench: Workbench) -> MappingPage:
    session = TargetSession(schema=Schema())
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: session)
    made = MappingPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.choose_table(bench.table.id)
    made._object.setEditText("Account")
    made._object.activated.emit(0)
    presenter.set_target("Company", "Name")
    presenter.set_target("Parent Key", "ParentId")
    made.refresh()
    made.show()
    qtbot.waitExposed(made)
    return made


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _row(page: MappingPage, source: str) -> int:
    grid = page._grid
    return next(r for r in range(grid.rowCount()) if grid.item(r, 0).text() == source)


def test_the_grid_has_a_match_parent_by_column(page: MappingPage) -> None:
    grid = page._grid
    assert grid.horizontalHeaderItem(PARENT_COLUMN).text() == "Match parent by"
    assert grid.item(_row(page, "Company"), PARENT_COLUMN).text() == NO_PARENT
    pick = grid.item(_row(page, "Parent Key"), PARENT_COLUMN)
    assert pick.text() == "Pick how"
    assert pick.data(TONE_ROLE) == "warning"


def test_only_a_lookup_row_shows_the_picker(page: MappingPage) -> None:
    picker = find(page, QWidget, "mapParentPicker")
    page._grid.selectRow(_row(page, "Company"))
    assert not picker.isVisible()
    page._grid.selectRow(_row(page, "Parent Key"))
    assert picker.isVisible()
    assert not find(page, QComboBox, "mapParentObject").isVisible()
    keys = find(page, QComboBox, "mapParentKey")
    assert [keys.itemText(i) for i in range(keys.count())] == [
        "Record ID",
        "Legacy Key (Legacy_Key__c)",
        "Name (Name)",
    ]
    assert keys.currentIndex() == -1
    assert (
        "External ID and ID-lookup fields on Account" in find(page, QLabel, "mapParentHint").text()
    )


def test_picking_a_key_shows_the_bulk_header(page: MappingPage) -> None:
    row = _row(page, "Parent Key")
    page._grid.selectRow(row)
    keys = find(page, QComboBox, "mapParentKey")
    keys.setCurrentIndex(keys.findData("Legacy_Key__c"))
    keys.activated.emit(keys.currentIndex())
    assert page.presenter.rows[row].lookup == Lookup(object="Account", field="Legacy_Key__c")
    assert page._grid.item(row, PARENT_COLUMN).text() == "Legacy Key (Account)"
    page._grid.selectRow(row)
    assert find(page, QLabel, "mapSentHeader").text() == "Parent.Legacy_Key__c"
    keys.setCurrentIndex(keys.findData("Id"))
    keys.activated.emit(keys.currentIndex())
    assert page.presenter.rows[row].lookup is None
    assert page._grid.item(row, PARENT_COLUMN).text() == "Record ID"
    page._grid.selectRow(row)
    assert find(page, QLabel, "mapSentHeader").text() == "ParentId"
