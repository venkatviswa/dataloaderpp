"""INT-062: the Map page's Connect view: drag a column onto a field to draw a link, search
both sides, one column to several fields, pick an arrow and remove it (Venkat, Dec 15)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import QApplication, QListWidget, QStackedWidget, QTabBar
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_canvas import DETAIL_ROLE, REQUIRED_ROLE, Link, _cubic
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, MapStatus, TargetSession
from dataloaderpp.ui.skins import SKINS, SkinId, chip_colors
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
    made._external.setCurrentText("Legacy_Key__c")
    made._external.activated.emit(0)
    made.show()
    qtbot.waitExposed(made)
    return made


def _center(view: QListWidget, name: str) -> QPoint:
    """The row's middle, scrolled into view first, as a person would scroll to it (on the
    Mac runner a smaller screen and taller rows put some fields below the fold)."""
    page_canvas = view.parentWidget()
    assert page_canvas is not None
    for row in range(view.count()):
        item = view.item(row)
        if item.text() == name:
            view.scrollToItem(item)
            QApplication.processEvents()
            return view.visualItemRect(item).center()
    raise AssertionError(name)


def _mouse(kind: QEvent.Type, view: QListWidget, local: QPoint, held: bool = True) -> None:
    port = view.viewport()
    event = QMouseEvent(
        kind,
        QPointF(local),
        QPointF(port.mapToGlobal(local)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(port, event)


def _drag(page: MappingPage, source: str, target: str) -> None:
    canvas = page.canvas
    start = _center(canvas.sources, source)
    _mouse(QEvent.Type.MouseButtonPress, canvas.sources, start)
    _mouse(QEvent.Type.MouseMove, canvas.sources, start + QPoint(30, 0))
    end_global = canvas.fields.viewport().mapToGlobal(_center(canvas.fields, target))
    end_local = canvas.sources.viewport().mapFromGlobal(end_global)
    _mouse(QEvent.Type.MouseMove, canvas.sources, end_local)
    assert canvas.lane.drag_from == source
    _mouse(QEvent.Type.MouseButtonRelease, canvas.sources, end_local, held=False)


def test_connect_is_the_first_view_and_grid_the_second(page: MappingPage) -> None:
    tabs = page.findChild(QTabBar, "mapViewTabs")
    stack = page.findChild(QStackedWidget, "mapViews")
    assert tabs is not None
    assert stack is not None
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Connect", "Grid"]
    assert stack.currentWidget() is page.canvas
    tabs.setCurrentIndex(1)
    assert stack.currentWidget() is page._grid


def test_both_sides_list_what_can_be_linked(page: MappingPage) -> None:
    canvas = page.canvas
    columns = [canvas.sources.item(i).text() for i in range(canvas.sources.count())]
    assert columns == [r.source for r in page.presenter.rows]
    fields = {
        canvas.fields.item(i).text(): canvas.fields.item(i) for i in range(canvas.fields.count())
    }
    assert "Not mapped" not in fields
    assert fields["Name"].data(REQUIRED_ROLE) is True
    assert fields["ParentId"].data(DETAIL_ROLE).endswith("reference")


def test_dragging_a_column_onto_a_field_draws_a_link(page: MappingPage) -> None:
    words: list[str] = []
    page.message.connect(words.append)
    _drag(page, "Company", "Name")
    assert page.presenter.links() == (("Company", "Name"),)
    assert words[-1] == "Company fills Name."
    assert page.canvas.links == (Link("Company", "Name", "success"),)
    assert page.canvas.lane.drag_from is None
    assert page._route.text() == "Company → Name"


def test_a_column_can_be_dragged_to_a_second_field(page: MappingPage) -> None:
    _drag(page, "Company", "Name")
    _drag(page, "Company", "Sub_Type__c")
    assert page.presenter.targets_of("Company") == ("Name", "Sub_Type__c")
    item = page.canvas.item(page.canvas.sources, "Company")
    assert item is not None
    assert item.data(DETAIL_ROLE) == "2 fields"
    grid = page._grid
    assert [grid.item(r, 0).text() for r in range(grid.rowCount())].count("Company") == 2


def test_a_drop_outside_the_fields_links_nothing(page: MappingPage) -> None:
    canvas = page.canvas
    start = _center(canvas.sources, "Company")
    _mouse(QEvent.Type.MouseButtonPress, canvas.sources, start)
    _mouse(QEvent.Type.MouseMove, canvas.sources, start + QPoint(40, 0))
    _mouse(QEvent.Type.MouseButtonRelease, canvas.sources, start + QPoint(40, 0), held=False)
    assert page.presenter.links() == ()
    assert canvas.lane.drag_from is None


def test_a_click_without_a_drag_only_picks_the_column(page: MappingPage) -> None:
    canvas = page.canvas
    start = _center(canvas.sources, "Fax")
    _mouse(QEvent.Type.MouseButtonPress, canvas.sources, start)
    _mouse(QEvent.Type.MouseButtonRelease, canvas.sources, start, held=False)
    assert page.presenter.links() == ()
    assert page._fact_title.text() == "Fax"


def test_searches_filter_each_side_and_say_how_many_links_hide(page: MappingPage) -> None:
    canvas = page.canvas
    _drag(page, "Company", "Name")
    canvas.field_search.setText("name")
    assert canvas.hidden_note.text() == ""
    canvas.field_search.setText("picklist")
    shown = [
        canvas.fields.item(i).text()
        for i in range(canvas.fields.count())
        if not canvas.fields.item(i).isHidden()
    ]
    assert "Sub_Type__c" in shown
    assert "Name" not in shown
    assert canvas.hidden_note.text() == "1 link hidden by the search"
    canvas.source_search.setText("comp")
    assert [
        canvas.sources.item(i).text()
        for i in range(canvas.sources.count())
        if not canvas.sources.item(i).isHidden()
    ] == ["Company"]
    page.refresh()
    assert canvas.field_search.text() == "picklist"
    canvas.field_search.clear()
    assert canvas.hidden_note.text() == ""


def test_clicking_an_arrow_picks_it_and_delete_removes_it(qtbot: QtBot, page: MappingPage) -> None:
    _drag(page, "Company", "Name")
    _drag(page, "Company", "ParentId")
    lane = page.canvas.lane
    ends = lane.ends(Link("Company", "ParentId", "info"))
    assert ends is not None
    middle = _cubic(ends[0], ends[1], 0.75)
    qtbot.mouseClick(lane, Qt.MouseButton.LeftButton, pos=middle.toPoint())
    assert page.canvas.picked_link == ("Company", "ParentId")
    assert page._route.text() == "Company → ParentId"
    assert page._kind_chip.text() == MapStatus.LOOKUP.value
    assert page.canvas.unlink_button.isEnabled()
    qtbot.keyClick(lane, Qt.Key.Key_Delete)
    assert page.presenter.targets_of("Company") == ("Name",)
    qtbot.mouseClick(lane, Qt.MouseButton.LeftButton, pos=QPoint(lane.width() // 2, 2))
    assert page.canvas.picked_link is None
    assert not page.canvas.unlink_button.isEnabled()


def test_remove_link_takes_the_picked_arrow_away(page: MappingPage) -> None:
    _drag(page, "Company", "Name")
    page.canvas.lane.picked.emit("Company", "Name")
    page.canvas.unlink_button.click()
    assert page.presenter.links() == ()
    assert page._kind_chip.text() == MapStatus.EXCLUDED.value


def test_the_keyboard_links_a_picked_column_and_field(page: MappingPage) -> None:
    canvas = page.canvas
    assert not canvas.link_button.isEnabled()
    canvas.item(canvas.sources, "Fax").setSelected(True)  # type: ignore[union-attr]
    canvas.item(canvas.fields, "Region_Code__c").setSelected(True)  # type: ignore[union-attr]
    assert canvas.link_button.isEnabled()
    canvas.link_button.click()
    assert page.presenter.links() == (("Fax", "Region_Code__c"),)
    canvas.item(canvas.sources, "Score").setSelected(True)  # type: ignore[union-attr]
    canvas.fields.itemDoubleClicked.emit(canvas.item(canvas.fields, "Rating_Score__c"))
    assert ("Score", "Rating_Score__c") in page.presenter.links()


def test_a_drop_on_a_taken_field_moves_it(page: MappingPage) -> None:
    words: list[str] = []
    page.message.connect(words.append)
    _drag(page, "Company", "Name")
    _drag(page, "Fax", "Name")
    assert page.presenter.links() == (("Fax", "Name"),)
    assert words[-1] == "Name now comes from Fax instead of Company."


def test_a_field_below_the_fold_can_take_a_drag(page: MappingPage) -> None:
    """INT-067: on a short window the field list scrolls; the drag still lands."""
    page.resize(1280, 360)
    QApplication.processEvents()
    fields = page.canvas.fields
    last = fields.item(fields.count() - 1)
    assert not fields.viewport().rect().contains(fields.visualItemRect(last).center())
    name = last.text()
    _drag(page, "Company", name)
    assert name in page.presenter.targets_of("Company")


def test_picking_a_second_grid_row_shows_that_link(page: MappingPage) -> None:
    _drag(page, "Company", "Name")
    _drag(page, "Company", "Sub_Type__c")
    index = page.presenter.row_index("Company", "Sub_Type__c")
    assert index is not None
    page._grid.selectRow(index)
    assert page._route.text() == "Company → Sub_Type__c"
    assert page.canvas.picked_link == ("Company", "Sub_Type__c")
    page._target.setCurrentText("Region_Code__c")
    page._target.activated.emit(0)
    assert page.presenter.targets_of("Company") == ("Name", "Region_Code__c")
    assert page._route.text() == "Company → Region_Code__c"


def test_arrows_take_their_status_color_from_the_skin(page: MappingPage) -> None:
    lane = page.canvas.lane
    for skin_id in SkinId:
        skin = SKINS[skin_id]
        page.set_skin(skin)
        for tone in ("info", "success", "warning", "neutral"):
            assert lane._color(tone) == QColor(chip_colors(skin, tone)[0])
    page.set_skin(SKINS[SkinId.STANDARD])
