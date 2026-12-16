"""The shared parts of every screen (INT-054): labels, buttons, cards, the empty-state
overlay for item views and the row delegate for tables.

Screens build from these so the look stays one look: a pill button, a card panel and a
table read the same on Home, Data, Prepare and the screens still to come. Colors come
from the stylesheet (`ui.skins`); icons are recolored when the skin changes
(`ui.theme.apply_to` finds every widget that names an icon).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, cast, override

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSize,
    Qt,
    SignalInstance,
)
from PySide6.QtGui import QFontMetrics, QHelpEvent, QKeyEvent, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QFrame,
    QLabel,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.preferences import GridDensity
from dataloaderpp.ui.design.tokens import row_height

#: The dynamic property naming a widget's Lucide icon; the theme recolors it.
ICON_PROPERTY: Final = "iconName"
#: Row height for every table, in pixels: room for the text and the 4 px padding. This is
#: the comfortable height; compact takes 8 px off it (INT-075).
ROW_HEIGHT: Final = 32
#: The property that keeps a grid's comfortable row height, so a density change finds it.
COMFORTABLE_ROW: Final = "comfortableRow"
#: The application property that holds the grid density for every window.
DENSITY_PROPERTY: Final = "gridDensity"
#: Compact rows keep at least this much room around one line of text.
_TEXT_ROOM: Final = 8
#: The selected row's bar at the left edge, in pixels.
BAR_WIDTH: Final = 3
#: Icon size on buttons, in pixels.
BUTTON_ICON: Final = 16

type _Index = QModelIndex | QPersistentModelIndex


def named[W: QWidget](widget: W, name: str, accessible: str | None = None) -> W:
    widget.setObjectName(name)
    if accessible:
        widget.setAccessibleName(accessible)
    return widget


def label(text: str, name: str, role: str | None = None) -> QLabel:
    """A label; ``role`` is muted, small, heading, title or warning."""
    widget = named(QLabel(text), name)
    if role:
        widget.setProperty("role", role)
    return widget


def set_icon(widget: QWidget, name: str) -> None:
    """Name the widget's icon; `ui.theme` draws it in the current skin's colors."""
    widget.setProperty(ICON_PROPERTY, name)


def button(
    text: str,
    name: str,
    *,
    primary: bool = False,
    flat: bool = False,
    icon: str | None = None,
    accessible: str | None = None,
) -> QPushButton:
    """A pill button: plain, ``primary`` (filled accent) or ``flat`` (a link-like action)."""
    widget = named(QPushButton(text), name, accessible)
    if primary:
        widget.setProperty("primary", True)
    if flat:
        widget.setProperty("flat", True)
    if icon:
        set_icon(widget, icon)
        _draw_now(widget, icon)
    return widget


def icon_button(icon: str, name: str, accessible: str) -> QPushButton:
    """A button that shows only an icon; its name doubles as its tooltip."""
    widget = button("", name, icon=icon, accessible=accessible)
    widget.setProperty("iconOnly", True)
    widget.setToolTip(accessible)
    return widget


def key_text(key: str) -> str:
    """A key as this computer writes it: Ctrl+S here, Cmd-S (as a symbol) on a Mac."""
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)


class _KeyInTooltip(QObject):
    """Puts the key back when a page later changes the tooltip's words (INT-083)."""

    def __init__(self, widget: QWidget, key: str) -> None:
        super().__init__(widget)
        self._suffix = f"({key_text(key)})"
        widget.installEventFilter(self)

    def apply(self, widget: QWidget) -> None:
        tip = widget.toolTip()
        if tip.endswith(self._suffix):
            return
        words = tip or widget.accessibleName() or getattr(widget, "text", str)()
        widget.setToolTip(f"{words} {self._suffix}".strip())

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTipChange and isinstance(watched, QWidget):
            self.apply(watched)
        return False


def name_key(widget: QWidget, key: str) -> None:
    """Add the key to the widget's tooltip, keeping its words, now and after the page
    changes them (INT-083)."""
    _KeyInTooltip(widget, key).apply(widget)


def _press(button: QAbstractButton) -> None:
    """What a shortcut does: the same as a click. Tests replace this to watch it."""
    button.click()


def add_key(
    owner: QWidget, key: str, action: Callable[[], object], *, focused: bool = False
) -> QShortcut:
    """A key that runs ``action`` while ``owner`` shows (INT-083, INT-084). With
    ``focused`` it works only while the focus is in ``owner``. Every key the app binds goes
    through here, ``add_shortcut`` or a window action, so the shortcut sheet can list it."""
    shortcut = QShortcut(QKeySequence(key), owner)
    if focused:
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    shortcut.activated.connect(action)
    return shortcut


