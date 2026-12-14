"""INT-012, GUI-05: the shell under each of the four skins. Every interactive widget has a
name, Tab reaches every enabled action on the Home and Settings pages, and the window
draws."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.accessibility import unnamed_widgets, unreachable_by_tab
from tests.gui.harness.screenshots import render
from tests.gui.harness.services import FakeServices

SKINS = [Theme.STANDARD, Theme.DARK, Theme.HIGH_CONTRAST, Theme.GLASS]


@pytest.fixture
def presenter(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    acme = fake_services.registry.create_client("Acme Synthetic")
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(acme.id)
    shell.open_workspace(shell.create_workspace("Synthetic Q4").workspace_id)
    shell.select_client(None)
    shell.create_workspace("Loose import")
    shell.select_client(acme.id)
    yield shell
    shell.shutdown()


def _show(qtbot: QtBot, presenter: ShellPresenter, theme: Theme) -> MainWindow:
    presenter.set_theme(theme)
    window = MainWindow(presenter)
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    return window


def _go(qtbot: QtBot, window: MainWindow, key: str) -> None:
    button = window.findChild(QToolButton, f"nav_{key}")
    assert button is not None
    button.click()
    qtbot.waitUntil(lambda: window.current_page() == key)


@pytest.mark.parametrize("theme", SKINS, ids=lambda t: t.value)
def test_every_widget_is_named(qtbot: QtBot, presenter: ShellPresenter, theme: Theme) -> None:
    window = _show(qtbot, presenter, theme)
    assert window.skin.id.value == theme.value
    assert unnamed_widgets(window) == []
    _go(qtbot, window, "settings")
    assert unnamed_widgets(window) == []


@pytest.mark.parametrize("theme", SKINS, ids=lambda t: t.value)
def test_tab_reaches_every_action(qtbot: QtBot, presenter: ShellPresenter, theme: Theme) -> None:
    window = _show(qtbot, presenter, theme)
    assert unreachable_by_tab(window) == []
    _go(qtbot, window, "settings")
    assert unreachable_by_tab(window) == []


@pytest.mark.parametrize("theme", SKINS, ids=lambda t: t.value)
def test_window_draws(qtbot: QtBot, presenter: ShellPresenter, theme: Theme) -> None:
    window = _show(qtbot, presenter, theme)
    image = render(window, 1280, 800)
    assert image.width() == 1280
    colors = {image.pixel(x, y) for x in range(0, 1280, 64) for y in range(0, 800, 64)}
    assert len(colors) > 3
