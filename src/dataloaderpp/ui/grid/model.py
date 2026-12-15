"""One page of a table for a `QTableView` (INT-014; INT-056 adds column details).

Text values with null and blank marked in words and italics, numbers right-aligned, and,
for profiled tables, each column's `ColumnMeta` on the horizontal header for `GridHeader`.
"""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QFont

from dataloaderpp.core.preview import GridPage
from dataloaderpp.ui.data_view import BLANK_TEXT, NULL_TEXT, ColumnMeta

type AnyIndex = QModelIndex | QPersistentModelIndex

#: A header's `ColumnMeta` (or None) and a cell's "null or blank" flag.
META_ROLE: Final = Qt.ItemDataRole.UserRole + 10
MISSING_ROLE: Final = Qt.ItemDataRole.UserRole + 11
_RIGHT: Final = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_LEFT: Final = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


class GridTableModel(QAbstractTableModel):
    """One page of the grid: text values with null and blank marked in words."""

    def __init__(self) -> None:
        super().__init__()
        self._page: GridPage | None = None
        self._headers: tuple[str, ...] = ()
        self._meta: tuple[ColumnMeta | None, ...] = ()

    def set_page(
        self,
        page: GridPage | None,
        headers: tuple[str, ...],
        meta: tuple[ColumnMeta | None, ...] = (),
    ) -> None:
        self.beginResetModel()
        self._page = page
        self._headers = headers if page is not None else ()
        self._meta = meta if page is not None else ()
        self.endResetModel()

    def meta(self, column: int) -> ColumnMeta | None:
        return self._meta[column] if 0 <= column < len(self._meta) else None

    @override
    def rowCount(self, parent: AnyIndex = QModelIndex()) -> int:  # noqa: B008 - Qt API
        return 0 if parent.isValid() or self._page is None else len(self._page.rows)

    @override
    def columnCount(self, parent: AnyIndex = QModelIndex()) -> int:  # noqa: B008 - Qt API
        return 0 if parent.isValid() or self._page is None else len(self._page.columns)

    def _value(self, index: AnyIndex) -> tuple[bool, str | None]:
        if self._page is None or not index.isValid():
            return False, None
        row, column = index.row(), index.column()
        if not (0 <= row < len(self._page.rows) and 0 <= column < len(self._page.columns)):
            return False, None
        return True, self._page.rows[row][column]

    @override
    def data(self, index: AnyIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        found, value = self._value(index)
        if not found:
            return None
        missing = value is None or not value.strip()
        if role == Qt.ItemDataRole.DisplayRole:
            if value is None:
                return NULL_TEXT
            return BLANK_TEXT if missing else value
        if role == MISSING_ROLE:
            return missing
        if role == Qt.ItemDataRole.FontRole and missing:
            font = QFont()
            font.setItalic(True)
            return font
        if role == Qt.ItemDataRole.TextAlignmentRole:
            meta = self.meta(index.column())
            return _RIGHT if meta is not None and meta.numeric and not missing else _LEFT
        return None

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if self._page is None:
            return None
        if orientation is Qt.Orientation.Horizontal:
            if not 0 <= section < len(self._headers):
                return None
            if role == Qt.ItemDataRole.DisplayRole:
                return self._headers[section]
            meta = self.meta(section)
            if role == META_ROLE:
                return meta
            if role == Qt.ItemDataRole.ToolTipRole and meta is not None:
                return meta.tooltip
            return None
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        numbers = self._page.row_numbers
        return str(numbers[section]) if 0 <= section < len(numbers) else None

    @override
    def flags(self, index: AnyIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
