"""The Map page's Connect view (INT-062): source columns on the left, Salesforce fields on
the right, each with its own search, and a lane between them where every link is drawn as
an arrow. Drag a column onto a field to link them; the arrow follows the pointer while you
drag. A column can fill several fields; a field takes one column, so a drop on a field that
another column fills moves it (the presenter decides; this view only asks). Click an arrow
to pick it and press Delete (or Remove link) to take it away. With the keyboard, pick a
column and a field and press Link.

The view holds no mapping of its own: the page fills it from the ``MappingPresenter`` and
the signals carry each ask back to it (GUI-01). Arrows are painted with QPainter, no
library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, override

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QPointF,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyleOptionViewItem,
    QWidget,
)

from dataloaderpp.ui import components
from dataloaderpp.ui.mapping_view import TargetField
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, chip_colors

#: The name a list item stands for (a column or a field).
#: The fields list when it is empty because no object is picked.
FIELDS_HINT: Final = "Pick an object to list the fields it can fill."
NAME_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 51
#: A field item's second line: its label and type.
DETAIL_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 52
#: A field the operation needs a column for.
REQUIRED_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 53
#: How many links an item has.
LINKS_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 54
LANE_WIDTH: Final = 150
_ROW_HEIGHT: Final = 34
_PICK_DISTANCE: Final = 6.0
#: How strongly an arrow shows while another link or column is picked (INT-100).
_FADED_ALPHA: Final = 55

type _Index = QModelIndex | QPersistentModelIndex


@dataclass(frozen=True, slots=True)
class Link:
    """One arrow: a column, a field and the chip tone of its status."""

    source: str
    target: str
    tone: str


def field_order(
    sources: tuple[tuple[str, int], ...],
    fields: tuple[TargetField, ...],
    links: tuple[Link, ...],
) -> list[TargetField]:
    """Linked fields first, in the order of the columns that fill them, then the rest in
    their usual order, so the arrows run side by side instead of crossing (INT-100)."""
    column_at = {name: index for index, (name, _count) in enumerate(sources)}
    first: dict[str, tuple[int, int]] = {}
    for order, link in enumerate(links):
        rank = (column_at.get(link.source, len(column_at)), order)
        first[link.target] = min(first.get(link.target, rank), rank)
    linked = sorted((f for f in fields if f.name in first), key=lambda f: first[f.name])
    return linked + [f for f in fields if f.name not in first]


def _cubic(start: QPointF, end: QPointF, t: float) -> QPointF:
    mid = (start.x() + end.x()) / 2
    c1, c2 = QPointF(mid, start.y()), QPointF(mid, end.y())
    u = 1 - t
    x = u**3 * start.x() + 3 * u * u * t * c1.x() + 3 * u * t * t * c2.x() + t**3 * end.x()
    y = u**3 * start.y() + 3 * u * u * t * c1.y() + 3 * u * t * t * c2.y() + t**3 * end.y()
    return QPointF(x, y)


class _ItemDelegate(components.RowDelegate):
    """A list row: the name, and on the right a muted detail (a field's label and type, a
    column's count of fields) or Required for a field the operation needs."""

    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self._skin: Skin = SKINS[SkinId.STANDARD]

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        self.set_accent(skin.tokens.accent)

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), _ROW_HEIGHT)

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        detail = index.data(DETAIL_ROLE)
        required = bool(index.data(REQUIRED_ROLE))
        links = int(index.data(LINKS_ROLE) or 0)
        words = ""
        color = QColor(self._skin.tokens.muted)
        if required and not links:
            words = "Required"
            color = QColor(chip_colors(self._skin, "warning")[0])
        elif detail:
            words = str(detail)
        if not words:
            return
        rect = option.rect.adjusted(0, 0, -SPACING["m"], 0)
        metrics = option.fontMetrics
        name_width = metrics.horizontalAdvance(str(index.data(Qt.ItemDataRole.DisplayRole)))
        room = rect.width() - name_width - SPACING["l"] * 2
        if room < 40:
            return
        painter.save()
        painter.setPen(color)
        painter.drawText(
            rect,
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            metrics.elidedText(words, Qt.TextElideMode.ElideRight, room),
        )
        painter.restore()


