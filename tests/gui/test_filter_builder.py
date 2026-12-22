"""INT-091: the filter builder on the Prepare page (PREP-03, GUI-01, GUI-05). Each condition
is a card with a column, a test in words and a value that shows only when the test takes
one; Keep or Remove is a choice; each card counts the sample rows it matches and a line
under them says what the filter does to the sample."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_widgets import ChoiceButtons, ConditionCards
from tests.gui.test_prepare_page import find, opened, page

__all__ = ["opened", "page"]


def _card(page: PreparePage, number: int) -> ConditionCards:
    cards = find(page, ConditionCards, "field_conditions")
    assert cards.findChild(QComboBox, f"conditionColumn_{number}") is not None
    return cards


def _fill(page: PreparePage, number: int, column: str, test: str, value: str = "") -> None:
    cards = _card(page, number)
    columns = find(cards, QComboBox, f"conditionColumn_{number}")
    columns.setCurrentIndex(columns.findText(column))
    tests = find(cards, QComboBox, f"conditionTest_{number}")
    tests.setCurrentIndex(tests.findData(test))
    if value:
        find(cards, QLineEdit, f"conditionValue_{number}").setText(value)


def test_a_condition_is_a_card_with_the_tests_in_words(page: PreparePage) -> None:
    page.add_step("filter_rows")
    cards = _card(page, 1)
    tests = find(cards, QComboBox, "conditionTest_1")
    words = [tests.itemText(i) for i in range(tests.count())]
    assert words[:3] == ["is", "is not", "contains"]
    assert "is blank" in words
    assert "is empty (null only)" not in words
    columns = find(cards, QComboBox, "conditionColumn_1")
    assert [columns.itemText(i) for i in range(columns.count())] == [
        "Legacy_Id",
        "Name",
        "BillingState",
    ]


def test_the_value_shows_only_when_the_test_takes_one(page: PreparePage) -> None:
    page.add_step("filter_rows")
    _fill(page, 1, "Name", "is_blank")
    value = find(page, QLineEdit, "conditionValue_1")
    assert value.isHidden()
    _fill(page, 1, "Name", "is_one_of")
    assert not value.isHidden()
    assert value.placeholderText() == "Values separated by commas"


def test_each_card_counts_its_rows_and_the_total_shows(qtbot: QtBot, page: PreparePage) -> None:
    page.add_step("filter_rows")
    _fill(page, 1, "BillingState", "equals", "va")
    find(page, QPushButton, "addConditionButton").click()
    _fill(page, 2, "Name", "starts_with", "B")
    page.flush_draft()
    qtbot.waitUntil(lambda: find(page, QLabel, "conditionCount_2").text() != "")
    assert find(page, QLabel, "conditionCount_1").text() == "2 of 5 sample rows"
    assert find(page, QLabel, "conditionCount_2").text() == "1 of 5 sample rows"
    assert find(page, QLabel, "filterTotal").text() == "Keeps 0 of 5 sample rows"
    join = find(page, QComboBox, "field_join")
    join.setCurrentIndex(join.findData("any"))
    page.flush_draft()
    qtbot.waitUntil(lambda: find(page, QLabel, "filterTotal").text() == "Keeps 3 of 5 sample rows")


def test_keep_or_remove_is_a_choice(qtbot: QtBot, page: PreparePage) -> None:
    page.add_step("filter_rows")
    choice = find(page, ChoiceButtons, "field_keep")
    assert [b.text() for b in choice.findChildren(QRadioButton)] == ["Keep", "Remove"]
    _fill(page, 1, "BillingState", "equals", "va")
    choice.choose("False")
    page.flush_draft()
    qtbot.waitUntil(
        lambda: find(page, QLabel, "filterTotal").text() == "Removes 2 of 5 sample rows"
    )
    find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    assert steps.item(0).text() == "1 Filter rows: Drop rows by BillingState"


def test_ignore_case_and_removing_a_card(qtbot: QtBot, page: PreparePage) -> None:
    page.add_step("filter_rows")
    _fill(page, 1, "BillingState", "equals", "VA")
    find(page, QPushButton, "addConditionButton").click()
    cards = find(page, ConditionCards, "field_conditions")
    assert len(cards.conditions()) == 2
    find(cards, QPushButton, "removeCondition_2").click()
    assert len(cards.conditions()) == 1
    find(page, QCheckBox, "field_ignore_case").setChecked(True)
    page.flush_draft()
    qtbot.waitUntil(lambda: find(page, QLabel, "conditionCount_1").text() == "2 of 5 sample rows")


def test_filter_by_this_column_fills_the_first_card(page: PreparePage) -> None:
    menu = page.column_menu("Name")
    action = next(a for a in menu.actions() if a.objectName() == "columnStep_filter_rows")
    action.trigger()
    assert find(page, QComboBox, "conditionColumn_1").currentText() == "Name"
    assert find(page, QComboBox, "conditionTest_1").currentData() == "equals"


def test_two_cards_fit_the_editor_panel(page: PreparePage) -> None:
    page.add_step("filter_rows")
    find(page, QPushButton, "addConditionButton").click()
    cards = find(page, ConditionCards, "field_conditions")
    assert cards.minimumSizeHint().width() <= 300
    assert not find(page, QPushButton, "removeCondition_2").isHidden()


def test_a_condition_on_a_column_gone_at_its_step_survives_an_edit(page: PreparePage) -> None:
    """Review fix: a filter moved below a step that drops its column still opens with that
    condition, so Apply doesn't silently lose it."""
    p = page.presenter
    p.add_step("filter_rows")
    p.set_field("conditions", [("Name", "starts_with", "B"), ("BillingState", "equals", "va")])
    assert p.apply() is None, p.message()
    p.add_step("exclude", "Name")
    assert p.apply() is None, p.message()
    p.move_step(1, 0)
    page.refresh()
    page._step_chosen(1)
    cards = find(page, ConditionCards, "field_conditions")
    assert [c for c, _t, _v in cards.conditions()] == ["Name", "BillingState"]
    find(cards, QLineEdit, "conditionValue_2").setText("md")
    page._apply_clicked()
    kept = p.recipe().steps[1].model_dump()["conditions"]
    assert [c["column"] for c in kept] == ["Name", "BillingState"]
