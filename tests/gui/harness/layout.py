"""Layout checks at exact window sizes on every platform (INT-073, GUI-02, GUI-05).

A top-level window is fitted to its screen by the platform: the Windows CI screen is 1,024
pixels wide and the macOS runner's is narrower than 1,440 points, so a window asked for a
supported size there gets a smaller one, and Windows says so with a geometry notice that
the GUI harness ignores. A check made on that window would test the wrong size, or be
skipped.

``hosted`` sidesteps the screen: the main window becomes a child of a small top-level
scroll area and is fixed at the size asked for. A child widget is never fitted by the
platform, so its layout runs at exactly that size, with the platform's own fonts and
style. ``clipped`` then names every visible button that got less room than it needs, or
that runs past the window's edge outside a scroll area.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QAbstractButton, QAbstractScrollArea, QScrollArea, QWidget
from pytestqt.qtbot import QtBot

#: The screen sizes Profile D names for every screen (docs/standards/profile-d-desktop.md).
SUPPORTED_SIZES: Final[tuple[tuple[int, int], ...]] = ((1280, 800), (1440, 900), (1920, 1080))
#: The host's own size: small enough for any CI screen.
_HOST: Final = (800, 600)


def hosted(qtbot: QtBot, window: QWidget, size: tuple[int, int]) -> QScrollArea:
    """Show ``window`` at exactly ``size`` inside a small top-level host, and return it."""
    host = QScrollArea()
    host.setObjectName("layoutHost")
    host.setAccessibleName("Layout check host")
    host.setWidgetResizable(False)
    host.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    host.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    qtbot.addWidget(host)
    host.setWidget(window)  # a child now, so the platform never fits it to the screen
    resize(window, size)
    host.resize(*_HOST)
    host.show()
    qtbot.waitExposed(host)
    return host


def resize(window: QWidget, size: tuple[int, int]) -> None:
    """Fix a hosted window at another size."""
    window.setFixedSize(*size)
    window.updateGeometry()


def _in_scroll_area(widget: QWidget, window: QWidget) -> bool:
    parent = widget.parentWidget()
    while parent is not None and parent is not window:
        if isinstance(parent, QAbstractScrollArea):
            return True
        parent = parent.parentWidget()
    return False


def clipped(window: QWidget) -> list[str]:
    """Visible buttons with less room than their minimum size, or cut by the window edge."""
    edge = QRect(0, 0, window.width(), window.height())
    found: list[str] = []
    for button in window.findChildren(QAbstractButton):
        if not button.isVisibleTo(window):
            continue
        # A layout never gives a widget more than its maximum, so neither does this check:
        # the style sheet sizes a tool button 3 px taller than its own box (INT-073) and
        # caps it with max-height to line up with the push buttons beside it.
        need = button.minimumSizeHint().boundedTo(button.maximumSize())
        name = button.objectName() or button.text() or type(button).__name__
        if button.width() < need.width() or button.height() < need.height():
            found.append(
                f"{name}: {button.width()}x{button.height()}, needs {need.width()}x{need.height()}"
            )
            continue
        if _in_scroll_area(button, window):
            continue
        place = QRect(button.mapTo(window, button.rect().topLeft()), button.size())
        if not edge.contains(place):
            found.append(f"{name}: past the window edge")
    return found
