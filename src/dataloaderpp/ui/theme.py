"""Applies a skin from `ui.skins` to Qt (INT-012): a palette and one stylesheet, set on the
window rather than the whole application, and what the desktop asks for (dark, more
contrast).

INT-054: the application draws with Qt's Fusion style, so no widget falls back to the
platform's own look under the stylesheet; headings follow the window font; and every icon
named through `ui.components` is redrawn in the skin's colors.

INT-055: one application event filter bands every table and tree and gives every drop-down
list the stylesheet's rows in a frameless popup, so widgets made later (dialogs, pages built
on demand) get the same look; check boxes draw a tick from a small SVG written per skin.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QLabel,
    QStyledItemDelegate,
    QTableView,
    QTreeView,
    QWidget,
)

from dataloaderpp.ui import icons
from dataloaderpp.ui.components import BUTTON_ICON, ICON_PROPERTY, RowDelegate
from dataloaderpp.ui.grid.bars import BarListDelegate, DistributionBar, MetricBar
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.grid.delegates import GridDelegate
from dataloaderpp.ui.grid.header import GridHeader
from dataloaderpp.ui.home_widgets import StepTracker, TrackerColors
from dataloaderpp.ui.skins import Skin, stylesheet

#: The Qt style every widget draws with under the stylesheet.
STYLE = "Fusion"
#: The point size headings scale from when the window font gives none (pixel-sized fonts).
DEFAULT_POINT_SIZE = 10.0


#: The page mark's icon size beside a page title (INT-056).
PAGE_MARK_ICON = 20

#: A property a view sets to keep plain rows (none does today; kept for lists of items).
NO_BANDING = "noBanding"
_POLISHED = "dlppPolished"
#: Lucide's check mark, drawn in the skin's text-on-accent color.
_TICK = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" '
    'fill="none" stroke="{color}" stroke-width="3.2" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>'
)
_tick_folder: Path | None = None


def band(view: QAbstractItemView) -> None:
    """Alternate row colors on a table or tree, unless it asked for plain rows."""
    if isinstance(view, (QTableView, QTreeView)) and not view.property(NO_BANDING):
        view.setAlternatingRowColors(True)


def polish_combo(combo: QComboBox) -> None:
    """Give a drop-down list the stylesheet's rows (hover, selected, padding) and a popup
    with no platform frame or shadow; the stylesheet draws its thin border and corners."""
    if combo.property(_POLISHED):
        return
    combo.setProperty(_POLISHED, True)
    # Qt gives a drop-down Tab focus alone on macOS, so Tab skips it there (INT-067).
    if combo.focusPolicy() & Qt.FocusPolicy.StrongFocus != Qt.FocusPolicy.StrongFocus:
        combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    combo.setItemDelegate(QStyledItemDelegate(combo))
    view = combo.view()
    view.setFrameShape(QFrame.Shape.NoFrame)
    popup = view.window()
    if popup is combo.window():
        return
    popup.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    popup.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
    # Rounded corners need a see-through window; X11 without a compositor paints that
    # black, so there the popup stays square.
    if QGuiApplication.platformName() != "xcb":
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)


class _Polisher(QObject):
    """Bands tables and trees and polishes drop-downs as Qt first shows them."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Polish:
            if isinstance(watched, QAbstractItemView):
                band(watched)
            elif isinstance(watched, QComboBox):
                polish_combo(watched)
        return False


_polisher: _Polisher | None = None


def use_fusion() -> None:
    """Draw the whole application with Fusion, let Tab reach every control and install the
    polisher; once is enough, and it is safe to repeat."""
    global _polisher
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    if app.style().name().lower() != STYLE.lower():
        app.setStyle(STYLE)
    # macOS tabs between text fields only unless the person turns on keyboard navigation;
    # every control is reachable by Tab here on every platform (NFR accessibility, INT-067).
    app.styleHints().setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    if _polisher is None:
        _polisher = _Polisher(app)
        app.installEventFilter(_polisher)


def tick_image(color: str) -> str:
    """The path of a tick SVG in ``color``, written once per color in a private folder."""
    global _tick_folder
    if _tick_folder is None:
        _tick_folder = Path(tempfile.mkdtemp(prefix="dlpp-ui-"))
    path = _tick_folder / f"check-{color.lstrip('#')}.svg"
    if not path.exists():
        path.write_text(_TICK.format(color=color), encoding="utf-8")
    return path.as_posix()


