"""The grid's cell delegate (INT-056): the shared row look (`RowDelegate`), the selected
column tinted, and null or blank cells in the secondary color as well as in words."""

from __future__ import annotations

from typing import override

from PySide6.QtCore import QModelIndex, QPersistentModelIndex
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QAbstractItemView, QStyle, QStyleOptionViewItem

from dataloaderpp.ui.components import RowDelegate
from dataloaderpp.ui.grid.colors import DEFAULT_COLORS, GridColors
from dataloaderpp.ui.grid.model import MISSING_ROLE

type _Index = QModelIndex | QPersistentModelIndex


class GridDelegate(RowDelegate):
    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view, DEFAULT_COLORS.accent)
        self._colors = DEFAULT_COLORS
        self._column = -1

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.set_accent(colors.accent)

    def colors(self) -> GridColors:
        return self._colors

    def set_column(self, column: int) -> None:
        self._column = column

    def column(self) -> int:
        return self._column

    @override
    def initStyleOption(self, option: QStyleOptionViewItem, index: _Index) -> None:
        super().initStyleOption(option, index)
        if index.data(MISSING_ROLE):
            option.palette.setColor(QPalette.ColorRole.Text, QColor(self._colors.muted))

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if index.column() == self._column and not selected:
            painter.fillRect(option.rect, QColor(self._colors.column_tint))
        super().paint(painter, option, index)
