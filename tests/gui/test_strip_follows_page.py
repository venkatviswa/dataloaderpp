"""INT-101: the step strip's "here" and the page mark follow what the Data page shows.

Venkat's hand test, Dec 17: "The current screen should be profile but it shows as though
it's in import here at the top". Import and Profile share the Data page, and both marks
followed the rail button used to reach it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.home_view import Step
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices
from tests.gui.test_step_strip import CSV, _strip


class Opened:
    """A window on a workspace that has no table yet."""

    def __init__(self, window: MainWindow, services: FakeServices, workspace: str, client: str):
        self.window = window
        self.services = services
        self.workspace = workspace
        self.client = client

    def import_csv(self, tmp_path: Path) -> None:
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.services.imports.import_csv(
            self.workspace, source, CsvOptions(), active_client=self.client
        )
        page = self.window._data_page
        assert page is not None
        page.reload(self.workspace, self.client)
        QApplication.processEvents()


@pytest.fixture
def opened(qtbot: QtBot, fake_services: FakeServices) -> Iterator[Opened]:
    s = fake_services
    client = s.registry.create_client("Acme Synthetic")
    presenter = ShellPresenter(
        s.registry, s.workspaces, s.preferences, loaded=s.preferences.load().preferences, environ={}
    )
    presenter.select_client(client.id)
    workspace = presenter.create_workspace("Q4").workspace_id
    presenter.open_workspace(workspace)
    win = MainWindow(
        presenter,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    yield Opened(win, s, workspace, client.id)
    presenter.shutdown()


def _mark(window: MainWindow) -> str:
    mark = window.findChild(QLabel, "tableIcon")
    assert mark is not None
    return mark.accessibleName()


@pytest.mark.parametrize("key", ["data", "profile"])
def test_with_no_table_the_data_page_marks_import(opened: Opened, key: str) -> None:
    opened.window.go(key)
    QApplication.processEvents()
    assert _strip(opened.window).here() is Step.IMPORT
    assert _mark(opened.window) == Step.IMPORT.value


def test_after_an_import_the_page_marks_profile(opened: Opened, tmp_path: Path) -> None:
    opened.window.go("data")
    QApplication.processEvents()
    opened.import_csv(tmp_path)
    # INT-112: the shell's own import goes on to Profile (tests/gui/test_import_after_import.py);
    # this table arrived behind the page's back, so the page stays on Import until Profile.
    assert _strip(opened.window).here() is Step.IMPORT
    opened.window.go("profile")
    QApplication.processEvents()
    assert _strip(opened.window).here() is Step.PROFILE
    assert _mark(opened.window) == Step.PROFILE.value


def test_import_on_the_rail_with_a_table_open_marks_import(opened: Opened, tmp_path: Path) -> None:
    # INT-112: Import stays reachable after an import (to replace the file or add a table),
    # so the Import key shows the Import step; Profile shows the table.
    opened.import_csv(tmp_path)
    opened.window.go("data")
    QApplication.processEvents()
    assert _strip(opened.window).here() is Step.IMPORT
    assert _mark(opened.window) == Step.IMPORT.value
    opened.window.go("profile")
    QApplication.processEvents()
    assert _strip(opened.window).here() is Step.PROFILE
    assert _mark(opened.window) == Step.PROFILE.value
