"""The Environment Manager (INT-013), laid out as mockup 02 (docs/diagrams/mockups/) and,
since INT-058, as the Dec 15 concept's page (ui/environments_page.py holds the two).

A custom ``QAbstractItemModel`` over the presenter's nodes, a ``QSortFilterProxyModel`` that
keeps the parents of matches (ENV-03), the toolbar, filter, context menu and footer, the
details panel for the context pane, and the add and edit dialog. Widgets show what the
`EnvironmentPresenter` returns and pass clicks to it; no rule lives here (GUI-01).

With a ``ConnectionController`` (INT-023) Connect, Disconnect, Reconnect, View org
details and Open query editor work; each sign-in runs on the controller's worker and the
tree redraws when a leaf's state changes. Selecting a node never changes the source or the
target (GUI-04).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.registry import AccessPolicy, Environment, ExpectedType, name_key
from dataloaderpp.ui import components, icons
from dataloaderpp.ui.connect_dialog import ConnectDialog, ConnectionController
from dataloaderpp.ui.connect_view import declared_line
from dataloaderpp.ui.environments import (
    SIGN_IN_LATER,
    TYPE_CHOICES,
    WRITES_CHOICES,
    ActionState,
    EnvironmentPresenter,
    EnvNode,
    NodeDetails,
    NodeKind,
)
from dataloaderpp.ui.skins import SPACING

LABEL_ROLE: Final = Qt.ItemDataRole.UserRole + 1
KIND_ROLE: Final = Qt.ItemDataRole.UserRole + 2
ID_ROLE: Final = Qt.ItemDataRole.UserRole + 3
KEY_ROLE: Final = Qt.ItemDataRole.UserRole + 4
UNASSIGNED_KEY: Final = "unassigned"

#: What the add and edit dialog returns: name, declared type, writes (None when adding).
EnvironmentChoice = tuple[str, ExpectedType, AccessPolicy | None]
_ModelIndex = QModelIndex | QPersistentModelIndex
_SEPARATE_BEFORE: Final = frozenset({"set_source", "rename"})
#: Each node kind's icon in the tree (INT-058, as the concept draws them).
_KIND_ICONS: Final = {
    NodeKind.CLIENT: "building-2",
    NodeKind.FAMILY: "users",
    NodeKind.ENVIRONMENT: "server",
    NodeKind.UNASSIGNED: "inbox",
}
_TREE_ICON: Final = 16


def _key(node: EnvNode) -> str:
    return node.node_id or UNASSIGNED_KEY


class _Item:
    __slots__ = ("children", "node", "parent", "row")

    def __init__(self, node: EnvNode | None, parent: _Item | None, row: int) -> None:
        self.node = node
        self.parent = parent
        self.row = row
        self.children: list[_Item] = []


class EnvironmentTreeModel(QAbstractItemModel):
    """The client → org family → environment tree, one column (ENV-03)."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = _Item(None, None, 0)
        self._icons: dict[NodeKind, QIcon] = {}

    def set_icon_color(self, color: str) -> None:
        """Draw each row's kind icon in ``color`` (INT-058: the concept's tree icons)."""
        self._icons = {
            kind: icons.icon(name, color, size=_TREE_ICON) for kind, name in _KIND_ICONS.items()
        }
        if self._root.children:
            last = self.index(len(self._root.children) - 1, 0)
            self.dataChanged.emit(self.index(0, 0), last, [Qt.ItemDataRole.DecorationRole])

    def set_nodes(self, nodes: list[EnvNode]) -> None:
        self.beginResetModel()
        self._root = _Item(None, None, 0)
        self._add(self._root, nodes)
        self.endResetModel()

    def _add(self, parent: _Item, nodes: tuple[EnvNode, ...] | list[EnvNode]) -> None:
        for row, node in enumerate(nodes):
            item = _Item(node, parent, row)
            parent.children.append(item)
            self._add(item, node.children)

    def _item(self, index: _ModelIndex) -> _Item:
        if index.isValid():
            item = index.internalPointer()
            assert isinstance(item, _Item)  # noqa: S101 - set by index() below
            return item
        return self._root

    def index(self, row: int, column: int, parent: _ModelIndex = QModelIndex()) -> QModelIndex:  # noqa: B008 - Qt's default
        owner = self._item(parent)
        if column != 0 or not 0 <= row < len(owner.children):
            return QModelIndex()
        return self.createIndex(row, 0, owner.children[row])

    def parent(self, child: _ModelIndex = QModelIndex()) -> QModelIndex:  # type: ignore[override]  # noqa: B008
        if not child.isValid():
            return QModelIndex()
        owner = self._item(child).parent
        if owner is None or owner is self._root:
            return QModelIndex()
        return self.createIndex(owner.row, 0, owner)

    def rowCount(self, parent: _ModelIndex = QModelIndex()) -> int:  # noqa: B008
        return len(self._item(parent).children) if parent.column() <= 0 else 0

    def columnCount(self, parent: _ModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 1

    def data(self, index: _ModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        node = self._item(index).node
        assert node is not None  # noqa: S101 - only the root has no node
        if role == Qt.ItemDataRole.DisplayRole:
            return "   ".join(p for p in (node.label, node.detail, node.marker, node.state) if p)
        if role in (Qt.ItemDataRole.AccessibleTextRole, Qt.ItemDataRole.ToolTipRole):
            return node.text
        if role == Qt.ItemDataRole.DecorationRole:
            return self._icons.get(node.kind)
        if role == LABEL_ROLE:
            return node.label
        if role == KIND_ROLE:
            return node.kind.value
        if role == ID_ROLE:
            return node.node_id
        if role == KEY_ROLE:
            return _key(node)
        return None

    def flags(self, index: _ModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable


class EnvironmentFilter(QSortFilterProxyModel):
    """Keeps a matching node with everything under it, and its ancestors (ENV-03)."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._wanted = ""
        self.setRecursiveFilteringEnabled(True)
        self.setAutoAcceptChildRows(True)

    @property
    def text(self) -> str:
        return self._wanted

    def set_text(self, text: str) -> None:
        self.beginFilterChange()
        self._wanted = name_key(text)
        self.endFilterChange()

    def filterAcceptsRow(self, source_row: int, source_parent: _ModelIndex) -> bool:
        if not self._wanted:
            return True
        index = self.sourceModel().index(source_row, 0, source_parent)
        return self._wanted in name_key(str(index.data(LABEL_ROLE)))


def _button(
    text: str, name: str, accessible: str | None = None, *, flat: bool = False
) -> QPushButton:
    return components.button(text, name, accessible=accessible, flat=flat)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    label = components.label(text, name, role)
    label.setWordWrap(True)
    return label


class EnvironmentDock(QWidget):
    """The Environment Manager's body: toolbar, filter, tree and footer."""

    LABEL_ROLE: Final = LABEL_ROLE

    #: A node was selected: its kind and its ID (None for Unassigned).
    nodeSelected = Signal(str, object)
    #: The registry changed through the dock; the shell redraws.
    changed = Signal()
    #: A short message for the status bar (a refused change, or why an action waits).
    message = Signal(str)
    #: A page to show (Open query editor asks for "query").
    pageRequested = Signal(str)
    #: Show the details panel for an environment (View org details).
    detailsRequested = Signal(str)

    def __init__(
        self,
        presenter: EnvironmentPresenter,
        parent: QWidget | None = None,
        *,
        controller: ConnectionController | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("environmentManager")
        self._presenter = presenter
        self._controller = controller
        self.last_dialog: QDialog | None = None
        if controller is not None:
            controller.changed.connect(self._connection_changed)
            controller.message.connect(self._say)
        self._restoring = False
        self._expanded: set[str] = set(presenter.expanded())
        self.last_message = ""
        self._model = EnvironmentTreeModel(self)
        self._proxy = EnvironmentFilter(self)
        self._proxy.setSourceModel(self._model)
        self._build()
        self.reload()

    # Building

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["s"], SPACING["s"], SPACING["s"], SPACING["s"])
        column.setSpacing(SPACING["s"])
        bar = QHBoxLayout()
        bar.setSpacing(SPACING["xs"])
        # One "+ Add" whose menu follows the selection (INT-055): a client always, an org
        # family in the selected client, an environment in the selected family.
        self._add = QToolButton()
        self._add.setObjectName("addButton")
        self._add.setAccessibleName("Add client, org family or environment")
        self._add.setText("+ Add")
        self._add.setProperty("arrowInText", True)
        self._add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._add_menu = QMenu(self._add)
        self._add_menu.setObjectName("addMenu")
        self._add_menu.aboutToShow.connect(self._fill_add_menu)
        self._add.setMenu(self._add_menu)
        bar.addWidget(self._add)
        bar.addStretch(1)
        column.addLayout(bar)
        # Expand all and Collapse all read as links on a row of their own above the tree, so
        # the dock fits its 260 px (INT-054).
        tree_bar = QHBoxLayout()
        tree_bar.setSpacing(SPACING["xs"])
        expand = _button("Expand all", "expandAllButton", flat=True)
        expand.clicked.connect(self.expand_all)
        collapse = _button("Collapse all", "collapseAllButton", flat=True)
        collapse.clicked.connect(self.collapse_all)
        tree_bar.addWidget(expand)
        tree_bar.addWidget(collapse)
        tree_bar.addStretch(1)
        self._filter = QLineEdit()
        self._filter.setObjectName("envFilter")
        self._filter.setAccessibleName("Filter clients, orgs and environments")
        self._filter.setPlaceholderText("Filter clients, orgs and environments")
        self._filter.setClearButtonEnabled(True)
        self._filter.textChanged.connect(self._filter_changed)
        column.addWidget(self._filter)
        column.addWidget(_label("Filter keeps parents of matches visible", "filterNote", "muted"))
        self._archived = QCheckBox("Show archived")
        self._archived.setObjectName("showArchived")
        self._archived.toggled.connect(self._archived_toggled)
        column.addWidget(self._archived)
        column.addLayout(tree_bar)
        self._tree = QTreeView()
        self._tree.setObjectName("envTree")
        self._tree.setAccessibleName("Clients, org families and environments")
        self._tree.setHeaderHidden(True)
        self._tree.setUniformRowHeights(True)
        self._tree.setMouseTracking(True)
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.setModel(self._proxy)
        self._tree.customContextMenuRequested.connect(self._show_menu)
        self._tree.expanded.connect(lambda index: self._expansion(index, opened=True))
        self._tree.collapsed.connect(lambda index: self._expansion(index, opened=False))
        self._tree.selectionModel().currentChanged.connect(self._current_changed)
        self._tree.entered.connect(self._hovered)
        self._tree.viewport().installEventFilter(self)
        # A "…" button on the hovered row opens the same menu as a right-click, so the
        # actions can be found without knowing to right-click (INT-055).
        self._row_button = QToolButton(self._tree.viewport())
        self._row_button.setObjectName("rowMenuButton")
        self._row_button.setProperty("iconOnly", True)
        components.set_icon(self._row_button, "ellipsis")
        self._row_button.setAutoRaise(True)
        self._row_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._row_button.clicked.connect(self._open_row_menu)
        self._row_button.hide()
        self._row_index = QPersistentModelIndex()
        column.addWidget(self._tree, 1)
        self._first_client = _button("Add your first client", "addFirstClient")
        self._first_client.setProperty("primary", True)
        self._first_client.clicked.connect(self.add_client)
        self._first_client.setHidden(True)
        column.addWidget(self._first_client, 0, Qt.AlignmentFlag.AlignHCenter)
        self._active = _label("Active: none selected", "envActive")
        self._source = _label("", "envSource")
        self._target = _label("", "envTarget")
        for footer in (self._active, self._source, self._target):
            column.addWidget(footer)
        self._show_picks()

    # Showing

    @property
    def tree(self) -> QTreeView:
        return self._tree

    def reload(self) -> None:
        """Rebuild the tree from the registry, keeping the selection and expanded nodes."""
        current = self._tree.currentIndex().data(KEY_ROLE)
        self._restoring = True
        try:
            self._model.set_nodes(self._presenter.tree())
            self._apply_expansion()
            if current is not None:
                index = self.index_for(str(current))
                if index.isValid():
                    self._tree.setCurrentIndex(index)
        finally:
            self._restoring = False
        self._row_button.hide()
        self._first_client.setHidden(self._presenter.has_clients())
        self._show_picks()

    def _apply_expansion(self) -> None:
        if self._proxy.text:
            self._tree.expandAll()
            return
        self._tree.collapseAll()
        for key in self._expanded:
            index = self.index_for(key)
            if index.isValid():
                self._tree.expand(index)

    def index_for(self, key: str, parent: QModelIndex | None = None) -> QModelIndex:
        """The tree's index for a node ID (or "unassigned"), if it is showing."""
        parent = parent if parent is not None else QModelIndex()
        for row in range(self._proxy.rowCount(parent)):
            index = self._proxy.index(row, 0, parent)
            if index.data(KEY_ROLE) == key:
                return index
            found = self.index_for(key, index)
            if found.isValid():
                return found
        return QModelIndex()

    def select(self, key: str, *, quiet: bool = False) -> None:
        index = self.index_for(key)
        if not index.isValid():
            return
        self._restoring = quiet
        try:
            self._tree.setCurrentIndex(index)
        finally:
            self._restoring = False
        self._show_active(index)

    def _show_active(self, index: QModelIndex) -> None:
        if not index.isValid():
            self._active.setText("Active: none selected")
            return
        kind = NodeKind(str(index.data(KIND_ROLE)))
        crumb = self._presenter.breadcrumb(kind, index.data(ID_ROLE))
        self._active.setText(f"Active: {crumb}")

    def _show_picks(self) -> None:
        self._source.setText(f"Source: {self._presenter.source_text()}")
        self._target.setText(f"Target: {self._presenter.target_text()}")

    # Expanding (ENV-03, ENV-05)

    def _save_expanded(self) -> None:
        try:
            self._presenter.save_expanded(self._expanded)
        except DataLoaderError as error:
            self._say(str(error))

    def _expansion(self, index: QModelIndex, *, opened: bool) -> None:
        if self._restoring or self._proxy.text:
            return
        key = str(index.data(KEY_ROLE))
        if NodeKind(str(index.data(KIND_ROLE))) not in {NodeKind.CLIENT, NodeKind.FAMILY}:
            return
        if opened:
            self._expanded.add(key)
        else:
            self._expanded.discard(key)
        self._save_expanded()

    def _all_parents(self, parent: QModelIndex | None = None) -> list[str]:
        parent = parent if parent is not None else QModelIndex()
        keys: list[str] = []
        for row in range(self._model.rowCount(parent)):
            index = self._model.index(row, 0, parent)
            if self._model.rowCount(index):
                keys.append(str(index.data(KEY_ROLE)))
                keys.extend(self._all_parents(index))
        return keys

    def expand_all(self) -> None:
        self._restoring = True
        try:
            self._tree.expandAll()
        finally:
            self._restoring = False
        if not self._proxy.text:
            self._expanded = set(self._all_parents())
            self._save_expanded()

    def collapse_all(self) -> None:
        self._restoring = True
        try:
            self._tree.collapseAll()
        finally:
            self._restoring = False
        if not self._proxy.text:
            self._expanded = set()
            self._save_expanded()

    # Reacting

    def _filter_changed(self, text: str) -> None:
        self._restoring = True
        try:
            self._proxy.set_text(text)
            self._apply_expansion()
        finally:
            self._restoring = False

    def _archived_toggled(self, checked: bool) -> None:
        self._presenter.set_show_archived(checked)
        self.reload()

    def _current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if not current.isValid():
            return
        self._show_active(current)
        if self._restoring:
            return
        self.nodeSelected.emit(str(current.data(KIND_ROLE)), current.data(ID_ROLE))

    def _say(self, text: str) -> None:
        self.last_message = text
        self.message.emit(text)

    # The context menu (ENV-04)

    def build_menu(self, index: _ModelIndex) -> QMenu:
        menu = QMenu(self)
        menu.setObjectName("envMenu")
        menu.setToolTipsVisible(True)
        if not index.isValid():
            return menu
        kind = NodeKind(str(index.data(KIND_ROLE)))
        node_id = index.data(ID_ROLE)
        for state in self._presenter.actions(kind, node_id):
            if kind is NodeKind.ENVIRONMENT and state.key in _SEPARATE_BEFORE:
                menu.addSeparator()
            action = menu.addAction(state.label)
            action.setEnabled(state.enabled)
            if state.reason:
                action.setToolTip(state.reason)
                action.setStatusTip(state.reason)
            action.triggered.connect(
                lambda _checked=False, k=state.key: self.run_action(k, kind, node_id)
            )
        return menu

    def _selected(self) -> tuple[NodeKind | None, str | None]:
        """The selected node's kind and ID (both None with nothing selected)."""
        index = self._tree.currentIndex()
        if not index.isValid():
            return None, None
        return NodeKind(str(index.data(KIND_ROLE))), index.data(ID_ROLE)

    def set_icon_color(self, color: str) -> None:
        self._model.set_icon_color(color)

    def add_environment_here(self) -> bool:
        """Add an environment to the selected org family, or to the selected environment's
        family (INT-058: the page's Add environment). False when the selection has none."""
        kind, node_id = self._selected()
        for choice in self._presenter.add_menu(kind or NodeKind.CLIENT, node_id):
            if choice.key == "add_environment" and choice.parent_id is not None:
                self._add_environment(NodeKind.FAMILY, choice.parent_id)
                return True
        return False

    def add_menu(self) -> QMenu:
        """The "+ Add" menu as it reads for the current selection."""
        self._fill_add_menu()
        return self._add_menu

    def _fill_add_menu(self) -> None:
        self._add_menu.clear()
        kind, node_id = self._selected()
        for choice in self._presenter.add_menu(kind or NodeKind.CLIENT, node_id):
            action = self._add_menu.addAction(choice.label)
            action.triggered.connect(
                lambda _checked=False, c=choice: self._run_add(c.key, c.parent_id)
            )

    def _run_add(self, key: str, parent_id: str | None) -> None:
        if key == "add_client" or parent_id is None:
            self.add_client()
        elif key == "add_family":
            self._add_family(NodeKind.CLIENT, parent_id)
        else:
            self._add_environment(NodeKind.FAMILY, parent_id)

    def _hovered(self, index: QModelIndex) -> None:
        if not index.isValid():
            self._row_button.hide()
            return
        self._row_index = QPersistentModelIndex(index)
        rect = self._tree.visualRect(index)
        if not rect.isValid() or not self._tree.viewport().rect().intersects(rect):
            self._row_button.hide()
            return
        side = max(18, rect.height() - 4)
        self._row_button.setFixedSize(side + 6, side)
        viewport = self._tree.viewport().rect()
        x = viewport.right() - self._row_button.width() - 2
        y = rect.top() + (rect.height() - side) // 2
        self._row_button.move(x, y)
        self._row_button.setAccessibleName(f"Actions for {index.data(LABEL_ROLE)}")
        self._row_button.setToolTip("Actions")
        self._row_button.show()
        self._row_button.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self._tree.viewport()
            and event.type() == QEvent.Type.Leave
            and not self._row_button.underMouse()
        ):
            self._row_button.hide()
        return super().eventFilter(watched, event)

    def row_menu(self) -> QMenu:
        """The menu of the row under the "…" button, the same as its right-click menu."""
        return self.build_menu(self._row_index)

    def _open_row_menu(self) -> None:
        menu = self.row_menu()
        menu.popup(self._row_button.mapToGlobal(self._row_button.rect().bottomLeft()))

    def _show_menu(self, point: QPoint) -> None:
        index = self._tree.indexAt(point)
        if index.isValid():
            self.build_menu(index).popup(self._tree.viewport().mapToGlobal(point))

    # Actions

    def _guard(self, action: Callable[[], object]) -> bool:
        try:
            action()
        except DataLoaderError as error:
            self._say(str(error))
            return False
        return True

    def _done(self, select: str | None = None) -> None:
        self.reload()
        if select is not None:
            parent = self._model_parent_key(select)
            if parent is not None and parent not in self._expanded:
                self._expanded.add(parent)
                self._save_expanded()
                self._apply_expansion()
            self.select(select)
            index = self.index_for(select)
            if index.isValid():
                self.nodeSelected.emit(str(index.data(KIND_ROLE)), index.data(ID_ROLE))
        self.changed.emit()

    def _model_parent_key(self, key: str) -> str | None:
        index = self.index_for(key)
        parent = index.parent() if index.isValid() else QModelIndex()
        return str(parent.data(KEY_ROLE)) if parent.isValid() else None

    def add_client(self) -> None:
        """Ask for a client's name and add it (the Add menu, Home and the empty tree)."""
        name = self.ask_name("Add client", "Client name")
        if not name:
            return
        made: list[str] = []
        if self._guard(lambda: made.append(self._presenter.add_client(name).id)):
            self._done(made[0])

    def run_action(self, key: str, kind: NodeKind, node_id: str | None) -> None:
        """Do what a menu item or details button asks, through the presenter."""
        if node_id is None:
            return
        handlers: dict[str, Callable[[NodeKind, str], None]] = {
            "add_family": self._add_family,
            "add_environment": self._add_environment,
            "rename": self._rename,
            "edit": self._edit,
            "archive": self._archive,
            "set_source": self._set_source,
            "set_target": self._set_target,
            "allow_writes": self._allow_writes,
            "keep_read_only": self._keep_read_only,
        }
        if self._controller is not None:
            handlers |= {
                "connect": self._connect,
                "disconnect": self._disconnect,
                "test": self._test,
                "view_org": self._view_org,
                "query_editor": self._query_editor,
            }
        handler = handlers.get(key)
        if handler is None:
            self._say(SIGN_IN_LATER)
            return
        handler(kind, node_id)

    def _add_family(self, _kind: NodeKind, client_id: str) -> None:
        name = self.ask_name("Add org family", "Org family name")
        if not name:
            return
        made: list[str] = []
        if self._guard(lambda: made.append(self._presenter.add_family(client_id, name).id)):
            self._done(made[0])

    def _add_environment(self, _kind: NodeKind, family_id: str) -> None:
        choice = self.ask_environment(family_id, None)
        if choice is None:
            return
        name, expected_type, _writes = choice
        made: list[str] = []
        if self._guard(
            lambda: made.append(self._presenter.add_environment(family_id, name, expected_type).id)
        ):
            self._done(made[0])

    def _rename(self, kind: NodeKind, node_id: str) -> None:
        current = self._presenter.name_of(kind, node_id)
        name = self.ask_name("Rename", "Name", current)
        if not name or name == current:
            return
        if self._guard(lambda: self._presenter.rename(kind, node_id, name)):
            self._done(node_id)

    def _edit(self, _kind: NodeKind, environment_id: str) -> None:
        environment = self._presenter.environment(environment_id)
        choice = self.ask_environment(environment.org_family_id, environment)
        if choice is None:
            return
        name, expected_type, writes = choice
        policy = writes if writes is not None else environment.access_policy
        if self._guard(
            lambda: self._presenter.edit_environment(environment_id, name, expected_type, policy)
        ):
            self._done(environment_id)

    def _allow_writes(self, _kind: NodeKind, environment_id: str) -> None:
        if self._guard(lambda: self._presenter.allow_writes(environment_id)):
            self._done(environment_id)

    def _keep_read_only(self, _kind: NodeKind, environment_id: str) -> None:
        if self._guard(lambda: self._presenter.keep_read_only(environment_id)):
            self._done(environment_id)

    def _archive(self, kind: NodeKind, node_id: str) -> None:
        if not self.confirm(self._presenter.archive_text(kind, node_id)):
            return
        if self._guard(lambda: self._presenter.archive(kind, node_id)):
            self._done()

    def _set_source(self, _kind: NodeKind, environment_id: str) -> None:
        if self._guard(lambda: self._presenter.set_source(environment_id)):
            self._show_picks()

    def _set_target(self, _kind: NodeKind, environment_id: str) -> None:
        if self._guard(lambda: self._presenter.set_target(environment_id)):
            self._show_picks()

    # Connections (INT-023)

    @property
    def controller(self) -> ConnectionController | None:
        return self._controller

    def _connection_changed(self, _environment_id: str) -> None:
        self.reload()
        self.changed.emit()

    def _connect(self, _kind: NodeKind, environment_id: str) -> None:
        controller = self._controller
        if controller is None:
            return
        if controller.busy:
            self._say("Another sign-in or test is still running. Try again when it finishes.")
            return
        environment = self._presenter.environment(environment_id)
        dialog = ConnectDialog(
            controller,
            environment_id,
            self._presenter.breadcrumb(NodeKind.ENVIRONMENT, environment_id),
            declared_line(environment),
            self,
        )
        self.last_dialog = dialog
        self.show_dialog(dialog)

    def _disconnect(self, _kind: NodeKind, environment_id: str) -> None:
        controller = self._controller
        if controller is None:
            return
        crumb = self._presenter.breadcrumb(NodeKind.ENVIRONMENT, environment_id)
        text = (
            f"Disconnect {crumb}? Its saved sign-ins are removed from the keychain and revoked "
            "at Salesforce where they can be. The environment and its binding stay; connect "
            "again to use it."
        )
        if self.confirm(text, title="Disconnect"):
            controller.disconnect_leaf(environment_id)

    def _test(self, _kind: NodeKind, environment_id: str) -> None:
        if self._controller is not None and self._controller.test(environment_id):
            self._say("Signing in with the saved sign-in…")

    def _view_org(self, _kind: NodeKind, environment_id: str) -> None:
        self.select(environment_id)
        self.nodeSelected.emit(NodeKind.ENVIRONMENT.value, environment_id)
        self.detailsRequested.emit(environment_id)

    def _query_editor(self, _kind: NodeKind, environment_id: str) -> None:
        self.select(environment_id)
        self.nodeSelected.emit(NodeKind.ENVIRONMENT.value, environment_id)
        self.pageRequested.emit("query")

    # Questions to the user; tests replace these.

    def show_dialog(self, dialog: QDialog) -> None:
        """Show a Connect dialog without blocking the window."""
        dialog.open()

    def ask_name(self, title: str, label: str, current: str = "") -> str | None:
        text, ok = QInputDialog.getText(self, title, label, text=current)
        return text.strip() if ok and text.strip() else None

    def ask_environment(
        self, family_id: str, environment: Environment | None
    ) -> EnvironmentChoice | None:
        dialog = EnvironmentDialog(self._presenter, family_id, environment, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.choice()

    def confirm(self, text: str, title: str = "Archive") -> bool:
        answer = QMessageBox.question(self, title, text)
        return answer == QMessageBox.StandardButton.Yes


class EnvironmentDialog(QDialog):
    """Add or edit an environment, with the one-production rule shown before saving (ENV-02)."""

    def __init__(
        self,
        presenter: EnvironmentPresenter,
        family_id: str,
        environment: Environment | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("environmentDialog")
        self._presenter = presenter
        self._family_id = family_id
        self._environment = environment
        crumb = presenter.breadcrumb(NodeKind.FAMILY, family_id)
        self.setWindowTitle(
            f"Add environment under {crumb}" if environment is None else f"Edit {environment.alias}"
        )
        form = QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        # Wide enough for its title and a roomy name box (Venkat's hand look, Dec 15).
        title = self.fontMetrics().horizontalAdvance(self.windowTitle())
        self.setMinimumWidth(max(420, title + 120))
        self._name = QLineEdit(environment.alias if environment else "")
        self._name.setObjectName("envName")
        self._name.setAccessibleName("Name")
        form.addRow("Name", self._name)
        self._type = QComboBox()
        self._type.setObjectName("envType")
        self._type.setAccessibleName("Type")
        for expected_type, text in TYPE_CHOICES:
            self._type.addItem(text, expected_type.value)
        chosen = environment.expected_type if environment else ExpectedType.SANDBOX
        self._type.setCurrentIndex(self._type.findData(chosen.value))
        form.addRow("Type", self._type)
        self._writes = QComboBox()
        self._writes.setObjectName("envWrites")
        self._writes.setAccessibleName("Writes")
        for policy, text in WRITES_CHOICES:
            self._writes.addItem(text, policy.value)
        if environment is not None:
            self._writes.setCurrentIndex(self._writes.findData(environment.access_policy.value))
            form.addRow("Writes", self._writes)
        else:
            self._writes.hide()
        self._rule = _label("", "envRule", "warning")
        self._rule.setHidden(True)
        form.addRow(self._rule)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.setObjectName("envButtons")
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Add" if environment is None else "Save")
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        form.addRow(self._buttons)
        self._name.textChanged.connect(self._update)
        self._type.currentIndexChanged.connect(self._update)
        self._update()

    def _chosen_type(self) -> ExpectedType:
        return ExpectedType(self._type.currentData())

    def _update(self) -> None:
        conflict = self._presenter.production_conflict(
            self._family_id,
            self._chosen_type(),
            environment_id=self._environment.id if self._environment else None,
        )
        self._rule.setText(f"⚠ {conflict}" if conflict else "")
        self._rule.setHidden(conflict is None)
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(bool(self._name.text().strip()) and conflict is None)

    def choice(self) -> EnvironmentChoice:
        writes = AccessPolicy(self._writes.currentData()) if self._environment is not None else None
        return self._name.text().strip(), self._chosen_type(), writes


def _clear(layout: QBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.hide()
            widget.setParent(None)  # off the tree now, so a lookup finds the new one
            widget.deleteLater()


def _check_row(index: int, name: str, expected: str, found: str, result: str) -> QWidget:
    """One check of the last verification: its name and result on one line, what was
    expected and found under it, so it fits the narrow context pane (mockup 04)."""
    row = QWidget()
    row.setObjectName(f"check_{index}")
    grid = QGridLayout(row)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(SPACING["s"])
    grid.setVerticalSpacing(2)
    title = _label(name, f"check_{index}_name")
    font = title.font()
    font.setBold(True)
    title.setFont(font)
    outcome = _label(result, f"check_{index}_result")
    outcome.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    detail = _label(f"Expected {expected}\nFound {found}", f"check_{index}_detail", "small")
    for part in (title, outcome, detail):
        part.setTextFormat(Qt.TextFormat.PlainText)
        part.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    grid.addWidget(title, 0, 0)
    grid.addWidget(outcome, 0, 1)
    grid.addWidget(detail, 1, 0, 1, 2)
    grid.setColumnStretch(0, 1)
    row.setAccessibleName(f"{name}: {result}. Expected {expected}. Found {found}.")
    return row


#: The icon on the details panel's main button, by action (INT-058).
_MAIN_ICONS: Final = {"test": "key-round", "connect": "key-round", "add_family": "plus"}
#: The details panel's own buttons beside the main one (INT-058).
_SECONDARY: Final = {
    "set_source": ("detailSource", "arrow-up"),
    "set_target": ("detailTarget", "arrow-down"),
}
_OVERVIEW, _PROFILES, _HISTORY = 0, 1, 2


def _icon_label(icon: str, name: str) -> QLabel:
    mark = components.label("", name)
    mark.setProperty("inlineIcon", True)
    mark.setProperty(components.ICON_PROPERTY, icon)
    mark.setFixedSize(20, 20)
    return mark


class EnvironmentDetails(QWidget):
    """The selected node's details, laid out as the Dec 15 concept (INT-058; ENV-06,
    ENV-07): the name as a heading, the breadcrumb with its chips, tabs for the overview,
    the sign-in profiles and the last verification, the main action with its own buttons
    beside it and the rest under "…", and the note."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("nodeDetails")
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["l"], SPACING["l"], SPACING["l"], SPACING["l"])
        column.setSpacing(SPACING["s"])
        self._title = _label("", "nodeTitle", "pageTitle")
        column.addWidget(self._title)
        crumbs = QHBoxLayout()
        crumbs.setSpacing(SPACING["s"])
        self._crumb = _label("", "nodeBreadcrumb", "muted")
        self._crumb.setWordWrap(False)
        crumbs.addWidget(self._crumb)
        self._chips = QHBoxLayout()
        self._chips.setSpacing(SPACING["xs"])
        crumbs.addLayout(self._chips)
        crumbs.addStretch(1)
        column.addLayout(crumbs)
        self._message = _label("", "connectionMessage")
        self._message.setWordWrap(True)
        self._message.setHidden(True)
        column.addWidget(self._message)
        self._tabs = QTabWidget()
        self._tabs.setObjectName("detailTabs")
        self._tabs.setDocumentMode(True)
        self._tabs.tabBar().setProperty("underline", True)
        self._tabs.addTab(self._build_overview(), "Overview")
        self._tabs.addTab(self._build_profiles(), "Sign-in profiles")
        self._tabs.addTab(self._build_history(), "History")
        column.addWidget(self._tabs)
        self._run: Callable[[str], None] = lambda _key: None
        self._buttons = QVBoxLayout()
        column.addLayout(self._buttons)
        self._note = components.card("envNote", "Note")
        note_row = QHBoxLayout(self._note)
        note_row.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        note_row.setSpacing(SPACING["s"])
        note_row.addWidget(_icon_label("shield-check", "envNoteIcon"))
        self._note_text = _label("", "envNoteText")
        self._note_text.setWordWrap(True)
        note_row.addWidget(self._note_text, 1)
        # INT-148: Allow writes and Keep read-only, for a production left read-only by the
        # old default.
        self._note_buttons = QHBoxLayout()
        self._note_buttons.setSpacing(SPACING["xs"])
        note_row.addLayout(self._note_buttons)
        self._note.setHidden(True)
        column.addWidget(self._note)
        column.addStretch(1)

    def _build_overview(self) -> QWidget:
        page = QWidget()
        page.setObjectName("overviewTab")
        column = QVBoxLayout(page)
        column.setContentsMargins(0, SPACING["s"], 0, 0)
        column.setSpacing(SPACING["s"])
        self._form = QFormLayout()
        self._form.setHorizontalSpacing(SPACING["xl"])
        self._form.setVerticalSpacing(SPACING["s"])
        column.addLayout(self._form)
        self._profile_heading = _label("Active sign-in profile", "activeProfileHeading", "section")
        column.addWidget(self._profile_heading)
        self._profile_card = components.card("profileCard", "Active sign-in profile")
        card = QHBoxLayout(self._profile_card)
        card.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        card.setSpacing(SPACING["m"])
        card.addWidget(_icon_label("key-round", "profileIcon"))
        self._profile_name = _label("", "profileName", "value")
        self._profile_method = _label("", "profileMethod", "muted")
        self._profile_state = _label("", "profileState")
        for part in (self._profile_name, self._profile_method, self._profile_state):
            card.addWidget(part)
        card.addStretch(1)
        column.addWidget(self._profile_card)
        return page

    def _build_profiles(self) -> QWidget:
        self._profiles = QWidget()
        self._profiles.setObjectName("profilesPanel")
        profiles = QVBoxLayout(self._profiles)
        profiles.setContentsMargins(0, SPACING["s"], 0, 0)
        profiles.addWidget(_label("Sign-in profiles", "profilesHeading", "heading"))
        self._profiles_note = _label("", "profilesNote", "muted")
        profiles.addWidget(self._profiles_note)
        self._add_profile = _button("+ Add profile", "addProfileButton")
        self._add_profile.setEnabled(False)
        self._add_profile.setToolTip(SIGN_IN_LATER)
        self._add_profile.clicked.connect(lambda: self._run("connect"))
        profiles.addWidget(self._add_profile, 0, Qt.AlignmentFlag.AlignLeft)
        profiles.addWidget(_label("Each operation pins one profile.", "pinNote", "muted"))
        profiles.addStretch(1)
        return self._profiles

    def _build_history(self) -> QWidget:
        page = QWidget()
        page.setObjectName("historyTab")
        column = QVBoxLayout(page)
        column.setContentsMargins(0, SPACING["s"], 0, 0)
        column.setSpacing(SPACING["s"])
        self._checks_heading = _label("Last verification", "checksHeading", "heading")
        self._checks = QWidget()
        self._checks.setObjectName("checksList")
        self._checks.setAccessibleName("Last verification")
        self._check_rows = QVBoxLayout(self._checks)
        self._check_rows.setContentsMargins(0, 0, 0, 0)
        self._check_rows.setSpacing(SPACING["s"])
        self._history_empty = _label(
            "No sign-in checked in this session yet. Connect fills this in.",
            "historyEmpty",
            "muted",
        )
        self._history_empty.setWordWrap(True)
        for shown in (self._checks_heading, self._checks, self._history_empty):
            column.addWidget(shown)
        column.addStretch(1)
        return page

    @property
    def tabs(self) -> QTabWidget:
        return self._tabs

    def show_details(self, details: NodeDetails, run: Callable[[str], None]) -> None:
        self._title.setText(details.title)
        self._crumb.setText(details.breadcrumb)
        _clear(self._chips)
        for index, chip in enumerate(details.chips):
            shown = _label(chip.text, f"chip_{index}")
            shown.setProperty("chip", chip.tone)
            shown.setAccessibleName(chip.text)
            self._chips.addWidget(shown)
            shown.setVisible(True)  # now, not when the layout's queued show runs
        while self._form.rowCount():
            self._form.removeRow(0)
        for label, value in details.rows:
            shown = _label(value, f"row_{label.replace(' ', '_')}")
            shown.setWordWrap(True)
            caption = _label(label, f"rowLabel_{label.replace(' ', '_')}", "muted")
            self._form.addRow(caption, shown)
        self._run = run
        environment = bool(details.profiles)
        self._show_profile(details, shown=environment)
        for tab in (_PROFILES, _HISTORY):
            self._tabs.setTabVisible(tab, environment)
        if not environment:
            self._tabs.setCurrentIndex(_OVERVIEW)
        self._profiles_note.setText(details.profiles)
        self._add_profile.setEnabled(details.can_add_profile)
        self._add_profile.setToolTip("" if details.can_add_profile else SIGN_IN_LATER)
        self._message.setText(details.message)
        self._message.setHidden(not details.message)
        _clear(self._check_rows)
        for index, (name, expected, found, result) in enumerate(details.checks):
            self._check_rows.addWidget(_check_row(index, name, expected, found, result))
        for part in (self._checks_heading, self._checks):
            part.setHidden(not details.checks)
        self._history_empty.setHidden(bool(details.checks))
        self._note_text.setText(details.note)
        self._note.setHidden(not details.note)
        _clear(self._note_buttons)
        for key, text in details.note_actions:
            note_button = _button(text, f"envNote_{key}")
            note_button.clicked.connect(lambda _checked=False, k=key: run(k))
            self._note_buttons.addWidget(note_button)
        _clear(self._buttons)
        actions = self._actions(details, run)
        self._buttons.addWidget(actions)
        actions.setVisible(True)

    def _show_profile(self, details: NodeDetails, *, shown: bool) -> None:
        self._profile_heading.setVisible(shown)
        self._profile_card.setVisible(shown)
        card = details.profile
        if card is None:
            self._profile_name.setText("No sign-in profile yet")
            self._profile_method.setText("Connect adds one.")
            self._profile_method.setHidden(False)
            self._profile_state.setHidden(True)
            return
        self._profile_name.setText(card.name)
        self._profile_method.setText(card.method)
        # A profile named after its method would say the same thing twice.
        self._profile_method.setHidden(card.method == card.name)
        self._profile_state.setText(card.state)
        self._profile_state.setProperty("chip", card.tone)
        self._profile_state.style().unpolish(self._profile_state)
        self._profile_state.style().polish(self._profile_state)
        self._profile_state.setHidden(False)

    def _actions(self, details: NodeDetails, run: Callable[[str], None]) -> QWidget:
        """One main action as a filled button (INT-055), Set as source and Set as target as
        their own buttons and the rest under "…" (INT-058, as the concept draws them)."""
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        main = next((s for s in details.buttons if s.key == details.main), None)
        shown = [main] if main is not None else []
        if main is not None:
            button = _button(main.label, "detailMain")
            button.setProperty("primary", True)
            icon = _MAIN_ICONS.get(main.key)
            if icon:
                components.set_icon(button, icon)
            row.addWidget(self._wire(button, main, run))
        for key in details.secondary:
            state = next((s for s in details.buttons if s.key == key), None)
            if state is None or key not in _SECONDARY:
                continue
            name, icon = _SECONDARY[key]
            button = _button(state.label, name)
            components.set_icon(button, icon)
            row.addWidget(self._wire(button, state, run))
            shown.append(state)
        rest = [s for s in details.buttons if s not in shown]
        if rest:
            more = QToolButton()
            more.setObjectName("detailMore")
            more.setProperty("arrowInText", True)
            more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            components.set_icon(more, "ellipsis")
            more.setAccessibleName(f"More actions for {details.title}")
            more.setToolTip("More actions")
            more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(more)
            menu.setObjectName("detailMoreMenu")
            menu.setToolTipsVisible(True)
            for state in rest:
                action = menu.addAction(state.label)
                action.setObjectName(f"detail_{state.key}")
                action.setEnabled(state.enabled)
                if state.reason:
                    action.setToolTip(state.reason)
                action.triggered.connect(lambda _checked=False, k=state.key: run(k))
            more.setMenu(menu)
            row.addWidget(more)
        row.addStretch(1)
        holder = QWidget()
        holder.setObjectName("detailActions")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, SPACING["s"], 0, 0)
        column.setSpacing(SPACING["xs"])
        column.addLayout(row)
        if main is not None and details.main_hint:
            # INT-108: what pressing the main button does, in one line under it.
            hint = _label(details.main_hint, "detailMainHint", "muted")
            hint.setAccessibleName(details.main_hint)
            column.addWidget(hint)
        return holder

    @staticmethod
    def _wire(button: QPushButton, state: ActionState, run: Callable[[str], None]) -> QPushButton:
        button.setEnabled(state.enabled)
        if state.reason:
            button.setToolTip(state.reason)
        button.clicked.connect(lambda _checked=False, k=state.key: run(k))
        button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        button.resize(button.sizeHint())
        return button
