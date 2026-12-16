"""The app's own icon and name (INT-089).

Venkat's B-Midnight art ships in ``ui/brand`` as PNGs from 16 to 512 px and an SVG. The
window icon carries every size, so Qt picks the right one for the Dock, Cmd-Tab, the taskbar,
Alt-Tab and the title bar; the header and About draw it at their own sizes, sharp on a
high-density screen. The packaged Mac bundle and Windows EXE take ``packaging/brand``'s ICNS
and ICO from the PyInstaller spec instead. Qt stays in the GUI package, so the headless CLI
never imports this module.
"""

from __future__ import annotations

import ctypes
import sys
from importlib.resources import files
from typing import Final

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication

APP_NAME: Final = "DataLoader++"
# The Mac bundle identifier (Venkat, Dec 16: "Use com.venkatviswa"); on Windows the same
# string is the taskbar ID, so a run from source groups under this icon, not Python's.
APP_ID: Final = "com.venkatviswa.dataloaderpp"
BRAND_SIZES: Final = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256, 512)
HEADER_PX: Final = 24
ABOUT_PX: Final = 64

_ICON: list[QIcon] = []


def app_icon() -> QIcon:
    """The icon at every bundled size, built once per process."""
    if not _ICON:
        icon = QIcon()
        folder = files("dataloaderpp.ui") / "brand"
        for size in BRAND_SIZES:
            pixmap = QPixmap()
            pixmap.loadFromData((folder / f"DLPP-{size}.png").read_bytes(), "PNG")
            icon.addPixmap(pixmap)
        _ICON.append(icon)
    return _ICON[0]


def brand_pixmap(size: int, ratio: float) -> QPixmap:
    """The icon at ``size`` logical pixels for a screen at ``ratio`` device pixels each."""
    side = round(size * ratio)
    pixmap = app_icon().pixmap(QSize(side, side))
    if pixmap.width() != side:
        pixmap = pixmap.scaled(side, side)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def name_the_app(app: QApplication) -> None:
    """Name the app DataLoader++ and give it the window icon, before any window opens. On
    a Mac run from source, Cmd-Tab shows this icon but keeps the name "Python": macOS takes
    the name from the program, so only the packaged bundle carries DataLoader++ there."""
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(app_icon())
    if sys.platform == "win32":
        _set_windows_app_id(APP_ID)


def _set_windows_app_id(app_id: str) -> None:  # pragma: no cover - Windows only
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)


__all__ = [
    "ABOUT_PX",
    "APP_ID",
    "APP_NAME",
    "BRAND_SIZES",
    "HEADER_PX",
    "app_icon",
    "brand_pixmap",
    "name_the_app",
]