def _list(name: str, accessible: str) -> QListWidget:
    view = components.named(QListWidget(), name, accessible)
    view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    view.setUniformItemSizes(True)
    view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    view.setProperty("flatGrid", True)
    return view


def _search(name: str, placeholder: str) -> QLineEdit:
    edit = components.named(QLineEdit(), name, placeholder)
    edit.setPlaceholderText(placeholder)
    edit.setClearButtonEnabled(True)
    return edit


class LinkLane(QWidget):
    """The strip between the two lists where the arrows are drawn."""

    picked = Signal(str, str)
    removeRequested = Signal(str, str)

    def __init__(self, canvas: MapCanvas) -> None:
        super().__init__(canvas)
        self.setObjectName("mapLane")
        self.setAccessibleName("Links between columns and fields")
        self.setMinimumWidth(LANE_WIDTH)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(False)
        self._canvas = canvas
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self.drag_from: str | None = None
        self.drag_to: QPoint | None = None

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        self.update()

    def _y(self, view: QListWidget, name: str) -> tuple[float, bool] | None:
        """The lane y of an item's middle, and whether it is scrolled out of sight (then
        the y is held at the list's edge); None when the search hides it."""
        item = self._canvas.item(view, name)
        if item is None or item.isHidden():
            return None
        rect = view.visualItemRect(item)
        port = view.viewport()
        canvas = self._canvas
        middle = self.mapFrom(canvas, port.mapTo(canvas, rect.center()))
        top = self.mapFrom(canvas, port.mapTo(canvas, QPoint(0, 0))).y()
        bottom = top + port.height()
        y = float(middle.y())
        outside = y < top or y > bottom
        return min(max(y, top + 2.0), bottom - 2.0), outside

    def ends(self, link: Link) -> tuple[QPointF, QPointF, bool] | None:
        """Where an arrow starts and ends, and whether either end is out of sight."""
        left = self._y(self._canvas.sources, link.source)
        right = self._y(self._canvas.fields, link.target)
        if left is None or right is None:
            return None
        return (
            QPointF(2.0, left[0]),
            QPointF(self.width() - 4.0, right[0]),
            left[1] or right[1],
        )

    def link_at(self, point: QPointF) -> Link | None:
        """The arrow nearest ``point``, if it passes within a few pixels."""
        best: tuple[float, Link] | None = None
        for link in self._canvas.links:
            ends = self.ends(link)
            if ends is None:
                continue
            start, end, _hidden = ends
            for step in range(33):
                at = _cubic(start, end, step / 32)
                distance = ((at.x() - point.x()) ** 2 + (at.y() - point.y()) ** 2) ** 0.5
                if distance <= _PICK_DISTANCE and (best is None or distance < best[0]):
                    best = (distance, link)
        return None if best is None else best[1]

    def faded(self, link: Link) -> bool:
        """Whether ``link`` is drawn faded: another link, or another column's link, is
        picked (INT-100). With nothing picked every arrow is at full strength."""
        picked = self._canvas.picked_link
        if picked is not None:
            return picked != (link.source, link.target)
        column = self._canvas.picked_source()
        return column is not None and column != link.source

    def _color(self, tone: str) -> QColor:
        return QColor(chip_colors(self._skin, tone)[0])

    def _arrow(self, painter: QPainter, start: QPointF, end: QPointF, pen: QPen) -> None:
        path = QPainterPath(start)
        mid = (start.x() + end.x()) / 2
        tip = QPointF(end.x() - 6, end.y())
        path.cubicTo(QPointF(mid, start.y()), QPointF(mid, end.y()), tip)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pen.color())
        head = QPolygonF(
            [
                QPointF(end.x(), end.y()),
                QPointF(end.x() - 8, end.y() - 4.5),
                QPointF(end.x() - 8, end.y() + 4.5),
            ]
        )
        painter.drawPolygon(head)
        painter.drawEllipse(start, 3.0, 3.0)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        picked = self._canvas.picked_link
        # Faded arrows first, so the picked ones are drawn on top of them.
        for link in sorted(self._canvas.links, key=lambda item: not self.faded(item)):
            ends = self.ends(link)
            if ends is None:
                continue
            start, end, hidden = ends
            color = self._color(link.tone)
            chosen = picked == (link.source, link.target)
            if self.faded(link):
                color.setAlpha(_FADED_ALPHA)
            elif hidden and not chosen:
                color.setAlpha(110)
            pen = QPen(color, 3.0 if chosen else 1.75)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            if hidden:
                pen.setStyle(Qt.PenStyle.DashLine)
            self._arrow(painter, start, end, pen)
        if self.drag_from is not None and self.drag_to is not None:
            left = self._y(self._canvas.sources, self.drag_from)
            if left is not None:
                end = QPointF(
                    min(max(self.drag_to.x(), 12), self.width() - 4.0), float(self.drag_to.y())
                )
                pen = QPen(QColor(self._skin.tokens.accent), 2.0, Qt.PenStyle.DashLine)
                self._arrow(painter, QPointF(2.0, left[0]), end, pen)
        painter.end()

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            link = self.link_at(event.position())
            self.picked.emit(*(("", "") if link is None else (link.source, link.target)))
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        picked = self._canvas.picked_link
        if picked and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.removeRequested.emit(*picked)
            return
        super().keyPressEvent(event)


