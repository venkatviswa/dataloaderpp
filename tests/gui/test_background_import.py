"""INT-121: an import reads its file on the worker, so the window answers while it reads.

Quick offline import, Import file, Replace this file and Add another table all read on a
worker. A bar under the window's title names the file with a busy line and a Cancel
button. Cancel leaves the workspace as it was: no new table, and on Replace the old table
stays the one the steps use. Errors come back to the status bar as before.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices
from tests.gui.test_home import presenter, window  # noqa: F401 - Home with imports

CSV = "Name;Phone;City\nNorthwind Traders;555-0100;Seattle\nContoso;555-0101;Austin\n"
OTHER = "Name;City\nFabrikam;Denver\n"


@pytest.fixture
def accounts(tmp_path: Path) -> Path:
    path = tmp_path / "Accounts.csv"
    path.write_text(CSV, encoding="utf-8")
    return path


@pytest.fixture
def gate(fake_services: FakeServices, monkeypatch: pytest.MonkeyPatch) -> Iterator[threading.Event]:
    """Hold every CSV read until the test opens the gate; the real read then runs."""
    opened = threading.Event()
    real: Callable[..., object] = fake_services.imports.import_csv

    def held(*args: object, **kwargs: object) -> object:
        opened.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(fake_services.imports, "import_csv", held)
    yield opened
    opened.set()


def _bar(win: MainWindow) -> tuple[QFrame, QLabel, QPushButton]:
    bar = win.findChild(QFrame, "importBar")
    line = win.findChild(QLabel, "importBusyLine")
    cancel = win.findChild(QPushButton, "importCancelButton")
    assert bar is not None
    assert line is not None
    assert cancel is not None
    return bar, line, cancel


def _tables(fake_services: FakeServices, shell: ShellPresenter, workspace: str) -> int:
    choices = fake_services.previews.tables(workspace, active_client=shell.active_client)
    return len([c for c in choices if c.rows is not None])


def test_the_bar_is_hidden_while_nothing_is_read(window: MainWindow) -> None:  # noqa: F811
    bar, _, _ = _bar(window)
    assert bar.isVisible() is False
    assert window.importing is False


def test_quick_import_reads_on_the_worker_and_the_window_answers(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    accounts: Path,
    gate: threading.Event,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import()
    # The call came back before the read ended, so the window's thread is free.
    assert window.importing is True
    bar, line, cancel = _bar(window)
    assert bar.isVisible()
    assert line.text().startswith("Reading Accounts.csv (")
    assert cancel.isEnabled()
    ticked: list[bool] = []
    QTimer.singleShot(0, lambda: ticked.append(True))
    qtbot.waitUntil(lambda: ticked == [True])
    window.go("settings")
    assert window.current_page() == "settings"
    gate.set()
    wait_for_import(qtbot, window)
    assert bar.isVisible() is False
    assert presenter.open_workspace_name == "Accounts"
    assert window.current_page() == "data"
    assert "Imported 2 rows" in window.statusBar().currentMessage()


def test_cancel_leaves_no_workspace_behind(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    accounts: Path,
    gate: threading.Event,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import()
    _, line, cancel = _bar(window)
    qtbot.mouseClick(cancel, Qt.MouseButton.LeftButton)
    assert cancel.isEnabled() is False
    assert line.text() == "Cancelling the import of Accounts.csv. Nothing will be saved."
    gate.set()
    wait_for_import(qtbot, window)
    assert window.statusBar().currentMessage() == "Import cancelled. Nothing was imported."
    assert fake_services.workspaces.list(presenter.active_client) == []
    assert presenter.open_workspace_id is None


def test_cancel_on_replace_keeps_the_old_table_current(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    accounts: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import()
    wait_for_import(qtbot, window)
    workspace = presenter.open_workspace_id
    assert workspace is not None
    data = window._data_page
    assert data is not None
    before = data.presenter.table_id
    other = tmp_path / "Other.csv"
    other.write_text(OTHER, encoding="utf-8")
    opened = threading.Event()
    real = fake_services.imports.import_csv

    def held(*args: object, **kwargs: object) -> object:
        opened.wait(10)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(fake_services.imports, "import_csv", held)
    window._import_file(other, replace=True)
    assert window.importing is True
    _, line, cancel = _bar(window)
    assert line.text().startswith("Reading Other.csv (")
    qtbot.mouseClick(cancel, Qt.MouseButton.LeftButton)
    opened.set()
    wait_for_import(qtbot, window)
    assert window.statusBar().currentMessage() == "Import cancelled. Nothing was imported."
    assert _tables(fake_services, presenter, workspace) == 1
    assert data.presenter.table_id == before


def test_a_second_import_waits_for_the_first(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    accounts: Path,
    gate: threading.Event,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import()
    window._quick_import()
    assert window.statusBar().currentMessage() == (
        "An import is already running. Wait for it or cancel it first."
    )
    gate.set()
    wait_for_import(qtbot, window)


def test_a_read_error_comes_back_to_the_status_bar(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = tmp_path / "Empty.csv"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setattr(window, "ask_file", lambda: empty)
    window._quick_import()
    wait_for_import(qtbot, window)
    bar, _, _ = _bar(window)
    assert bar.isVisible() is False
    assert window.statusBar().currentMessage() != ""
    assert "Imported" not in window.statusBar().currentMessage()
    assert presenter.open_workspace_id is None
