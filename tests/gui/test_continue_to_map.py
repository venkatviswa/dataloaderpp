"""INT-079: Continue to Map takes the prepared table from Prepare to Map (PREP-01 to PREP-06,
VAL-01, GUI-01). Since INT-086 it is the step footer's Continue, not a button beside Replay all."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.prepare_widgets import ColumnList
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices

CSV = b"Legacy Key,Company\nA-1, Acme \nA-2,Globex\n"


@pytest.fixture
def shell(fake_services: FakeServices, tmp_path: Path) -> Iterator[ShellPresenter]:
    registry = fake_services.registry
    client = registry.create_client("Acme Synthetic")
    presenter = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    presenter.select_client(client.id)
    workspace = presenter.create_workspace("Q4").workspace_id
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace, source, CsvOptions(), active_client=client.id)
    presenter.open_workspace(workspace)
    yield presenter
    presenter.shutdown()


def _window(qtbot: QtBot, shell: ShellPresenter, s: FakeServices, *, mapping: bool) -> MainWindow:
    def target(_environment_id: str, _sign_in: bool) -> TargetSession | None:
        return None

    win = MainWindow(
        shell,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
        mapping=MappingPresenter(s.mappings, s.previews, target) if mapping else None,
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


@pytest.fixture
def window(qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    return _window(qtbot, shell, fake_services, mapping=True)


def _prepare(window: MainWindow) -> PreparePage:
    window.go("prepare")
    page = window.findChild(PreparePage)
    assert page is not None
    return page


def _button(window: MainWindow) -> QPushButton:
    button = window.findChild(QPushButton, "stepContinue")
    assert button is not None
    return button


def _map_table(window: MainWindow) -> str | None:
    page = window.findChild(MappingPage)
    assert page is not None
    combo = page.findChild(QComboBox, "mapTable")
    assert combo is not None
    data = combo.currentData()
    return None if data is None else str(data)


def _replay(page: PreparePage, column: str) -> None:
    page.add_step("trim")
    field = page.findChild(ColumnList, "field_columns")
    assert field is not None
    field.set_picked([column])
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None
    apply.click()
    replay = page.findChild(QPushButton, "replayButton")
    assert replay is not None
    replay.click()


def test_continue_to_map_is_the_footer_button_on_prepare(window: MainWindow) -> None:
    page = _prepare(window)
    assert page.findChild(QPushButton, "continueToMapButton") is None
    button = _button(window)
    assert button.text() == "Continue to Map"
    assert button.isVisible()
    assert button.accessibleName() == "Continue to Map"


def test_after_replay_all_it_takes_the_new_table(window: MainWindow) -> None:
    page = _prepare(window)
    shown = page.presenter.table_id
    _replay(page, "Company")
    made = page.presenter.map_table_id()
    assert made is not None
    assert made != shown
    assert _button(window).isEnabled(), _button(window).toolTip()
    _button(window).click()
    assert window.current_page() == "map"
    assert _map_table(window) == made


def test_a_step_added_after_replay_all_turns_continue_off(window: MainWindow) -> None:
    """Review fix: Continue never opens the raw table while saying it opens the prepared
    one. A step changed after Replay all needs Replay all again."""
    page = _prepare(window)
    _replay(page, "Company")
    assert _button(window).isEnabled()
    page.add_step("trim")
    field = page.findChild(ColumnList, "field_columns")
    assert field is not None
    field.set_picked(["Legacy Key"])
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None
    apply.click()
    button = _button(window)
    assert not button.isEnabled()
    assert button.toolTip() == "Replay all first, so Map gets the prepared rows."
    replay = page.findChild(QPushButton, "replayButton")
    assert replay is not None
    replay.click()
    assert _button(window).isEnabled()
    _button(window).click()
    assert _map_table(window) == page.presenter.map_table_id() != page.presenter.table_id
