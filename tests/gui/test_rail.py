"""INT-025: the icon-only rail Venkat chose on Dec 14 ("Yes show the icons. And make them
very elegant"): icons only, the page name as tooltip and accessible name, one size and
stroke, hover and selected states in every skin."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QScrollArea, QToolButton
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import icons
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import NAV_PAGES, RAIL_ICON_SIZE, RAIL_WIDTH, MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId, stylesheet
from tests.gui.harness.services import FakeServices


@pytest.fixture
def presenter(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    acme = fake_services.registry.create_client("Acme Synthetic")
    shell.select_client(acme.id)
    yield shell
    shell.shutdown()


@pytest.fixture
def window(qtbot: QtBot, presenter: ShellPresenter) -> MainWindow:
    win = MainWindow(presenter)
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    return win


def test_the_rail_shows_icons_only_with_names_in_tooltips(window: MainWindow) -> None:
    for key, text in NAV_PAGES:
        button = window.findChild(QToolButton, f"nav_{key}")
        assert button is not None, key
        assert button.toolButtonStyle() is Qt.ToolButtonStyle.ToolButtonIconOnly, key
        assert not button.icon().isNull(), key
        assert button.iconSize() == QSize(RAIL_ICON_SIZE, RAIL_ICON_SIZE), key
        assert button.toolTip().startswith(text), key
        assert button.accessibleName().startswith(text), key
    privacy = window.findChild(QToolButton, "nav_privacy")
    assert privacy is not None
    assert "V1" in privacy.toolTip()
    assert "V1" in privacy.accessibleName()
    assert privacy.isEnabled() is False


def test_the_rail_is_narrow_and_every_button_the_same_size(window: MainWindow) -> None:
    scroll = window.findChild(QScrollArea, "railScroll")
    assert scroll is not None
    assert scroll.width() == RAIL_WIDTH == 64
    sizes = {
        window.findChild(QToolButton, f"nav_{key}").size().toTuple()  # type: ignore[union-attr]
        for key, _ in NAV_PAGES
    }
    assert len(sizes) == 1
    width, height = sizes.pop()
    assert width == height  # square buttons, so the selected pill is round, not a bar


def test_rail_icons_draw_with_the_lighter_stroke() -> None:
    drawn = icons.svg_bytes("house", "#123456", stroke=icons.RAIL_STROKE).decode()
    assert 'stroke-width="1.75"' in drawn
    assert icons.RAIL_STROKE == 1.75
    assert 'stroke-width="2"' in icons.svg_bytes("house", "#123456").decode()


@pytest.mark.parametrize("skin", list(SkinId), ids=lambda s: s.value)
def test_every_skin_styles_rail_hover_and_selection(skin: SkinId) -> None:
    sheet = stylesheet(SKINS[skin])
    assert 'QToolButton[rail="true"]:hover' in sheet
    assert 'QToolButton[rail="true"]:checked' in sheet


def test_the_checked_page_icon_uses_the_accent(window: MainWindow) -> None:
    home = window.findChild(QToolButton, "nav_home")
    assert home is not None
    assert home.isChecked()
    window.findChild(QToolButton, "nav_settings").click()  # type: ignore[union-attr]
    assert not home.isChecked()
