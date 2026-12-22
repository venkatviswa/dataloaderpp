"""The Map page (INT-031), re-laid as a mapping studio by INT-062 (mockup 06 in the Dec 15
visual standard, with the outside review's Mapping notes).

Top, the title row: the mark, Map and the target line, with Open saved mapping (this
workspace's, then the client's other workspaces', INT-117), Import, Export mapping and Save
(the one primary). Under it, the target card: the table, the object, the
operation and the upsert key on one line. Then the columns card (Auto-suggest, the completion
summary, and two views: Connect, where a column is dragged onto a field and each link is an
arrow (``MapCanvas``), and Grid, one row per link with its Salesforce field, the confidence
and a status chip painted by ``MapDelegate``) beside the inspector, which shows the picked
link's kind, the field's facts and the mapping's checks. A column can fill several fields. Widgets show only what the
``MappingPresenter`` holds and pass clicks to it (GUI-01). Everything here reads the
workspace and the metadata cache. The one exception is Load fields (INT-078): it fetches the
object list and the picked object's fields read-only through the environment's saved sign-in,
on a worker thread, so the window stays responsive.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Final, get_args, override

from PySide6.QtCore import (
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QStyleOptionViewItem,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Readiness, UserMatchKey
from dataloaderpp.engines.sdl_export import ExportFormat
from dataloaderpp.ui import components, icons
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.mapping_canvas import FIELDS_HINT, Link, MapCanvas
from dataloaderpp.ui.mapping_view import (
    DEFAULT_OWNER_KINDS,
    DEFAULT_OWNER_WORDS,
    NOT_MAPPED,
    OPERATIONS,
    OWNER_MATCH_KEYS,
    OWNER_MATCH_WORDS,
    PICK_PARENT,
    REVIEW_NOTE,
    STATUS_TONES,
    MappingPresenter,
    confidence_words,
    parent_choice_words,
)
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, chip_colors

HEADERS: Final = ("Source column", "Salesforce field", "Match parent by", "Confidence", "Status")
#: The Match parent by column (INT-116, board 24): a dash on rows that aren't lookups.
PARENT_COLUMN: Final = 2
NO_PARENT: Final = "\u2013"
#: The status cell's chip tone (``mapping_view.STATUS_TONES``).
TONE_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 41
#: A cell drawn in the secondary color: a column that is not mapped.
MUTED_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 42
_TARGET_COLUMN: Final = 1
_INSPECTOR_WIDTH: Final = 300
_JOIN_SECONDS: Final = 5.0
LOAD_FIELDS: Final = "Load fields"
REFRESH_FIELDS: Final = "Refresh fields"
#: Map with a table and no object yet (INT-105, board 22).
START_TITLE: Final = "Pick a Salesforce object to start"
START_TEXT: Final = (
    "Your {count:,} columns are ready. Pick the object they load into, and Map suggests"
    " a field for each one."
)
#: Map with a table and no connected org (INT-108).
CONNECT_TITLE: Final = "Connect an org to see its fields"
CONNECT_TEXT: Final = (
    "{label} isn't connected yet. Connect it in the Environment Manager, and Map opens"
    " again once the sign-in passes."
)
CONNECT_PICK_TEXT: Final = (
    "Map reads the object's fields from a Salesforce org. Pick or add one in the"
    " Environment Manager and connect it, and Map opens again once the sign-in passes."
)
NO_OBJECT_YET: Final = "An External ID field, after the object"
#: Owner rows (INT-118, board 06): the picker's words and what each value is sent as.
MATCH_OWNER_BY: Final = "Match owner by"
MATCH_PARENT_BY: Final = "Match parent by"
OWNER_PICK_HINT: Final = (
    "Record ID sends the values as they are. Email, Username or Federation ID finds each"
    " owner among the org's active users."
)
SENT_NOTE: Final = "Bulk API column header"
OWNER_SENT_NOTE: Final = "Bulk API column header; each value is sent as the matched user's ID"
CHECK_OWNERS: Final = "Check owners"
CHECK_OWNERS_AGAIN: Final = "Check owners again"
CHECKING_OWNERS: Final = "Checking owners…"
_OWNER_NAME_HINTS: Final = {"user": "The user's username", "queue": "The queue's API name"}
_FIELDS_WORKER: Final = "map-fields"
_OWNERS_WORKER: Final = "map-owners"
_READINESS_WORDS: Final = {
    Readiness.PASS_LOCAL: "The mapping passes its checks.",
    Readiness.WARNING: "The mapping has warnings.",
    Readiness.UNKNOWN: "Some checks need the object's metadata.",
    Readiness.BLOCKED: "The mapping can't be used yet.",
}
_READINESS_ICONS: Final = {
    Readiness.PASS_LOCAL: "circle-check",
    Readiness.WARNING: "triangle-alert",
    Readiness.UNKNOWN: "circle-help",
    Readiness.BLOCKED: "x",
}

type _Index = QModelIndex | QPersistentModelIndex


class _Bridge(QObject):
    """Carries Load fields' result from its worker thread to the window (INT-078)."""

    done = Signal(object)
    failed = Signal(object)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def _searchable(box: QComboBox, placeholder: str) -> QComboBox:
    """An editable combo that filters its list as you type and adds nothing new."""
    box.setEditable(True)
    box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    completer = box.completer()
    if completer is not None:
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
    edit = box.lineEdit()
    if edit is not None:
        edit.setPlaceholderText(placeholder)
    return box


def _combo(name: str, accessible: str) -> QComboBox:
    box = components.named(QComboBox(), name, accessible)
    box.setMinimumContentsLength(14)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    return box


def _field(text: str, box: QComboBox) -> QVBoxLayout:
    """A setup box with its label over it, tied to it for screen readers (INT-105)."""
    column = QVBoxLayout()
    column.setSpacing(SPACING["xs"])
    made = components.label(text, f"{box.objectName()}Label", "small")
    made.setBuddy(box)
    column.addWidget(made)
    column.addWidget(box)
    return column


def _icon_label(name: str, icon: str, *, mark: bool = False) -> QLabel:
    """A picture, not a control: the theme paints it in the accent (a page mark) or muted."""
    made = components.named(QLabel(), name)
    made.setProperty("pageMark" if mark else "inlineIcon", True)
    made.setProperty(components.ICON_PROPERTY, icon)
    side = 40 if mark else 18
    made.setFixedSize(side, side)
    made.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return made


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