class _EnterOpens(QObject):
    """Turns Enter on a list or table into its "activated" signal (INT-082, INT-083)."""

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress or not isinstance(watched, QAbstractItemView):
            return False
        key = cast(QKeyEvent, event).key()
        if key not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return False
        if watched.state() == QAbstractItemView.State.EditingState:
            return False
        index = watched.currentIndex()
        if index.isValid():
            watched.activated.emit(index)
        return True


def open_on_enter(view: QAbstractItemView) -> None:
    """Enter opens the current row, as a double-click does. A Mac's list views don't treat
    Enter as "open", so the app handles the key itself, the same way on every platform."""
    view.installEventFilter(_EnterOpens(view))


def add_shortcut(button: QAbstractButton, *keys: str, scope: QWidget | None = None) -> None:
    """Keys that press ``button`` (INT-083). The first key goes in its tooltip.

    With no ``scope`` a key works anywhere in the window while the button can be seen and
    used, so a page that is not showing never answers. With a ``scope`` it works only while
    the focus is in that widget, and still only while the button can be seen and used.
    """
    for key in keys:
        shortcut = QShortcut(QKeySequence(key), scope or button)
        if scope is not None:
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(
            lambda b=button: _press(b) if b.isVisible() and b.isEnabled() else None
        )
    if keys:
        name_key(button, keys[0])


def _draw_now(widget: QWidget, icon: str) -> None:
    """A first drawing in neutral colors, replaced when the window applies its skin."""
    from dataloaderpp.ui import icons

    if isinstance(widget, QPushButton):
        widget.setIcon(icons.icon(icon, "#555d6b"))
        widget.setIconSize(QSize(BUTTON_ICON, BUTTON_ICON))


def card(name: str | None = None, accessible: str | None = None) -> QFrame:
    """A card panel: the panel color, a hairline border and round corners."""
    frame = QFrame()
    if name:
        named(frame, name, accessible)
    frame.setProperty("panel", True)
    return frame


class EmptyState(QWidget):
    """Words over an item view while it has no rows: what the space is for and how to
    fill it. It lies on the view's viewport, takes no clicks and never takes focus."""

    def __init__(self, view: QAbstractItemView, title: str, hint: str = "") -> None:
        super().__init__(view.viewport())
        self.setObjectName("emptyState")
        self.setProperty("emptyState", True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._view = view
        self._model: QAbstractItemModel | None = None
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 16, 16, 16)
        column.addStretch(1)
        self._title = label(title, "emptyTitle", "heading")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setWordWrap(True)
        self._hint = label(hint, "emptyHint", "muted")
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setWordWrap(True)
        self._hint.setVisible(bool(hint))
        column.addWidget(self._title)
        column.addWidget(self._hint)
        column.addStretch(1)
        view.viewport().installEventFilter(self)
        view.installEventFilter(self)
        self._watch()

    def title(self) -> str:
        return self._title.text()

    def set_text(self, title: str, hint: str = "") -> None:
        self._title.setText(title)
        self._hint.setText(hint)
        self._hint.setVisible(bool(hint))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and watched is self._view.viewport():
            self.setGeometry(self._view.viewport().rect())
        elif watched is self._view and event.type() in (QEvent.Type.Show, QEvent.Type.Polish):
            self._watch()
        return False

    def _watch(self) -> None:
        model = self._view.model()
        if model is not self._model:
            if self._model is not None:
                for signal in self._signals(self._model):
                    signal.disconnect(self.refresh)
            self._model = model
            if model is not None:
                for signal in self._signals(model):
                    signal.connect(self.refresh)
        self.refresh()

    @staticmethod
    def _signals(model: QAbstractItemModel) -> tuple[SignalInstance, ...]:
        return (model.rowsInserted, model.rowsRemoved, model.modelReset, model.layoutChanged)

    def refresh(self, *_args: object) -> None:
        """Show over an empty view, hide once it has a row."""
        model = self._model
        empty = model is None or model.rowCount() == 0
        self.setGeometry(self._view.viewport().rect())
        self.setVisible(empty)
        if empty:
            self.raise_()


def attach_empty_state(view: QAbstractItemView, title: str, hint: str = "") -> EmptyState:
    """Put an empty state on ``view``; it follows the view's model, also one set later."""
    empty = EmptyState(view, title, hint)
    original = view.setModel

    def set_model(model: QAbstractItemModel | None) -> None:
        original(model)
        empty._watch()

    view.setModel = set_model  # type: ignore[method-assign]
    return empty


