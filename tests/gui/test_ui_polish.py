"""INT-054: the polish pass on the real window: Fusion under the stylesheet, rail icons,
the table look, empty states, and Home, Data and Prepare fitting 1,440 by 900 with the
Environment Manager and the context pane open, in every skin."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QListWidget,
    QTableView,
    QTableWidget,
    QToolButton,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui import components
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.mapping_view import MappingPresenter
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import NAV_PAGES, MainWindow
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.harness.services import FakeServices

CSV = b"Legacy_Id,Name,BillingState\n" + b"".join(
    f"NW-{i},Account number {i} Holdings with a long name,VA\n".encode() for i in range(1, 30)
)
WIDTH = 1440


@pytest.fixture
def shell(fake_services: FakeServices, tmp_path: Path) -> Iterator[ShellPresenter]:
    client = fake_services.registry.create_client("Acme Synthetic")
    workspace = fake_services.workspaces.create(client.id, "Q4 migration").workspace
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
    presenter = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    presenter.select_client(client.id)
    presenter.open_workspace(workspace.id)
    yield presenter
    presenter.shutdown()


def _no_target(_environment_id: str, _sign_in: bool) -> None:
    return None


def _screen_holds(win: MainWindow, width: int) -> bool:
    """Whether the window's screen has room for ``width``: a platform window manager keeps
    a window inside its screen, so on a smaller screen only the minimum size is checked."""
    screen = win.screen()
    return screen is None or screen.availableGeometry().width() >= width


def _window(qtbot: QtBot, shell: ShellPresenter, services: FakeServices) -> MainWindow:
    win = MainWindow(
        shell,
        data=DataPresenter(services.previews, services.profiles),
        prepare=PreparePresenter(services.previews, services.recipes),
        mapping=MappingPresenter(services.mappings, services.previews, _no_target),
        validation=ValidationPresenter(
            services.validation, services.mappings, services.previews, _no_target, services.exports
        ),
    )
    qtbot.addWidget(win)
    win.resize(WIDTH, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


@pytest.fixture
def window(qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    return _window(qtbot, shell, fake_services)


def test_the_app_draws_with_fusion_under_the_stylesheet(window: MainWindow) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    assert app.style().name().lower() == "fusion"


def test_every_rail_button_has_an_icon_and_keeps_its_text(window: MainWindow) -> None:
    for key, text in NAV_PAGES:
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None, key
        assert not button.icon().isNull(), key
        assert button.text().startswith(text)


def test_tables_and_lists_use_the_shared_look(window: MainWindow) -> None:
    for name in ("recentTable", "dataGrid", "previewTable"):
        view = window.findChild(QTableView, name) or window.findChild(QTableWidget, name)
        assert view is not None, name
        assert not view.showGrid(), name
        assert isinstance(view.itemDelegate(), components.RowDelegate), name


def test_empty_views_say_so(window: MainWindow) -> None:
    unassigned = window.findChild(QListWidget, "unassignedList")
    assert unassigned is not None
    empty = unassigned.findChild(components.EmptyState)
    assert empty is not None
    assert empty.isVisible()
    assert empty.title()


@pytest.mark.parametrize("theme", [Theme.STANDARD, Theme.DARK, Theme.HIGH_CONTRAST, Theme.GLASS])
def test_the_work_pages_fit_1440_with_both_panes_open(
    qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices, theme: Theme
) -> None:
    shell.set_theme(theme)
    win = _window(qtbot, shell, fake_services)
    for key in ("home", "data", "prepare", "map", "validate"):
        win.go(key)
        if key == "prepare":
            page = win.findChild(PreparePage, "preparePage")
            assert page is not None
            page.add_step("trim", "Name")
        QApplication.processEvents()
        assert win.minimumSizeHint().width() <= WIDTH, key
        if not _screen_holds(win, WIDTH):
            continue  # INT-067: the Mac runner's screen is narrower than 1440 points
        assert win.width() == WIDTH, key
        clipped = [
            button.objectName()
            for button in win.findChildren(QAbstractButton)
            if button.isVisible() and button.width() < button.minimumSizeHint().width()
        ]
        assert clipped == [], key
