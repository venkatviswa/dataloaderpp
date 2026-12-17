"""INT-115: a client picker on Home, in step with the Environment Manager tree.

Venkat's hand test, Dec 17: "So where's the step to choose client ? It's always demo", then
"Add the picker". Home showed the active client's name but had no way to change it, and the
app always started on the first client by name.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QTreeView
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.environment_dock import ID_ROLE, EnvironmentDock
from dataloaderpp.ui.environments import EnvironmentPresenter
from dataloaderpp.ui.presenter import UNASSIGNED, ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices


class Estate:
    def __init__(self, window: MainWindow, services: FakeServices, acme: str, zenith: str):
        self.window = window
        self.services = services
        self.acme = acme
        self.zenith = zenith


@pytest.fixture
def estate(qtbot: QtBot, fake_services: FakeServices) -> Iterator[Estate]:
    s = fake_services
    acme = s.registry.create_client("Acme Synthetic").id
    zenith = s.registry.create_client("Zenith Synthetic").id
    presenter = ShellPresenter(
        s.registry,
        s.workspaces,
        s.preferences,
        loaded=s.preferences.load().preferences,
        environ={},
        tables=s.mappings,
        imports=s.imports,
    )
    presenter.select_client(acme)
    for client, name in ((acme, "Acme Q4"), (zenith, "Zenith pilot")):
        presenter.select_client(client)
        presenter.open_workspace(presenter.create_workspace(name).workspace_id)
    presenter.select_client(acme)
    win = MainWindow(
        presenter,
        EnvironmentPresenter(s.registry),
        data=DataPresenter(s.previews, s.profiles),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.go("home")
    yield Estate(win, s, acme, zenith)
    presenter.shutdown()


def _picker(window: MainWindow) -> QComboBox:
    picker = window.findChild(QComboBox, "homeClientPicker")
    assert picker is not None
    return picker


def _recent_names(window: MainWindow) -> list[str]:
    from PySide6.QtWidgets import QTableWidget

    table = window.findChild(QTableWidget, "recentTable")
    assert table is not None
    return [table.item(r, 0).text() for r in range(table.rowCount())]


def _tree_client(window: MainWindow) -> object:
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    tree = dock.findChild(QTreeView, "envTree")
    assert tree is not None
    return tree.currentIndex().data(ID_ROLE)


def test_home_has_a_picker_with_each_active_client(estate: Estate) -> None:
    picker = _picker(estate.window)
    assert picker.isVisible()
    assert picker.accessibleName() == "Client"
    items = [picker.itemText(i) for i in range(picker.count())]
    assert items[:3] == ["Acme Synthetic", "Zenith Synthetic", UNASSIGNED]
    assert items[-1] == "Add client…"
    assert picker.currentText() == "Acme Synthetic"


def test_picking_a_client_switches_home_and_the_tree(estate: Estate) -> None:
    window = estate.window
    assert "Acme Q4" in _recent_names(window)[0]
    picker = _picker(window)
    picker.setCurrentIndex(picker.findText("Zenith Synthetic"))
    QApplication.processEvents()
    assert window._presenter.active_client == estate.zenith
    assert "Zenith pilot" in _recent_names(window)[0]
    assert all("Acme" not in name for name in _recent_names(window))
    assert _tree_client(window) == estate.zenith
    recent = window.findChild(QLabel, "recentTitle")
    assert recent is not None
    assert recent.text() == "Recent in Zenith Synthetic"


def test_picking_in_the_tree_moves_the_picker(estate: Estate) -> None:
    window = estate.window
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    dock.select(estate.zenith)
    QApplication.processEvents()
    assert _picker(window).currentText() == "Zenith Synthetic"


def test_a_pick_is_remembered(estate: Estate) -> None:
    picker = _picker(estate.window)
    picker.setCurrentIndex(picker.findText("Zenith Synthetic"))
    QApplication.processEvents()
    assert estate.services.registry.last_client_key() == estate.zenith


def test_add_client_from_the_picker_adds_and_picks_it(estate: Estate) -> None:
    window = estate.window
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    dock.ask_name = lambda *_a, **_k: "Fabrikam Synthetic"  # type: ignore[method-assign]
    picker = _picker(window)
    picker.setCurrentIndex(picker.count() - 1)
    QApplication.processEvents()
    assert picker.currentText() == "Fabrikam Synthetic"
    assert window._presenter.active_client is not None
    assert window._presenter.active_label() == "Fabrikam Synthetic"


def test_a_cancelled_add_client_keeps_the_pick(estate: Estate) -> None:
    window = estate.window
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    dock.ask_name = lambda *_a, **_k: ""  # type: ignore[method-assign]
    picker = _picker(window)
    picker.setCurrentIndex(picker.count() - 1)
    QApplication.processEvents()
    assert picker.currentText() == "Acme Synthetic"
    assert window._presenter.active_client == estate.acme
