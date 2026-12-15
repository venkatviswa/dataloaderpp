"""The bundled Inter font and the application's base font (INT-056).

Inter 4.1 (SIL Open Font License 1.1, license text in ``ui/fonts/LICENSE.txt``) is
registered once with Qt's font database. When it cannot load, the application keeps the
platform's own interface font, with no error: the type scale works with either.
"""

from __future__ import annotations

from importlib.resources import files
from typing import Final

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget

from dataloaderpp.ui.design.tokens import BODY_PIXELS

FAMILY: Final = "Inter"
FILES: Final = (
    "Inter-Regular.ttf",
    "Inter-Italic.ttf",
    "Inter-Medium.ttf",
    "Inter-SemiBold.ttf",
    "Inter-Bold.ttf",
)
#: The body size in points at 96 dpi for the standard 14 px body text.
BODY_POINTS: Final = BODY_PIXELS * 72 / 96

_loaded: str | None = None
_tried = False


def load_fonts() -> str | None:
    """Register the bundled font files; returns the family name, or None when none loaded.
    Safe to call more than once."""
    global _loaded, _tried
    if _tried:
        return _loaded
    _tried = True
    folder = files("dataloaderpp.ui") / "fonts"
    for name in FILES:
        data = (folder / name).read_bytes()
        found = QFontDatabase.addApplicationFontFromData(data)
        if found >= 0 and FAMILY in QFontDatabase.applicationFontFamilies(found):
            _loaded = FAMILY
    return _loaded


def base_font(platform: QFont, family: str | None) -> QFont:
    """The application font: ``family`` when given (else the platform's), at the larger of
    the platform's size and the standard body size, so the user's scaling still applies."""
    font = QFont(platform)
    if family:
        font.setFamilies([family, *platform.families()])
    size = platform.pointSizeF()
    if size > 0:
        font.setPointSizeF(max(size, BODY_POINTS))
    return font


def apply(widget: QWidget) -> str | None:
    """Give one widget and its children the bundled font family at the application's size.

    The size stays the application's, so the user's font scale and the stylesheet's text
    roles (sized from the application font) agree. INT-056 uses this on the Data Explorer
    only until the new look is accepted; the other screens move to it with their own
    redesign intents, and then ``install`` takes over.
    """
    family = load_fonts()
    if family:
        font = QFont(QApplication.font())
        font.setFamilies([family, *font.families()])
        widget.setFont(font)
    return family


def install(app: QApplication) -> str | None:
    """Load the bundled font and make it the application font; returns the family used."""
    family = load_fonts()
    app.setFont(base_font(QApplication.font(), family))
    return family
