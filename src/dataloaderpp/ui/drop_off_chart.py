"""The Waterfall on the "Where rows went" tab (INT-150, boards 47 and 49).

One column per stage on an axis that counts only the rows lost, so a drop of 12 in 100,000
still shows. Totals are printed labels, never bar heights. A drop under the smallest size
is drawn at that size, hatched, and says so; the exact count is always printed. High
contrast also hatches the rows Salesforce turned away, so no two kinds differ by color
alone. Click a column, or Tab to it, and its stage is outlined; ``stageSelected`` carries
the index of that stage's group so the page can mark it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, override

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget

from dataloaderpp.ui.drop_off_view import WaterfallColumn
from dataloaderpp.ui.grid.colors import DEFAULT_COLORS, GridColors

SMALLEST: Final = 4
SMALLEST_NOTE: Final = ("drawn at the", "smallest size")
AXIS_TITLE: Final = "Rows lost so far"
_LEFT: Final = 78
_TOP: Final = 40
_BOTTOM: Final = 52
_RIGHT: Final = 16
_HEIGHT: Final = 300
#: Small windows squeeze the chart to this before the tab scrolls.
_MINIMUM_HEIGHT: Final = 220


def ticks(lost: int) -> tuple[int, ...]:
    """Axis marks: 0, round steps, and the total lost (a step too near it is left out)."""
    if lost <= 0:
        return (0,)
    raw = lost / 4
    magnitude = 10 ** (len(str(int(raw))) - 1)
    steps = (1, 2, 2.5, 5, 10) if magnitude >= 10 else (1, 2, 5, 10)
    step = next(m * magnitude for m in steps if m * magnitude >= raw)
    marks = [int(k * step) for k in range(int(lost // step) + 1)]
    kept = [mark for mark in marks if lost - mark > step * 0.3]
    return (*kept, lost)


@dataclass(frozen=True, slots=True)
class _Plot:
    left: float
    top: float
    width: float
    height: float
    lost: int
    slots: int

    def y(self, rows: int) -> float:
        return self.top + self.height * rows / max(self.lost, 1)

    def centre(self, index: int) -> float:
        return self.left + self.width * (index + 0.5) / self.slots

    @property
    def bar_width(self) -> float:
        return self.width / self.slots * 0.45


class WaterfallChart(QWidget):
    """Paints ``WaterfallColumn`` values; ``stageSelected`` emits a group index or -1."""

    stageSelected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dropOffWaterfall")
        self.setAccessibleName("Rows lost by stage")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(_MINIMUM_HEIGHT)
        self._columns: tuple[WaterfallColumn, ...] = ()
        self._lost = 0
        self._selected: int | None = None
        self._colors = DEFAULT_COLORS

    def set_columns(self, columns: tuple[WaterfallColumn, ...], lost: int, spoken: str) -> None:
        self._columns = columns
        self._lost = lost
        self._selected = None
        self.setAccessibleDescription(spoken)
        self.update()

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.update()

    def columns(self) -> tuple[WaterfallColumn, ...]:
        return self._columns

    def selected(self) -> int | None:
        return self._selected

    def stages(self) -> tuple[int, ...]:
        """Indexes of the columns that can be picked: every stage, not the totals."""
        return tuple(i for i, column in enumerate(self._columns) if column.total is None)

    def select(self, index: int | None) -> None:
        if index is not None and index not in self.stages():
            index = None
        self._selected = index
        group = self._columns[index].group if index is not None else None
        self.stageSelected.emit(-1 if group is None else group)
        self.update()

    def bar_rect(self, index: int) -> QRectF:
        """Where column ``index``'s bar is drawn, at least the smallest size."""
        plot = self._plot()
        column = self._columns[index]
        top = plot.y(column.lost_before)
        height = plot.y(column.lost_before + column.lost) - top
        if column.total is not None:
            height = 4
        elif column.lost > 0:
            height = max(SMALLEST, height)
        width = plot.bar_width
        return QRectF(plot.centre(index) - width / 2, top, width, height)

    def drawn_small(self, index: int) -> bool:
        column = self._columns[index]
        if column.total is not None or column.lost == 0:
            return False
        return self._plot().height * column.lost / max(self._lost, 1) < SMALLEST

    @override
    def sizeHint(self) -> QSize:
        return QSize(860, _HEIGHT)

    def _plot(self) -> _Plot:
        return _Plot(
            _LEFT,
            _TOP,
            max(1.0, self.width() - _LEFT - _RIGHT),
            max(1.0, self.height() - _TOP - _BOTTOM),
            self._lost,
            max(1, len(self._columns)),
        )

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        plot = self._plot()
        x = event.position().x()
        index = int((x - plot.left) / plot.width * plot.slots)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.select(index if 0 <= index < len(self._columns) else None)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Left):
            self._step(forward=key == Qt.Key.Key_Right)
            return
        if key == Qt.Key.Key_Escape and self._selected is not None:
            self.select(None)
            return
        super().keyPressEvent(event)

    @override
    def focusInEvent(self, event: QFocusEvent) -> None:
        stages = self.stages()
        if stages and event.reason() is Qt.FocusReason.TabFocusReason:
            self.select(stages[0])
        elif stages and event.reason() is Qt.FocusReason.BacktabFocusReason:
            self.select(stages[-1])
        super().focusInEvent(event)

    @override
    def focusNextPrevChild(self, next: bool) -> bool:
        # Qt asks the focused widget first, so a call here means the chart has focus.
        if self._step(forward=next, wrap=False):
            return True
        self.select(None)
        return super().focusNextPrevChild(next)

    def _step(self, *, forward: bool, wrap: bool = True) -> bool:
        stages = self.stages()
        if not stages:
            return False
        if self._selected is None:
            self.select(stages[0] if forward else stages[-1])
            return True
        at = stages.index(self._selected) + (1 if forward else -1)
        if 0 <= at < len(stages):
            self.select(stages[at])
            return True
        if wrap:
            self.select(stages[at % len(stages)])
            return True
        return False

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            plot = self._plot()
            self._paint_axis(painter, plot)
            for index in range(len(self._columns)):
                self._paint_column(painter, plot, index)
            self._paint_selection(painter)
        finally:
            painter.end()

    def _font(self, *, bold: bool = False, scale: float = 1.0) -> QFont:
        font = QFont(self.font())
        font.setBold(bold)
        if scale != 1.0:
            font.setPointSizeF(max(6.0, font.pointSizeF() * scale))
        return font

    def _paint_axis(self, painter: QPainter, plot: _Plot) -> None:
        painter.setFont(self._font(scale=0.9))
        for mark in ticks(self._lost):
            y = plot.y(mark)
            painter.setPen(QPen(QColor(self._colors.border), 1))
            painter.drawLine(QPointF(plot.left, y), QPointF(plot.left + plot.width, y))
            painter.setPen(QColor(self._colors.muted))
            box = QRectF(0, y - 9, plot.left - 10, 18)
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(box, align, f"{mark:,}")
        painter.save()
        painter.translate(12, plot.top + plot.height / 2)
        painter.rotate(-90)
        width = max(plot.height, painter.fontMetrics().horizontalAdvance(AXIS_TITLE) + 4)
        painter.drawText(
            QRectF(-width / 2, -9, width, 18), Qt.AlignmentFlag.AlignCenter, AXIS_TITLE
        )
        painter.restore()

    def _bar_color(self, column: WaterfallColumn) -> QColor:
        if column.total is not None:
            loaded_end = column is self._columns[-1] and column.label == "Committed"
            return QColor(self._colors.success if loaded_end else self._colors.muted)
        return QColor(self._colors.danger if column.danger else self._colors.warning)

    def _text_color(self, column: WaterfallColumn) -> QColor:
        if column.lost == 0:
            return QColor(self._colors.muted)
        if column.danger:
            return QColor(self._colors.danger)
        return QColor(self._colors.text if self._colors.contrast else self._colors.warning)

    def _paint_column(self, painter: QPainter, plot: _Plot, index: int) -> None:
        column = self._columns[index]
        rect = self.bar_rect(index)
        color = self._bar_color(column)
        if column.total is not None or column.lost > 0:
            self._paint_bar(painter, rect, color, column, small=self.drawn_small(index))
        if index + 1 < len(self._columns):
            painter.setPen(QPen(QColor(self._colors.muted), 1, Qt.PenStyle.DashLine))
            bottom = plot.y(column.lost_before + column.lost)
            nxt = plot.centre(index + 1) - plot.bar_width / 2
            painter.drawLine(QPointF(rect.right(), bottom), QPointF(nxt, bottom))
        self._paint_labels(painter, plot, index, rect)

    def _paint_bar(
        self,
        painter: QPainter,
        rect: QRectF,
        color: QColor,
        column: WaterfallColumn,
        *,
        small: bool,
    ) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        if small:
            painter.setPen(QPen(color, 1.5))
            painter.setBrush(QBrush(color, Qt.BrushStyle.BDiagPattern))
            painter.drawRoundedRect(rect, 2, 2)
            return
        painter.setBrush(color)
        painter.drawRoundedRect(rect, 3, 3)
        if column.danger and self._colors.contrast:
            painter.setBrush(QBrush(QColor(self._colors.header), Qt.BrushStyle.BDiagPattern))
            painter.drawRoundedRect(rect, 3, 3)

    def _paint_labels(self, painter: QPainter, plot: _Plot, index: int, rect: QRectF) -> None:
        column = self._columns[index]
        slot = plot.width / plot.slots
        x = plot.centre(index) - slot / 2
        if column.total is not None:
            painter.setFont(self._font(bold=True, scale=1.4))
            painter.setPen(
                self._bar_color(column)
                if column.label == "Committed"
                else QColor(self._colors.text)
            )
            painter.drawText(
                QRectF(x, rect.top() - 34, slot, 30),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                f"{column.total:,}",
            )
        elif column.lost == 0:
            painter.setFont(self._font(bold=True, scale=1.15))
            painter.setPen(self._text_color(column))
            painter.drawText(
                QRectF(x, rect.top() - 28, slot, 24),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                column.lost_text,
            )
        else:
            painter.setFont(self._font(bold=True, scale=1.15))
            painter.setPen(self._text_color(column))
            left = rect.right() + 10
            painter.drawText(
                QRectF(left, rect.top() - 4, slot, 24),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                column.lost_text,
            )
            if self.drawn_small(index):
                painter.setFont(self._font(scale=0.85))
                for line, text in enumerate(SMALLEST_NOTE):
                    painter.drawText(
                        QRectF(left, rect.top() + 18 + 16 * line, slot, 16),
                        Qt.AlignmentFlag.AlignLeft,
                        text,
                    )
        base = plot.top + plot.height + 10
        painter.setFont(self._font(bold=True))
        painter.setPen(QColor(self._colors.text))
        painter.drawText(QRectF(x, base, slot, 20), Qt.AlignmentFlag.AlignHCenter, column.label)
        painter.setFont(self._font(scale=0.9))
        painter.setPen(QColor(self._colors.muted))
        painter.drawText(
            QRectF(x, base + 20, slot, 20), Qt.AlignmentFlag.AlignHCenter, column.caption
        )

    def _paint_selection(self, painter: QPainter) -> None:
        if self._selected is None:
            return
        rect = self.bar_rect(self._selected).adjusted(-5, -5, 5, 5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(self._colors.accent), 2.5))
        painter.drawRoundedRect(rect, 5, 5)