class MapDelegate(components.RowDelegate):
    """The grid's cells (INT-062): the shared row look, an arrow before the Salesforce
    field, a column that is not mapped in the secondary color, and the status as a chip."""

    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self._arrow = QIcon()
        self.set_skin(self._skin)

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        self.set_accent(skin.tokens.accent)
        self._arrow = icons.icon("arrow-right", skin.tokens.muted, size=14)

    def skin(self) -> Skin:
        return self._skin

    @override
    def initStyleOption(self, option: QStyleOptionViewItem, index: _Index) -> None:
        super().initStyleOption(option, index)
        if index.data(MUTED_ROLE):
            option.palette.setColor(QPalette.ColorRole.Text, QColor(self._skin.tokens.muted))
        if index.column() == _TARGET_COLUMN:
            option.icon = self._arrow
            option.decorationSize = QSize(14, 14)
            option.features |= QStyleOptionViewItem.ViewItemFeature.HasDecoration
        if index.data(TONE_ROLE):
            option.text = ""

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        tone = index.data(TONE_ROLE)
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not tone or not text:
            return
        fg, bg = chip_colors(self._skin, str(tone))
        metrics = option.fontMetrics
        width = metrics.horizontalAdvance(str(text)) + 16
        height = min(22, option.rect.height() - 6)
        chip = QRect(
            option.rect.x() + SPACING["s"],
            option.rect.y() + (option.rect.height() - height) // 2,
            min(width, option.rect.width() - SPACING["s"] * 2),
            height,
        )
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(chip, 6, 6)
        painter.setPen(QColor(fg))
        painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), str(text))
        painter.restore()

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        hint = super().sizeHint(option, index)
        if index.data(TONE_ROLE):
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            hint.setWidth(max(hint.width(), option.fontMetrics.horizontalAdvance(text) + 40))
        return hint


_JSON_FILTER: Final = "DataLoader++ mapping (*.mapping.json)"
_SDL_FILTER: Final = "Data Loader mapping (*.sdl)"


