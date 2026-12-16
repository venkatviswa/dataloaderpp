"""INT-092: Check emails on the Prepare page (SPEC §7.2, PREP-01). The step is in the Add
step menu's Values group and first on a mail column's right-click menu; how to tidy and
what to do with a bad address are radio buttons with a note each, and "clear the address"
saves as the step's own setting."""

from __future__ import annotations

from PySide6.QtWidgets import QListWidget, QPushButton, QRadioButton

from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_widgets import ChoiceButtons
from tests.gui.test_prepare_page import find, opened, page

__all__ = ["opened", "page"]


def test_the_bad_address_choice_is_three_radio_buttons(page: PreparePage) -> None:
    page.add_step("normalize_email", "Name")
    choice = find(page, ChoiceButtons, "field_on_error")
    assert [b.text() for b in choice.findChildren(QRadioButton)] == [
        "Stop and show me the rows",
        "Set those rows aside",
        "Clear the address, keep the row",
    ]
    tidy = find(page, ChoiceButtons, "field_lowercase")
    assert [b.text() for b in tidy.findChildren(QRadioButton)] == [
        "Lowercase the part after the @",
        "Lowercase the whole address",
    ]
    assert page.findChild(ChoiceButtons, "field_if_bad") is None


def test_clear_the_address_is_saved_and_shown_again(page: PreparePage) -> None:
    page.add_step("normalize_email", "Name")
    find(page, QRadioButton, "choice_clear").setChecked(True)
    find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    assert steps.item(0).text() == "1 Check emails: Name"
    steps.setCurrentRow(0)
    assert find(page, QRadioButton, "choice_clear").isChecked()
