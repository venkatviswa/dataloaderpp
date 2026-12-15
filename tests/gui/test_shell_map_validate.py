"""INT-031: the Map and Validate screens in the window, in place of their placeholders."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QStackedWidget, QToolButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_page import ValidationPage
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.harness.services import FakeServices

CSV = b"Legacy Key,Company\nA-1,Acme\nA-2,Globex\n"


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


@pytest.fixture
def window(qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    s = fake_services

    def target(_environment_id: str, _sign_in: bool) -> TargetSession | None:
        return None  # never bound: the pages say so, nothing signs in

    win = MainWindow(
        shell,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
        mapping=MappingPresenter(s.mappings, s.previews, target),
        validation=ValidationPresenter(s.validation, s.mappings, s.previews, target, s.exports),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


def test_map_and_validate_are_real_screens(qtbot: QtBot, window: MainWindow) -> None:
    pages = window.findChild(QStackedWidget, "pages")
    assert pages is not None
    for key in ("map", "validate"):
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None
        assert "arrives" not in button.toolTip()
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
        assert pages.currentWidget().objectName() == f"page_{key}"
        assert window.findChild(QLabel, f"note_{key}") is None
    table = window.findChild(QComboBox, "mapTable")
    assert table is not None
    assert table.count() == 1  # the open workspace's table


def test_fix_in_prepare_opens_prepare_with_a_fix_step(qtbot: QtBot, window: MainWindow) -> None:
    page = window.findChild(ValidationPage)
    assert page is not None
    table = window.findChild(QComboBox, "valTable")
    assert table is not None
    assert table.count() == 1
    page.fixRequested.emit(str(table.currentData()), "Company")
    assert window.current_page() == "prepare"
