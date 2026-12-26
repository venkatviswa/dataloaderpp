"""INT-013: the Environment Manager dock from mockup 02, driven through real widgets.

Rules are tested in tests/unit/test_ui_environments.py; these tests check the wiring: the
parts are there, the filter and menus do what the presenter says, and the shell follows the
tree's selection. All names are synthetic.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QDockWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QToolButton,
    QTreeView,
)
from pytestqt.modeltest import ModelTester
from pytestqt.qtbot import QtBot

from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.ui.environment_dock import (
    EnvironmentDialog,
    EnvironmentDock,
    EnvironmentFilter,
    EnvironmentTreeModel,
)
from dataloaderpp.ui.environments import EnvironmentPresenter, NodeKind
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices


@pytest.fixture
def estate(fake_services: FakeServices) -> dict[str, str]:
    registry = fake_services.registry
    northwind = registry.create_client("Northwind")
    contoso = registry.create_client("Contoso Bank")
    sales = registry.create_family(northwind.id, "Sales")
    registry.create_family(northwind.id, "Service")
    prod = registry.create_environment(sales.id, "PROD", ExpectedType.PRODUCTION)
    uat = registry.create_environment(sales.id, "UAT", ExpectedType.SANDBOX)
    return {
        "northwind": northwind.id,
        "contoso": contoso.id,
        "sales": sales.id,
        "prod": prod.id,
        "uat": uat.id,
    }


@pytest.fixture
def presenter(fake_services: FakeServices, estate: dict[str, str]) -> Iterator[ShellPresenter]:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(estate["northwind"])
    yield shell
    shell.shutdown()


@pytest.fixture
def environments(fake_services: FakeServices) -> EnvironmentPresenter:
    return EnvironmentPresenter(fake_services.registry)


@pytest.fixture
def window(
    qtbot: QtBot, presenter: ShellPresenter, environments: EnvironmentPresenter
) -> MainWindow:
    win = MainWindow(presenter, environments)
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    return win


def find[T](win: MainWindow, kind: type[T], name: str) -> T:
    widget = win.findChild(kind, name)
    assert widget is not None, name
    return widget


def dock_of(win: MainWindow) -> EnvironmentDock:
    return find(win, EnvironmentDock, "environmentManager")


def visible_labels(tree: QTreeView, parent: QModelIndex | None = None) -> list[str]:
    model = tree.model()
    parent = parent if parent is not None else QModelIndex()
    labels: list[str] = []
    for row in range(model.rowCount(parent)):
        index = model.index(row, 0, parent)
        labels.append(str(index.data(EnvironmentDock.LABEL_ROLE)))
        labels.extend(visible_labels(tree, index))
    return labels


def index_of(tree: QTreeView, label: str, parent: QModelIndex | None = None) -> QModelIndex:
    model = tree.model()
    parent = parent if parent is not None else QModelIndex()
    for row in range(model.rowCount(parent)):
        index = model.index(row, 0, parent)
        if index.data(EnvironmentDock.LABEL_ROLE) == label:
            return index
        found = index_of(tree, label, index)
        if found.isValid():
            return found
    return QModelIndex()


def test_dock_parts_match_mockup_02(window: MainWindow) -> None:
    # INT-058: the manager is a page with its own title, not a dock.
    assert window.findChild(QDockWidget, "environmentDock") is None
    assert find(window, QLabel, "environmentsTitle").text() == "Environment Manager"
    # INT-055 replaced "+ Client" with one "+ Add" menu that follows the selection.
    assert find(window, QToolButton, "addButton").text() == "+ Add"
    for name, text in (
        ("expandAllButton", "Expand all"),
        ("collapseAllButton", "Collapse all"),
    ):
        assert find(window, QPushButton, name).text() == text
    assert window.findChild(QPushButton, "hideDockButton") is None  # INT-058: a page now
    assert find(window, QLabel, "filterNote").text() == "Filter keeps parents of matches visible"
    assert find(window, QCheckBox, "showArchived").text() == "Show archived"
    tree = find(window, QTreeView, "envTree")
    assert visible_labels(tree) == [
        "Contoso Bank",
        "Northwind",
        "Sales",
        "PROD",
        "UAT",
        "Service",
        "Unassigned",
    ]
    prod = index_of(tree, "PROD")
    assert "Production · writes allowed" in prod.data(Qt.ItemDataRole.DisplayRole)  # INT-148
    assert "Not configured" in prod.data(Qt.ItemDataRole.DisplayRole)
    assert prod.data(Qt.ItemDataRole.AccessibleTextRole) == (
        "PROD, Production, Production · writes allowed, Not configured"
    )
    for name in ("envActive", "envSource", "envTarget"):
        assert find(window, QLabel, name).text()


def test_filter_keeps_parents_of_matches(qtbot: QtBot, window: MainWindow) -> None:
    tree = find(window, QTreeView, "envTree")
    qtbot.keyClicks(find(window, QLineEdit, "envFilter"), "uat")
    assert visible_labels(tree) == ["Northwind", "Sales", "UAT"]
    find(window, QLineEdit, "envFilter").clear()
    assert "Contoso Bank" in visible_labels(tree)


def test_expand_and_collapse_all_and_the_state_is_restored(
    qtbot: QtBot,
    window: MainWindow,
    presenter: ShellPresenter,
    environments: EnvironmentPresenter,
    estate: dict[str, str],
) -> None:
    tree = find(window, QTreeView, "envTree")
    find(window, QPushButton, "collapseAllButton").click()
    assert not tree.isExpanded(index_of(tree, "Northwind"))
    assert environments.expanded() == frozenset()
    tree.expand(index_of(tree, "Northwind"))
    assert environments.expanded() == {estate["northwind"]}
    find(window, QPushButton, "expandAllButton").click()
    assert estate["sales"] in environments.expanded()
    second = MainWindow(presenter, EnvironmentPresenter(presenter.registry))
    qtbot.addWidget(second)
    tree2 = find(second, QTreeView, "envTree")
    assert tree2.isExpanded(index_of(tree2, "Sales"))
    assert tree2.isExpanded(index_of(tree2, "Northwind"))
    assert not tree2.isExpanded(index_of(tree2, "Contoso Bank"))


def test_dock_hides_and_the_header_button_brings_it_back(qtbot: QtBot, window: MainWindow) -> None:
    # INT-058: the header button opens the Environment Manager page and goes back.
    dock = dock_of(window)
    toggle = find(window, QToolButton, "environmentToggle")
    assert not dock.isVisible()
    assert not toggle.isChecked()
    toggle.click()
    qtbot.waitUntil(dock.isVisible)
    assert toggle.isChecked()
    toggle.click()
    qtbot.waitUntil(lambda: not dock.isVisible())
    assert not toggle.isChecked()


def test_menu_shows_leaf_actions_only_on_environments(window: MainWindow) -> None:
    dock = dock_of(window)
    tree = find(window, QTreeView, "envTree")
    leaf = dock.build_menu(index_of(tree, "UAT"))
    texts = [a.text() for a in leaf.actions() if not a.isSeparator()]
    assert texts == [
        "Connect…",
        "Disconnect",
        "Reconnect",
        "Refresh metadata",
        "View org details",
        "Set as source",
        "Set as target",
        "Open query editor",
        "Open scoped workspace",
        "Rename…",
        "Edit…",
        "Archive…",
    ]
    connect = leaf.actions()[0]
    assert not connect.isEnabled()
    assert connect.toolTip() == "Arrives with sign-in in 0.3.0."
    family = dock.build_menu(index_of(tree, "Sales"))
    assert [a.text() for a in family.actions()] == ["Add environment…", "Rename…", "Archive…"]
    assert dock.build_menu(index_of(tree, "Unassigned")).isEmpty()


def test_add_client_and_family_from_the_dock(
    window: MainWindow, fake_services: FakeServices, estate: dict[str, str]
) -> None:
    dock = dock_of(window)
    answers = iter(["Fabrikam", "Retail"])
    dock.ask_name = lambda *_args, **_kw: next(answers)  # type: ignore[method-assign]
    next(a for a in dock.add_menu().actions() if a.text() == "Client…").trigger()
    tree = find(window, QTreeView, "envTree")
    assert index_of(tree, "Fabrikam").isValid()
    fabrikam = next(
        c for c in fake_services.registry.list_clients() if c.display_name == "Fabrikam"
    )
    dock.run_action("add_family", NodeKind.CLIENT, fabrikam.id)
    assert index_of(tree, "Retail").isValid()


def test_add_environment_dialog_shows_the_production_rule(
    qtbot: QtBot, environments: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    dialog = EnvironmentDialog(environments, estate["sales"])
    qtbot.addWidget(dialog)
    add = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
    assert add.text() == "Add"
    assert not add.isEnabled()
    qtbot.keyClicks(dialog.findChild(QLineEdit, "envName"), "Second prod")
    assert add.isEnabled()
    kind = dialog.findChild(QComboBox, "envType")
    kind.setCurrentIndex(kind.findData(ExpectedType.PRODUCTION.value))
    rule = dialog.findChild(QLabel, "envRule")
    assert rule.text().startswith("⚠ Sales already has a production environment (PROD).")
    assert not rule.isHidden()
    assert not add.isEnabled()
    kind.setCurrentIndex(kind.findData(ExpectedType.SANDBOX.value))
    assert rule.isHidden()
    assert add.isEnabled()
    assert dialog.choice() == ("Second prod", ExpectedType.SANDBOX, None)


def test_add_environment_from_the_menu_adds_a_leaf(
    window: MainWindow, estate: dict[str, str]
) -> None:
    dock = dock_of(window)
    dock.ask_environment = lambda *_a, **_k: ("SIT", ExpectedType.SANDBOX, None)  # type: ignore[method-assign]
    dock.run_action("add_environment", NodeKind.FAMILY, estate["sales"])
    assert index_of(find(window, QTreeView, "envTree"), "SIT").isValid()


def test_archive_asks_first(
    window: MainWindow, fake_services: FakeServices, estate: dict[str, str]
) -> None:
    dock = dock_of(window)
    asked: list[str] = []
    dock.confirm = lambda text: asked.append(text) or False  # type: ignore[method-assign]
    dock.run_action("archive", NodeKind.ENVIRONMENT, estate["uat"])
    assert asked[0].startswith("Archive UAT?")
    assert fake_services.registry.get_environment(estate["uat"]).active
    dock.confirm = lambda _text: True  # type: ignore[method-assign]
    dock.run_action("archive", NodeKind.ENVIRONMENT, estate["uat"])
    assert not fake_services.registry.get_environment(estate["uat"]).active
    tree = find(window, QTreeView, "envTree")
    assert not index_of(tree, "UAT").isValid()
    find(window, QCheckBox, "showArchived").setChecked(True)
    assert index_of(tree, "UAT").isValid()


def test_selecting_an_environment_shows_details_and_sets_the_breadcrumb(
    qtbot: QtBot, window: MainWindow
) -> None:
    tree = find(window, QTreeView, "envTree")
    tree.setCurrentIndex(index_of(tree, "PROD"))
    assert find(window, QLabel, "nodeTitle").text() == "PROD"
    assert find(window, QLabel, "nodeBreadcrumb").text() == "Northwind / Sales / PROD"
    assert find(window, QLabel, "row_Write_access").text() == "Allowed"  # INT-148
    assert find(window, QPushButton, "addProfileButton").isEnabled() is False
    assert find(window, QLabel, "breadcrumb").text().startswith("Northwind / Sales / PROD")
    assert find(window, QLabel, "envActive").text() == "Active: Northwind / Sales / PROD"


def test_set_source_and_target_show_in_the_footer(
    window: MainWindow, estate: dict[str, str]
) -> None:
    dock = dock_of(window)
    dock.run_action("set_source", NodeKind.ENVIRONMENT, estate["prod"])
    dock.run_action("set_target", NodeKind.ENVIRONMENT, estate["uat"])
    assert find(window, QLabel, "envSource").text() == (
        "Source: Northwind / Sales / PROD · org ID not verified"
    )
    assert find(window, QLabel, "envTarget").text() == (
        "Target: Northwind / Sales / UAT · org ID not verified"
    )


def test_selecting_a_client_switches_the_recents(
    window: MainWindow, presenter: ShellPresenter
) -> None:
    presenter.open_workspace(presenter.create_workspace("Northwind Q4").workspace_id)
    window.refresh()
    table = find(window, QTableWidget, "recentTable")
    assert table.rowCount() == 1
    tree = find(window, QTreeView, "envTree")
    tree.setCurrentIndex(index_of(tree, "Contoso Bank"))
    assert table.rowCount() == 0
    assert find(window, QLabel, "recentTitle").text() == "Recent in Contoso Bank"
    tree.setCurrentIndex(index_of(tree, "Unassigned"))
    assert presenter.active_client is None
    assert find(window, QLabel, "recentTitle").text() == "Recent in Unassigned"


def test_tree_model_and_filter_pass_the_model_tester(
    qtmodeltester: ModelTester, environments: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    assert estate["sales"]
    model = EnvironmentTreeModel()
    model.set_nodes(environments.tree())
    qtmodeltester.check(model)
    proxy = EnvironmentFilter()
    proxy.setSourceModel(model)
    qtmodeltester.check(proxy)
    proxy.set_text("sal")
    qtmodeltester.check(proxy)
    assert proxy.rowCount() == 1
    model.set_nodes(environments.tree())
    qtmodeltester.check(proxy)