def desktop_preferences() -> tuple[bool, bool]:
    """``(dark, high_contrast)`` as the desktop reports them; both False when unknown."""
    hints = QGuiApplication.styleHints()
    dark = hints.colorScheme() == Qt.ColorScheme.Dark
    high_contrast = hints.accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast
    return dark, high_contrast


def palette(skin: Skin) -> QPalette:
    t = skin.tokens
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.window,
        QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.panel,
        QPalette.ColorRole.AlternateBase: t.window,
        QPalette.ColorRole.Text: t.text,
        QPalette.ColorRole.Button: t.panel,
        QPalette.ColorRole.ButtonText: t.text,
        QPalette.ColorRole.Highlight: t.accent,
        QPalette.ColorRole.HighlightedText: t.accent_text,
        QPalette.ColorRole.Link: t.accent,
        QPalette.ColorRole.PlaceholderText: t.muted,
        QPalette.ColorRole.ToolTipBase: t.panel,
        QPalette.ColorRole.ToolTipText: t.text,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.disabled))
    return pal


def apply_to(widget: QWidget, skin: Skin) -> None:
    """Set the skin's palette and stylesheet on ``widget`` and recolor every icon in it."""
    use_fusion()
    size = widget.font().pointSizeF()
    widget.setPalette(palette(skin))
    widget.setStyleSheet(
        stylesheet(
            skin,
            base_pt=size if size > 0 else DEFAULT_POINT_SIZE,
            check_image=tick_image(skin.tokens.accent_text),
        )
    )
    recolor(widget, skin)


def apply_app_palette(skin: Skin) -> None:
    """The skin's palette for the whole app (INT-102). Dialogs are windows of their own and
    style sheets fill the roles they don't set (link colors among them) from the app's
    palette, which is otherwise the desktop's: dark-mode black under a light skin's text."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setPalette(palette(skin))


def _recolor_icon(item: QWidget, skin: Skin) -> None:
    """Redraw one widget's named icon: a button's, a page mark's or a search box's lens."""
    t = skin.tokens
    name = item.property(ICON_PROPERTY)
    if isinstance(name, str) and isinstance(item, QAbstractButton):
        if item.property("rail"):
            # INT-025: the rail's icons rest in the muted tone, darken on hover and
            # take the accent when their page is shown, with the lighter line.
            item.setIcon(
                icons.icon(
                    name,
                    t.muted,
                    checked=t.accent,
                    hover=t.text,
                    disabled=t.disabled,
                    size=icons.SIZE,
                    stroke=icons.RAIL_STROKE,
                )
            )
            item.setIconSize(QSize(icons.SIZE, icons.SIZE))
        else:
            color = t.accent_text if item.property("primary") else t.text
            item.setIcon(
                icons.icon(name, color, checked=t.accent, disabled=t.disabled, size=BUTTON_ICON)
            )
            item.setIconSize(QSize(BUTTON_ICON, BUTTON_ICON))
    elif isinstance(name, str) and isinstance(item, QLabel) and item.property("pageMark"):
        item.setPixmap(icons.pixmap(name, t.accent, PAGE_MARK_ICON))
    elif isinstance(name, str) and isinstance(item, QLabel) and item.property("inlineIcon"):
        item.setPixmap(icons.pixmap(name, t.muted, BUTTON_ICON))


def recolor(root: QWidget, skin: Skin) -> None:
    """Redraw the icons under ``root``, the tables' selected-row bar and the redesigned
    grid's header, cells and bars in the skin's colors."""
    t = skin.tokens
    grid_colors = GridColors.for_skin(skin)
    tracker_colors = TrackerColors.for_skin(skin)
    for item in [root, *root.findChildren(QWidget)]:
        _recolor_icon(item, skin)
        if isinstance(item, QComboBox):
            polish_combo(item)
        if isinstance(item, QAbstractItemView):
            band(item)
            delegate = item.itemDelegate()
            if isinstance(delegate, RowDelegate):
                delegate.set_accent(t.accent)
            # INT-056: the redesigned grid and the inspector's bars paint in the skin.
            if isinstance(delegate, (GridDelegate, BarListDelegate)):
                delegate.set_colors(grid_colors)
        if isinstance(item, (GridHeader, MetricBar, DistributionBar)):
            item.set_colors(grid_colors)
        # INT-057: Home's step tracker.
        if isinstance(item, StepTracker):
            item.set_colors(tracker_colors)
