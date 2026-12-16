"""INT-090: the easier step editor on the Prepare page (PREP-01 to PREP-06, GUI-01, GUI-05):
a column list kept in click order, error choices as radio buttons with notes, fields that
appear when they apply, a preview before Apply, Delete only for a saved step, a searchable
Add step menu and steps offered on a preview column's right-click."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QToolButton,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_widgets import ChoiceButtons, ColumnList
from tests.gui.test_prepare_page import find, opened, page

__all__ = ["opened", "page"]


def test_columns_are_picked_from_a_list_in_click_order(page: PreparePage) -> None:
    page.add_step("reorder")
    listing = find(page, ColumnList, "field_columns")
    assert [listing.item(i).text() for i in range(listing.count())] == [
        "Legacy_Id",
        "Name",
        "BillingState",
    ]
    listing.item(2).setCheckState(listing.item(2).checkState().Checked)
    listing.item(0).setCheckState(listing.item(0).checkState().Checked)
    assert listing.picked() == ["BillingState", "Legacy_Id"]
    assert find(page, QLabel, "picked_columns").text() == "Picked: BillingState, Legacy_Id"
    find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    assert steps.item(0).text() == "1 Reorder columns: BillingState, Legacy_Id"


def test_a_one_column_field_is_a_fixed_picker(page: PreparePage) -> None:
    page.add_step("split")
    combo = find(page, QComboBox, "field_column")
    assert not combo.isEditable()
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Legacy_Id",
        "Name",
        "BillingState",
    ]
    assert combo.currentIndex() == -1


def test_the_error_choice_is_radio_buttons_with_notes(page: PreparePage) -> None:
    page.add_step("parse_decimal")
    choice = find(page, ChoiceButtons, "field_on_error")
    labels = [b.text() for b in choice.findChildren(QRadioButton)]
    assert labels == ["Stop and show me", "Set those rows aside", "Drop those rows"]
    assert find(page, QLabel, "note_quarantine").text().startswith("Those rows go to")
    assert choice.value() == "block"


def test_a_field_appears_when_it_applies(page: PreparePage) -> None:
    page.add_step("cast")
    assert page.findChild(QLineEdit, "field_scale") is None
    to = find(page, QComboBox, "field_to")
    assert to.currentText() == "Text"
    to.setCurrentIndex(to.findData("decimal"))
    page.flush_draft()
    assert page.findChild(QLineEdit, "field_scale") is not None


def test_the_step_is_previewed_before_apply(qtbot: QtBot, page: PreparePage) -> None:
    page.add_step("change_case")
    assert find(page, QLabel, "previewError").text() == (
        "Finish the step's settings to see the preview."
    )
    find(page, ColumnList, "field_columns").set_picked(["BillingState"])
    qtbot.waitUntil(lambda: find(page, QLabel, "changedLabel").text() == "4 rows changed")
    assert find(page, QLabel, "previewTitle").text() == "Preview of step 1, not applied yet"
    assert not find(page, QLabel, "previewError").isVisible()
    assert find(page, QListWidget, "stepsList").count() == 0


def test_delete_shows_only_for_a_saved_step(page: PreparePage) -> None:
    page.add_step("trim")
    delete = find(page, QPushButton, "deleteButton")
    apply = find(page, QPushButton, "applyButton")
    assert not delete.isVisible()
    assert apply.text() == "Add step"
    find(page, ColumnList, "field_columns").set_picked(["Name"])
    apply.click()
    assert delete.isVisible()
    assert apply.text() == "Apply"


def test_the_add_step_menu_has_descriptions_and_search(page: PreparePage) -> None:
    menu = find(page, QToolButton, "addStepButton").menu()
    assert menu is not None
    trim = next(a for a in menu.actions() if a.objectName() == "addStep_trim")
    assert trim.text() == "Trim spaces\tRemove spaces at the start and end"
    find(page, QLineEdit, "addStepSearch").setText("spaces")
    shown = {a.objectName() for a in menu.actions() if a.isVisible() and a.objectName()}
    assert {"addStep_trim", "addStep_collapse_whitespace"} <= shown
    assert "addStep_rename" not in shown
    sections = [a.text() for a in menu.actions() if a.isSeparator() and a.isVisible()]
    assert sections == ["Text"]
    trim.trigger()
    assert find(page, QLabel, "editorTitle").text() == "Add step: trim spaces"


def test_a_preview_column_offers_steps_for_it(page: PreparePage) -> None:
    menu = page.column_menu("Name")
    names = [a.objectName() for a in menu.actions()]
    assert names[:2] == ["columnStep_trim", "columnStep_change_case"]
    next(a for a in menu.actions() if a.objectName() == "columnStep_trim").trigger()
    assert find(page, ColumnList, "field_columns").picked() == ["Name"]


def test_replay_asks_before_dropping_rows(page: PreparePage) -> None:
    page.add_step("cast")
    find(page, ColumnList, "field_columns").set_picked(["Name"])
    to = find(page, QComboBox, "field_to")
    to.setCurrentIndex(to.findData("integer"))
    find(page, QRadioButton, "choice_skip").setChecked(True)
    find(page, QPushButton, "applyButton").click()
    asked: list[bool] = []
    page.confirm_drop = lambda: asked.append(True) or False
    find(page, QPushButton, "replayButton").click()
    assert asked == [True]
    assert find(page, QLabel, "messageLabel").text() == ""
    page.confirm_drop = lambda: True
    find(page, QPushButton, "replayButton").click()
    assert find(page, QLabel, "messageLabel").text().startswith("Replayed every step")
