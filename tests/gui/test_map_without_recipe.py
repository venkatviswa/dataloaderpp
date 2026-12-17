"""INT-094: Prepare is optional, so with no steps Continue leads to Map with the imported
table, and Map opened any way picks the workspace's table (PREP-01, MAP-01, GUI-01)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_widgets import ColumnList
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices
from tests.gui.test_steps_lead_on import _window, empty_shell, shell  # noqa: F401


def _continue(window: MainWindow) -> QPushButton:
    button = window.findChild(QPushButton, "stepContinue")
    assert button is not None
    return button


def _map_table(window: MainWindow) -> QComboBox:
    mapping = window.findChild(MappingPage)
    assert mapping is not None
    combo = mapping.findChild(QComboBox, "mapTable")
    assert combo is not None
    return combo


def test_prepare_with_no_steps_leads_to_map_with_the_imported_table(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
) -> None:
    window = _window(qtbot, shell, fake_services)
    window.go("prepare")
    page = window.findChild(PreparePage)
    assert page is not None
    assert page.presenter.steps() == []
    imported = page.presenter.map_table_id()
    assert imported is not None
    button = _continue(window)
    assert button.isEnabled(), button.toolTip()
    assert button.toolTip() == "Opens Map with the imported table."
    button.click()
    assert window.current_page() == "map"
    assert _map_table(window).currentData() == imported


def test_steps_not_replayed_keep_continue_off(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
) -> None:
    window = _window(qtbot, shell, fake_services)
    window.go("prepare")
    page = window.findChild(PreparePage)
    assert page is not None
    page.add_step("trim")
    field = page.findChild(ColumnList, "field_columns")
    assert field is not None
    field.set_picked(["Company"])
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None
    apply.click()
    assert len(page.presenter.steps()) == 1
    button = _continue(window)
    assert not button.isEnabled()
    assert button.toolTip() == "Replay all first, so Map gets the prepared rows."


def test_map_from_the_step_strip_picks_the_workspace_table(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
) -> None:
    window = _window(qtbot, shell, fake_services)
    window.go("map")
    combo = _map_table(window)
    assert combo.count() == 1
    assert combo.currentIndex() == 0
    assert combo.currentData() is not None
    mapping = window.findChild(MappingPage)
    assert mapping is not None
    assert mapping.presenter.rows, "the table's columns are listed"


def test_an_empty_table_box_reads_table(
    qtbot: QtBot,
    empty_shell: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
) -> None:
    window = _window(qtbot, empty_shell, fake_services)
    window.go("map")
    combo = _map_table(window)
    assert combo.currentIndex() == -1
    assert combo.placeholderText() == "Table"
