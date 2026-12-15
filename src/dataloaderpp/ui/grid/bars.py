"""Small painted bars for the column inspector (INT-056): a column's quality bar and the
format list's rows (shape, share bar and percent). Painted, so they follow the skin and
stay cheap; the numbers are also in words for screen readers.

INT-063 adds the ``DistributionBar``: one rounded bar split into tone segments, for the
Validate page's rows by state."""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from dataloaderpp.ui.design.tokens import SIZE, SPACE
from dataloaderpp.ui.grid.colors import DEFAULT_COLORS, GridColors

type _Index = QModelIndex | QPersistentModelIndex

#: A format row's share (0 to 1) and its percent text.
SHARE_ROLE: Final = Qt.ItemDataRole.UserRole + 20
PERCENT_ROLE: Final = Qt.ItemDataRole.UserRole + 21
LABEL_ROLE: Final = Qt.ItemDataRole.UserRole + 22
_ROW: Final = 44


class MetricBar(QWidget):
    """A rounded bar: the filled share in the success color, the flagged share in the
    warning color, the rest as the track."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = DEFAULT_COLORS
        self._filled = 0.0
        self._flagged = 0.0
        self.setFixedHeight(SIZE.metric_bar + 2)

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.update()

    def colors(self) -> GridColors:
        return self._colors

    def set_shares(self, filled: float, flagged: float) -> None:
        self._filled = max(0.0, min(1.0, filled))
        self._flagged = max(0.0, min(1.0 - self._filled, flagged))
        self.update()

    def shares(self) -> tuple[float, float]:
        return self._filled, self._flagged

    @override
    def sizeHint(self) -> QSize:
        return QSize(200, SIZE.metric_bar + 2)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            height = SIZE.metric_bar
            width = self.width()
            y = (self.height() - height) / 2
            radius = height / 2
            painter.setBrush(QColor(self._colors.track))
            painter.drawRoundedRect(QRectF(0, y, width, height), radius, radius)
            filled = width * self._filled
            flagged = width * self._flagged
            if filled + flagged > 0:
                painter.setClipRect(QRectF(0, y, filled + flagged, height))
                painter.setBrush(QColor(self._colors.warning))
                painter.drawRoundedRect(QRectF(0, y, width, height), radius, radius)
                painter.setClipRect(QRectF(0, y, filled, height))
                painter.setBrush(QColor(self._colors.success))
                painter.drawRoundedRect(QRectF(0, y, width, height), radius, radius)
        finally:
            painter.end()


#: The distribution bar's height and the gap between its segments.
_DISTRIBUTION_HEIGHT: Final = 10
_SEGMENT_GAP: Final = 2.0


class DistributionBar(QWidget):
    """A rounded bar split into segments, each a share (0 to 1) in a chip tone (success,
    warning, danger, neutral), left to right; the rest is the track. A segment too small to
    see is drawn a few pixels wide, so a single blocked row still shows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = DEFAULT_COLORS
        self._segments: tuple[tuple[str, float], ...] = ()
        self.setFixedHeight(_DISTRIBUTION_HEIGHT + 4)

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.update()

    def colors(self) -> GridColors:
        return self._colors

    def set_segments(self, segments: tuple[tuple[str, float], ...]) -> None:
        self._segments = tuple((tone, max(0.0, min(1.0, share))) for tone, share in segments)
        self.update()

    def segments(self) -> tuple[tuple[str, float], ...]:
        return self._segments

    def color(self, tone: str) -> str:
        """A segment's color in the skin; neutral reads as muted, apart from the track."""
        c = self._colors
        return {"success": c.success, "warning": c.warning, "danger": c.danger}.get(tone, c.muted)

    @override
    def sizeHint(self) -> QSize:
        return QSize(400, _DISTRIBUTION_HEIGHT + 4)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            height = _DISTRIBUTION_HEIGHT
            width = float(self.width())
            y = (self.height() - height) / 2
            radius = height / 2
            outline = QPainterPath()
            outline.addRoundedRect(QRectF(0, y, width, height), radius, radius)
            painter.setClipPath(outline)
            painter.fillRect(QRectF(0, y, width, height), QColor(self._colors.track))
            shown = [(tone, share) for tone, share in self._segments if share > 0]
            gaps = _SEGMENT_GAP * max(0, len(shown) - 1)
            room = max(0.0, width - gaps)
            x = 0.0
            for tone, share in shown:
                span = max(room * share, 3.0)
                painter.fillRect(QRectF(x, y, span, height), QColor(self.color(tone)))
                x += span + _SEGMENT_GAP
        finally:
            painter.end()


class BarListDelegate(QStyledItemDelegate):
    """A list row as a label over a thin bar, with the percent at the right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = DEFAULT_COLORS

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(option.rect.width(), _ROW)

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        c = self._colors
        rect: QRect = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver):
            painter.fillRect(rect, QColor(c.column_tint))
        label = index.data(LABEL_ROLE)
        percent = index.data(PERCENT_ROLE)
        share = index.data(SHARE_ROLE)
        share = float(share) if isinstance(share, (int, float)) else 0.0
        inner = rect.adjusted(SPACE.tight, SPACE.tight, -SPACE.tight, -SPACE.tight)
        text_height = inner.height() - SIZE.metric_bar - SPACE.tight
        painter.setPen(QColor(c.text))
        mono = QFont(option.font)
        painter.setFont(mono)
        percent_text = "" if percent is None else str(percent)
        percent_width = painter.fontMetrics().horizontalAdvance("100%") + SPACE.component
        line = QRect(inner.left(), inner.top(), inner.width() - percent_width, text_height)
        shown = painter.fontMetrics().elidedText(
            "" if label is None else str(label), Qt.TextElideMode.ElideRight, line.width()
        )
        painter.drawText(line, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
        painter.setPen(QColor(c.muted))
        painter.drawText(
            QRect(inner.right() - percent_width, inner.top(), percent_width, inner.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            percent_text,
        )
        bar_y = inner.bottom() - SIZE.metric_bar + 1
        bar_width = inner.width() - percent_width - SPACE.component
        radius = SIZE.metric_bar / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c.track))
        painter.drawRoundedRect(
            QRectF(inner.left(), bar_y, bar_width, SIZE.metric_bar), radius, radius
        )
        if share > 0:
            painter.setBrush(QColor(c.accent))
            painter.drawRoundedRect(
                QRectF(
                    inner.left(), bar_y, max(SIZE.metric_bar, bar_width * share), SIZE.metric_bar
                ),
                radius,
                radius,
            )
        painter.restore()
