"""INT-108: Map asks for a connected org with one card, and the Environment Manager's main
button says what it does (ENV-06, CON-04, MAP-01, GUI-01, GUI-05).

Venkat, Dec 17: "If they have not connected to any org yet by the time they get to Map they
need to create a connection. In the connection screen in the environment manager it just
says test connection the button label. It doesn't mean that will be the actual connection
which is what it is." He said "Build both".
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.infrastructure.registry.store import REGISTRY_FILE
from dataloaderpp.ui.connect_dialog import ConnectionController
from dataloaderpp.ui.connect_view import ConnectionBook, ConnectPresenter
from dataloaderpp.ui.environment_dock import EnvironmentDock
from dataloaderpp.ui.environments import (
    CONNECT_HINT,
    RECONNECT_HINT,
    EnvironmentPresenter,
    NodeKind,
)
from dataloaderpp.ui.mapping_page import CONNECT_TITLE, MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices
from tests.gui.test_connect_dialog import Rig, _connect_sf, rig  # noqa: F401 - the rig fixture
from tests.unit._connect_estate import FilePort
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _page(qtbot: QtBot, bench: Workbench, session: TargetSession | None) -> MappingPage:
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: session)
    made = MappingPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.choose_table(bench.table.id)
    made.show()
    qtbot.waitExposed(made)
    return made


def _find[W: QWidget](root: QWidget, kind: type[W], name: str) -> W:
    child = root.findChild(kind, name)
    assert child is not None, name
    return child


def test_with_no_connected_org_map_shows_one_connect_card(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench, None)
    assert _find(page, QLabel, "mapStartTitle").text() == CONNECT_TITLE
    assert CONNECT_TITLE == "Connect an org to see its fields"
    text = _find(page, QLabel, "mapStartText").text()
    assert "Northwind sandbox" in text
    connect = _find(page, QPushButton, "mapConnect")
    assert connect.isVisible()
    assert connect.text() == "Connect"
    assert connect.property("primary") is True
    assert not _find(page, QPushButton, "mapPickObject").isVisible()


def test_with_no_environment_picked_the_card_says_to_pick_one(
    qtbot: QtBot, bench: Workbench
) -> None:
    page = _page(qtbot, bench, None)
    page.set_environment(None, "")
    assert _find(page, QLabel, "mapStartTitle").text() == CONNECT_TITLE
    assert "Environment Manager" in _find(page, QLabel, "mapStartText").text()
    assert _find(page, QPushButton, "mapConnect").isVisible()


def test_with_a_connected_org_map_starts_with_the_object(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench, TargetSession(schema=Schema()))
    assert _find(page, QLabel, "mapStartTitle").text() == "Pick a Salesforce object to start"
    assert not _find(page, QPushButton, "mapConnect").isVisible()
    assert _find(page, QPushButton, "mapPickObject").isVisible()


def test_a_mapping_with_its_object_keeps_its_rows(qtbot: QtBot, bench: Workbench) -> None:
    """A saved mapping opened with no org still shows its rows, under the banner."""
    page = _page(qtbot, bench, None)
    page.presenter.set_object("Account", "insert")
    page.refresh()
    assert not _find(page, QPushButton, "mapConnect").isVisible()
    assert "isn't connected to an org yet" in page.presenter.banner()


def test_connect_asks_the_window_for_the_environment_manager(
    qtbot: QtBot, bench: Workbench
) -> None:
    page = _page(qtbot, bench, None)
    with qtbot.waitSignal(page.connectRequested, timeout=1000):
        _find(page, QPushButton, "mapConnect").click()


# The window: Connect on Map opens the Environment Manager and comes back after a sign-in


@pytest.fixture
def mapped(
    qtbot: QtBot, fake_services: FakeServices, bench: Workbench
) -> Iterator[tuple[Rig, MappingPage]]:
    """The connection rig's window, built with a Map page (its own workbench)."""
    port = FilePort(fake_services.data_dir / REGISTRY_FILE)
    uat = port.leaf()
    prod = port.leaf("PROD", ExpectedType.PRODUCTION)
    controller = ConnectionController(ConnectPresenter(ConnectionBook(port), port.client_of))
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(port.client.id)
    window = MainWindow(
        shell,
        EnvironmentPresenter(fake_services.registry, controller.presenter.book),
        mapping=MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: None),
        connections=controller,
    )
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    dock.expand_all()
    page = window.findChild(MappingPage)
    assert page is not None
    window.go("map")
    yield Rig(port, controller, window, dock, uat, prod, shell), page
    window.close()
    shell.shutdown()


def test_connect_on_map_goes_back_to_map_after_a_passed_sign_in(
    qtbot: QtBot, mapped: tuple[Rig, MappingPage]
) -> None:
    bed, page = mapped
    window: MainWindow = bed.window
    page.connectRequested.emit()
    assert window.current_page() == "environments"
    bed.dock.select(bed.uat.id)
    _connect_sf(qtbot, bed, bed.uat)
    qtbot.waitUntil(lambda: window.current_page() == "map", timeout=5000)


def test_a_failed_sign_in_stays_on_the_environment_manager(
    qtbot: QtBot, mapped: tuple[Rig, MappingPage]
) -> None:
    bed, page = mapped
    page.connectRequested.emit()
    bed.dock.select(bed.uat.id)
    bed.controller.finished.emit(bed.uat.id, False)
    assert bed.window.current_page() == "environments"


def test_going_elsewhere_first_forgets_the_way_back(
    qtbot: QtBot, mapped: tuple[Rig, MappingPage]
) -> None:
    bed, page = mapped
    page.connectRequested.emit()
    bed.window.go("home")
    bed.window.go("environments")
    bed.dock.select(bed.uat.id)
    _connect_sf(qtbot, bed, bed.uat)
    assert bed.window.current_page() == "environments"


def test_the_details_panel_says_what_the_main_button_does(qtbot: QtBot, rig: Rig) -> None:  # noqa: F811
    rig.window.go("environments")
    rig.dock.select(rig.uat.id)
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.uat.id)
    assert _find(rig.window, QPushButton, "detailMain").text() == "Connect…"
    hint = _find(rig.window, QLabel, "detailMainHint")
    assert hint.text() == CONNECT_HINT
    assert hint.isVisible()
    _connect_sf(qtbot, rig, rig.uat)
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.uat.id)
    assert _find(rig.window, QPushButton, "detailMain").text() == "Reconnect"
    assert _find(rig.window, QLabel, "detailMainHint").text() == RECONNECT_HINT
