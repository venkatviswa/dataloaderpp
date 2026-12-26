"""INT-058: the Environment Manager as its own page, laid out as the Dec 15 concept
(reviews/2026-12-15-visual-redesign/02-Environment-Manager).

The presenter's rules are tested in tests/unit/test_ui_environments_view.py; these tests
check the page's parts, how you reach it and leave it, and that every skin can read it.
All names are synthetic.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDockWidget,
    QFrame,
    QLabel,
    QPushButton,
    QTabWidget,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.registry import AccessPolicy, Environment, ExpectedType
from dataloaderpp.ui.environment_dock import EnvironmentDetails, EnvironmentDock
from dataloaderpp.ui.environments import EnvironmentPresenter, NodeKind
from dataloaderpp.ui.environments_page import EnvironmentsPage
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import CHIP_TONES, SKINS, chip_colors, contrast_ratio
from tests.gui.harness.services import FakeServices


@pytest.fixture
def estate(fake_services: FakeServices) -> dict[str, str]:
    registry = fake_services.registry
    acme = registry.create_client("Acme Synthetic")
    sales = registry.create_family(acme.id, "Sales")
    prod = registry.create_environment(sales.id, "PROD", ExpectedType.PRODUCTION)
    uat = registry.create_environment(sales.id, "UAT", ExpectedType.SANDBOX)
    return {"acme": acme.id, "sales": sales.id, "prod": prod.id, "uat": uat.id}


@pytest.fixture
def window(
    qtbot: QtBot, fake_services: FakeServices, estate: dict[str, str]
) -> Iterator[MainWindow]:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(estate["acme"])
    win = MainWindow(shell, EnvironmentPresenter(fake_services.registry))
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    yield win
    shell.shutdown()


def find[T](win: QWidget, kind: type[T], name: str) -> T:
    widget = win.findChild(kind, name)
    assert widget is not None, name
    return widget


def _show(win: MainWindow, env: str) -> EnvironmentDock:
    win.go("environments")
    dock = find(win, EnvironmentDock, "environmentManager")
    dock.select(env)
    dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, env)
    return dock


def test_there_is_no_left_dock_and_the_page_holds_the_tree(window: MainWindow) -> None:
    assert window.findChild(QDockWidget, "environmentDock") is None
    page = find(window, EnvironmentsPage, "page_environments")
    assert page.isAncestorOf(find(window, EnvironmentDock, "environmentManager"))
    assert page.isAncestorOf(find(window, EnvironmentDetails, "nodeDetails"))
    window.go("environments")
    title = find(page, QLabel, "environmentsTitle")
    assert title.text() == "Environment Manager"
    assert title.property("role") == "pageTitle"
    assert find(page, QLabel, "environmentsMark").property("pageMark") is True
    add = find(page, QPushButton, "addEnvironmentButton")
    assert add.text() == "Add environment"
    assert add.property("primary") is True


def test_the_header_button_opens_the_page_and_goes_back(window: MainWindow) -> None:
    toggle = find(window, QToolButton, "environmentToggle")
    assert toggle.text() == "Environments"
    window.go("settings")
    toggle.click()
    page = find(window, EnvironmentsPage, "page_environments")
    assert page.isVisible()
    assert toggle.isChecked()
    toggle.click()
    assert not page.isVisible()
    assert find(window, QWidget, "page_settings").isVisible()
    assert not toggle.isChecked()


def test_the_context_pane_steps_aside_on_the_page(qtbot: QtBot, window: MainWindow) -> None:
    context = find(window, QDockWidget, "contextPane")
    assert context.isVisible()
    window.go("environments")
    qtbot.waitUntil(lambda: not context.isVisible())
    window.go("home")
    qtbot.waitUntil(context.isVisible)


def test_view_org_details_opens_the_page(window: MainWindow, estate: dict[str, str]) -> None:
    dock = find(window, EnvironmentDock, "environmentManager")
    dock.detailsRequested.emit(estate["uat"])
    assert find(window, EnvironmentsPage, "page_environments").isVisible()


def test_details_show_the_concepts_parts(window: MainWindow, estate: dict[str, str]) -> None:
    _show(window, estate["prod"])
    details = find(window, EnvironmentDetails, "nodeDetails")
    assert find(details, QLabel, "nodeTitle").text() == "PROD"
    assert find(details, QLabel, "nodeBreadcrumb").text() == "Acme Synthetic / Sales / PROD"
    chips = [find(details, QLabel, f"chip_{i}") for i in range(2)]
    assert [(c.text(), c.property("chip")) for c in chips] == [
        ("Production", "info"),
        ("Not verified", "neutral"),
    ]
    assert all(c.isVisible() for c in chips)
    tabs = find(details, QTabWidget, "detailTabs")
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Overview",
        "Sign-in profiles",
        "History",
    ]
    assert find(details, QLabel, "row_Write_access").text() == "Allowed"  # INT-148
    assert find(details, QFrame, "profileCard").isVisible()
    assert find(details, QLabel, "profileName").text() == "No sign-in profile yet"
    assert find(details, QPushButton, "detailSource").text() == "Set as source"
    assert find(details, QPushButton, "detailTarget").text() == "Set as target"
    more = find(details, QToolButton, "detailMore")
    assert more.accessibleName() == "More actions for PROD"
    assert more.text() == ""
    texts = [a.text() for a in more.menu().actions() if not a.isSeparator()]
    assert "Set as source" not in texts
    assert "Archive…" in texts
    note = find(details, QLabel, "envNoteText")
    assert note.text() == (
        "Loads to production need I understand this is a production load at approval."
    )
    assert note.isVisible()
    assert details.findChild(QPushButton, "envNote_allow_writes") is None


def _old_default(services: FakeServices, environment_id: str) -> None:
    """A production saved read-only by the default before INT-148."""
    store = services.registry._repo  # the test reaches the store to make an old row
    env = store.get_environment(environment_id)
    assert env is not None
    store.update_environment(
        parse_contract(
            Environment,
            env.model_dump() | {"access_policy": AccessPolicy.READ_ONLY, "access_chosen": False},
        )
    )


def test_a_production_left_read_only_offers_allow_writes_and_keep(
    window: MainWindow, fake_services: FakeServices, estate: dict[str, str]
) -> None:
    """INT-148, board 45: the note card's two buttons."""
    _old_default(fake_services, estate["prod"])
    _show(window, estate["prod"])
    details = find(window, EnvironmentDetails, "nodeDetails")
    note = find(details, QLabel, "envNoteText")
    assert note.text() == "Production can now be loaded. This one is still read-only."
    keep = find(details, QPushButton, "envNote_keep_read_only")
    assert keep.text() == "Keep read-only"
    keep.click()
    stored = fake_services.registry.get_environment(estate["prod"])
    assert stored.access_policy is AccessPolicy.READ_ONLY
    assert stored.access_chosen
    _old_default(fake_services, estate["prod"])
    _show(window, estate["prod"])
    allow = find(details, QPushButton, "envNote_allow_writes")
    assert allow.text() == "Allow writes"
    allow.click()
    assert fake_services.registry.get_environment(estate["prod"]).access_policy is (
        AccessPolicy.READ_WRITE
    )
    assert find(details, QLabel, "row_Write_access").text() == "Allowed"