def _plain(index: QPersistentModelIndex) -> QModelIndex:
    model = index.model()
    if model is None:
        return QModelIndex()
    return model.index(index.row(), index.column(), index.parent())


class RowDelegate(QStyledItemDelegate):
    """Tables' cells: one line, clamped with an ellipsis and the full text as a tooltip;
    the selected row gets a bar at its left edge on top of the stylesheet's tint."""

    def __init__(self, view: QAbstractItemView, accent: str = "#2457d6") -> None:
        super().__init__(view)
        self._accent = accent

    def set_accent(self, color: str) -> None:
        self._accent = color

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected and index.column() == 0:
            rect = option.rect
            painter.save()
            painter.fillRect(rect.x(), rect.y(), BAR_WIDTH, rect.height(), self._accent)
            painter.restore()

    def tooltip(self, view: QAbstractItemView, index: _Index) -> str | None:
        """The cell's full text when it does not fit its column, else None."""
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if text is None:
            return None
        text = str(text)
        if not text:
            return None
        plain = index if isinstance(index, QModelIndex) else _plain(index)
        width = view.visualRect(plain).width() - 16
        return text if view.fontMetrics().horizontalAdvance(text) > width else None

    def helpEvent(
        self,
        event: QHelpEvent,
        view: QAbstractItemView,
        option: QStyleOptionViewItem,
        index: _Index,
    ) -> bool:
        if event.type() == QEvent.Type.ToolTip and index.isValid():
            explicit = index.data(Qt.ItemDataRole.ToolTipRole)
            full = explicit or self.tooltip(view, index)
            if full:
                QToolTip.showText(event.globalPos(), str(full), view)
                return True
            QToolTip.hideText()
            return True
        return super().helpEvent(event, view, option, index)


def density() -> GridDensity:
    """The grid density the windows use now (INT-075); comfortable until one is applied."""
    app = QApplication.instance()
    value = app.property(DENSITY_PROPERTY) if app is not None else None
    return GridDensity(value) if value in set(GridDensity) else GridDensity.COMFORTABLE


def _fit_rows(view: QTableView) -> None:
    comfortable = view.property(COMFORTABLE_ROW)
    if not isinstance(comfortable, int):
        return
    height = row_height(density(), comfortable)
    if height < comfortable:
        # Compact never cuts a line of the grid's own text, at any text size.
        height = min(comfortable, max(height, QFontMetrics(view.font()).height() + _TEXT_ROOM))
    rows = view.verticalHeader()
    rows.setMinimumSectionSize(min(height, rows.minimumSectionSize()))
    rows.setDefaultSectionSize(height)
    rows.setMinimumSectionSize(height)


def set_row_height(view: QTableView, comfortable: int, *, follows_density: bool = True) -> None:
    """Give ``view`` rows of ``comfortable`` pixels, or the compact height when the window
    is compact (INT-075). A table whose rows hold controls passes ``follows_density=False``
    and keeps its height, so a 36 px control is never cut."""
    if follows_density:
        view.setProperty(COMFORTABLE_ROW, comfortable)
        _fit_rows(view)
        return
    view.setProperty(COMFORTABLE_ROW, None)
    rows = view.verticalHeader()
    rows.setMinimumSectionSize(min(comfortable, rows.minimumSectionSize()))
    rows.setDefaultSectionSize(comfortable)
    rows.setMinimumSectionSize(comfortable)


def apply_density(chosen: GridDensity) -> None:
    """Use ``chosen`` for every grid at once, and for every grid made after (INT-075)."""
    app = QApplication.instance()
    if app is None:
        return
    app.setProperty(DENSITY_PROPERTY, chosen.value)
    for widget in QApplication.allWidgets():
        if isinstance(widget, QTableView):
            _fit_rows(widget)


def style_table(
    view: QTableView, *, row_numbers: bool = False, row: int = ROW_HEIGHT
) -> RowDelegate:
    """The shared table look: no grid, rows of ``row`` pixels at the window's density, one
    clamped line per cell, hover and the selected-row bar. Row numbers stay only where the
    screen uses them."""
    delegate = RowDelegate(view)
    view.setItemDelegate(delegate)
    view.setShowGrid(False)
    view.setWordWrap(False)
    view.setTextElideMode(Qt.TextElideMode.ElideRight)
    view.setMouseTracking(True)
    view.setAlternatingRowColors(True)
    set_row_height(view, row)
    rows = view.verticalHeader()
    rows.setVisible(row_numbers)
    view.horizontalHeader().setHighlightSections(False)
    view.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )
    return delegate
