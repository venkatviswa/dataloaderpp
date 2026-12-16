"""INT-059: the Prepare page in the Dec 15 concept's layout, driven through real widgets
over the real services and a synthetic import. The INT-018 wiring tests stay as they are
in tests/gui/test_prepare_page.py; these check the new look."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QLabel,
    QListWidget,
    QPushButton,
    QTableView,
    QTableWidget,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui import components
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.prepare_widgets import ColumnList, StepCardDelegate
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId, changed_cell_color, warning_card_color
from tests.gui.harness.services import FakeServices
from tests.gui.test_prepare_page import find, opened, page

__all__ = ["opened", "page"]


def _apply(page: PreparePage, op: str, field: str, value: str) -> None:
    page.add_step(op)
    find(page, ColumnList, f"field_{field}").set_picked([value])
    find(page, QPushButton, "applyButton").click()


def _map_state(page: PreparePage) -> None:
    page.add_step("map_values")
    find(page, ColumnList, "field_columns").set_picked(["BillingState"])
    find(page, QPushButton, "addMappingButton").click()
    table = find(page, QTableWidget, "field_mapping")
    table.item(0, 0).setText("va")
    table.item(0, 1).setText("VA")
    find(page, QPushButton, "applyButton").click()


def _color(value: object) -> str:
    if isinstance(value, QBrush):
        return value.color().name()
    assert isinstance(value, QColor), value
    return value.name()


def test_the_title_row_holds_the_pickers_and_the_page_actions(page: PreparePage) -> None:
    row = find(page, QWidget, "prepareTitleRow")
    mark = find(page, QLabel, "prepareMark")
    assert mark.property("pageMark") is True
    assert mark.property(components.ICON_PROPERTY) == "wand-sparkles"
    title = find(page, QLabel, "prepareTitle")
    assert title.text() == "Prepare"
    assert title.property("role") == "pageTitle"
    for kind, name in (
        (QComboBox, "tableCombo"),
        (QComboBox, "recipeCombo"),
        (QPushButton, "undoButton"),
        (QPushButton, "redoButton"),
        (QPushButton, "importButton"),
        (QPushButton, "exportButton"),
        (QPushButton, "saveButton"),
    ):
        assert row.isAncestorOf(find(page, kind, name)), name
    save = find(page, QPushButton, "saveButton")
    assert save.property("primary") is True
    assert save.property(components.ICON_PROPERTY) == "save"
    primaries = [b for b in row.findChildren(QPushButton) if b.property("primary")]
    assert primaries == [save]


def test_the_panes_are_plain_columns(page: PreparePage) -> None:
    steps = find(page, QFrame, "stepsPanel")
    editor = find(page, QFrame, "editorPanel")
    assert steps.property("pane") == "left"
    assert editor.property("pane") == "right"
    assert not steps.property("panel")
    assert not editor.property("panel")


def test_steps_are_cards_and_the_status_mark_switches_a_step(
    qtbot: QtBot, page: PreparePage
) -> None:
    _apply(page, "trim", "columns", "Name")
    _apply(page, "exclude", "columns", "Legacy_Id")
    steps = find(page, QListWidget, "stepsList")
    delegate = steps.itemDelegate()
    assert isinstance(delegate, StepCardDelegate)
    first = steps.visualItemRect(steps.item(0))
    assert first.height() >= 44
    mark = StepCardDelegate.status_rect(first)
    assert first.contains(mark)
    qtbot.mouseClick(steps.viewport(), Qt.MouseButton.LeftButton, pos=mark.center())
    assert steps.item(0).checkState() == Qt.CheckState.Unchecked
    assert steps.item(0).text() == "1 Trim spaces: Name (off)"
    qtbot.mouseClick(steps.viewport(), Qt.MouseButton.LeftButton, pos=mark.center())
    assert steps.item(0).checkState() == Qt.CheckState.Checked
    second = steps.visualItemRect(steps.item(1)).center()
    qtbot.mouseClick(steps.viewport(), Qt.MouseButton.LeftButton, pos=second)
    assert steps.currentRow() == 1
    assert steps.item(1).checkState() == Qt.CheckState.Checked


def test_space_still_switches_the_current_step(qtbot: QtBot, page: PreparePage) -> None:
    _apply(page, "trim", "columns", "Name")
    _apply(page, "exclude", "columns", "Legacy_Id")
    steps = find(page, QListWidget, "stepsList")
    steps.setFocus()
    steps.setCurrentRow(0)
    qtbot.keyClick(steps, Qt.Key.Key_Space)
    assert steps.item(0).checkState() == Qt.CheckState.Unchecked


def test_a_step_waiting_for_a_survivor_is_taller_and_says_why(page: PreparePage) -> None:
    _apply(page, "trim", "columns", "Name")
    _apply(page, "deduplicate_exact", "keys", "Legacy_Id")
    steps = find(page, QListWidget, "stepsList")
    plain = steps.visualItemRect(steps.item(0)).height()
    waiting = steps.visualItemRect(steps.item(1)).height()
    assert waiting > plain
    assert "group needs a survivor" in steps.item(1).text()
    assert steps.item(1).toolTip()


def test_changed_and_flagged_cells_are_tinted(page: PreparePage) -> None:
    _map_state(page)
    model = find(page, QTableView, "previewTable").model()
    standard = SKINS[SkinId.STANDARD]
    changed = model.data(model.index(0, 2), Qt.ItemDataRole.BackgroundRole)
    assert _color(changed) == changed_cell_color(standard)
    assert model.data(model.index(0, 1), Qt.ItemDataRole.BackgroundRole) is None
    flagged_row = next(
        r for r in range(model.rowCount()) if model.data(model.index(r, 1)) == "Virginia"
    )
    flagged = model.data(model.index(flagged_row, 2), Qt.ItemDataRole.BackgroundRole)
    assert _color(flagged) == warning_card_color(standard)
    assert model.data(model.index(0, 2)).startswith("▲")
    assert model.data(QModelIndex(), Qt.ItemDataRole.BackgroundRole) is None


def test_editor_labels_sit_above_their_fields(page: PreparePage) -> None:
    page.add_step("trim")
    form = find(page, QWidget, "editorForm").layout()
    assert isinstance(form, QFormLayout)
    assert form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapAllRows


def test_a_map_row_is_removed_with_its_trash_button(page: PreparePage) -> None:
    page.add_step("map_values")
    find(page, ColumnList, "field_columns").set_picked(["BillingState"])
    table = find(page, QTableWidget, "field_mapping")
    add = find(page, QPushButton, "addMappingButton")
    add.click()
    add.click()
    table.item(0, 0).setText("nope")
    table.item(0, 1).setText("NOPE")
    table.item(1, 0).setText("va")
    table.item(1, 1).setText("VA")
    trash = [b for b in table.findChildren(QPushButton) if b.objectName() == "removeRowButton"]
    assert len(trash) == 2
    assert all(b.accessibleName() == "Remove this row" for b in trash)
    trash[0].click()
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "va"
    find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    assert steps.item(0).text() == "1 Map values: BillingState · 1 value"


def test_the_duplicate_groups_card_has_its_warning_icon(page: PreparePage) -> None:
    _apply(page, "deduplicate_exact", "keys", "Legacy_Id")
    card = find(page, QFrame, "groupsPanel")
    assert card.isVisible()
    icon = find(page, QLabel, "groupsIcon")
    assert icon.property(components.ICON_PROPERTY) == "triangle-alert"
    assert icon.isVisible()


def test_delete_step_is_a_quiet_action(page: PreparePage) -> None:
    _apply(page, "trim", "columns", "Name")
    delete = find(page, QPushButton, "deleteButton")
    assert delete.property("flat") is True
    assert delete.property(components.ICON_PROPERTY) == "trash-2"
    assert find(page, QPushButton, "applyButton").property("primary") is True


def test_the_move_buttons_are_icons_beside_the_heading(page: PreparePage) -> None:
    up = find(page, QPushButton, "moveUpButton")
    down = find(page, QPushButton, "moveDownButton")
    assert up.property("iconOnly") is True
    assert down.property("iconOnly") is True
    assert (up.accessibleName(), down.accessibleName()) == ("Move up", "Move down")
    add = find(page, QToolButton, "addStepButton")
    assert add.text() == "+ Add step ▾"


def test_set_skin_recolors_the_tints(page: PreparePage) -> None:
    _map_state(page)
    dark = SKINS[SkinId.DARK]
    page.set_skin(dark)
    model = find(page, QTableView, "previewTable").model()
    value = model.data(model.index(0, 2), Qt.ItemDataRole.BackgroundRole)
    assert _color(value) == changed_cell_color(dark)
    delegate = find(page, QListWidget, "stepsList").itemDelegate()
    assert isinstance(delegate, StepCardDelegate)
    assert delegate.skin.id is SkinId.DARK


def test_the_window_passes_its_skin_to_prepare(
    qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str]
) -> None:
    workspace_id, client_id = opened
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    try:
        shell.select_client(client_id)
        shell.open_workspace(workspace_id)
        shell.set_theme(Theme.DARK)
        window = MainWindow(
            shell,
            data=DataPresenter(fake_services.previews, fake_services.profiles),
            prepare=PreparePresenter(fake_services.previews, fake_services.recipes),
        )
        qtbot.addWidget(window)
        window.show()
        window.findChild(QToolButton, "nav_prepare").click()
        qtbot.waitUntil(lambda: window.current_page() == "prepare")
        page_widget = window.findChild(PreparePage, "preparePage")
        assert page_widget is not None
        delegate = page_widget.findChild(QListWidget, "stepsList").itemDelegate()
        assert isinstance(delegate, StepCardDelegate)
        assert delegate.skin.id is SkinId.DARK
        shell.set_theme(Theme.STANDARD)
        window.apply_skin()
        assert delegate.skin.id is SkinId.STANDARD
    finally:
        shell.shutdown()
