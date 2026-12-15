"""INT-055: row banding, drop-down lists, check boxes, the add-client prompt and the
Environment Manager rework (Venkat's hand look, Dec 15). Synthetic names only."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex, QPoint, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QMenu,
    QPushButton,
    QStyledItemDelegate,
    QTableView,
    QTableWidget,
    QToolButton,
    QTreeView,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.environment_dock import EnvironmentDialog, EnvironmentDock
from dataloaderpp.ui.environments import EnvironmentPresenter, NodeKind
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices


def _shell(services: FakeServices) -> ShellPresenter:
    return ShellPresenter(
        services.registry,
        services.workspaces,
        services.preferences,
        loaded=services.preferences.load().preferences,
        environ={},
    )


def _window(qtbot: QtBot, shell: ShellPresenter, services: FakeServices) -> MainWindow:
    win = MainWindow(
        shell,
        EnvironmentPresenter(services.registry),
        data=DataPresenter(services.previews, services.profiles),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


@pytest.fixture
def estate(fake_services: FakeServices) -> dict[str, str]:
    registry = fake_services.registry
    northwind = registry.create_client("Northwind")
    sales = registry.create_family(northwind.id, "Sales")
    uat = registry.create_environment(sales.id, "UAT", ExpectedType.SANDBOX)
    return {"northwind": northwind.id, "sales": sales.id, "uat": uat.id}


@pytest.fixture
def full(qtbot: QtBot, fake_services: FakeServices, estate: dict[str, str]) -> Iterator[MainWindow]:
    shell = _shell(fake_services)
    shell.select_client(estate["northwind"])
    yield _window(qtbot, shell, fake_services)
    shell.shutdown()


@pytest.fixture
def empty(qtbot: QtBot, fake_services: FakeServices) -> Iterator[MainWindow]:
    shell = _shell(fake_services)
    yield _window(qtbot, shell, fake_services)
    shell.shutdown()


def find[T](win: MainWindow, kind: type[T], name: str) -> T:
    widget = win.findChild(kind, name)
    assert widget is not None, name
    return widget


def dock_of(win: MainWindow) -> EnvironmentDock:
    return find(win, EnvironmentDock, "environmentManager")


# The look


def test_tables_and_trees_band_their_rows(full: MainWindow) -> None:
    for view in full.findChildren(QTableView):
        assert view.alternatingRowColors(), view.objectName()
    for tree in full.findChildren(QTreeView):
        assert tree.alternatingRowColors(), tree.objectName()


def test_banding_reaches_a_table_made_later(qtbot: QtBot, full: MainWindow) -> None:
    table = QTableWidget(3, 2, full)
    table.show()
    qtbot.waitUntil(table.alternatingRowColors)


def test_drop_down_lists_are_frameless_with_stylesheet_rows(full: MainWindow) -> None:
    combo = find(full, QComboBox, "settingsSkin")
    assert isinstance(combo.itemDelegate(), QStyledItemDelegate)
    popup = combo.view().window()
    assert popup.windowFlags() & Qt.WindowType.FramelessWindowHint
    # On Windows, PySide6 reads the flags back without their two highest bits: the read
    # lacks the full-screen button hint too, which Qt adds to every popup (INT-067).
    if sys.platform != "win32":
        assert popup.windowFlags() & Qt.WindowType.NoDropShadowWindowHint
    assert popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert combo.view().frameShape() == QFrame.Shape.NoFrame


@pytest.mark.parametrize("theme", [Theme.STANDARD, Theme.DARK, Theme.HIGH_CONTRAST, Theme.GLASS])
def test_check_boxes_get_a_tick_in_every_skin(full: MainWindow, theme: Theme) -> None:
    full._presenter.set_theme(theme)
    full.apply_skin()
    sheet = full.styleSheet()
    assert "QCheckBox::indicator:checked" in sheet
    path = sheet.split("QCheckBox::indicator:checked")[1].split("url(")[1].split(")")[0]
    assert Path(path).is_file()
    assert "<path" in Path(path).read_text(encoding="utf-8")
    full.go("environments")  # INT-058: the tree is on the Environment Manager page
    assert find(full, QCheckBox, "showArchived").isVisible()


# Home and Settings


def test_home_offers_add_client_while_there_is_none(empty: MainWindow) -> None:
    assert find(empty, QPushButton, "homeAddClient").isVisible()


def test_home_has_no_add_client_once_a_client_exists(full: MainWindow) -> None:
    assert not find(full, QPushButton, "homeAddClient").isVisible()


def test_home_add_client_adds_and_selects_it(
    empty: MainWindow, fake_services: FakeServices
) -> None:
    dock = dock_of(empty)
    dock.ask_name = lambda *_a, **_k: "Fabrikam"  # type: ignore[method-assign]
    find(empty, QPushButton, "homeAddClient").click()
    assert [c.display_name for c in fake_services.registry.list_clients()] == ["Fabrikam"]
    assert not find(empty, QPushButton, "homeAddClient").isVisible()


def test_an_empty_recent_card_is_a_short_hint(empty: MainWindow) -> None:
    table = find(empty, QTableWidget, "recentTable")
    hint = find(empty, QLabel, "recentHint")
    assert table.isHidden()
    assert hint.isVisible()
    assert hint.text() == "No recent workspaces yet. Open or create one and it shows here."
    panel = find(empty, QFrame, "recentPanel")
    assert panel.sizeHint().height() < 140


def test_assign_offers_to_create_a_client_when_none_exist(
    empty: MainWindow, fake_services: FakeServices
) -> None:
    asked: list[str] = []
    empty.confirm = lambda text: asked.append(text) or True  # type: ignore[method-assign]
    dock_of(empty).ask_name = lambda *_a, **_k: "Fabrikam"  # type: ignore[method-assign]
    client_id = empty.ask_client()
    assert asked == ["There's no client yet. Add one now and assign the workspace to it?"]
    clients = fake_services.registry.list_clients()
    assert [c.display_name for c in clients] == ["Fabrikam"]
    assert client_id == clients[0].id


def test_assign_without_a_client_can_be_declined(
    empty: MainWindow, fake_services: FakeServices
) -> None:
    empty.confirm = lambda _text: False  # type: ignore[method-assign]
    assert empty.ask_client() is None
    assert fake_services.registry.list_clients() == []


def test_settings_buttons_keep_their_natural_width(full: MainWindow) -> None:
    full.go("settings")
    for name in ("clearRecentsHere", "clearRecentsAll", "resetPreferences"):
        button = find(full, QPushButton, name)
        assert button.width() <= button.sizeHint().width() + 2, name
    picker = find(full, QComboBox, "settingsSkin")
    assert picker.width() <= picker.sizeHint().width() + 40


def test_the_status_bar_skin_picker_is_compact(full: MainWindow) -> None:
    picker = find(full, QComboBox, "skinPicker")
    assert picker.property("compact") is True


def test_the_add_environment_dialog_fits_its_title(
    qtbot: QtBot, fake_services: FakeServices, estate: dict[str, str]
) -> None:
    dialog = EnvironmentDialog(EnvironmentPresenter(fake_services.registry), estate["sales"])
    qtbot.addWidget(dialog)
    dialog.show()
    title = dialog.fontMetrics().horizontalAdvance(dialog.windowTitle())
    assert dialog.width() >= max(420, title + 120)


# The Environment Manager


def _menu_texts(menu: QMenu) -> list[str]:
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_one_add_button_whose_menu_follows_the_selection(
    full: MainWindow, estate: dict[str, str]
) -> None:
    dock = dock_of(full)
    add = find(full, QToolButton, "addButton")
    assert add.text() == "+ Add"
    assert full.findChild(QPushButton, "addClientButton") is None
    dock.select(estate["northwind"])
    assert _menu_texts(dock.add_menu()) == ["Client…", "Org family in Northwind…"]
    dock.select(estate["sales"])
    assert _menu_texts(dock.add_menu()) == [
        "Client…",
        "Org family in Northwind…",
        "Environment in Sales…",
    ]


def test_adding_an_environment_from_the_add_menu(
    full: MainWindow, fake_services: FakeServices, estate: dict[str, str]
) -> None:
    dock = dock_of(full)
    dock.ask_environment = lambda *_a: ("DEV", ExpectedType.SANDBOX, None)  # type: ignore[method-assign]
    dock.select(estate["sales"])
    action = next(a for a in dock.add_menu().actions() if a.text() == "Environment in Sales…")
    action.trigger()
    aliases = [e.alias for e in fake_services.registry.list_environments(estate["sales"])]
    assert sorted(aliases) == ["DEV", "UAT"]


def test_a_row_menu_button_shows_on_hover(
    qtbot: QtBot, full: MainWindow, estate: dict[str, str]
) -> None:
    full.go("environments")  # INT-058: the tree is on the Environment Manager page
    dock = dock_of(full)
    tree = dock.tree
    more = find(full, QToolButton, "rowMenuButton")
    assert more.isHidden()
    index = dock.index_for(estate["northwind"])
    tree.entered.emit(index)
    assert more.isVisible()
    assert more.accessibleName() == "Actions for Northwind"
    rect = tree.visualRect(index)
    assert rect.top() <= more.geometry().center().y() <= rect.bottom()
    menu = dock.row_menu()
    assert _menu_texts(menu) == _menu_texts(dock.build_menu(index))


def test_details_show_one_main_button_and_more(full: MainWindow, estate: dict[str, str]) -> None:
    dock = dock_of(full)
    dock.select(estate["uat"])
    dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, estate["uat"])
    main = find(full, QPushButton, "detailMain")
    assert main.text() == "Connect…"
    assert main.property("primary") is True
    # INT-058: More is a "…" button, with Set as source and Set as target beside the main one.
    more = find(full, QToolButton, "detailMore")
    assert more.accessibleName() == "More actions for UAT"
    texts = _menu_texts(more.menu())
    assert "Connect…" not in texts
    assert "Set as source" not in texts
    assert find(full, QPushButton, "detailSource").text() == "Set as source"
    assert "Archive…" in texts
    assert main.width() <= main.sizeHint().width() + 2


def test_an_empty_tree_offers_the_first_client(
    empty: MainWindow, fake_services: FakeServices
) -> None:
    empty.go("environments")  # INT-058: the tree is on the Environment Manager page
    first = find(empty, QPushButton, "addFirstClient")
    assert first.isVisible()
    assert first.text() == "Add your first client"
    dock_of(empty).ask_name = lambda *_a, **_k: "Fabrikam"  # type: ignore[method-assign]
    first.click()
    assert [c.display_name for c in fake_services.registry.list_clients()] == ["Fabrikam"]
    assert not first.isVisible()


def test_row_menu_point_is_inside_the_tree(full: MainWindow, estate: dict[str, str]) -> None:
    dock = dock_of(full)
    dock.tree.expand(dock.index_for(estate["northwind"]))
    index = dock.index_for(estate["sales"])
    dock.tree.entered.emit(index)
    more = find(full, QToolButton, "rowMenuButton")
    assert dock.tree.viewport().rect().contains(more.geometry().topLeft() + QPoint(1, 1))
    assert isinstance(index, QModelIndex)
