"""The Data page (INT-014), redesigned as the Data Explorer (INT-056) to the approved
Dec 15, 2026 concept.

A title with the table's size and the one primary action (Open in Prepare); a compact
toolbar (search, filter, sort, columns, more); the paged grid, flat, with each column's
type icon and quality bar painted in its header; and an inspector on the right for the
selected column: its figures, its formats as bars, the table's data quality findings and
the advice. Widgets show only what the `DataPresenter` holds and pass clicks to it; no rule
lives here (GUI-01). Nulls and blanks are marked in words as well as color (GUI-05).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preview import ColumnFilter, Drill, FilterOp
from dataloaderpp.ui import components
from dataloaderpp.ui.data_view import BLANK_TEXT, NULL_TEXT, REIMPORT_REASON, DataPresenter
from dataloaderpp.ui.design import typography
from dataloaderpp.ui.design.tokens import SIZE, SPACE
from dataloaderpp.ui.grid.bars import (
    LABEL_ROLE,
    PERCENT_ROLE,
    SHARE_ROLE,
    BarListDelegate,
    MetricBar,
)
from dataloaderpp.ui.grid.delegates import GridDelegate
from dataloaderpp.ui.grid.header import GridHeader
from dataloaderpp.ui.grid.model import GridTableModel

__all__ = ["BLANK_TEXT", "NULL_TEXT", "DataPage", "FilterDialog", "GridTableModel"]

type AnyIndex = QModelIndex | QPersistentModelIndex

DRILL_ROLE: Final = Qt.ItemDataRole.UserRole + 1
COLUMN_ROLE: Final = Qt.ItemDataRole.UserRole + 2
#: The inspector's figures and the object names they keep from the first Data page.
_STAT_NAMES: Final = {
    "Total rows": "profile_Rows",
    "Filled": "profile_Filled",
    "Missing": "profile_Null_or_blank",
    "Unique": "profile_Unique",
    "Duplicates": "profile_Duplicates",
    "Length": "profile_Length",
    "Formats": "profile_Formats",
}
_SEARCH_DELAY_MS: Final = 200
#: The band the grid's columns are sized within, in pixels (INT-056).
_MIN_COLUMN: Final = 96
_MAX_COLUMN: Final = 280
_TABLE_MIN: Final = 140
_SEARCH_MIN: Final = 104

#: What the import takes (INT-103): the file types the importer reads, in its words.
_FILE_TYPES: Final = ("CSV", "Excel .xlsx", "Parquet")
_DROP_NOTE: Final = (
    "The app guesses a CSV's delimiter. If a CSV isn't UTF-8, it asks which encoding to "
    "read it with; Windows-1252 works too."
)
_NEXT_STEPS: Final = (
    (2, "Profile shows what's in each column"),
    (3, "Prepare tidies it with a recipe"),
    (4, "Map matches columns to Salesforce fields"),
)
MAKE_UP_TIP: Final = (
    "Make up rows for one object from the fields saved for the environment picked in the "
    "tree. Nothing is sent to Salesforce."
)
_KEPT_NOTE: Final = "Your file is copied into this workspace; the original isn't changed."
#: Import once a table is in (INT-112): what Replace does to the steps after it.
REPLACE_NOTE: Final = (
    "Replace brings in a new file as this workspace's table. Profile, Prepare and Map switch "
    "to it; your recipe and mapping stay, so check them against its columns. The old table "
    "is kept in the workspace."
)
ADD_TABLE_TIP: Final = (
    "Import another file as a second table in this workspace; this one stays as it is (Ctrl+I)"
)

#: Before the profile, where its counts will go (INT-104): the label and a bar's width.
_PREVIEW_ROWS: Final = (
    ("Filled", 46),
    ("Missing", 30),
    ("Unique", 40),
    ("Duplicates", 24),
    ("Formats", 52),
)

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


def _shrinkable(label: QLabel) -> QLabel:
    """Let a supporting label give up width so the page fits 1,440 px with both panes open."""
    label.setMinimumWidth(1)
    return label


def _separator() -> QFrame:
    line = QFrame()
    line.setProperty("separator", True)
    line.setFrameShape(QFrame.Shape.HLine)
    return line


class SearchBox(QLineEdit):
    """A line edit with a magnifier inside its left edge (INT-056). The magnifier is a
    picture that ignores the mouse; the theme paints it in the muted tone."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lens = QLabel(self)
        self._lens.setObjectName("searchLens")
        self._lens.setProperty("inlineIcon", True)
        self._lens.setProperty(components.ICON_PROPERTY, "search")
        self._lens.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._lens.setFixedSize(SIZE.icon, SIZE.icon)
        self.setTextMargins(SIZE.icon + SPACE.component, 0, 0, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._lens.move(SPACE.section - 4, (self.height() - SIZE.icon) // 2)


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
    #: The page showed new state; the window recomputes the step footer (INT-086).
    changed = Signal()
    #: Open in Prepare, Add fix step or Exclude column: the action ("open", "fix" or
    #: "exclude"), the table's artifact ID and the selected column ("" when none).
    prepareRequested = Signal(str, str, str)
    #: Import file: the window asks for a file and adds it to the open workspace (INT-093).
    importRequested = Signal()
    #: Replace this file (INT-112): the window imports a new file in place of this one.
    replaceRequested = Signal()
    #: Make up rows (INT-135, board 39): the window opens the dialog for the open workspace.
    fakeRowsRequested = Signal()

    def __init__(self, presenter: DataPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # The new look's font, on this page only until the redesign is accepted (INT-056).
        typography.apply(self)
        self._presenter = presenter
        self._syncing = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(_SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self._search)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._body = _named(QSplitter(Qt.Orientation.Horizontal), "dataSplitter")
        self._body.setChildrenCollapsible(False)
        main = QWidget()
        column = QVBoxLayout(main)
        column.setContentsMargins(SPACE.page, SPACE.page - 4, SPACE.component, SPACE.section)
        column.setSpacing(SPACE.section - 4)
        column.addLayout(self._build_title())
        # INT-103: with no table, one drop area stands in for the table tools.
        self._drop_area = self._build_drop_area()
        column.addWidget(self._drop_area, 1)
        self._after_import = self._build_after_import()
        column.addWidget(self._after_import)
        # INT-112: Import once a table is in shows it, with Replace and Add another table.
        self._import_view = False
        self._current_file = self._build_current_file()
        column.addWidget(self._current_file)
        self._toolbar = QWidget()
        self._toolbar.setLayout(self._build_toolbar())
        column.addWidget(self._toolbar)
        column.addWidget(self._build_drill_bar())
        self._empty = _label("", "emptyNote", "muted")
        self._empty.setWordWrap(True)
        column.addWidget(self._empty)
        self._grid_holder = self._build_grid()
        column.addWidget(self._grid_holder, 1)
        self._body.addWidget(main)
        self._inspector = self._build_profile_panel()
        self._body.addWidget(self._inspector)
        self._body.setStretchFactor(0, 1)
        self._body.setStretchFactor(1, 0)
        outer.addWidget(self._body)
        self.refresh()

    # Building

    def _build_title(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACE.section - 4)
        # A picture, not a control: the theme paints the icon in the skin's accent.
        mark = _named(QLabel(), "tableIcon", "Table")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "file-text")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Centred on the title and the line under it (INT-103), not above them.
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        names = QVBoxLayout()
        names.setSpacing(2)
        self._title = _label("", "tableTitle", "pageTitle")
        names.addWidget(self._title)
        line = QHBoxLayout()
        line.setSpacing(SPACE.component)
        self._meta = _shrinkable(_label("", "tableMeta", "supporting"))
        line.addWidget(self._meta)
        self._tables = _named(QComboBox(), "tableCombo", "Table")
        self._tables.setProperty("compact", True)
        self._tables.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        # Full width when there is room; it may shrink to this so the page fits 1,440 px.
        self._tables.setMinimumWidth(_TABLE_MIN)
        self._tables.setToolTip("Switch to another table in this workspace")
        self._tables.currentIndexChanged.connect(self._table_chosen)
        line.addWidget(self._tables)
        line.addStretch(1)
        names.addLayout(line)
        row.addLayout(names, 1)
        # INT-135 (board 39): a second way into Import, from the saved schema.
        self._make_up = _button("Make up rows", "makeUpRowsButton", "wand-sparkles")
        self._make_up.setToolTip(MAKE_UP_TIP)
        self._make_up.clicked.connect(self.fakeRowsRequested.emit)
        row.addWidget(self._make_up, 0, Qt.AlignmentFlag.AlignTop)
        self._import = _button("Import file", "importFileButton", "plus")
        self._import.setToolTip("Add a CSV, Excel or Parquet file to this workspace (Ctrl+I)")
        self._import.clicked.connect(self.importRequested.emit)
        row.addWidget(self._import, 0, Qt.AlignmentFlag.AlignTop)
        # INT-104: Profile now leads beside the title until the table is profiled.
        self._title_profile = _button("Profile now", "titleProfileButton", "chart-column")
        self._title_profile.clicked.connect(lambda: self._act(self._presenter.profile_now))
        row.addWidget(self._title_profile, 0, Qt.AlignmentFlag.AlignTop)
        self._open_prepare = _button("Open in Prepare", "openPrepareButton", "arrow-right")
        self._open_prepare.setProperty("primary", True)
        # The arrow follows the words, as in the concept.
        self._open_prepare.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._open_prepare.clicked.connect(lambda: self._to_prepare("open"))
        row.addWidget(self._open_prepare, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _build_drop_area(self) -> QFrame:
        """The import screen of a workspace with no table (INT-103, board 20). A dropped file
        goes to the window, which imports it (INT-083, INT-093), so the area takes no drops."""
        area = _named(QFrame(), "importDropArea", "Import a file")
        area.setProperty("dropArea", True)
        column = QVBoxLayout(area)
        column.setContentsMargins(SPACE.page, SPACE.page, SPACE.page, SPACE.page)
        column.setSpacing(SPACE.component)
        column.addStretch(1)
        mark = _named(QLabel(), "dropIcon")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "file-text")
        mark.setFixedSize(48, 48)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        title = _label("Drop a file here to import it", "dropTitle", "section")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(title)
        row = QHBoxLayout()
        row.setSpacing(SPACE.component)
        row.addStretch(1)
        row.addWidget(_label("or", "dropOr", "muted"))
        self._choose = _button("Choose a file", "chooseFileButton", "plus")
        self._choose.setToolTip("Add a CSV, Excel or Parquet file to this workspace")
        self._choose.clicked.connect(self.importRequested.emit)
        row.addWidget(self._choose)
        key = components.key_text("Ctrl+I")
        row.addWidget(_label(f"\N{MIDDLE DOT} shortcut {key}", "dropShortcut", "muted"))
        row.addStretch(1)
        column.addLayout(row)
        types = _named(QWidget(), "dropFileTypes", "File types")
        chips = QHBoxLayout(types)
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(SPACE.tight)
        chips.addStretch(1)
        for index, text in enumerate(_FILE_TYPES):
            chip = _label(text, f"fileType_{index}")
            chip.setProperty("chip", "neutral")
            chips.addWidget(chip)
        chips.addStretch(1)
        column.addWidget(types)
        note = _label(_DROP_NOTE, "dropNote", "supporting")
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        note.setWordWrap(True)
        column.addWidget(note)
        # INT-135 (board 39): no file yet? Make up rows from the saved schema.
        fake = QHBoxLayout()
        fake.setSpacing(SPACE.tight)
        fake.addStretch(1)
        fake.addWidget(_label("No file yet?", "dropNoFile", "muted"))
        link = components.button(
            "Make up rows for one object",
            "makeUpRowsLink",
            flat=True,
            icon="wand-sparkles",
            accessible="Make up rows for one object",
        )
        link.setToolTip(MAKE_UP_TIP)
        link.clicked.connect(self.fakeRowsRequested.emit)
        fake.addWidget(link)
        fake.addStretch(1)
        column.addLayout(fake)
        column.addStretch(1)
        area.setVisible(False)
        return area

    def _build_current_file(self) -> QFrame:
        """Import with a table already in (INT-112): the current file, Replace this file and
        Add another table, and what replacing does to the steps after it."""
        card = _named(QFrame(), "currentFileCard", "Current file")
        card.setProperty("panel", True)
        column = QVBoxLayout(card)
        column.setContentsMargins(SPACE.section, SPACE.section, SPACE.section, SPACE.section)
        column.setSpacing(SPACE.component)
        column.addWidget(_label("Current file", "currentFileTitle", "overline"))
        self._current_name = _label("", "currentFileName", "section")
        column.addWidget(self._current_name)
        note = _label(REPLACE_NOTE, "currentFileNote", "supporting")
        note.setWordWrap(True)
        column.addWidget(note)
        row = QHBoxLayout()
        row.setSpacing(SPACE.component)
        replace = _button("Replace this file…", "replaceFileButton", "refresh-cw")
        self._replace = replace
        replace.setToolTip("Import a new file to use in place of this one")
        replace.clicked.connect(self.replaceRequested.emit)
        row.addWidget(replace)
        add = _button("Add another table…", "addTableButton", "plus")
        add.setToolTip(ADD_TABLE_TIP)
        add.clicked.connect(self.importRequested.emit)
        row.addWidget(add)
        row.addStretch(1)
        column.addLayout(row)
        column.addStretch(1)
        card.setVisible(False)
        return card

    def set_import_view(self, on: bool) -> None:
        """Show Import (the current file, INT-112) or Profile when a table is in."""
        if on == self._import_view:
            return
        self._import_view = on
        self.refresh()

    def _build_after_import(self) -> QFrame:
        """What happens next, under the drop area (INT-103, board 20)."""
        strip = _named(QFrame(), "afterImportStrip", "After the import")
        strip.setProperty("panel", True)
        row = QHBoxLayout(strip)
        row.setContentsMargins(
            SPACE.section - 4, SPACE.component, SPACE.section - 4, SPACE.component
        )
        row.setSpacing(SPACE.section)
        row.addWidget(_label("After the import", "afterImportTitle", "overline"))
        for number, text in _NEXT_STEPS:
            row.addWidget(_label(f"{number}  {text}", f"afterImport_{number}", "supporting"))
        row.addStretch(1)
        kept = _shrinkable(_label(_KEPT_NOTE, "afterImportKept", "supporting"))
        row.addWidget(kept)
        strip.setVisible(False)
        return strip

    def _build_toolbar(self) -> QVBoxLayout:
        rows = QVBoxLayout()
        rows.setSpacing(SPACE.component)
        row = QHBoxLayout()
        row.setSpacing(SPACE.component)
        self._search_box = _named(SearchBox(), "searchBox", "Search rows")
        self._search_box.setPlaceholderText("Search rows")
        self._search_box.setClearButtonEnabled(True)
        self._search_box.setMinimumWidth(_SEARCH_MIN)
        self._search_box.setMaximumWidth(320)
        self._search_box.textChanged.connect(lambda _text: self._search_timer.start())
        row.addWidget(self._search_box)
        self._add_filter = _button("Filter", "addFilterButton", "filter")
        self._add_filter.setAccessibleName("Add filter")
        self._add_filter.clicked.connect(self._filter_clicked)
        components.add_shortcut(self._add_filter, "Ctrl+F")
        row.addWidget(self._add_filter)
        self._sort_button = _named(QToolButton(), "sortButton", "Sort")
        self._sort_button.setText("Sort")
        components.set_icon(self._sort_button, "arrow-up-down")
        self._sort_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._sort_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._sort_button.setProperty("arrowInText", True)
        sort_menu = QMenu(self._sort_button)
        self._sort_up = sort_menu.addAction("Sort by the selected column")
        self._sort_up.setObjectName("sortSelectedAction")
        self._sort_up.triggered.connect(self._sort_selected)
        clear_sort = sort_menu.addAction("Clear sort")
        clear_sort.setObjectName("clearSortAction")
        clear_sort.triggered.connect(lambda: self._act(self._presenter.clear_sort))
        self._sort_button.setMenu(sort_menu)
        row.addWidget(self._sort_button)
        self._columns = _named(QToolButton(), "columnsButton", "Columns")
        self._columns.setText("Columns")
        self._columns.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._columns.setProperty("arrowInText", True)
        components.set_icon(self._columns, "columns-3")
        self._columns.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._columns.setMenu(QMenu(self._columns))
        row.addWidget(self._columns)
        self._more = _named(QToolButton(), "moreButton", "More actions")
        self._more.setToolTip("More actions")
        self._more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._more.setProperty("arrowInText", True)
        components.set_icon(self._more, "ellipsis")
        more = QMenu(self._more)
        more.setToolTipsVisible(True)
        self._reimport = more.addAction("Re-import options…")
        self._reimport.setObjectName("reimportAction")
        self._reimport.setEnabled(False)
        self._reimport.setToolTip(REIMPORT_REASON)
        self._more.setMenu(more)
        row.addWidget(self._more)
        self._clear_filters = _button("Clear filters", "clearFiltersButton")
        self._clear_filters.setProperty("flat", True)
        self._clear_filters.clicked.connect(lambda: self._act(self._presenter.clear_filters))
        components.add_shortcut(self._clear_filters, "Esc")
        row.addWidget(self._clear_filters)
        row.addStretch(1)
        self._sort = _shrinkable(_label("", "sortLabel", "supporting"))
        row.addWidget(self._sort)
        self._count = _shrinkable(_label("", "countLabel", "supporting"))
        row.addWidget(self._count)
        rows.addLayout(row)
        self._filters = _label("", "filterLabel", "muted")
        self._filters.setWordWrap(True)
        rows.addWidget(self._filters)
        return rows

    def _build_drill_bar(self) -> QFrame:
        self._drill_bar = _named(QFrame(), "drillBar")
        self._drill_bar.setProperty("panel", True)
        row = QHBoxLayout(self._drill_bar)
        row.setContentsMargins(SPACE.section - 4, SPACE.tight, SPACE.component, SPACE.tight)
        self._drill_label = _label("", "drillLabel")
        row.addWidget(self._drill_label, 1)
        clear = _button("Show all rows", "clearDrillButton")
        clear.setProperty("flat", True)
        clear.clicked.connect(lambda: self._act(self._presenter.clear_drill))
        row.addWidget(clear)
        return self._drill_bar

    def _build_grid(self) -> QWidget:
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACE.section - 4)
        self._model = GridTableModel()
        self._grid = _named(QTableView(), "dataGrid", "Data grid")
        self._grid.setProperty("flatGrid", True)
        self._header = GridHeader(self._grid)
        self._grid.setHorizontalHeader(self._header)
        self._grid.setModel(self._model)
        self._grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self._grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        components.style_table(self._grid, row_numbers=True, row=SIZE.row_comfortable)
        self._cells = GridDelegate(self._grid)
        self._grid.setItemDelegate(self._cells)
        # Tab leaves the grid; the arrow keys move between cells (GUI-05).
        self._grid.setTabKeyNavigation(False)
        self._header.setDefaultSectionSize(160)
        self._header.sectionClicked.connect(self._header_clicked)
        self._grid.selectionModel().currentChanged.connect(self._cell_changed)
        column.addWidget(self._grid, 1)
        row = QHBoxLayout()
        row.setSpacing(SPACE.component)
        self._previous = _button("\N{SINGLE LEFT-POINTING ANGLE QUOTATION MARK} Prev", "prevButton")
        self._previous.setAccessibleName("Previous page")
        self._previous.clicked.connect(lambda: self._act(self._presenter.previous_page))
        components.add_shortcut(self._previous, "Ctrl+PgUp")
        row.addWidget(self._previous)
        self._range = _label("", "rangeLabel")
        row.addWidget(self._range)
        self._next = _button("Next \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK}", "nextButton")
        self._next.setAccessibleName("Next page")
        self._next.clicked.connect(lambda: self._act(self._presenter.next_page))
        components.add_shortcut(self._next, "Ctrl+PgDown")
        row.addWidget(self._next)
        row.addStretch(1)
        self._timing = _shrinkable(_label("", "timingLabel", "supporting"))
        row.addWidget(self._timing)
        column.addLayout(row)
        return holder

    def _build_profile_panel(self) -> QFrame:
        panel = _named(QFrame(), "profilePanel", "Column profile")
        panel.setProperty("inspector", True)
        panel.setMinimumWidth(SIZE.inspector_min)
        panel.setMaximumWidth(SIZE.inspector_max)
        holder = QVBoxLayout(panel)
        holder.setContentsMargins(0, 0, 0, 0)
        scroll = _named(QScrollArea(), "profileScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        column = QVBoxLayout(body)
        column.setContentsMargins(SPACE.page, SPACE.page - 4, SPACE.page, SPACE.page)
        column.setSpacing(SPACE.component)
        column.addWidget(_label("Column profile", "inspectorOverline", "overline"))
        self._column_title = _label("", "columnTitle", "pageTitle")
        self._column_title.setWordWrap(True)
        column.addWidget(self._column_title)
        self._kind = _label("", "kindLabel", "muted")
        column.addWidget(self._kind)
        self._quality = _named(MetricBar(), "columnQuality", "Column quality")
        column.addWidget(self._quality)
        # INT-104: before the profile, a card that says what Profile now does and grey
        # bars where the counts will go, in place of labels without values.
        column.addWidget(self._build_no_profile())
        self._profiled = _named(QWidget(), "profiledBlock")
        outer = column
        column = QVBoxLayout(self._profiled)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACE.component)
        outer.addWidget(self._profiled)
        column.addSpacing(SPACE.tight)
        stats = QGridLayout()
        stats.setHorizontalSpacing(SPACE.component)
        stats.setVerticalSpacing(SPACE.component)
        self._profile_values: dict[str, QLabel] = {}
        for index, (text, name) in enumerate(_STAT_NAMES.items()):
            stats.addWidget(_label(text, f"{name}Label", "muted"), index, 0)
            value = _label("", name, "value")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._profile_values[text] = value
            stats.addWidget(value, index, 1)
        column.addLayout(stats)
        column.addSpacing(SPACE.tight)
        column.addWidget(_separator())
        column.addWidget(_label("Formats", "formatsTitle", "panel"))
        self._formats = _named(QListWidget(), "formatsList", "Formats found")
        self._formats.setProperty("bars", True)
        self._format_bars = BarListDelegate(self._formats)
        self._formats.setItemDelegate(self._format_bars)
        self._formats.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._formats.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._formats.setMouseTracking(True)
        self._formats.itemActivated.connect(self._format_activated)
        components.attach_empty_state(
            self._formats, "No formats yet", "Profile the table to see them."
        )
        column.addWidget(self._formats)
        column.addWidget(_separator())
        column.addWidget(_label("Data quality", "issuesTitle", "panel"))
        self._issues = _named(QListWidget(), "issuesList", "Data quality findings")
        self._issues.setWordWrap(True)
        self._issues.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._issues.itemActivated.connect(lambda item: self._open_issue(item, drill=True))
        self._issues.currentRowChanged.connect(lambda _row: self._show_issue_buttons())
        components.attach_empty_state(self._issues, "No issues listed")
        column.addWidget(self._issues)
        row = QHBoxLayout()
        self._show_rows = _button("Review rows", "showRowsButton", "arrow-right")
        self._show_rows.setProperty("flat", True)
        self._show_rows.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._show_rows.clicked.connect(
            lambda: self._open_issue(self._issues.currentItem(), drill=True)
        )
        row.addWidget(self._show_rows)
        self._details = _button("Details", "detailsButton")
        self._details.setProperty("flat", True)
        self._details.clicked.connect(
            lambda: self._open_issue(self._issues.currentItem(), drill=False)
        )
        row.addWidget(self._details)
        row.addStretch(1)
        column.addLayout(row)
        self._advice = _label(self._presenter.advice_text(), "adviceLabel", "supporting")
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
        outer.addStretch(1)
        return panel

    def _build_no_profile(self) -> QWidget:
        """The panel before the table is profiled (INT-104, board 21)."""
        block = QWidget()
        column = QVBoxLayout(block)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACE.section - 4)
        self._no_profile = _named(QFrame(), "noProfileCard", "No profile yet")
        self._no_profile.setProperty("panel", True)
        card = QVBoxLayout(self._no_profile)
        card.setContentsMargins(SPACE.section, SPACE.section, SPACE.section, SPACE.section)
        card.setSpacing(SPACE.component)
        mark = _named(QLabel(), "noProfileIcon")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "chart-column")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        title = _label("No profile yet", "noProfileTitle", "heading")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.addWidget(title)
        self._profile_note = _label("", "profileNote", "supporting")
        self._profile_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._profile_note.setWordWrap(True)
        card.addWidget(self._profile_note)
        self._profile_now = _button("Profile now", "profileNowButton", "chart-column")
        self._profile_now.clicked.connect(lambda: self._act(self._presenter.profile_now))
        card.addWidget(self._profile_now, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self._no_profile)
        self._preview = _named(QWidget(), "profilePreview", "What you'll see here")
        rows = QGridLayout(self._preview)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setHorizontalSpacing(SPACE.component)
        rows.setVerticalSpacing(SPACE.component)
        rows.addWidget(_label("What you'll see here", "previewTitle", "overline"), 0, 0, 1, 2)
        for index, (text, width) in enumerate(_PREVIEW_ROWS, start=1):
            rows.addWidget(_label(text, f"preview_{index}", "muted"), index, 0)
            bar = _named(QFrame(), f"previewBar_{index}")
            bar.setProperty("skeleton", True)
            bar.setFixedSize(width, 10)
            rows.addWidget(bar, index, 1, Qt.AlignmentFlag.AlignRight)
        column.addWidget(self._preview)
        return block

    # Showing

    def show_workspace(self, workspace_id: str | None, active_client: str | None) -> None:
        """Show ``workspace_id``'s tables; nothing changes when it is already shown."""
        if workspace_id == self._presenter.workspace_id and workspace_id is not None:
            return
        self._act(lambda: self._presenter.set_workspace(workspace_id, active_client))

    def reload(self, workspace_id: str | None, active_client: str | None) -> None:
        """Read the workspace's tables again, for instance after an import."""
        self._act(lambda: self._presenter.set_workspace(workspace_id, active_client))

    @property
    def presenter(self) -> DataPresenter:
        return self._presenter

    @property
    def showing_table(self) -> bool:
        """True when a table and its profile are on screen, False on the import screen;
        the step strip marks Profile or Import by it (INT-101)."""
        return not self._presenter.empty_text() and not self._import_view

    def focus_profile(self) -> None:
        self._issues.setFocus() if self._presenter.has_profile() else self._profile_now.setFocus()

    def refresh(self) -> None:
        """Show what the presenter holds now, then tell the window so the step footer can
        follow (INT-086)."""
        self._show_now()
        self.changed.emit()

    def _show_now(self) -> None:
        p = self._presenter
        self._syncing = True
        try:
            self._tables.clear()
            self._tables.addItems(p.table_labels())
            self._tables.setCurrentIndex(p.table_index if p.table_labels() else -1)
            # An empty chooser drew as a blank pill under the title (INT-093), and one
            # with a single table named it twice (INT-104).
            self._tables.setVisible(len(p.table_labels()) > 1)
            self._fill_columns_menu()
            if not p.search_text and not self._search_timer.isActive():
                # A new table resets the search, so the box drops the old words too.
                self._search_box.blockSignals(True)
                self._search_box.clear()
                self._search_box.blockSignals(False)
        finally:
            self._syncing = False
        empty = p.empty_text()
        has_tables = bool(p.table_labels())
        # INT-103: an open workspace with no table shows the drop area alone; the note
        # stays for the window with no workspace open.
        dropping = p.workspace_id is not None and not has_tables
        importing = self._import_view and has_tables and not empty
        self._empty.setText(empty)
        self._empty.setVisible(bool(empty) and not dropping)
        self._drop_area.setVisible(dropping)
        self._after_import.setVisible(dropping)
        self._current_file.setVisible(importing)
        # The one primary action while the card shows (INT-112).
        self._set_primary(self._replace, importing)
        self._current_name.setText(p.table_labels()[p.table_index] if importing else "")
        self._toolbar.setVisible(not empty and not importing)
        self._grid_holder.setVisible(not empty and not importing)
        self._inspector.setVisible(not empty and not importing)
        self._title.setText("Import" if importing else (p.title_text() or "Import"))
        # Import file leads until the workspace has a table, then Open in Prepare does.
        # INT-112: with a table in it adds a second one, and says so.
        self._import.setVisible(p.workspace_id is not None and not importing)
        # Board 39: beside Import file while the workspace has no table yet.
        self._make_up.setVisible(p.workspace_id is not None and not has_tables)
        self._import.setText("Add another table" if has_tables else "Import file")
        self._import.setToolTip(
            ADD_TABLE_TIP
            if has_tables
            else "Add a CSV, Excel or Parquet file to this workspace (Ctrl+I)"
        )
        self._import.setAccessibleName(self._import.text())
        self._set_primary(self._import, not has_tables)
        self._set_primary(self._choose, dropping)
        self._set_primary(self._open_prepare, has_tables)
        self._meta.setText("No tables yet" if dropping else p.meta_text())
        for widget in (
            self._add_filter,
            self._clear_filters,
            self._columns,
            self._search_box,
            self._open_prepare,
            self._sort_button,
            self._more,
        ):
            widget.setEnabled(not empty)
        column_chosen = not empty and p.selected_column is not None
        self._add_fix.setEnabled(column_chosen)
        self._exclude.setEnabled(column_chosen)
        self._refresh_grid()

    @staticmethod
    def _set_primary(button: QPushButton, primary: bool) -> None:
        if button.property("primary") is not primary:
            button.setProperty("primary", primary)
            button.style().unpolish(button)
            button.style().polish(button)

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
        self._show_column_count()

    def _refresh_grid(self) -> None:
        p = self._presenter
        visible = p.visible_columns()
        self._model.set_page(p.page, visible, tuple(p.column_meta(c) for c in visible))
        self._fit_columns()
        self._mark_selected()
        hidden = len(p.all_columns()) - len(visible)
        count = p.count_text()
        noun = "column" if hidden == 1 else "columns"
        self._count.setText(f"{count} · {hidden:,} hidden {noun}" if count and hidden else count)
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
        self._show_column_count()
        self._refresh_panel()

    def _show_column_count(self) -> None:
        # The button keeps one short label so its width never changes; the count is in the
        # tooltip, and hidden columns are named next to the row count.
        text = self._presenter.columns_text()
        self._columns.setToolTip(text)
        self._columns.setAccessibleDescription(text)

    def _refresh_panel(self) -> None:
        p = self._presenter
        column = p.selected_column
        self._column_title.setText(column or "")
        self._kind.setText(p.kind_text())
        meta = p.column_meta(column) if column is not None else None
        self._quality.setVisible(meta is not None)
        if meta is not None:
            self._quality.set_shares(meta.filled, meta.flagged)
        values = dict(p.stat_rows())
        for text, label in self._profile_values.items():
            label.setText(values.get(text, ""))
        self._formats.clear()
        for row, bar in zip(p.formats(), p.format_bars(), strict=False):
            item = QListWidgetItem(row.text)
            item.setData(DRILL_ROLE, row.drill)
            item.setData(LABEL_ROLE, bar.label)
            item.setData(SHARE_ROLE, bar.share)
            item.setData(PERCENT_ROLE, bar.percent)
            item.setToolTip(row.text)
            self._formats.addItem(item)
        self._fit_list(self._formats)
        self._issues.clear()
        for issue in p.issues():
            item = QListWidgetItem(issue.text)
            item.setData(DRILL_ROLE, issue.drill)
            item.setData(COLUMN_ROLE, issue.column)
            self._issues.addItem(item)
        self._fit_list(self._issues)
        self._profile_note.setText(p.profile_note())
        table = p.page is not None
        profiled = table and p.has_profile()
        # INT-104: the counts, findings and fixes once profiled; before, the card.
        self._no_profile.setVisible(table and not profiled)
        self._preview.setVisible(table and not profiled)
        self._profiled.setVisible(profiled)
        self._set_primary(self._profile_now, table and not profiled)
        self._title_profile.setVisible(table and not self._import_view)
        self._title_profile.setText("Profile again" if profiled else "Profile now")
        self._title_profile.setAccessibleName(self._title_profile.text())
        self._set_primary(self._title_profile, table and not profiled)
        self._open_prepare.setVisible(profiled and not self._import_view)
        self._show_issue_buttons()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # The inspector's width can change with the window; wrapped findings follow it.
        self._fit_list(self._issues)

    @staticmethod
    def _fit_list(view: QListWidget) -> None:
        """Size a short list to its rows, so the inspector scrolls as one column."""
        rows = view.count()
        view.doItemsLayout()
        if rows:
            # Wrapped rows are laid out at the list's own width, so measure them there.
            last = view.visualItemRect(view.item(rows - 1))
            first = view.visualItemRect(view.item(0))
            height = last.bottom() - first.top() + 1
        else:
            height = 72
        view.setFixedHeight(height + 2 * view.frameWidth() + 8)

    def _fit_columns(self) -> None:
        """Size each column to its header and the page's values, within a sensible band,
        so short columns don't push the rest off the screen."""
        for column in range(self._model.columnCount()):
            wanted = max(self._header.sectionSizeHint(column), self._grid.sizeHintForColumn(column))
            self._header.resizeSection(column, max(_MIN_COLUMN, min(_MAX_COLUMN, wanted + 8)))

    def _mark_selected(self) -> None:
        """Underline and tint the selected column, as the concept shows."""
        visible = self._presenter.visible_columns()
        column = self._presenter.selected_column
        index = visible.index(column) if column in visible else -1
        self._header.set_selected(index)
        self._cells.set_column(index)
        self._grid.viewport().update()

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

    def _sort_selected(self) -> None:
        column = self._presenter.selected_column
        if column is None:
            self.message.emit("Pick a column in the grid to sort by it.")
            return
        self._act(lambda: self._presenter.sort_by(column))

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
            self._mark_selected()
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
