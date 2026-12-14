"""The Data page (INT-014), laid out as the approved grid and profile mockup.

A toolbar (table, filters, sort, columns, row count), a search box, the paged grid and the
profile panel for the selected column: its counts, its formats, the issues in the table
and the advice. Widgets show only what the `DataPresenter` holds and pass clicks to it; no
rule lives here (GUI-01). Nulls and blanks are marked in words, not color (GUI-05).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, override

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSplitter,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preview import ColumnFilter, Drill, FilterOp, GridPage
from dataloaderpp.ui import components
from dataloaderpp.ui.data_view import BLANK_TEXT, NULL_TEXT, REIMPORT_REASON, DataPresenter
from dataloaderpp.ui.skins import SPACING

type AnyIndex = QModelIndex | QPersistentModelIndex

DRILL_ROLE: Final = Qt.ItemDataRole.UserRole + 1
COLUMN_ROLE: Final = Qt.ItemDataRole.UserRole + 2
_PROFILE_LABELS: Final = ("Rows", "Null or blank", "Unique", "Duplicates", "Length", "Formats")
_SEARCH_DELAY_MS: Final = 200
_FILTER_OPS: Final = (
    (FilterOp.CONTAINS, "contains"),
    (FilterOp.EQUALS, "equals"),
    (FilterOp.IS_BLANK, "is blank"),
    (FilterOp.NOT_BLANK, "is not blank"),
)


def _named[W: QWidget](widget: W, name: str, accessible: str | None = None) -> W:
    return components.named(widget, name, accessible)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    return components.label(text, name, role)


def _button(text: str, name: str, icon: str | None = None) -> QPushButton:
    return components.button(text, name, icon=icon, accessible=text.rstrip("…"))


def _waiting(button: QPushButton) -> QPushButton:
    button.setEnabled(False)
    button.setToolTip(REIMPORT_REASON)
    button.setAccessibleDescription(REIMPORT_REASON)
    return button


class GridTableModel(QAbstractTableModel):
    """One page of the grid: text values with null and blank marked in words."""

    def __init__(self) -> None:
        super().__init__()
        self._page: GridPage | None = None
        self._headers: tuple[str, ...] = ()

    def set_page(self, page: GridPage | None, headers: tuple[str, ...]) -> None:
        self.beginResetModel()
        self._page = page
        self._headers = headers if page is not None else ()
        self.endResetModel()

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
        if role == Qt.ItemDataRole.FontRole and missing:
            font = QFont()
            font.setItalic(True)
            return font
        return None

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if role != Qt.ItemDataRole.DisplayRole or self._page is None:
            return None
        if orientation is Qt.Orientation.Horizontal:
            return self._headers[section] if 0 <= section < len(self._headers) else None
        numbers = self._page.row_numbers
        return str(numbers[section]) if 0 <= section < len(numbers) else None

    @override
    def flags(self, index: AnyIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable


class FilterDialog(QDialog):
    """Pick a column, how to match and, for contains or equals, the text."""

    def __init__(self, columns: tuple[str, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add filter")
        form = QFormLayout(self)
        self._column = _named(QComboBox(), "filterColumn", "Column")
        self._column.addItems(list(columns))
        form.addRow("Column", self._column)
        self._op = _named(QComboBox(), "filterOp", "Match")
        for op, text in _FILTER_OPS:
            self._op.addItem(text, op.value)
        form.addRow("Match", self._op)
        self._value = _named(QLineEdit(), "filterValue", "Text")
        form.addRow("Text", self._value)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._op.currentIndexChanged.connect(self._update)
        self._update()

    def _update(self) -> None:
        self._value.setEnabled(
            FilterOp(self._op.currentData()) in {FilterOp.CONTAINS, FilterOp.EQUALS}
        )

    def chosen(self) -> ColumnFilter | None:
        op = FilterOp(self._op.currentData())
        value = self._value.text() if self._value.isEnabled() else ""
        if not self._column.currentText() or (self._value.isEnabled() and not value):
            return None
        return ColumnFilter(column=self._column.currentText(), op=op, value=value)


class DataPage(QWidget):
    """The grid and profile view of the open workspace's tables."""

    message = Signal(str)
    #: Open in Prepare, Add fix step or Exclude column: the action ("open", "fix" or
    #: "exclude"), the table's artifact ID and the selected column ("" when none).
    prepareRequested = Signal(str, str, str)

    def __init__(self, presenter: DataPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._presenter = presenter
        self._syncing = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(_SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self._search)
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["l"], SPACING["m"], SPACING["l"], SPACING["s"])
        column.setSpacing(SPACING["s"])
        column.addLayout(self._build_toolbar())
        column.addWidget(self._build_drill_bar())
        self._empty = _label("", "emptyNote", "muted")
        self._empty.setWordWrap(True)
        column.addWidget(self._empty)
        self._body = _named(QSplitter(Qt.Orientation.Horizontal), "dataSplitter")
        self._body.addWidget(self._build_grid())
        self._body.addWidget(self._build_profile_panel())
        self._body.setStretchFactor(0, 3)
        self._body.setStretchFactor(1, 1)
        column.addWidget(self._body, 1)
        self.refresh()

    # Building

    def _build_toolbar(self) -> QVBoxLayout:
        rows = QVBoxLayout()
        rows.setSpacing(SPACING["s"])
        top = QHBoxLayout()
        top.setSpacing(SPACING["s"])
        self._tables = _named(QComboBox(), "tableCombo", "Table")
        self._tables.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._tables.setMinimumContentsLength(26)
        self._tables.currentIndexChanged.connect(self._table_chosen)
        top.addWidget(self._tables)
        top.addWidget(_waiting(_button("Re-import options…", "reimportButton", "refresh-cw")))
        self._open_prepare = _button("Open in Prepare", "openPrepareButton", "wand-sparkles")
        self._open_prepare.clicked.connect(lambda: self._to_prepare("open"))
        top.addWidget(self._open_prepare)
        top.addStretch(1)
        self._count = _label("", "countLabel")
        top.addWidget(self._count)
        rows.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        self._add_filter = _button("+ Filter", "addFilterButton")
        self._add_filter.setAccessibleName("Add filter")
        self._add_filter.clicked.connect(self._filter_clicked)
        row.addWidget(self._add_filter)
        self._clear_filters = _button("Clear filters", "clearFiltersButton")
        self._clear_filters.clicked.connect(lambda: self._act(self._presenter.clear_filters))
        row.addWidget(self._clear_filters)
        self._sort = _label("", "sortLabel")
        row.addWidget(self._sort)
        self._columns = _named(QToolButton(), "columnsButton", "Columns")
        self._columns.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        components.set_icon(self._columns, "columns-3")
        self._columns.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._columns.setMenu(QMenu(self._columns))
        row.addWidget(self._columns)
        self._search_box = _named(QLineEdit(), "searchBox", "Search rows")
        self._search_box.setPlaceholderText("Search the visible columns")
        self._search_box.setClearButtonEnabled(True)
        self._search_box.textChanged.connect(lambda _text: self._search_timer.start())
        row.addWidget(self._search_box, 1)
        rows.addLayout(row)
        self._filters = _label("", "filterLabel", "muted")
        self._filters.setWordWrap(True)
        rows.addWidget(self._filters)
        return rows

    def _build_drill_bar(self) -> QFrame:
        self._drill_bar = _named(QFrame(), "drillBar")
        self._drill_bar.setProperty("panel", True)
        row = QHBoxLayout(self._drill_bar)
        row.setContentsMargins(SPACING["m"], SPACING["xs"], SPACING["s"], SPACING["xs"])
        self._drill_label = _label("", "drillLabel")
        row.addWidget(self._drill_label, 1)
        clear = _button("Show all rows", "clearDrillButton")
        clear.clicked.connect(lambda: self._act(self._presenter.clear_drill))
        row.addWidget(clear)
        return self._drill_bar

    def _build_grid(self) -> QWidget:
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        self._model = GridTableModel()
        self._grid = _named(QTableView(), "dataGrid", "Data grid")
        self._grid.setModel(self._model)
        self._grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self._grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        components.style_table(self._grid, row_numbers=True)
        # Tab leaves the grid; the arrow keys move between cells (GUI-05).
        self._grid.setTabKeyNavigation(False)
        header = self._grid.horizontalHeader()
        header.setSectionsClickable(True)
        header.setDefaultSectionSize(150)
        header.sectionClicked.connect(self._header_clicked)
        self._grid.selectionModel().currentChanged.connect(self._cell_changed)
        column.addWidget(self._grid, 1)
        row = QHBoxLayout()
        self._previous = _button("\N{SINGLE LEFT-POINTING ANGLE QUOTATION MARK} Prev", "prevButton")
        self._previous.setAccessibleName("Previous page")
        self._previous.clicked.connect(lambda: self._act(self._presenter.previous_page))
        row.addWidget(self._previous)
        self._range = _label("", "rangeLabel")
        row.addWidget(self._range)
        self._next = _button("Next \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK}", "nextButton")
        self._next.setAccessibleName("Next page")
        self._next.clicked.connect(lambda: self._act(self._presenter.next_page))
        row.addWidget(self._next)
        row.addStretch(1)
        self._timing = _label("", "timingLabel", "muted")
        row.addWidget(self._timing)
        column.addLayout(row)
        return holder

    def _build_profile_panel(self) -> QFrame:
        panel = _named(QFrame(), "profilePanel", "Profile")
        panel.setProperty("panel", True)
        panel.setMinimumWidth(280)
        column = QVBoxLayout(panel)
        column.setContentsMargins(SPACING["l"], SPACING["m"], SPACING["l"], SPACING["l"])
        column.setSpacing(SPACING["s"])
        self._column_title = _label("", "columnTitle", "heading")
        column.addWidget(self._column_title)
        self._method = _label("", "methodLabel", "muted")
        column.addWidget(self._method)
        form = QFormLayout()
        self._profile_values: dict[str, QLabel] = {}
        for text in _PROFILE_LABELS:
            value = _label("", f"profile_{text.replace(' ', '_')}")
            self._profile_values[text] = value
            form.addRow(text, value)
        column.addLayout(form)
        column.addWidget(_label("Formats found", "formatsTitle", "heading"))
        self._formats = _named(QListWidget(), "formatsList", "Formats found")
        self._formats.setWordWrap(True)
        self._formats.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._formats.itemActivated.connect(self._format_activated)
        components.attach_empty_state(
            self._formats, "No formats yet", "Profile the table to see them."
        )
        column.addWidget(self._formats)
        column.addWidget(_label("Issues in this dataset", "issuesTitle", "heading"))
        self._issues = _named(QListWidget(), "issuesList", "Issues in this dataset")
        self._issues.setWordWrap(True)
        self._issues.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._issues.itemActivated.connect(lambda item: self._open_issue(item, drill=True))
        self._issues.currentRowChanged.connect(lambda _row: self._show_issue_buttons())
        components.attach_empty_state(self._issues, "No issues listed")
        column.addWidget(self._issues)
        row = QHBoxLayout()
        self._show_rows = _button("Show rows", "showRowsButton")
        self._show_rows.clicked.connect(
            lambda: self._open_issue(self._issues.currentItem(), drill=True)
        )
        row.addWidget(self._show_rows)
        self._details = _button("Details", "detailsButton")
        self._details.clicked.connect(
            lambda: self._open_issue(self._issues.currentItem(), drill=False)
        )
        row.addWidget(self._details)
        column.addLayout(row)
        self._advice = _label(self._presenter.advice_text(), "adviceLabel", "muted")
        self._advice.setWordWrap(True)
        column.addWidget(self._advice)
        row = QHBoxLayout()
        self._add_fix = _button("Add fix step", "addFixButton")
        self._add_fix.clicked.connect(lambda: self._to_prepare("fix"))
        self._exclude = _button("Exclude column", "excludeButton")
        self._exclude.clicked.connect(lambda: self._to_prepare("exclude"))
        row.addWidget(self._add_fix)
        row.addWidget(self._exclude)
        column.addLayout(row)
        self._profile_note = _label("", "profileNote", "muted")
        self._profile_note.setWordWrap(True)
        column.addWidget(self._profile_note)
        self._profile_now = _button("Profile now", "profileNowButton", "chart-column")
        self._profile_now.setProperty("primary", True)
        self._profile_now.clicked.connect(lambda: self._act(self._presenter.profile_now))
        column.addWidget(self._profile_now)
        column.addStretch(1)
        return panel

    # Showing

    def show_workspace(self, workspace_id: str | None, active_client: str | None) -> None:
        """Show ``workspace_id``'s tables; nothing changes when it is already shown."""
        if workspace_id == self._presenter.workspace_id and workspace_id is not None:
            return
        self._act(lambda: self._presenter.set_workspace(workspace_id, active_client))

    def reload(self, workspace_id: str | None, active_client: str | None) -> None:
        """Read the workspace's tables again, for instance after an import."""
        self._act(lambda: self._presenter.set_workspace(workspace_id, active_client))

    def focus_profile(self) -> None:
        self._issues.setFocus() if self._presenter.has_profile() else self._profile_now.setFocus()

    def refresh(self) -> None:
        p = self._presenter
        self._syncing = True
        try:
            self._tables.clear()
            self._tables.addItems(p.table_labels())
            self._tables.setCurrentIndex(p.table_index if p.table_labels() else -1)
            self._fill_columns_menu()
        finally:
            self._syncing = False
        empty = p.empty_text()
        self._empty.setText(empty)
        self._empty.setVisible(bool(empty))
        self._body.setVisible(not empty)
        for widget in (
            self._add_filter,
            self._clear_filters,
            self._columns,
            self._search_box,
            self._open_prepare,
        ):
            widget.setEnabled(not empty)
        column_chosen = not empty and p.selected_column is not None
        self._add_fix.setEnabled(column_chosen)
        self._exclude.setEnabled(column_chosen)
        self._refresh_grid()

    def _fill_columns_menu(self) -> None:
        p = self._presenter
        menu = self._columns.menu()
        menu.clear()
        visible = set(p.visible_columns())
        for name in p.all_columns():
            action = QAction(name, menu)
            action.setCheckable(True)
            action.setChecked(name in visible)
            action.toggled.connect(lambda _on, n=name: self._column_toggled(n))
            menu.addAction(action)
        self._columns.setText(p.columns_text())

    def _refresh_grid(self) -> None:
        p = self._presenter
        visible = p.visible_columns()
        self._model.set_page(p.page, tuple(p.header(c) for c in visible))
        self._count.setText(p.count_text())
        self._range.setText(p.range_text())
        self._timing.setText(p.timing_text())
        self._sort.setText(p.sort_text() if p.page is not None else "")
        filters = p.filter_texts()
        self._filters.setText("Filters: " + "; ".join(filters) if filters else "")
        self._filters.setVisible(bool(filters))
        self._clear_filters.setVisible(bool(filters))
        self._previous.setEnabled(p.can_previous())
        self._next.setEnabled(p.can_next())
        drill = p.drill_text()
        self._drill_label.setText(drill)
        self._drill_bar.setVisible(bool(drill))
        self._columns.setText(p.columns_text())
        self._refresh_panel()

    def _refresh_panel(self) -> None:
        p = self._presenter
        self._column_title.setText(p.column_title())
        self._method.setText(p.method_text())
        values = dict(p.profile_rows())
        for text, label in self._profile_values.items():
            label.setText(values.get(text, ""))
        self._formats.clear()
        for row in p.formats():
            item = QListWidgetItem(row.text)
            item.setData(DRILL_ROLE, row.drill)
            self._formats.addItem(item)
        self._issues.clear()
        for issue in p.issues():
            item = QListWidgetItem(issue.text)
            item.setData(DRILL_ROLE, issue.drill)
            item.setData(COLUMN_ROLE, issue.column)
            self._issues.addItem(item)
        note = p.profile_note()
        self._profile_note.setText(note)
        self._profile_note.setVisible(bool(note))
        self._profile_now.setVisible(p.page is not None)
        self._profile_now.setText("Profile again" if p.has_profile() else "Profile now")
        self._show_issue_buttons()

    def _show_issue_buttons(self) -> None:
        item = self._issues.currentItem()
        self._show_rows.setEnabled(item is not None and item.data(DRILL_ROLE) is not None)
        self._details.setEnabled(item is not None)

    # Acting

    def _to_prepare(self, action: str) -> None:
        target = self._presenter.prepare_target()
        if target is not None:
            artifact_id, column = target
            self.prepareRequested.emit(action, artifact_id, column or "")

    def _act(self, action: Callable[[], object]) -> None:
        """Run a presenter action, then redraw; a refusal shows as a message."""
        try:
            action()
        except DataLoaderError as error:
            self.message.emit(error.message)
        self.refresh()

    def _table_chosen(self, index: int) -> None:
        if not self._syncing and index >= 0:
            self._act(lambda: self._presenter.choose_table(index))

    def _search(self) -> None:
        self._act(lambda: self._presenter.set_search(self._search_box.text()))

    def ask_filter(self) -> ColumnFilter | None:
        dialog = FilterDialog(self._presenter.visible_columns(), self)
        return dialog.chosen() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def _filter_clicked(self) -> None:
        chosen = self.ask_filter()
        if chosen is not None:
            self._act(lambda: self._presenter.add_filter(chosen))

    def _header_clicked(self, section: int) -> None:
        visible = self._presenter.visible_columns()
        if 0 <= section < len(visible):
            self._act(lambda: self._presenter.sort_by(visible[section]))

    def _column_toggled(self, name: str) -> None:
        if self._syncing:
            return
        shown = {a.text() for a in self._columns.menu().actions() if a.isChecked()}
        if not shown:
            self.message.emit("Keep at least one column visible.")
            self.refresh()
            return
        self._act(lambda: self._presenter.set_columns(tuple(shown)))

    def _cell_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        visible = self._presenter.visible_columns()
        if current.isValid() and 0 <= current.column() < len(visible):
            self._presenter.select_column(visible[current.column()])
            self._refresh_panel()

    def _format_activated(self, item: QListWidgetItem) -> None:
        drill = item.data(DRILL_ROLE)
        if isinstance(drill, Drill):
            self._act(lambda: self._presenter.drill(drill))

    def _open_issue(self, item: QListWidgetItem | None, *, drill: bool) -> None:
        if item is None:
            return
        column = item.data(COLUMN_ROLE)
        if isinstance(column, str):
            self._presenter.select_column(column)
        found = item.data(DRILL_ROLE)
        if drill and isinstance(found, Drill):
            self._act(lambda: self._presenter.drill(found))
        else:
            self._refresh_panel()
