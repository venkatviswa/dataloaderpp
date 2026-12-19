"""INT-093: import a file into the open workspace, from the Import page, Ctrl+I or a drop.

Venkat's hand test, Dec 17 (02:01Z), on the Import step of an empty workspace: "Looks blank. No
option to browse and import anything. Seems like bug?" Ctrl+I worked, but made a new workspace
named after the file instead of adding a table to the open one.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QComboBox, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preferences import Encoding
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices
from tests.gui.test_home import presenter, window  # noqa: F401 - Home with imports

CSV = "Name;Phone;City\nNorthwind Traders;555-0100;Seattle\nContoso;555-0101;Austin\n"
WINDOWS_CSV = "Name;City\nMüller GmbH;Köln\nSørensen A/S;Århus\n"


@pytest.fixture
def accounts(tmp_path: Path) -> Path:
    path = tmp_path / "01_accounts_clean.csv"
    path.write_text(CSV, encoding="utf-8")
    return path


@pytest.fixture
def opened(window: MainWindow, presenter: ShellPresenter) -> str:  # noqa: F811
    """An empty workspace, open on the Import page, as in Venkat's photo."""
    workspace = presenter.create_workspace("ws2").workspace_id
    presenter.open_workspace(workspace)
    window.refresh()
    window.go("data")
    return workspace


def _tables(fake_services: FakeServices, shell: ShellPresenter, workspace: str) -> int:
    choices = fake_services.previews.tables(workspace, active_client=shell.active_client)
    return len([c for c in choices if c.rows is not None])


def _button(win: MainWindow) -> QPushButton:
    button = win.findChild(QPushButton, "importFileButton")
    assert button is not None, "importFileButton"
    return button


def test_the_import_page_has_an_import_file_button(window: MainWindow, opened: str) -> None:  # noqa: F811
    button = _button(window)
    assert button.isVisible()
    assert button.isEnabled()
    assert button.text() == "Import file"
    assert button.property("primary") is True


def test_the_table_chooser_hides_while_there_are_no_tables(
    window: MainWindow,  # noqa: F811
    opened: str,
) -> None:
    chooser = window.findChild(QComboBox, "tableCombo")
    assert chooser is not None
    assert chooser.isVisible() is False


def test_the_button_adds_the_file_to_the_open_workspace(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    opened: str,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = len(presenter.recents())
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    qtbot.mouseClick(_button(window), Qt.MouseButton.LeftButton)
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_id == opened
    assert presenter.open_workspace_name == "ws2"
    assert _tables(fake_services, presenter, opened) == 1
    assert len(presenter.recents()) == before
    # INT-112: the new table shows as its profile, so the step is Profile.
    assert window.current_page() == "profile"
    assert window.statusBar().currentMessage() == "Imported 2 rows into ws2."
    chooser = window.findChild(QComboBox, "tableCombo")
    assert chooser is not None
    # INT-104: with one table the chooser stays hidden; the title names the table.
    assert chooser.isVisible() is False
    assert chooser.count() == 1
    assert _button(window).property("primary") is False


def test_ctrl_i_adds_the_file_to_the_open_workspace(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    opened: str,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import_by_key()
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_id == opened
    assert _tables(fake_services, presenter, opened) == 1


@pytest.mark.filterwarnings("ignore:Function.*QDropEvent:DeprecationWarning")
def test_a_dropped_file_goes_into_the_open_workspace(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    opened: str,
    accounts: Path,
) -> None:
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(accounts))])
    drop = QDropEvent(
        QPointF(200, 200),
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(drop)
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_id == opened
    assert _tables(fake_services, presenter, opened) == 1


def test_a_csv_that_isnt_utf8_asks_and_goes_into_the_open_workspace(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    opened: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "windows.csv"
    source.write_bytes(WINDOWS_CSV.encode("cp1252"))
    asked: list[Path] = []

    def pick(path: Path) -> Encoding:
        asked.append(path)
        return Encoding.CP1252

    monkeypatch.setattr(window, "ask_file", lambda: source)
    monkeypatch.setattr(window, "ask_encoding", pick)
    window._quick_import_by_key()
    wait_for_import(qtbot, window)
    assert asked == [source]
    assert presenter.open_workspace_id == opened
    assert _tables(fake_services, presenter, opened) == 1


def test_a_refused_file_adds_nothing(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    fake_services: FakeServices,
    opened: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_bytes(b"")
    monkeypatch.setattr(window, "ask_file", lambda: empty)
    window._quick_import_by_key()
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_id == opened
    assert _tables(fake_services, presenter, opened) == 0
    assert window.statusBar().currentMessage()


def test_with_no_workspace_open_ctrl_i_still_makes_one(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert presenter.open_workspace_id is None
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import_by_key()
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_name == "01_accounts_clean"


def test_homes_quick_import_card_still_makes_a_new_workspace(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811
    presenter: ShellPresenter,  # noqa: F811
    opened: str,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    window._quick_import()
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_id != opened
    assert presenter.open_workspace_name == "01_accounts_clean"


def test_the_presenter_refuses_with_no_workspace_open(
    presenter: ShellPresenter,  # noqa: F811
    accounts: Path,
) -> None:
    assert presenter.open_workspace_id is None
    with pytest.raises(DataLoaderError):
        presenter.import_into_open(accounts)