class MappingPage(QWidget):
    """The mapping editor over a ``MappingPresenter``."""

    #: A short message for the status bar.
    message = Signal(str)
    #: The page showed new state; the window recomputes the step footer (INT-086).
    changed = Signal()
    #: A mapping version was saved: its ID (the Validate page lists it).
    saved = Signal(str)
    #: Connect on the no-org card (INT-108): the window opens the Environment Manager.
    connectRequested = Signal()

    def __init__(self, presenter: MappingPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("mappingPage")
        self._presenter = presenter
        self._filling = False
        self._skin: Skin = SKINS[SkinId.STANDARD]
        #: The picked link: a column and its field (None for a column not mapped).
        self._picked: tuple[str, str | None] | None = None
        self._worker: threading.Thread | None = None
        #: A workspace picked while a job ran, applied when it ends (review fix).
        self._next_workspace: tuple[str | None, str | None] | None = None
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._load_done)
        self._bridge.failed.connect(self._load_failed)
        self._owner_bridge = _Bridge(self)
        self._owner_bridge.done.connect(self._load_done)
        self._owner_bridge.failed.connect(self._load_failed)
        #: A default user or queue picked whose name isn't typed yet (INT-118).
        self._owner_kind: str | None = None
        self._owner_values_open = False
        self._build()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_title())
        column.addWidget(self._build_header())
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "mapSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_grid())
        splitter.addWidget(self._inspector_scroll(self._build_inspector()))
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([840, _INSPECTOR_WIDTH])
        column.addWidget(splitter, 1)
        self._status = _label("", "mapStatus", "small")
        column.addWidget(self._status)

    def _build_title(self) -> QWidget:
        """The title row (INT-062): the mark, Map and the target line, then the page's
        actions with Save as the one primary."""
        row_widget = components.named(QWidget(), "mapTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        mark = _icon_label("mapMark", "arrow-left-right", mark=True)
        mark.setAccessibleName("Map")
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label("Map", "mapTitle", "pageTitle"))
        self._banner = _label("", "mapBanner", "muted")
        names.addWidget(self._banner)
        row.addLayout(names, 1)
        self._saved = _combo("mapSaved", "Open a saved mapping")
        self._saved.setPlaceholderText("Open saved mapping")
        self._saved.setMinimumContentsLength(18)
        self._saved.activated.connect(self._open_saved)
        self._import = components.button("Import", "mapImport", icon="upload")
        self._import.setToolTip(
            "Reads a Data Loader .sdl file, a mapping sheet or a mapping file; nothing is saved."
        )
        self._import.clicked.connect(self._import_clicked)
        self._export = components.button("Export mapping…", "mapExport", icon="file-text")
        self._export.clicked.connect(self._export_clicked)
        self._save = components.button("Save mapping v1", "mapSave", primary=True, icon="save")
        self._save.clicked.connect(self._save_clicked)
        components.add_shortcut(self._save, "Ctrl+S")
        self._load_fields = components.button(LOAD_FIELDS, "mapLoadFields", icon="download")
        self._load_fields.clicked.connect(self.load_fields)
        for widget in (self._load_fields, self._saved, self._import, self._export, self._save):
            row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return row_widget

    def _build_header(self) -> QWidget:
        panel = components.card("mapHeader", "Table and target")
        top = QHBoxLayout(panel)
        top.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        top.setSpacing(SPACING["s"])
        self._table = _combo("mapTable", "Table to map")
        self._table.setPlaceholderText("Table")
        self._table.setMinimumContentsLength(16)
        self._table.activated.connect(self._table_chosen)
        self._object = _searchable(
            _combo("mapObject", "Target object"), "Search objects, for example Contact"
        )
        self._object.activated.connect(lambda _i: self._target_chosen())
        self._operation = _combo("mapOperation", "Operation")
        self._operation.addItems(list(OPERATIONS))
        self._operation.setCurrentText("upsert")
        self._operation.setMinimumContentsLength(7)
        self._operation.activated.connect(lambda _i: self._target_chosen())
        self._external = _combo("mapExternalId", "Upsert key field")
        self._object.setMinimumContentsLength(12)
        self._external.setMinimumContentsLength(12)
        self._external.activated.connect(self._external_chosen)
        arrow = _icon_label("mapArrow", "arrow-right")
        arrow.setToolTip("Maps into")
        # INT-105: a label over each box says what it is (board 22).
        top.addLayout(_field("Table", self._table), 2)
        top.addWidget(arrow, 0, Qt.AlignmentFlag.AlignBottom)
        top.addLayout(_field("Salesforce object", self._object), 2)
        top.addLayout(_field("Operation", self._operation), 1)
        top.addLayout(_field("Match rows on", self._external), 2)
        return panel

    def _build_grid(self) -> QWidget:
        panel = components.card("mapGridCard", "Columns")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        top = QHBoxLayout()
        top.addWidget(components.label("Columns", "mapGridTitle", "panel"))
        top.addStretch(1)
        self._suggest = components.button("Auto-suggest", "mapSuggest", icon="wand-sparkles")
        self._suggest.setToolTip("Proposes a field for each column not mapped yet.")
        self._suggest.clicked.connect(self._suggest_clicked)
        # INT-095: keep the waiting suggestions in one press; hidden while none wait.
        self._keep_high = components.button("Keep high only", "mapKeepHigh", flat=True)
        self._keep_high.setToolTip("Keeps the suggestions at 95% or more and leaves the rest.")
        self._keep_high.clicked.connect(lambda: self._keep_clicked(high_only=True))
        self._keep_all = components.button("Keep all suggestions", "mapKeepAll", icon="check")
        self._keep_all.setToolTip("Keeps every suggestion as reviewed. Save stays your press.")
        self._keep_all.clicked.connect(lambda: self._keep_clicked(high_only=False))
        top.addWidget(self._keep_high)
        top.addWidget(self._keep_all)
        top.addWidget(self._suggest)
        layout.addLayout(top)
        self._chips = _label("", "mapChips", "muted")
        self._chips.setAccessibleName("Mapping summary")
        layout.addWidget(self._chips)
        self._views = components.named(QTabBar(), "mapViewTabs", "Map view")
        self._views.setDocumentMode(True)
        self._views.setProperty("underline", True)
        self._views.setDrawBase(False)
        self._views.addTab("Connect")
        self._views.addTab("Grid")
        self._views.setTabToolTip(0, "Drag a column onto a field to draw a link.")
        self._views.setTabToolTip(1, "One row per link, with its confidence and status.")
        layout.addWidget(self._views, 0, Qt.AlignmentFlag.AlignLeft)
        self._stack = components.named(QStackedWidget(), "mapViews")
        self._canvas = MapCanvas()
        self._canvas.linkRequested.connect(self._link_requested)
        self._canvas.removeRequested.connect(self._unlink_requested)
        self._canvas.linkPicked.connect(lambda s, f: self._pick(s, f))
        self._canvas.sourcePicked.connect(self._source_picked)
        self._stack.addWidget(self._canvas)
        self._views.currentChanged.connect(self._stack.setCurrentIndex)
        self._grid = components.named(QTableWidget(0, len(HEADERS)), "mapGrid", "Mapping")
        self._grid.setHorizontalHeaderLabels(list(HEADERS))
        self._grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        components.style_table(self._grid)
        self._delegate = MapDelegate(self._grid)
        self._grid.setItemDelegate(self._delegate)
        header = self._grid.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(_TARGET_COLUMN, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)
        self._grid.itemSelectionChanged.connect(self._row_selected)
        components.attach_empty_state(
            self._grid, "No table chosen", "Pick a table above to list its columns."
        )
        self._stack.addWidget(self._grid)
        self._start = self._build_start()
        self._stack.addWidget(self._start)
        layout.addWidget(self._stack, 1)
        layout.addWidget(_label(REVIEW_NOTE, "mapReviewNote", "small"))
        return panel

    def _build_start(self) -> QWidget:
        """Map with a table and no object yet (INT-105, board 22): the columns, and one
        thing to do."""
        start = components.named(QWidget(), "mapStart", "Start mapping")
        row = QHBoxLayout(start)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        columns = QVBoxLayout()
        columns.setSpacing(SPACING["xs"])
        self._start_count = components.label("", "mapStartCount", "small")
        columns.addWidget(self._start_count)
        self._start_columns = components.named(QListWidget(), "mapStartColumns", "Your columns")
        self._start_columns.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._start_columns.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._start_columns.setMaximumWidth(300)
        columns.addWidget(self._start_columns, 1)
        row.addLayout(columns)
        hint = QVBoxLayout()
        hint.addStretch(1)
        mark = _icon_label("mapStartMark", "arrow-left-right", mark=True)
        hint.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        title = components.label(START_TITLE, "mapStartTitle", "heading")
        self._start_title = title
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.addWidget(title)
        self._start_text = _label("", "mapStartText", "muted")
        self._start_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._start_text.setFixedWidth(460)
        # A wrapped label under an alignment flag keeps a one-line height, so it sits in
        # a row between stretches.
        text_row = QHBoxLayout()
        text_row.addStretch(1)
        text_row.addWidget(self._start_text)
        text_row.addStretch(1)
        hint.addLayout(text_row)
        self._pick_button = components.button("Pick an object", "mapPickObject", icon="search")
        self._pick_button.clicked.connect(self._pick_object)
        hint.addWidget(self._pick_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._connect_button = components.button(
            "Connect", "mapConnect", icon="key-round", accessible="Connect an org"
        )
        self._connect_button.clicked.connect(self.connectRequested.emit)
        hint.addWidget(self._connect_button, 0, Qt.AlignmentFlag.AlignHCenter)
        hint.addStretch(1)
        row.addLayout(hint, 1)
        return start

    def _pick_object(self) -> None:
        self._object.setFocus()
        self._object.showPopup()

    def _show_start(self) -> None:
        """With a table and no object, the start panel stands in for the views and the
        inspector (INT-105)."""
        p = self._presenter
        starting = p.table_id is not None and not p.object_name
        # INT-108: with no connected org the start panel is one Connect card. A saved
        # mapping opened with its object still shows its rows, under the banner.
        connect = starting and p.needs_org
        # One primary action at a time: Connect, or Pick an object while starting, Save after.
        self._connect_button.setProperty("primary", connect)
        self._pick_button.setProperty("primary", starting and not connect)
        self._save.setProperty("primary", not starting)
        self._object.setProperty("start", starting and not connect)
        for widget in (self._object, self._pick_button, self._connect_button, self._save):
            _repolish(widget)
        self._connect_button.setVisible(connect)
        self._pick_button.setVisible(not connect)
        self._views.setVisible(not starting)
        self._chips.setVisible(not starting)
        self._inspector.setVisible(not starting)
        self._inspector_host.setVisible(not starting)
        if starting:
            sources = [row.source for row in p.rows]
            self._start_columns.clear()
            self._start_columns.addItems(sources)
            self._start_count.setText(f"Your columns · {len(sources):,}")
            if connect:
                self._start_title.setText(CONNECT_TITLE)
                label = p.environment_label
                self._start_text.setText(
                    CONNECT_TEXT.format(label=label)
                    if p.environment_id is not None
                    else CONNECT_PICK_TEXT
                )
            else:
                self._start_title.setText(START_TITLE)
                self._start_text.setText(START_TEXT.format(count=len(sources)))
            self._stack.setCurrentWidget(self._start)
        else:
            self._stack.setCurrentIndex(self._views.currentIndex())

    def _inspector_scroll(self, panel: QWidget) -> QWidget:
        """The inspector scrolls when a lookup row's parent picker makes it taller than the
        window (INT-116)."""
        scroll = components.named(QScrollArea(), "mapInspectorScroll", "Selected column")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(_INSPECTOR_WIDTH - 20)
        scroll.setMaximumWidth(_INSPECTOR_WIDTH + 40)
        self._inspector_host = scroll
        return scroll

    def _build_inspector(self) -> QWidget:
        panel = components.card("mapInspector", "Selected column")
        self._inspector = panel
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        self._kind_chip = components.label("", "mapInspectorChip")
        self._kind_chip.setVisible(False)
        layout.addWidget(self._kind_chip, 0, Qt.AlignmentFlag.AlignLeft)
        self._fact_title = components.label("Details", "mapFactTitle", "heading")
        self._fact_title.setWordWrap(True)
        layout.addWidget(self._fact_title)
        self._route = _label("Pick a row to see its target field.", "mapRoute", "muted")
        layout.addWidget(self._route)
        self._matched = _label("", "mapMatched", "small")
        self._matched.setVisible(False)
        layout.addWidget(self._matched)
        layout.addWidget(components.label("Map this column to", "mapTargetLabel"))
        self._target = _searchable(
            _combo("mapTarget", "Target field for the selected column"), "Field"
        )
        self._target.setMinimumContentsLength(10)
        self._target.activated.connect(lambda _i: self._target_field_chosen())
        layout.addWidget(self._target)
        self._accept = components.button("Keep this suggestion", "mapAccept", flat=True)
        self._accept.clicked.connect(self._accept_clicked)
        # Enter on a picked column keeps its suggestion (INT-083); not in the search box.
        components.add_shortcut(self._accept, "Return", "Enter", scope=self._canvas.sources)
        layout.addWidget(self._accept, 0, Qt.AlignmentFlag.AlignLeft)
        self._kind = _label("", "mapKind")
        layout.addWidget(self._kind)
        layout.addWidget(self._build_parent_picker())
        layout.addWidget(self._build_owner_panel())
        facts_host = components.named(QWidget(), "mapFactsForm", "Field facts")
        self._facts = QFormLayout(facts_host)
        self._facts.setContentsMargins(0, SPACING["xs"], 0, 0)
        self._facts.setHorizontalSpacing(SPACING["m"])
        self._facts.setVerticalSpacing(SPACING["xs"])
        layout.addWidget(facts_host)
        checks = QHBoxLayout()
        checks.setSpacing(SPACING["s"])
        self._checks_mark = _icon_label("mapChecksMark", "circle-help")
        checks.addWidget(self._checks_mark)
        checks.addWidget(components.label("Checks", "mapChecksTitle", "heading"), 1)
        layout.addSpacing(SPACING["s"])
        layout.addLayout(checks)
        self._checks = _label("", "mapChecks")
        layout.addWidget(self._checks)
        layout.addStretch(1)
        panel.setMinimumWidth(_INSPECTOR_WIDTH - 20)
        panel.setMaximumWidth(_INSPECTOR_WIDTH + 40)
        return panel

    def _build_parent_picker(self) -> QWidget:
        """Parent object, Match parent by and What gets sent, shown on lookup rows (INT-116)."""
        host = components.named(QWidget(), "mapParentPicker", "Match parent by")
        box = QVBoxLayout(host)
        box.setContentsMargins(0, SPACING["xs"], 0, 0)
        box.setSpacing(SPACING["xs"])
        self._parent_object_label = components.label("Parent object", "mapParentObjectLabel")
        box.addWidget(self._parent_object_label)
        self._parent_object = _combo("mapParentObject", "Object this lookup points to")
        self._parent_object.activated.connect(lambda _i: self._parent_object_chosen())
        box.addWidget(self._parent_object)
        self._parent_key_label = components.label(MATCH_PARENT_BY, "mapParentKeyLabel")
        box.addWidget(self._parent_key_label)
        self._parent_key = _combo("mapParentKey", "How each value finds its parent")
        self._parent_key.activated.connect(lambda _i: self._parent_key_chosen())
        box.addWidget(self._parent_key)
        self._parent_hint = _label("", "mapParentHint", "small")
        box.addWidget(self._parent_hint)
        box.addWidget(components.label("What gets sent", "mapSentTitle", "heading"))
        self._sent = _label("", "mapSentHeader")
        self._sent.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self._sent)
        self._sent_note = _label(SENT_NOTE, "mapSentNote", "small")
        box.addWidget(self._sent_note)
        self._parent_box = host
        host.setVisible(False)
        return host

    def _show_parent_picker(self, index: int | None) -> None:
        p = self._presenter
        if index is None or not p.is_lookup_at(index):
            self._parent_box.setVisible(False)
            return
        self._parent_box.setVisible(True)
        if p.is_owner_at(index):
            self._show_owner_picker(index)
            return
        self._parent_key_label.setText(MATCH_PARENT_BY)
        self._sent_note.setText(SENT_NOTE)
        objects = p.parent_objects_at(index)
        parent = p.parent_object_at(index) or ""
        many = len(objects) > 1
        self._parent_object_label.setVisible(many)
        self._parent_object.setVisible(many)
        self._parent_object.clear()
        self._parent_object.addItems(list(objects))
        self._parent_object.setCurrentText(parent)
        self._parent_key.clear()
        for choice in p.parent_key_choices_at(index, parent):
            self._parent_key.addItem(parent_choice_words(choice), choice.field)
        if p.parent_words_at(index) == PICK_PARENT:
            self._parent_key.setCurrentIndex(-1)
            self._parent_key.setPlaceholderText(PICK_PARENT)
        else:
            self._parent_key.setCurrentIndex(self._parent_key.findData(p.parent_key_at(index)))
        self._parent_hint.setText(p.parent_hint_at(index))
        self._sent.setText(p.sent_header_at(index))

    def _show_owner_picker(self, index: int) -> None:
        """An owner row's picker: Record ID or one of the user keys (INT-118, board 06)."""
        p = self._presenter
        self._parent_key_label.setText(MATCH_OWNER_BY)
        self._parent_object_label.setVisible(False)
        self._parent_object.setVisible(False)
        self._parent_key.clear()
        for words in OWNER_MATCH_WORDS:
            self._parent_key.addItem(words, OWNER_MATCH_KEYS.get(words, "Id"))
        key = p.owner_match_at(index)
        if key is None and p.parent_words_at(index) == PICK_PARENT:
            self._parent_key.setCurrentIndex(-1)
            self._parent_key.setPlaceholderText(PICK_PARENT)
        else:
            self._parent_key.setCurrentIndex(self._parent_key.findData(key or "Id"))
        self._parent_hint.setText(OWNER_PICK_HINT)
        self._sent.setText(p.sent_header_at(index))
        self._sent_note.setText(OWNER_SENT_NOTE if key else SENT_NOTE)

    def _build_owner_panel(self) -> QWidget:
        """Board 06's translation box for an owner row matched by a user key (INT-118): the
        counts after Check owners, what happens to values that don't match, and the list of
        those values with their row counts."""
        host = components.named(QWidget(), "mapOwnerPanel", "Owner translation")
        box = QVBoxLayout(host)
        box.setContentsMargins(0, SPACING["s"], 0, 0)
        box.setSpacing(SPACING["xs"])
        self._owner_heading = components.label("", "mapOwnerHeading", "heading")
        box.addWidget(self._owner_heading)
        self._owner_hint = _label("", "mapOwnerHint", "small")
        box.addWidget(self._owner_hint)
        self._owner_counts = _label("", "mapOwnerCounts")
        box.addWidget(self._owner_counts)
        self._owner_chip = components.label("", "mapOwnerChip")
        self._owner_chip.setProperty("chip", "warning")
        box.addWidget(self._owner_chip, 0, Qt.AlignmentFlag.AlignLeft)
        self._check_owners = components.button(
            CHECK_OWNERS,
            "mapCheckOwners",
            icon="users",
            accessible="Read the org's users and match the owners, read-only",
        )
        self._check_owners.clicked.connect(self.check_owners)
        box.addWidget(self._check_owners, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(components.label("For values that don't match", "mapDefaultOwnerLabel"))
        self._default_owner = _combo("mapDefaultOwner", "For owner values that don't match")
        for kind in DEFAULT_OWNER_KINDS:
            self._default_owner.addItem(DEFAULT_OWNER_WORDS[kind], kind)
        self._default_owner.activated.connect(lambda _i: self._default_owner_chosen())
        box.addWidget(self._default_owner)
        self._default_owner_name = components.named(
            QLineEdit(), "mapDefaultOwnerName", "Default owner's username or queue name"
        )
        self._default_owner_name.editingFinished.connect(self._default_owner_typed)
        box.addWidget(self._default_owner_name)
        self._owner_values = components.button("", "mapOwnerValues", flat=True)
        self._owner_values.clicked.connect(self._toggle_owner_values)
        box.addWidget(self._owner_values, 0, Qt.AlignmentFlag.AlignLeft)
        self._owner_list = _label("", "mapOwnerValueList", "small")
        box.addWidget(self._owner_list)
        self._owner_checked = _label("", "mapOwnerChecked", "small")
        box.addWidget(self._owner_checked)
        self._owner_box = host
        host.setVisible(False)
        return host

    def _show_owner_panel(self, index: int | None) -> None:
        p = self._presenter
        view = p.owner_view_at(index) if index is not None else None
        if index is None or view is None:
            self._owner_box.setVisible(False)
            return
        self._owner_box.setVisible(True)
        self._owner_heading.setText(view.heading)
        self._owner_hint.setText(view.hint)
        self._owner_hint.setVisible(bool(view.hint))
        self._owner_counts.setText("\n".join(f"{label}: {value}" for label, value in view.lines))
        self._owner_counts.setVisible(bool(view.lines))
        self._owner_chip.setText(view.chip)
        self._owner_chip.setVisible(bool(view.chip))
        _repolish(self._owner_chip)
        checking = self.busy and self._worker is not None and self._worker.name == _OWNERS_WORKER
        self._check_owners.setEnabled(not self.busy)
        self._check_owners.setText(
            CHECKING_OWNERS if checking else CHECK_OWNERS_AGAIN if view.checked else CHECK_OWNERS
        )
        kind, name = p.default_owner_choice()
        if kind == "block" and self._owner_kind is not None:
            kind = self._owner_kind
        self._default_owner.setCurrentIndex(self._default_owner.findData(kind))
        typed = kind != "block"
        self._default_owner_name.setVisible(typed)
        if typed:
            self._default_owner_name.setPlaceholderText(_OWNER_NAME_HINTS[kind])
            if not self._default_owner_name.hasFocus():
                self._default_owner_name.setText(name)
        values = p.unmatched_at(index)
        self._owner_values.setVisible(bool(values))
        self._owner_values.setText(
            f"See the {len(values):,} value{'' if len(values) == 1 else 's'} and their rows"
            if not self._owner_values_open
            else "Hide the values"
        )
        self._owner_list.setVisible(bool(values) and self._owner_values_open)
        self._owner_list.setText(
            "\n".join(
                f"{value}\n    {why} · {count:,} row{'' if count == 1 else 's'}"
                for value, why, count in values
            )
        )
        self._owner_checked.setText(view.checked)
        self._owner_checked.setVisible(bool(view.checked))

    def _toggle_owner_values(self) -> None:
        self._owner_values_open = not self._owner_values_open
        self._show_owner_panel(self._picked_index())

    def _default_owner_chosen(self) -> None:
        if self._filling:
            return
        kind = self._default_owner.currentData()
        if not isinstance(kind, str):
            return
        if kind == "block":
            self._owner_kind = None
            self._apply_default_owner("block", "")
            return
        self._owner_kind = kind
        name = self._default_owner_name.text().strip()
        if name:
            self._apply_default_owner(kind, name)
        else:
            self._show_owner_panel(self._picked_index())
            self._default_owner_name.setFocus()

    def _default_owner_typed(self) -> None:
        if self._filling:
            return
        kind = self._default_owner.currentData()
        if not isinstance(kind, str) or kind == "block":
            return
        self._apply_default_owner(kind, self._default_owner_name.text())

    def _apply_default_owner(self, kind: str, name: str) -> None:
        try:
            self._presenter.set_default_owner(kind, name)
        except DataLoaderError as error:
            self.message.emit(failure_text(error))
            return
        self._owner_kind = None
        self.refresh()

    def check_owners(self) -> None:
        """Check owners (INT-118): read the org's users that hold the picked row's values,
        read-only, on a worker thread, and save the match in the workspace."""
        index = self._picked_index()
        if self.busy or index is None:
            return
        presenter, bridge = self._presenter, self._owner_bridge
        label = presenter.environment_label

        def work() -> None:
            try:
                words = presenter.check_owners_at(index)
            except BaseException as error:  # noqa: BLE001 - worded below
                bridge.failed.emit(error)
                return
            bridge.done.emit(words)

        self._worker = threading.Thread(target=work, name=_OWNERS_WORKER, daemon=True)
        self._worker.start()
        self._show_load_button()
        self._show_owner_panel(index)
        self.message.emit(f"Reading users from {label}, read-only…")

    def _parent_object_chosen(self) -> None:
        index = self._picked_index()
        if self._filling or index is None:
            return
        parent = self._parent_object.currentText()
        choices = self._presenter.parent_key_choices_at(index, parent)
        advised = next((c for c in choices if c.advised), None)
        key = advised.field if advised is not None else "Id"
        self._presenter.set_parent_key(index, parent, key)
        self.refresh()

    def _parent_key_chosen(self) -> None:
        index = self._picked_index()
        key = self._parent_key.currentData()
        if self._filling or index is None or not isinstance(key, str):
            return
        if self._presenter.is_owner_at(index):
            match = next((k for k in get_args(UserMatchKey) if k == key), None)
            self._presenter.set_owner_match(index, match)
            self.refresh()
            return
        parent = self._presenter.parent_object_at(index)
        if parent is None:
            return
        self._presenter.set_parent_key(index, parent, key)
        self.refresh()

    def set_skin(self, skin: Skin) -> None:
        """Take the window's skin for what the page paints itself: the status chips, the
        arrow and the cells of columns not mapped."""
        self._skin = skin
        self._delegate.set_skin(skin)
        self._canvas.set_skin(skin)
        qt_theme.recolor(self, skin)
        self._grid.viewport().update()

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> MappingPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        """Whether Load fields is fetching or its result is still on its way (INT-078)."""
        return self._worker is not None

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if self.busy:
            self._next_workspace = (workspace_id, client_id)
            return
        self._presenter.set_workspace(workspace_id, client_id)
        self.refresh()

    def _take_next_workspace(self) -> None:
        """Apply a workspace picked while the job ran, so Map and Save follow it."""
        picked, self._next_workspace = self._next_workspace, None
        if picked is not None:
            self._presenter.set_workspace(*picked)

    def set_environment(self, environment_id: str | None, label: str) -> None:
        if self.busy:
            return
        self._presenter.set_environment(environment_id, label)
        self.refresh()

    # -- loading fields (INT-078) -------------------------------------------------------

    def load_fields(self) -> None:
        """Fetch what Map is missing on a worker thread."""
        if self.busy or self._presenter.can_load_fields() is not None:
            return
        presenter, bridge = self._presenter, self._bridge
        label = presenter.environment_label

        def work() -> None:
            try:
                words = presenter.load_fields()
            except BaseException as error:  # noqa: BLE001 - worded below
                bridge.failed.emit(error)
                return
            bridge.done.emit(words)

        self._worker = threading.Thread(target=work, name=_FIELDS_WORKER, daemon=True)
        self._worker.start()
        self._show_load_button()
        self.message.emit(f"Loading fields from {label}, read-only…")

    def _load_done(self, words: object) -> None:
        owners = self._worker is not None and self._worker.name == _OWNERS_WORKER
        self._join()
        self._take_next_workspace()
        self.refresh()
        if owners and self._owner_box.isVisible():
            # The counts sit under the picker: bring them into view (board 06).
            self._inspector_host.verticalScrollBar().setValue(self._owner_box.y())
        self.message.emit(str(words))

    def _load_failed(self, error: object) -> None:
        self._join()
        self._take_next_workspace()
        self.refresh()
        self.message.emit(
            failure_text(error) if isinstance(error, BaseException) else "Loading fields failed."
        )

    def _join(self) -> None:
        worker = self._worker
        if worker is not None:
            worker.join(_JOIN_SECONDS)
        self._worker = None

    def wait(self) -> None:
        """Wait for a running Load fields (tests and shutdown)."""
        self._join()

    def shutdown(self) -> None:
        self._join()

    def _show_load_button(self) -> None:
        button, presenter = self._load_fields, self._presenter
        button.setVisible(presenter.environment_id is not None)
        if self.busy:
            worker = self._worker
            if worker is not None and worker.name == _FIELDS_WORKER:
                button.setText("Loading…")
            button.setEnabled(False)
            return
        reason = presenter.can_load_fields()
        button.setEnabled(reason is None)
        if presenter.fields_saved:
            button.setText(REFRESH_FIELDS)
            age = presenter.fields_age_words()
            saved = f" The saved copy is from {age}." if age else ""
            button.setToolTip(
                f"Fetches {presenter.object_name}'s fields again from "
                f"{presenter.environment_label}, read-only.{saved}"
            )
            return
        button.setText(LOAD_FIELDS)
        button.setToolTip(reason or "Fetches the object list and this object's fields, read-only.")

    def show_table(self, artifact_id: str) -> None:
        """Pick a table by ID after listing the tables again, so one made a moment ago
        is there (INT-079)."""
        if self.busy:
            return
        self.refresh()
        self.choose_table(artifact_id)

    def choose_table(self, artifact_id: str) -> None:
        index = self._table.findData(artifact_id)
        if index >= 0:
            self._table.setCurrentIndex(index)
            self._table_chosen(index)

    def refresh(self) -> None:
        """Show what the presenter holds now, then tell the window so the step footer can
        follow (INT-086). With no table chosen, the newest is picked first (INT-094)."""
        error = self._presenter.pick_newest_table()
        if error:
            self.message.emit(error)
        self._show_now()
        self.changed.emit()

    def _show_now(self) -> None:
        """Show what the presenter holds now."""
        p = self._presenter
        self._filling = True
        try:
            self._fill_combo(self._table, p.tables(), p.table_id)
            objects = p.objects()
            current = self._object.currentText()
            self._object.clear()
            self._object.addItems(list(objects))
            self._object.setEditText(p.object_name or current)
            self._operation.setCurrentText(p.operation.value)
            choices = p.external_id_choices()
            self._external.clear()
            self._external.addItems(list(choices))
            self._external.setCurrentIndex(
                choices.index(p.external_id) if p.external_id in choices else -1
            )
            self._external.setEnabled(p.operation.value == "upsert" and bool(choices))
            self._external.setPlaceholderText(
                "An External ID field" if p.object_name else NO_OBJECT_YET
            )
            self._fill_combo(self._saved, p.saved(), None)
            self._fill_grid()
            self._fill_canvas()
        finally:
            self._filling = False
        self._banner.setText(p.banner())
        self._show_load_button()
        self._chips.setText(p.summary() if p.rows else "")
        reason = p.can_save()
        self._save.setText(p.save_label())
        self._save.setEnabled(reason is None)
        self._save.setToolTip(reason or "Keeps this mapping as a new numbered version.")
        self._suggest.setEnabled(p.describe is not None and bool(p.rows))
        waiting, high = p.suggestion_counts()
        self._keep_all.setVisible(waiting > 0)
        self._keep_all.setText(
            "Keep the 1 suggestion" if waiting == 1 else f"Keep all {waiting:,} suggestions"
        )
        self._keep_high.setVisible(0 < high < waiting)
        self._keep_high.setText(f"Keep {high:,} high only")
        self._import.setEnabled(bool(p.object_name) and p.table_id is not None)
        not_yet = p.can_export()
        self._export.setEnabled(not_yet is None)
        self._export.setToolTip(
            not_yet or "Writes the open version as a mapping file or a Data Loader .sdl file."
        )
        self._show_checks()
        self._show_status()
        self._show_inspector()
        self._show_start()

    # -- filling ------------------------------------------------------------------------

    @staticmethod
    def _fill_combo(box: QComboBox, items: list[tuple[str, str]], current: str | None) -> None:
        box.clear()
        for value, text in items:
            box.addItem(text, value)
        box.setCurrentIndex(box.findData(current) if current is not None else -1)

    def _fill_grid(self) -> None:
        p = self._presenter
        rows = p.rows
        self._grid.clearSelection()
        self._grid.setRowCount(len(rows))
        for index, row in enumerate(rows):
            status = p.status_at(index)
            parent = p.parent_words_at(index)
            cells = (
                row.source,
                row.target or NOT_MAPPED,
                parent or NO_PARENT,
                confidence_words(row.score),
                status.value,
            )
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == _TARGET_COLUMN and row.target is None:
                    item.setData(MUTED_ROLE, True)
                    item.setData(Qt.ItemDataRole.ToolTipRole, "Not mapped: left out of the load")
                if col == PARENT_COLUMN:
                    if not parent:
                        item.setData(MUTED_ROLE, True)
                    else:
                        item.setToolTip(f"Bulk API column header: {p.sent_header_at(index)}")
                    if parent == PICK_PARENT:
                        item.setData(TONE_ROLE, "warning")
                if col == len(cells) - 1:
                    item.setData(TONE_ROLE, STATUS_TONES[status])
                    if row.note:
                        item.setToolTip(row.note)
                self._grid.setItem(index, col, item)
        picked = self._picked_index()
        if picked is not None:
            self._grid.selectRow(picked)
        self._grid.resizeColumnsToContents()

    def _fill_canvas(self) -> None:
        p = self._presenter
        counts: dict[str, int] = {}
        for row in p.rows:
            counts[row.source] = counts.get(row.source, 0) + (row.target is not None)
        links = tuple(
            Link(row.source, row.target, STATUS_TONES[p.status_at(index)])
            for index, row in enumerate(p.rows)
            if row.target is not None
        )
        picked = self._picked
        self._canvas.show_mapping(
            tuple(counts.items()),
            p.target_fields(),
            links,
            (picked[0], picked[1]) if picked and picked[1] else None,
            picked[0] if picked else None,
        )
        missing = p.object_name and p.describe is None and p.can_load_fields() is None
        hint = f"Load fields to list {p.object_name}'s fields." if missing else FIELDS_HINT
        self._canvas.fields_empty.set_text("No fields yet", hint)

    def _show_checks(self) -> None:
        readiness, lines = self._presenter.check_lines()
        if self._presenter.describe is None or not self._presenter.rows:
            readiness, lines = Readiness.UNKNOWN, ()
            self._checks.setText(
                "Pick a table and an object to check the mapping."
                if self._presenter.describe is None
                else ""
            )
        else:
            text = "\n".join([_READINESS_WORDS[readiness], *lines[:12]])
            if len(lines) > 12:
                text += f"\n…and {len(lines) - 12} more"
            self._checks.setText(text)
        self._checks_mark.setProperty(components.ICON_PROPERTY, _READINESS_ICONS[readiness])
        qt_theme.recolor(self._checks_mark.parentWidget() or self, self._skin)

    def _show_status(self) -> None:
        p = self._presenter
        parts = []
        if p.describe is not None:
            age = p.fields_age_words()
            parts.append(f"{p.object_name} fields saved on this computer {age}".rstrip())
        status = p.status()
        if status:
            parts.append(status)
        self._status.setText(" · ".join(parts))

    def _picked_index(self) -> int | None:
        """The presenter's row for the picked link, or None."""
        if self._picked is None:
            return None
        source, target = self._picked
        p = self._presenter
        found = p.row_index(source, target) if target else None
        return found if found is not None else p.row_index(source)

    def _selected_source(self) -> str | None:
        index = self._picked_index()
        return None if index is None else self._presenter.rows[index].source

    def _pick(self, source: str, target: str | None) -> None:
        """Show ``source``'s link to ``target`` in the inspector and the grid."""
        self._picked = (source, target or None)
        index = self._picked_index()
        self._filling = True
        try:
            self._grid.clearSelection()
            if index is not None:
                self._grid.selectRow(index)
        finally:
            self._filling = False
        self._show_inspector()

    def _source_picked(self, source: str) -> None:
        targets = self._presenter.targets_of(source)
        self._pick(source, targets[0] if targets else None)

    def _show_facts(self, facts: tuple[tuple[str, str], ...]) -> None:
        while self._facts.rowCount():
            self._facts.removeRow(0)
        for index, (label, value) in enumerate(facts):
            name = components.label(label, f"mapFactLabel_{index}", "muted")
            shown = _label(value, f"mapFactValue_{index}")
            self._facts.addRow(name, shown)

    def _row_selected(self) -> None:
        """The grid's selection changed: pick that row's link."""
        if self._filling:
            return
        items = self._grid.selectedItems()
        rows = self._presenter.rows
        if items and items[0].row() < len(rows):
            row = rows[items[0].row()]
            self._picked = (row.source, row.target)
            self._fill_canvas_picked()
        self._show_inspector()

    def _fill_canvas_picked(self) -> None:
        self._filling = True
        try:
            self._fill_canvas()
        finally:
            self._filling = False

    def _show_inspector(self) -> None:
        p = self._presenter
        index = self._picked_index()
        rows = p.rows
        row = rows[index] if index is not None else None
        self._target.setEnabled(row is not None and p.describe is not None)
        self._accept.setEnabled(
            row is not None and row.target is not None and row.score is not None
        )
        view = p.inspector_at(index) if index is not None else None
        if index is None or view is None:
            self._kind_chip.setVisible(False)
            self._fact_title.setText("Details")
            self._route.setText("Pick a row to see its target field.")
            self._matched.setVisible(False)
            self._kind.setText("")
            self._show_facts(())
            self._show_parent_picker(None)
            self._show_owner_panel(None)
            return
        self._kind_chip.setText(view.status.value)
        self._kind_chip.setProperty("chip", view.tone)
        self._kind_chip.setVisible(True)
        _repolish(self._kind_chip)
        self._fact_title.setText(view.heading)
        self._route.setText(f"{view.route[0]} → {view.route[1]}")
        self._matched.setText(view.matched)
        self._matched.setVisible(bool(view.matched))
        self._kind.setText(view.kind)
        _heading, facts = p.facts_at(index)
        self._show_facts(tuple(f for f in facts if f[0] != "Target"))
        self._filling = True
        try:
            self._target.clear()
            self._target.addItems(list(p.target_choices()))
            self._target.setCurrentText(row.target if row and row.target else NOT_MAPPED)
            self._show_parent_picker(index)
            self._show_owner_panel(index)
        finally:
            self._filling = False

    # -- clicks -------------------------------------------------------------------------

    def _table_chosen(self, index: int) -> None:
        if self._filling:
            return
        error = self._presenter.choose_table(self._table.itemData(index))
        if error:
            self.message.emit(error)
        self.refresh()

    def _target_chosen(self) -> None:
        if self._filling:
            return
        name = self._object.currentText().strip()
        if not name:
            return
        self._presenter.set_object(name, self._operation.currentText())
        self.refresh()

    def _external_chosen(self, _index: int) -> None:
        if self._filling:
            return
        self._presenter.set_external_id(self._external.currentText() or None)
        self.refresh()

    def _target_field_chosen(self) -> None:
        index = self._picked_index()
        if self._filling or index is None:
            return
        chosen = self._target.currentText().strip()
        if chosen != NOT_MAPPED and chosen not in self._presenter.target_choices():
            self.message.emit(f"{chosen} isn't a field this operation can fill.")
            return
        source = self._presenter.rows[index].source
        self._presenter.set_row_target(index, chosen)
        self._picked = (source, None if chosen == NOT_MAPPED else chosen)
        self.refresh()

    def _accept_clicked(self) -> None:
        index = self._picked_index()
        if index is not None:
            self._presenter.accept_row(index)
            self.refresh()

    def _link_requested(self, source: str, target: str) -> None:
        self.message.emit(self._presenter.link(source, target))
        if target in self._presenter.targets_of(source):
            self._picked = (source, target)
        self.refresh()

    def _unlink_requested(self, source: str, target: str) -> None:
        words = self._presenter.unlink(source, target)
        if words:
            self.message.emit(words)
        rest = self._presenter.targets_of(source)
        self._picked = (source, rest[0] if rest else None)
        self.refresh()

    @property
    def canvas(self) -> MapCanvas:
        return self._canvas

    def _suggest_clicked(self) -> None:
        self.message.emit(self._presenter.auto_suggest())
        self.refresh()

    def _keep_clicked(self, *, high_only: bool) -> None:
        self.message.emit(self._presenter.keep_suggestions(high_only=high_only))
        self.refresh()

    def _save_clicked(self) -> None:
        try:
            words = self._presenter.save()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit(words)
        self.saved.emit(self._presenter.mapping_id)
        self.refresh()

    def _open_saved(self, index: int) -> None:
        mapping_id = self._saved.itemData(index)
        if self._filling or not isinstance(mapping_id, str):
            return
        try:
            self.message.emit(self._presenter.open_saved(mapping_id))
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()

    def pick_import_file(self) -> str:
        """The file to import; tests replace this."""
        path, _filter = QFileDialog.getOpenFileName(
            self,
            "Import a mapping",
            "",
            "Mappings (*.sdl *.xlsx *.json);;Data Loader mapping (*.sdl);;Excel (*.xlsx);;"
            "DataLoader++ mapping (*.json)",
        )
        return path

    def pick_export_file(self, name: str) -> str:
        """Where to export, starting from ``name``; the dialog asks before replacing a file.
        Tests replace this."""
        path, chosen = QFileDialog.getSaveFileName(
            self,
            "Export mapping",
            name,
            f"{_JSON_FILTER};;{_SDL_FILTER}",
            _SDL_FILTER if name.endswith(".sdl") else _JSON_FILTER,
        )
        if path and chosen == _SDL_FILTER and not path.lower().endswith(".sdl"):
            path += ".sdl"
        elif path and chosen == _JSON_FILTER and not path.lower().endswith(".json"):
            path += ".mapping.json"
        return path

    def confirm_left_out(self, text: str) -> bool:
        """Ask before writing an .sdl file that leaves something out; tests replace this."""
        answer = QMessageBox.question(self, "Export mapping", text)
        return answer == QMessageBox.StandardButton.Yes

    def _export_clicked(self) -> None:
        p = self._presenter
        path = self.pick_export_file(p.default_export_name(ExportFormat.JSON))
        if not path:
            return
        fmt = ExportFormat.SDL if path.lower().endswith(".sdl") else ExportFormat.JSON
        try:
            draft = p.export_draft(fmt)
            if draft.left_out_words:
                lines = "\n".join(f"• {words}" for words in draft.left_out_words)
                text = f"An .sdl file can't carry these, so they'll be left out:\n\n{lines}"
                if not self.confirm_left_out(f"{text}\n\nExport anyway?"):
                    self.message.emit("Nothing exported.")
                    return
            self.message.emit(p.finish_export(Path(path), draft))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "That file couldn't be written.")

    def _import_clicked(self) -> None:
        path = self.pick_import_file()
        if not path:
            return
        try:
            self.message.emit(self._presenter.import_file(path))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "That file couldn't be read.")
        self.refresh()


__all__ = ["HEADERS", "NO_PARENT", "PARENT_COLUMN", "MappingPage"]
