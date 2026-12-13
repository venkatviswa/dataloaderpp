"""Small models that exist only to prove the GUI harness (INT-048, GUI-03).

The real environment tree, its filter proxy and the data grid come with INT-013 and INT-014
and get the same model tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import (
    QAbstractItemModel,
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
)

type AnyIndex = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()


@dataclass(eq=False)
class Node:
    """One row of the sample tree: a client, or an environment under a client."""

    name: str
    parent: Node | None = None
    children: list[Node] = field(default_factory=list)

    def row(self) -> int:
        return 0 if self.parent is None else self.parent.children.index(self)


def _tree(data: dict[str, list[str]]) -> Node:
    root = Node("")
    for client, environments in data.items():
        node = Node(client, root)
        node.children = [Node(name, node) for name in environments]
        root.children.append(node)
    return root


class SampleTreeModel(QAbstractItemModel):
    """Clients with their environments, one column, like the environment tree."""

    def __init__(self, data: dict[str, list[str]]) -> None:
        super().__init__()
        self._root = _tree(data)

    def _node(self, index: AnyIndex) -> Node:
        if index.isValid():
            node = index.internalPointer()
            assert isinstance(node, Node)
            return node
        return self._root

    def index(self, row: int, column: int, parent: AnyIndex = _ROOT) -> QModelIndex:
        node = self._node(parent)
        if column != 0 or not 0 <= row < len(node.children):
            return QModelIndex()
        return self.createIndex(row, column, node.children[row])

    def parent(self, index: AnyIndex = _ROOT) -> QModelIndex:  # type: ignore[override]
        if not index.isValid():
            return QModelIndex()
        up = self._node(index).parent
        if up is None or up is self._root:
            return QModelIndex()
        return self.createIndex(up.row(), 0, up)

    def rowCount(self, parent: AnyIndex = _ROOT) -> int:
        if parent.column() > 0:
            return 0
        return len(self._node(parent).children)

    def columnCount(self, parent: AnyIndex = _ROOT) -> int:
        return 1

    def data(self, index: AnyIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if index.isValid() and role == Qt.ItemDataRole.DisplayRole:
            return self._node(index).name
        return None

    def add(self, parent: QModelIndex, row: int, name: str) -> None:
        node = self._node(parent)
        self.beginInsertRows(parent, row, row)
        node.children.insert(row, Node(name, node))
        self.endInsertRows()

    def remove(self, parent: QModelIndex, row: int) -> None:
        node = self._node(parent)
        self.beginRemoveRows(parent, row, row)
        del node.children[row]
        self.endRemoveRows()

    def replace(self, data: dict[str, list[str]]) -> None:
        self.beginResetModel()
        self._root = _tree(data)
        self.endResetModel()


class SampleTableModel(QAbstractTableModel):
    """Name and row count per object, sortable, like a small results grid."""

    HEADERS = ("Object", "Rows")

    def __init__(self, rows: list[tuple[str, int]]) -> None:
        super().__init__()
        self._rows = list(rows)

    def rowCount(self, parent: AnyIndex = _ROOT) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: AnyIndex = _ROOT) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index: AnyIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        return self._rows[index.row()][index.column()]

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def insert(self, row: int, value: tuple[str, int]) -> None:
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.insert(row, value)
        self.endInsertRows()

    def remove(self, row: int, count: int = 1) -> None:
        self.beginRemoveRows(QModelIndex(), row, row + count - 1)
        del self._rows[row : row + count]
        self.endRemoveRows()

    def replace(self, rows: list[tuple[str, int]]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self.layoutAboutToBeChanged.emit()
        old = self.persistentIndexList()
        keyed = sorted(
            enumerate(self._rows),
            key=lambda pair: pair[1][column],
            reverse=order == Qt.SortOrder.DescendingOrder,
        )
        moved = {before: after for after, (before, _row) in enumerate(keyed)}
        self._rows = [row for _before, row in keyed]
        self.changePersistentIndexList(old, [self.index(moved[i.row()], i.column()) for i in old])
        self.layoutChanged.emit()


class BrokenTableModel(SampleTableModel):
    """Reports rows under a cell of a flat table, which the model tester must catch."""

    def rowCount(self, parent: AnyIndex = _ROOT) -> int:
        return len(self._rows)
