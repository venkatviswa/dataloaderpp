"""INT-012: the desktop shell from mockup 01, driven through real widgets (GUI-02).

Every rule is in the presenter (tests/unit/test_ui_presenter.py); these tests check the
wiring: the parts are there, a click calls the right thing and the screen shows the result.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QLabel,
    QListWidget,
    QPushButton,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QToolButton,
    QTreeView,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.environment_dock import EnvironmentDock
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import NAV_PAGES, MainWindow
from tests.gui.harness.services import FakeServices

RAIL = [
    "Home",
    "Step 1 of 7: Import",
    "Step 2 of 7: Profile",
    "Step 3 of 7: Prepare",
    "Step 4 of 7: Mask",
    "Step 5 of 7: Map",
    "Step 6 of 7: Validate",
    "Step 7 of 7: Load",
    "Quick Load",
    "Query",
    "Advisor",
    "Settings",
]


@pytest.fixture
def presenter(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    registry = fake_services.registry
    acme = registry.create_client("Acme Synthetic")
    registry.create_client("Globex Synthetic")
    shell = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(acme.id)
    yield shell
    shell.shutdown()


@pytest.fixture
def window(qtbot: QtBot, presenter: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    win = MainWindow(presenter, data=DataPresenter(fake_services.previews, fake_services.profiles))
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    return win


def find[T](win: MainWindow, kind: type[T], name: str) -> T:
    widget = win.findChild(kind, name)
    assert widget is not None, name
    return widget


def test_title_and_regions_match_mockup_01(window: MainWindow) -> None:
    assert window.windowTitle() == "DataLoader++"
    # INT-058: the Environment Manager is a page the header opens, not a left dock.
    assert window.findChild(QDockWidget, "environmentDock") is None
    assert find(window, QLabel, "environmentsTitle").text() == "Environment Manager"
    context = find(window, QDockWidget, "contextPane")
    assert window.dockWidgetArea(context) is Qt.DockWidgetArea.RightDockWidgetArea
    assert find(window, QLabel, "breadcrumb").text() == (
        "Acme Synthetic / No org selected / No environment · Not connected"
    )
    assert find(window, QToolButton, "activityButton").text() == "Activity (0 running)"
    assert find(window, QLabel, "statusWorkers").text() == "Workers idle"
    assert find(window, QLabel, "statusSalesforce").text() == "Salesforce not connected"
    assert find(window, QLabel, "statusDisk").text() == "Disk encryption: not checked yet"


def test_navigation_rail_names_every_page_and_privacy_is_hidden(window: MainWindow) -> None:
    # INT-025: the rail shows icons only; each page's name is its accessible name.
    # INT-080: the steps carry their number, and Privacy has no button until 0.6.0.
    names = [find(window, QToolButton, f"nav_{key}").accessibleName() for key, _ in NAV_PAGES]
    assert names == RAIL
    assert window.findChild(QToolButton, "nav_privacy") is None
    assert find(window, QToolButton, "nav_home").isChecked()


def test_rail_switches_pages(qtbot: QtBot, window: MainWindow) -> None:
    pages = find(window, QStackedWidget, "pages")
    qtbot.mouseClick(find(window, QToolButton, "nav_settings"), Qt.MouseButton.LeftButton)
    assert pages.currentWidget().objectName() == "page_settings"
    qtbot.mouseClick(find(window, QToolButton, "nav_data"), Qt.MouseButton.LeftButton)
    page = pages.currentWidget()
    assert page.objectName() == "page_data"
    assert window.current_page() == "data"
    assert page.findChild(QTableView, "dataGrid") is not None
    qtbot.mouseClick(find(window, QToolButton, "nav_profile"), Qt.MouseButton.LeftButton)
    assert pages.currentWidget().objectName() == "page_data"
    assert window.current_page() == "profile"
    assert find(window, QToolButton, "nav_profile").isChecked()
    assert find(window, QToolButton, "nav_data").isChecked() is False
    qtbot.mouseClick(find(window, QToolButton, "nav_query"), Qt.MouseButton.LeftButton)
    assert "0.3.0" in find(window, QLabel, "note_query").text()


def test_opening_a_workspace_loads_its_tables(
    window: MainWindow, presenter: ShellPresenter
) -> None:
    note = find(window, QLabel, "emptyNote")
    assert note.text() == "Open a workspace to see its tables."
    presenter.open_workspace(presenter.create_workspace("Acme Q4").workspace_id)
    window.refresh()
    assert note.text() == "This workspace has no tables yet. Import a file first."


def test_client_tree_switches_the_active_client_and_its_recents(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    presenter.open_workspace(presenter.create_workspace("Acme Q4").workspace_id)
    window.refresh()
    table = find(window, QTableWidget, "recentTable")
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "Acme Q4"
    tree = find(window, QTreeView, "envTree")
    model = tree.model()
    labels = [str(model.index(r, 0).data(EnvironmentDock.LABEL_ROLE)) for r in range(3)]
    assert labels == ["Acme Synthetic", "Globex Synthetic", "Unassigned"]
    assert model.rowCount() == 3
    tree.setCurrentIndex(model.index(1, 0))
    assert table.rowCount() == 0
    assert find(window, QLabel, "recentTitle").text() == "Recent in Globex Synthetic"
    assert find(window, QLabel, "breadcrumb").text().startswith("Globex Synthetic /")


def test_new_workspace_is_created_and_opened(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "ask_name", lambda: "Q4 cleanup")
    qtbot.mouseClick(find(window, QPushButton, "newButton"), Qt.MouseButton.LeftButton)
    table = find(window, QTableWidget, "recentTable")
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "Q4 cleanup"
    # INT-057: the last column shows progress now; "Open now" marks the open workspace.
    assert table.item(0, 1).text() == "Open now"
    assert table.item(0, 3).text() == "Empty"
    assert find(window, QLabel, "statusDisk").text() == "Warning: disk encryption not detected"
    assert find(window, QLabel, "detailsName").text() == "Q4 cleanup"


def test_cancelled_new_workspace_creates_nothing(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch, presenter: ShellPresenter
) -> None:
    monkeypatch.setattr(window, "ask_name", lambda: None)
    qtbot.mouseClick(find(window, QPushButton, "newButton"), Qt.MouseButton.LeftButton)
    assert presenter.recents() == []


def test_quick_offline_import_needs_the_import_service(window: MainWindow) -> None:
    # INT-057: Quick offline import works when the window has the import service
    # (tests/gui/test_home.py); this window was built without it, so the button says so.
    button = find(window, QPushButton, "quickImportButton")
    assert button.isEnabled() is False
    assert "0.2.0" not in button.toolTip()


def test_open_button_opens_the_selected_recent(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    first = presenter.create_workspace("First")
    presenter.open_workspace(first.workspace_id)
    presenter.open_workspace(presenter.create_workspace("Second").workspace_id)
    window.refresh()
    table = find(window, QTableWidget, "recentTable")
    row = next(r for r in range(table.rowCount()) if table.item(r, 0).text() == "First")
    table.selectRow(row)
    assert find(window, QLabel, "detailsName").text() == "First"
    qtbot.mouseClick(find(window, QPushButton, "openButton"), Qt.MouseButton.LeftButton)
    assert presenter.open_workspace_id == first.workspace_id


def test_unassigned_panel_assigns_to_the_chosen_client(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter, monkeypatch: pytest.MonkeyPatch
) -> None:
    acme = presenter.active_client
    presenter.select_client(None)
    presenter.create_workspace("Loose import")
    presenter.select_client(acme)
    window.refresh()
    loose = find(window, QListWidget, "unassignedList")
    assert loose.count() == 1
    loose.setCurrentRow(0)
    monkeypatch.setattr(window, "ask_client", lambda: acme)
    qtbot.mouseClick(find(window, QPushButton, "assignButton"), Qt.MouseButton.LeftButton)
    assert loose.count() == 0
    assert presenter.unassigned() == []


def test_clear_recents_from_home(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    presenter.open_workspace(presenter.create_workspace("Acme Q4").workspace_id)
    window.refresh()
    qtbot.mouseClick(find(window, QPushButton, "clearRecentsButton"), Qt.MouseButton.LeftButton)
    assert find(window, QTableWidget, "recentTable").rowCount() == 0


def test_settings_changes_and_saves_the_skin(
    window: MainWindow, fake_services: FakeServices
) -> None:
    picker = find(window, QComboBox, "settingsSkin")
    assert [picker.itemText(i) for i in range(picker.count())] == [
        "System",
        "Standard",
        "Dark",
        "High contrast",
        "Glass",
    ]
    picker.setCurrentIndex(picker.findText("Glass"))
    assert window.skin.label == "Glass"
    assert fake_services.preferences.load().preferences.appearance.theme is Theme.GLASS
    status = find(window, QComboBox, "skinPicker")
    assert status.currentText() == "Glass"
    status.setCurrentIndex(status.findText("Dark"))
    assert picker.currentText() == "Dark"
    assert window.skin.label == "Dark"


def test_settings_remember_recents_and_clear_all(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter
) -> None:
    presenter.open_workspace(presenter.create_workspace("Acme Q4").workspace_id)
    window.refresh()
    remember = find(window, QCheckBox, "rememberRecents")
    assert remember.isChecked()
    remember.setChecked(False)
    assert presenter.remember_recents() is False
    assert find(window, QTableWidget, "recentTable").rowCount() == 0
    remember.setChecked(True)
    presenter.open_workspace(presenter.create_workspace("Again").workspace_id)
    window.refresh()
    qtbot.mouseClick(find(window, QPushButton, "clearRecentsAll"), Qt.MouseButton.LeftButton)
    assert presenter.recents() == []


def test_reset_preferences_needs_a_confirmation(
    qtbot: QtBot,
    window: MainWindow,
    presenter: ShellPresenter,
    fake_services: FakeServices,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    presenter.set_theme(Theme.DARK)
    monkeypatch.setattr(window, "confirm", lambda _text: False)
    button = find(window, QPushButton, "resetPreferences")
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert fake_services.preferences.path.exists()
    monkeypatch.setattr(window, "confirm", lambda _text: True)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert not fake_services.preferences.path.exists()
    assert find(window, QComboBox, "settingsSkin").currentText() == "System"


def test_geometry_is_saved_on_close_and_restored(
    qtbot: QtBot, presenter: ShellPresenter, fake_services: FakeServices
) -> None:
    first = MainWindow(presenter)
    qtbot.addWidget(first)
    first.resize(first.minimumSizeHint().width(), 560)
    first.show()
    qtbot.waitExposed(first)
    size = first.size()
    first.close()
    saved = fake_services.preferences.load().preferences.window
    assert saved.geometry
    assert saved.state
    second = MainWindow(presenter)
    qtbot.addWidget(second)
    assert size.height() == 560
    # The offscreen screen is narrower than the window, so only the height is compared.
    assert second.size().height() == 560


def test_open_with_nothing_selected_says_so(qtbot: QtBot, window: MainWindow) -> None:
    qtbot.mouseClick(find(window, QPushButton, "openButton"), Qt.MouseButton.LeftButton)
    assert window.statusBar().currentMessage() == "Select a workspace first."