class MapCanvas(QWidget):
    """Two searchable lists and the lane of arrows between them."""

    #: Link a column to a field (a drop, a double-click or Link).
    linkRequested = Signal(str, str)
    #: Take a link away (Delete on a picked arrow, or Remove link).
    removeRequested = Signal(str, str)
    #: An arrow was picked ("" and "" when a click missed every arrow).
    linkPicked = Signal(str, str)
    #: A column was picked in the left list.
    sourcePicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("mapCanvas")
        self.links: tuple[Link, ...] = ()
        self.picked_link: tuple[str, str] | None = None
        self._filling = False
        self._press: tuple[str, QPoint] | None = None
        self._dragging = False
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(SPACING["s"])
        self.source_search = _search("mapSourceSearch", "Search columns")
        self.field_search = _search("mapFieldSearch", "Search Salesforce fields")
        self.sources = _list("mapSources", "Source columns")
        self.fields = _list("mapFields", "Salesforce fields")
        self._source_delegate = _ItemDelegate(self.sources)
        self._field_delegate = _ItemDelegate(self.fields)
        self.sources.setItemDelegate(self._source_delegate)
        self.fields.setItemDelegate(self._field_delegate)
        self.lane = LinkLane(self)
        tools = QHBoxLayout()
        tools.setSpacing(SPACING["s"])
        self.link_button = components.button("Link", "mapLinkButton", icon="arrow-right")
        self.link_button.setToolTip("Links the picked column to the picked field.")
        self.unlink_button = components.button("Remove link", "mapUnlinkButton", icon="x")
        self.unlink_button.setToolTip("Takes the picked arrow away (or press Delete).")
        self.hidden_note = components.label("", "mapHiddenLinks", "small")
        tools.addWidget(self.hidden_note, 1)
        tools.addWidget(self.link_button)
        tools.addWidget(self.unlink_button)
        grid.addWidget(self.source_search, 0, 0)
        grid.addWidget(self.field_search, 0, 2)
        grid.addWidget(self.sources, 1, 0)
        grid.addWidget(self.lane, 1, 1)
        grid.addWidget(self.fields, 1, 2)
        grid.addLayout(tools, 2, 0, 1, 3)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnMinimumWidth(1, LANE_WIDTH)
        self.source_search.textChanged.connect(lambda _t: self._filter(self.sources, _t))
        self.field_search.textChanged.connect(lambda _t: self._filter(self.fields, _t))
        for view in (self.sources, self.fields):
            view.verticalScrollBar().valueChanged.connect(lambda _v: self.lane.update())
        self.sources.itemSelectionChanged.connect(self._source_selected)
        self.fields.itemSelectionChanged.connect(self._field_selected)
        self.fields.itemDoubleClicked.connect(self._field_double_clicked)
        self.link_button.clicked.connect(self._link_clicked)
        self.unlink_button.clicked.connect(self._unlink_clicked)
        self.lane.picked.connect(self._lane_picked)
        self.lane.removeRequested.connect(self.removeRequested)
        self.sources.viewport().installEventFilter(self)
        components.attach_empty_state(
            self.sources, "No table chosen", "Pick a table above to list its columns."
        )
        #: Its hint changes when an object's fields aren't saved yet (INT-078).
        self.fields_empty = components.attach_empty_state(self.fields, "No fields yet", FIELDS_HINT)
        self._update_buttons()

    # -- filling ---------------------------------------------------------------------------

    def set_skin(self, skin: Skin) -> None:
        self._source_delegate.set_skin(skin)
        self._field_delegate.set_skin(skin)
        self.lane.set_skin(skin)
        for view in (self.sources, self.fields):
            view.viewport().update()

    def show_mapping(
        self,
        sources: tuple[tuple[str, int], ...],
        fields: tuple[TargetField, ...],
        links: tuple[Link, ...],
        picked: tuple[str, str] | None,
        picked_source: str | None,
    ) -> None:
        """Show the columns (with their count of fields), the fields and the arrows; the
        searches and the scroll positions stay."""
        self._filling = True
        try:
            self.links = links
            linked = {link.target for link in links}
            self._fill(
                self.sources,
                [
                    (name, f"{count} fields" if count > 1 else "", False, count)
                    for name, count in sources
                ],
            )
            self._fill(
                self.fields,
                [
                    (f.name, f"{f.label} · {f.type}", f.required, int(f.name in linked))
                    for f in field_order(sources, fields, links)
                ],
            )
            self._filter(self.sources, self.source_search.text())
            self._filter(self.fields, self.field_search.text())
            self.picked_link = picked
            self._select(self.sources, picked[0] if picked else picked_source)
            self._select(self.fields, picked[1] if picked else None)
        finally:
            self._filling = False
        self._update_buttons()
        self.lane.update()

    @staticmethod
    def _fill(view: QListWidget, rows: list[tuple[str, str, bool, int]]) -> None:
        bar = view.verticalScrollBar()
        keep = bar.value()
        view.clear()
        for name, detail, required, count in rows:
            item = QListWidgetItem(name)
            item.setData(NAME_ROLE, name)
            item.setData(DETAIL_ROLE, detail)
            item.setData(REQUIRED_ROLE, required)
            item.setData(LINKS_ROLE, count)
            item.setToolTip(detail or name)
            view.addItem(item)
        bar.setValue(keep)

    def _filter(self, view: QListWidget, text: str) -> None:
        needle = text.strip().casefold()
        for row in range(view.count()):
            item = view.item(row)
            haystack = f"{item.text()} {item.data(DETAIL_ROLE) or ''}".casefold()
            item.setHidden(bool(needle) and needle not in haystack)
        hidden = sum(1 for link in self.links if self.lane.ends(link) is None)
        self.hidden_note.setText(
            "" if not hidden else f"{hidden} link{'s' if hidden != 1 else ''} hidden by the search"
        )
        self.lane.update()

    @staticmethod
    def item(view: QListWidget, name: str) -> QListWidgetItem | None:
        for row in range(view.count()):
            item = view.item(row)
            if item.data(NAME_ROLE) == name:
                return item
        return None

    def _select(self, view: QListWidget, name: str | None) -> None:
        view.clearSelection()
        item = self.item(view, name) if name else None
        if item is not None:
            item.setSelected(True)
            view.setCurrentItem(item)

    @staticmethod
    def _picked_name(view: QListWidget) -> str | None:
        items = view.selectedItems()
        return str(items[0].data(NAME_ROLE)) if items else None

    def picked_source(self) -> str | None:
        """The column picked in the left list, if any."""
        return self._picked_name(self.sources)

    def _update_buttons(self) -> None:
        source = self._picked_name(self.sources)
        target = self._picked_name(self.fields)
        self.link_button.setEnabled(
            source is not None
            and target is not None
            and (source, target) not in {(link.source, link.target) for link in self.links}
        )
        self.unlink_button.setEnabled(self.picked_link is not None)

    # -- asks ------------------------------------------------------------------------------

    def _link_for_field(self, target: str) -> Link | None:
        return next((link for link in self.links if link.target == target), None)

    def _source_selected(self) -> None:
        if self._filling:
            return
        name = self._picked_name(self.sources)
        self.picked_link = None
        self._update_buttons()
        self.lane.update()
        if name is not None:
            self.sourcePicked.emit(name)

    def _field_selected(self) -> None:
        if self._filling or self._dragging:
            return
        name = self._picked_name(self.fields)
        link = self._link_for_field(name) if name else None
        source = self._picked_name(self.sources)
        if link is not None and (source is None or source == link.source):
            self.picked_link = (link.source, link.target)
            self.linkPicked.emit(link.source, link.target)
        self._update_buttons()
        self.lane.update()

    def _field_double_clicked(self, item: QListWidgetItem) -> None:
        source = self._picked_name(self.sources)
        if source is not None:
            self.linkRequested.emit(source, str(item.data(NAME_ROLE)))

    def _link_clicked(self) -> None:
        source = self._picked_name(self.sources)
        target = self._picked_name(self.fields)
        if source is not None and target is not None:
            self.linkRequested.emit(source, target)

    def _unlink_clicked(self) -> None:
        if self.picked_link is not None:
            self.removeRequested.emit(*self.picked_link)

    def _lane_picked(self, source: str, target: str) -> None:
        self.picked_link = (source, target) if source else None
        self._filling = True
        try:
            self._select(self.sources, source or None)
            self._select(self.fields, target or None)
        finally:
            self._filling = False
        self._update_buttons()
        self.lane.update()
        if source:
            self.linkPicked.emit(source, target)

    # -- dragging a column onto a field ----------------------------------------------------

    def field_at(self, global_pos: QPoint) -> str | None:
        """The field under a screen point, if any."""
        port = self.fields.viewport()
        local = port.mapFromGlobal(global_pos)
        if not port.rect().contains(local):
            return None
        item = self.fields.itemAt(local)
        return None if item is None or item.isHidden() else str(item.data(NAME_ROLE))

    def drag_move(self, source: str, global_pos: QPoint) -> None:
        """Draw the arrow from ``source`` toward the pointer and mark the field under it."""
        self._dragging = True
        self.lane.drag_from = source
        self.lane.drag_to = self.lane.mapFromGlobal(global_pos)
        target = self.field_at(global_pos)
        self.fields.clearSelection()
        item = self.item(self.fields, target) if target else None
        if item is not None:
            item.setSelected(True)
        self.lane.update()

    def drag_end(self, source: str, global_pos: QPoint) -> None:
        """Drop: link ``source`` to the field under the pointer, if there is one."""
        target = self.field_at(global_pos)
        self._dragging = False
        self.lane.drag_from = None
        self.lane.drag_to = None
        self.lane.update()
        if target is not None:
            self.linkRequested.emit(source, target)

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is not self.sources.viewport():
            return super().eventFilter(watched, event)
        kind = event.type()
        if kind is QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            item = self.sources.itemAt(event.position().toPoint())
            if event.button() is Qt.MouseButton.LeftButton and item is not None:
                self._press = (str(item.data(NAME_ROLE)), event.globalPosition().toPoint())
            return False
        if kind is QEvent.Type.MouseMove and isinstance(event, QMouseEvent) and self._press:
            name, start = self._press
            here = event.globalPosition().toPoint()
            far = (here - start).manhattanLength() >= QApplication.startDragDistance()
            if self._dragging or far:
                self.drag_move(name, here)
                return True
            return False
        if kind is QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            pressed, self._press = self._press, None
            if self._dragging and pressed is not None:
                self.drag_end(pressed[0], event.globalPosition().toPoint())
                return True
        return False


def lane_rect(canvas: MapCanvas) -> QRect:
    """The lane's rectangle in the canvas (for tests and screenshots)."""
    return canvas.lane.geometry()


__all__ = ["LANE_WIDTH", "Link", "LinkLane", "MapCanvas", "lane_rect"]
