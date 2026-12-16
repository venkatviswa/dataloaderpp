"""INT-089: the app's own icon and name. Venkat's B-Midnight art ships with the package; the
window icon carries every size so each place picks its own; the header and About show it;
the packaging spec names the ICNS, the ICO, the bundle identifier and the display names."""

from __future__ import annotations

from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.branding import (
    APP_ID,
    APP_NAME,
    BRAND_SIZES,
    app_icon,
    brand_pixmap,
    name_the_app,
)
from dataloaderpp.ui.help_dialogs import AboutDialog
from dataloaderpp.ui.help_view import about_facts
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def window(qtbot: QtBot, fake_services: FakeServices) -> Iterator[MainWindow]:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    win = MainWindow(shell)
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    yield win
    shell.shutdown()


def test_every_size_of_the_art_ships_with_the_package() -> None:
    folder = files("dataloaderpp.ui") / "brand"
    assert BRAND_SIZES == (16, 20, 24, 32, 40, 48, 64, 96, 128, 256, 512)
    for size in BRAND_SIZES:
        assert (folder / f"DLPP-{size}.png").is_file(), size
    assert (folder / "DLPP.svg").is_file()


def test_the_window_icon_carries_every_size(qtbot: QtBot) -> None:
    icon = app_icon()
    assert not icon.isNull()
    sizes = {size.width() for size in icon.availableSizes()}
    assert set(BRAND_SIZES) <= sizes


def test_the_app_is_named_dataloader_plus_plus(qtbot: QtBot) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    name_the_app(app)
    assert app.applicationName() == APP_NAME == "DataLoader++"
    assert app.applicationDisplayName() == "DataLoader++"
    assert not app.windowIcon().isNull()
    assert APP_ID == "com.venkatviswa.dataloaderpp"


def test_a_pixmap_is_drawn_at_its_place_and_screen_scale(qtbot: QtBot) -> None:
    small = brand_pixmap(24, 1.0)
    sharp = brand_pixmap(24, 2.0)
    assert small.size() == QSize(24, 24)
    assert sharp.size() == QSize(48, 48)
    assert sharp.devicePixelRatio() == 2.0


def test_the_header_shows_the_icon_before_the_wordmark(window: MainWindow) -> None:
    logo = window.findChild(QLabel, "productIcon")
    mark = window.findChild(QLabel, "productMark")
    assert logo is not None
    assert mark is not None
    assert logo.isVisible()
    pixmap = logo.pixmap()
    assert pixmap.width() / pixmap.devicePixelRatio() == 24
    assert logo.geometry().right() < mark.geometry().left()


def test_about_shows_the_icon(qtbot: QtBot) -> None:
    about = AboutDialog(about_facts("0.4.0", "3.14.6", "6.12.1", "Linux"))
    qtbot.addWidget(about)
    icon = about.findChild(QLabel, "aboutIcon")
    assert icon is not None
    pixmap = icon.pixmap()
    assert pixmap.width() / pixmap.devicePixelRatio() == 64


def test_the_spec_gives_the_bundle_and_the_exe_their_icon_and_names() -> None:
    spec = (ROOT / "spikes" / "int002" / "dataloaderpp.spec").read_text(encoding="utf-8")
    assert "DLPP.icns" in spec
    assert "DLPP.ico" in spec
    assert 'BUNDLE_ID = "com.venkatviswa.dataloaderpp"' in spec
    assert 'NAME = "DataLoader++"' in spec
    assert '"CFBundleName": NAME' in spec
    assert '"CFBundleDisplayName": NAME' in spec
    assert "bundle_identifier=BUNDLE_ID" in spec
    assert "ProductName" in spec
    assert "FileDescription" in spec
    for name in ("DLPP.icns", "DLPP.ico"):
        assert (ROOT / "packaging" / "brand" / name).is_file(), name
