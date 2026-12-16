"""INT-079: Continue to Map takes the prepared table from Prepare to Map (PREP-01 to PREP-06,
VAL-01, GUI-01)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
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


def _button(page: PreparePage) -> QPushButton:
    button = page.findChild(QPushButton, "continueToMapButton")
    assert button is not None
    return button


def _map_table(window: MainWindow) -> str | None:
    page = window.findChild(MappingPage)
    assert page is not None
    combo = page.findChild(QComboBox, "mapTable")
    assert combo is not None
    data = combo.currentData()
    return None if data is None else str(data)


def test_continue_to_map_sits_beside_replay_all(window: MainWindow) -> None:
    page = _prepare(window)
    button = _button(page)
    assert button.text() == "Continue to Map"
    replay = page.findChild(QPushButton, "replayButton")
    assert replay is not None
    assert button.parentWidget() is replay.parentWidget()
    assert button.isVisible()
    assert button.isEnabled()
    assert button.accessibleName() == "Continue to Map"


def test_before_a_replay_it_takes_the_table_shown(window: MainWindow) -> None:
    page = _prepare(window)
    shown = page.presenter.table_id
    assert shown is not None
    assert _button(page).toolTip() == (
        "Opens Map with the table shown. Replay all first to map the prepared rows."
    )
    _button(page).click()
    assert window.current_page() == "map"
    assert _map_table(window) == shown


def test_after_replay_all_it_takes_the_new_table(window: MainWindow) -> None:
    page = _prepare(window)
    shown = page.presenter.table_id
    page.add_step("trim")
    field = page.findChild(QLineEdit, "field_columns")
    assert field is not None
    field.setText("Company")
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None
    apply.click()
    replay = page.findChild(QPushButton, "replayButton")
    assert replay is not None
    replay.click()
    made = page.presenter.map_table_id()
    assert made is not None
    assert made != shown
    assert _button(page).toolTip() == "Opens Map with the table Replay all just made."
    _button(page).click()
    assert window.current_page() == "map"
    assert _map_table(window) == made


def test_without_a_map_page_the_button_is_hidden(
    qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices
) -> None:
    window = _window(qtbot, shell, fake_services, mapping=False)
    assert not _button(_prepare(window)).isVisible()