def test_set_as_source_works_from_its_own_button(
    window: MainWindow, estate: dict[str, str]
) -> None:
    _show(window, estate["uat"])
    find(window, QPushButton, "detailSource").click()
    assert "UAT" in find(window, QLabel, "envSource").text()


def test_a_client_shows_no_chips_or_note(window: MainWindow, estate: dict[str, str]) -> None:
    window.go("environments")
    dock = find(window, EnvironmentDock, "environmentManager")
    dock.select(estate["acme"])
    dock.nodeSelected.emit(NodeKind.CLIENT.value, estate["acme"])
    details = find(window, EnvironmentDetails, "nodeDetails")
    assert details.findChild(QLabel, "chip_0") is None
    assert not find(details, QFrame, "envNote").isVisible()
    assert not find(details, QFrame, "profileCard").isVisible()


def test_add_environment_adds_to_the_selected_family(
    window: MainWindow, fake_services: FakeServices, estate: dict[str, str]
) -> None:
    dock = _show(window, estate["uat"])
    dock.ask_environment = lambda *_a, **_k: ("QA", ExpectedType.SANDBOX, None)  # type: ignore[method-assign]
    find(window, QPushButton, "addEnvironmentButton").click()
    names = [e.alias for e in fake_services.registry.list_environments(estate["sales"])]
    assert "QA" in names


def test_add_environment_without_a_family_opens_the_add_menu(
    qtbot: QtBot, window: MainWindow, estate: dict[str, str]
) -> None:
    window.go("environments")
    dock = find(window, EnvironmentDock, "environmentManager")
    dock.select(estate["acme"])
    page = find(window, EnvironmentsPage, "page_environments")
    shown: list[list[str]] = []
    page.show_menu = lambda menu: shown.append(  # type: ignore[method-assign]
        [a.text() for a in menu.actions() if not a.isSeparator()]
    )
    find(window, QPushButton, "addEnvironmentButton").click()
    assert shown
    assert any("Org family" in text for text in shown[0])


def test_tree_rows_carry_an_icon_per_kind(window: MainWindow) -> None:
    window.go("environments")
    dock = find(window, EnvironmentDock, "environmentManager")
    model = dock.tree.model()
    index = model.index(0, 0)
    assert isinstance(index.data(Qt.ItemDataRole.DecorationRole), QIcon)
    assert not index.data(Qt.ItemDataRole.DecorationRole).isNull()


@pytest.mark.parametrize("skin", list(SKINS.values()), ids=lambda s: s.id.value)
@pytest.mark.parametrize("tone", CHIP_TONES)
def test_chips_read_in_every_skin(skin: object, tone: str) -> None:
    foreground, background = chip_colors(skin, tone)  # type: ignore[arg-type]
    assert contrast_ratio(foreground, background) >= 4.5
