"""INT-054: the shared parts every screen reuses: buttons, cards, the empty-state overlay
and the row delegate that clamps long cells."""

from __future__ import annotations

from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QListWidget, QTableView, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import components

LONG = "A long description for account 7 that keeps going well past the column width"


def test_button_kinds(qtbot: QtBot) -> None:
    del qtbot
    plain = components.button("Open workspace…", "open", icon="folder-open")
    primary = components.button("Save recipe", "save", primary=True)
    flat = components.button("Expand all", "expand", flat=True)
    assert plain.objectName() == "open"
    assert not plain.icon().isNull()
    assert primary.property("primary") is True
    assert flat.property("flat") is True
    assert plain.text() == "Open workspace…"


def test_icon_only_button_keeps_a_name(qtbot: QtBot) -> None:
    del qtbot
    hide = components.icon_button("panel-left-close", "hide", "Hide Environment Manager")
    assert hide.text() == ""
    assert hide.accessibleName() == "Hide Environment Manager"
    assert hide.toolTip() == "Hide Environment Manager"


def test_card_is_a_panel(qtbot: QtBot) -> None:
    del qtbot
    card = components.card("recentCard", "Recent workspaces")
    assert card.property("panel") is True
    assert card.accessibleName() == "Recent workspaces"


def test_empty_state_shows_only_while_the_view_is_empty(qtbot: QtBot) -> None:
    view = QListWidget()
    qtbot.addWidget(view)
    view.resize(300, 200)
    view.show()
    qtbot.waitExposed(view)
    empty = components.attach_empty_state(view, "Nothing unassigned", "Imports land here.")
    assert empty.isVisible()
    assert empty.title() == "Nothing unassigned"
    view.addItem("Q4 migration")
    assert not empty.isVisible()
    view.clear()
    assert empty.isVisible()
    assert empty.geometry() == view.viewport().rect()


def test_empty_state_follows_a_model_set_later(qtbot: QtBot) -> None:
    view = QTableView()
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    empty = components.attach_empty_state(view, "No preview yet", "Pick a step.")
    assert empty.isVisible()
    model = QStandardItemModel(0, 1)
    view.setModel(model)
    assert empty.isVisible()
    model.appendRow(QStandardItem("x"))
    assert not empty.isVisible()


def _table(qtbot: QtBot, text: str) -> QTableView:
    model = QStandardItemModel(1, 1)
    model.setItem(0, 0, QStandardItem(text))
    view = QTableView()
    qtbot.addWidget(view)
    view.setModel(model)
    components.style_table(view)
    view.setColumnWidth(0, 120)
    view.resize(300, 200)
    view.show()
    qtbot.waitExposed(view)
    return view


def test_style_table_clamps_rows_and_drops_the_grid(qtbot: QtBot) -> None:
    view = _table(qtbot, "short")
    assert not view.showGrid()
    assert isinstance(view.itemDelegate(), components.RowDelegate)
    assert view.verticalHeader().defaultSectionSize() == components.ROW_HEIGHT
    assert not view.wordWrap()


def test_a_clamped_cell_gives_its_full_text_as_tooltip(qtbot: QtBot) -> None:
    view = _table(qtbot, LONG)
    delegate = view.itemDelegate()
    assert isinstance(delegate, components.RowDelegate)
    index = view.model().index(0, 0)
    assert delegate.tooltip(view, index) == LONG
    short = _table(qtbot, "NW-7")
    short_delegate = short.itemDelegate()
    assert isinstance(short_delegate, components.RowDelegate)
    assert short_delegate.tooltip(short, short.model().index(0, 0)) is None


def test_named_sets_object_and_accessible_name(qtbot: QtBot) -> None:
    del qtbot
    widget = components.named(QWidget(), "thing", "The thing")
    assert widget.objectName() == "thing"
    assert widget.accessibleName() == "The thing"
