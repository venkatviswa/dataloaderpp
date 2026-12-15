"""The grid's column header (INT-056), painted rather than styled: the column's type icon
and name, a thin quality bar (filled, flagged, missing) and the selected column in the
accent with a line under it. Columns with no profile show the name alone."""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QHeaderView, QWidget

from dataloaderpp.ui import icons
from dataloaderpp.ui.data_view import ColumnMeta
from dataloaderpp.ui.design.tokens import SIZE, SPACE
from dataloaderpp.ui.grid.colors import DEFAULT_COLORS, GridColors
from dataloaderpp.ui.grid.model import META_ROLE

_UNDERLINE: Final = 2


class GridHeader(QHeaderView):
    """A horizontal header that draws each column's details from the model's `META_ROLE`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("gridHeader")
        self._colors = DEFAULT_COLORS
        self._selected = -1
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setMinimumHeight(SIZE.grid_header)

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.viewport().update()

    def colors(self) -> GridColors:
        return self._colors

    def set_selected(self, section: int) -> None:
        if section != self._selected:
            self._selected = section
            self.viewport().update()

    def selected(self) -> int:
        return self._selected

    @override
    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(hint.width(), max(hint.height(), SIZE.grid_header))

    @override
    def sectionSizeFromContents(self, logicalIndex: int) -> QSize:
        """Room for the painted icon, the bold name and the insets on both sides."""
        model = self.model()
        text = "" if model is None else model.headerData(logicalIndex, Qt.Orientation.Horizontal)
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        width = QFontMetrics(font).horizontalAdvance("" if text is None else str(text))
        width += 2 * (SPACE.component + 4) + SIZE.icon + 4
        return QSize(width, SIZE.grid_header)

    def _meta(self, section: int) -> ColumnMeta | None:
        model = self.model()
        if model is None:
            return None
        found = model.headerData(section, Qt.Orientation.Horizontal, META_ROLE)
        return found if isinstance(found, ColumnMeta) else None

    @override
    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        model = self.model()
        if model is None or not rect.isValid():
            return
        c = self._colors
        selected = logicalIndex == self._selected
        meta = self._meta(logicalIndex)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(rect, QColor(c.column_tint if selected else c.header))
        painter.fillRect(rect.left(), rect.bottom(), rect.width(), 1, QColor(c.border))
        left = rect.left() + SPACE.component + 4
        right = rect.right() - SPACE.component - 4
        middle = rect.top() + (rect.height() - SIZE.quality_bar - 4) // 2
        tone = c.accent if selected else c.muted
        if meta is not None:
            pixmap = icons.pixmap(meta.icon, tone, SIZE.icon - 2)
            painter.drawPixmap(left, middle - (SIZE.icon - 2) // 2, pixmap)
            left += SIZE.icon + 4
        text = model.headerData(logicalIndex, Qt.Orientation.Horizontal)
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(c.accent if selected else c.text))
        box = QRect(left, rect.top(), max(0, right - left), middle * 2 - rect.top() * 2)
        align = Qt.AlignmentFlag.AlignVCenter
        align |= (
            Qt.AlignmentFlag.AlignRight
            if meta is not None and meta.numeric
            else Qt.AlignmentFlag.AlignLeft
        )
        shown = painter.fontMetrics().elidedText(
            "" if text is None else str(text), Qt.TextElideMode.ElideRight, box.width()
        )
        painter.drawText(box, align, shown)
        if meta is not None:
            self._paint_quality(painter, rect, meta)
        if selected:
            painter.fillRect(
                rect.left(),
                rect.bottom() - _UNDERLINE + 1,
                rect.width(),
                _UNDERLINE,
                QColor(c.accent),
            )
        painter.restore()

    def _paint_quality(self, painter: QPainter, rect: QRect, meta: ColumnMeta) -> None:
        c = self._colors
        inset = SPACE.component + 4
        width = max(0, rect.width() - 2 * inset)
        y = rect.bottom() - SIZE.quality_bar - _UNDERLINE - 3
        track = QRectF(rect.left() + inset, y, width, SIZE.quality_bar)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c.track))
        painter.drawRoundedRect(track, 1.5, 1.5)
        filled = width * meta.filled
        flagged = width * meta.flagged
        if filled > 0:
            painter.setBrush(QColor(c.success))
            painter.drawRect(QRectF(track.left(), y, filled, SIZE.quality_bar))
        if flagged > 0:
            painter.setBrush(QColor(c.warning))
            painter.drawRect(QRectF(track.left() + filled, y, flagged, SIZE.quality_bar))
