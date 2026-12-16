"""The bundled Lucide icons (INT-054) and how a skin recolors them.

The SVGs in this folder are Lucide 1.91.0, unchanged; see README.md and LICENSE beside
them. Each draws with ``currentColor``, so an icon is recolored by putting the skin's color
in its place before QtSvg renders it. An icon carries one pixmap per state: the text color
normally, the accent when its button is checked, and the disabled color.
"""

from __future__ import annotations

from functools import cache
from importlib.resources import files
from typing import Final

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

#: Every icon in the folder. Screens name icons only from this set.
NAMES: Final[frozenset[str]] = frozenset(
    {
        "activity",
        "arrow-left-right",
        "chart-column",
        "check",
        "chevron-down",
        "chevrons-down-up",
        "chevrons-up-down",
        "circle-check",
        "circle-help",
        "clipboard-list",
        "columns-3",
        "database",
        "download",
        "ellipsis",
        "filter",
        "folder-open",
        "house",
        "inbox",
        "lightbulb",
        "panel-left",
        "panel-left-close",
        "play",
        "plus",
        "redo-2",
        "refresh-cw",
        "save",
        "settings",
        "shield",
        "table-2",
        "trash-2",
        "undo-2",
        "upload",
        "wand-sparkles",
        "x",
        "zap",
        "search",
        "arrow-up-down",
        "file-text",
        "type",
        "hash",
        "calendar",
        "toggle-left",
        "key-round",
        "circle-dashed",
        "triangle-alert",
        "arrow-right",
        "layers",
        "building-2",
        "users",
        "server",
        "shield-check",
        "arrow-up",
        "arrow-down",
    }
)

#: The navigation rail's icon for each page (mockup 01's pages, top to bottom). A step's
#: icon is the one `home_view.STEP_ICONS` gives it (INT-087).
RAIL: Final[dict[str, str]] = {
    "home": "house",
    "data": "file-text",
    "profile": "chart-column",
    "query": "database",
    "prepare": "wand-sparkles",
    "privacy": "shield",
    "map": "arrow-left-right",
    "validate": "circle-check",
    "jobs": "upload",
    "quick_load": "zap",
    "advisor": "lightbulb",
    "settings": "settings",
}

#: The pixel size icons are drawn at; buttons show them at 16, the rail at 20.
SIZE: Final = 20
#: The rail's lighter line (INT-025): Lucide draws at 2; 1.75 reads finer at 20 px.
RAIL_STROKE: Final = 1.75
_STROKE: Final = 'stroke-width="2"'


@cache
def _source(name: str) -> str:
    if name not in NAMES:
        raise KeyError(f"No bundled icon named {name!r}.")
    return (files(__name__) / f"{name}.svg").read_text(encoding="utf-8")


def svg_bytes(name: str, color: str, *, stroke: float | None = None) -> bytes:
    """The icon's SVG with ``currentColor`` replaced by ``color`` (``#rrggbb``) and, when
    given, the line width replaced by ``stroke``."""
    text = _source(name).replace("currentColor", color)
    if stroke is not None:
        text = text.replace(_STROKE, f'stroke-width="{stroke:g}"')
    return text.encode("utf-8")


def _pixmap(name: str, color: str, size: int, stroke: float | None = None) -> QPixmap:
    ratio = 1.0
    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        ratio = max(1.0, screen.devicePixelRatio())
    pixels = round(size * ratio)
    image = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg_bytes(name, color, stroke=stroke)))
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, pixels, pixels))
    finally:
        painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def pixmap(name: str, color: str, size: int = SIZE) -> QPixmap:
    """One drawing of the icon in ``color``, for widgets that paint it themselves (INT-056:
    the grid header's type icons)."""
    return _pixmap(name, color, size)


def icon(
    name: str,
    color: str,
    *,
    checked: str | None = None,
    disabled: str | None = None,
    hover: str | None = None,
    size: int = SIZE,
    stroke: float | None = None,
) -> QIcon:
    """The icon in ``color``; ``checked`` colors it when its button is checked,
    ``hover`` while the pointer is over it and ``disabled`` when its button is disabled.
    ``stroke`` draws a lighter or heavier line than the bundled 2."""
    made = QIcon()
    on = checked or color

    def add(tint: str, mode: QIcon.Mode, state: QIcon.State) -> None:
        made.addPixmap(_pixmap(name, tint, size, stroke), mode, state)

    add(color, QIcon.Mode.Normal, QIcon.State.Off)
    add(on, QIcon.Mode.Normal, QIcon.State.On)
    add(hover or color, QIcon.Mode.Active, QIcon.State.Off)
    add(on, QIcon.Mode.Active, QIcon.State.On)
    if disabled is not None:
        for state in (QIcon.State.Off, QIcon.State.On):
            add(disabled, QIcon.Mode.Disabled, state)
    return made
