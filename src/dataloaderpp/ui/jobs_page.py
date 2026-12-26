"""The Jobs page (INT-042), laid out as an operations console by INT-064.

The title row carries the page mark, Jobs and how many jobs the workspace holds. Left, the
job history: a search box and the filter, each job painted as a row (an icon in its state's
tone, the title over the environment, API and start time, the state as a chip), and the note
that closing the app doesn't stop jobs already sent. Right, the selected job: its title,
state chip and API with Cancel job; the outcome card that leads with the result, its counts,
the line that adds them up and the next actions (Review errors, Create retry table…); then
five tabs. Overview holds the job's own target, org ID, plan hash and approval, five tiles,
the quality bar and the stages the job reached. Errors holds the error groups with what each
code usually means and, beside them, the selected group's rows by number until the user
confirms Reveal. Records lists every reconciled row with its outcome, Salesforce ID and
codes, filtered by outcome. Timeline paints the journal as a rail. Artifacts lists the
result files kept in the workspace. INT-130 adds Save successes… and Save failures… after
a divider in the outcome card's actions, with the note that both files hold record values;
each opens the system's save window (CSV or Excel, Excel only when the rows fit a sheet)
and a saved line with Show in folder follows the save. Widgets show only what the ``JobsPresenter`` holds
(GUI-01). While a job is live, a timer reads the journal again; nothing here sends a request
to Salesforce.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, override

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QRect,
    QSize,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QHideEvent,
    QPainter,
    QPen,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QStyleOptionViewItem,
    QTabBar,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.application.jobs import RevealedRows
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.result_export import ResultFileKind, ResultFormat
from dataloaderpp.ui import components, icons
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.drop_off_panel import DropOffPanel
from dataloaderpp.ui.drop_off_view import NO_TRACE, DropAction
from dataloaderpp.ui.grid.bars import DistributionBar
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.jobs_view import (
    CANCEL_CONFIRM,
    CLOSING_NOTE,
    KEEP_WATCHING_TIP,
    RETRY_NOTE,
    REVEAL_CONFIRM,
    REVEAL_TEXT,
    REVIEW_RUNNING,
    SAID_BLANK_NOTE,
    SAID_CALL_NOTE,
    SAID_MESSAGE_NOTE,
    SAVE_NOTE,
    VALUES_NOTE,
    DiagnosisRow,
    JobDetail,
    JobRow,
    JobsPresenter,
    RecordLine,
    matches,
)
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, chip_colors
from dataloaderpp.ui.workers import Worker

#: How often the page reads the journal again while a job is live, in milliseconds.
REFRESH_MS: Final = 5000
_TILES: Final = (
    ("planned", "Rows in plan"),
    ("committed", "Committed"),
    ("failed", "Failed"),
    ("not_sent", "Not sent"),
    ("unknown", "Unknown"),
)
#: Each tile's icon and tone (INT-064); Lucide shapes already in the app.
_TILE_ICONS: Final = ("hash", "circle-check", "x", "triangle-alert", "circle-help")
_TILE_TONES: Final = ("neutral", "success", "danger", "warning", "neutral")
_TILE_ICON_SIZE: Final = 18
#: INT-124: the columns of "What Salesforce said about each part" (board 28).
_SAID_HEADERS: Final = (
    "Part",
    "Retries",
    "Processing time",
    "API",
    "Automation",
    "Run as",
    "Message",
)
SHOW_MESSAGE: Final = "Show message"
HIDE_MESSAGE: Final = "Hide message"
_FILTERS: Final = (
    ("all", "All"),
    ("live", "Live"),
    ("attention", "Needs a look"),
    ("done", "Done"),
)
_TABS: Final = ("Overview", "Errors", "Where rows went", "Records", "Timeline", "Artifacts")
#: The stages strip's cells: Approved, Sending, Running, Collecting results, the outcome.
_STAGE_CELLS: Final = 5
#: The Records tab's filter: its words and the outcomes it keeps (INT-064).
_RECORD_FILTERS: Final[tuple[tuple[str, frozenset[str]], ...]] = (
    ("All", frozenset()),
    ("Committed", frozenset({"Committed"})),
    ("Failed", frozenset({"Failed", "Rolled back"})),
    ("Not sent", frozenset({"Not sent"})),
    ("Unknown", frozenset({"Unknown"})),
)
_RECORD_HEADERS: Final = ("Row", "Outcome", "Salesforce ID", "Error")
_HIDDEN: Final = "Hidden"
_CSV_FILTER: Final = "CSV (UTF-8, comma) (*.csv)"
_XLSX_FILTER: Final = "Excel workbook (*.xlsx)"
_ERROR_WIDTH: Final = 300
#: Painted rows' data (INT-064): the chip tone, the icon, the second line, the state words,
#: and on the timeline the time, what happened and the counts.
CHIP_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 71
ICON_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 72
DETAIL_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 73
STATE_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 74
TIME_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 75
COUNTS_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 76
_JOB_ROW: Final = 58
_TIMELINE_ROW: Final = 68
_ROW_ICON: Final = 18
_RAIL_DOT: Final = 10

type _Index = QModelIndex | QPersistentModelIndex


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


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


def _table(name: str, accessible: str, headers: list[str]) -> QTableWidget:
    table = components.named(QTableWidget(0, len(headers)), name, accessible)
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    components.style_table(table)
    table.verticalHeader().setVisible(False)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setStretchLastSection(True)
    return table


def _keep(row: JobRow, choice: str) -> bool:
    if choice == "live":
        return row.live
    if choice == "attention":
        return row.tone in ("attention", "negative")
    if choice == "done":
        return not row.live and row.tone in ("positive", "neutral")
    return True


def _card(name: str, accessible: str) -> tuple[QFrame, QVBoxLayout]:
    card = components.card(name, accessible)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
    layout.setSpacing(SPACING["xs"])
    return card, layout


class _SkinnedDelegate(components.RowDelegate):
    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self._skin: Skin = SKINS[SkinId.STANDARD]

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        self.set_accent(skin.tokens.accent)

    def skin(self) -> Skin:
        return self._skin

    @override
    def initStyleOption(self, option: QStyleOptionViewItem, index: _Index) -> None:
        super().initStyleOption(option, index)
        option.text = ""  # the words are painted below

    def _chip(self, painter: QPainter, rect: QRect, text: str, tone: str, right: int) -> int:
        """A chip ending at ``right``, centered on ``rect``; returns its left edge."""
        fg, bg = chip_colors(self._skin, tone)
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + SPACING["s"] * 2
        height = metrics.height() + 4
        chip = QRect(right - width, rect.center().y() - height // 2, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(chip, 6, 6)
        painter.setPen(QColor(fg))
        painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), text)
        return chip.x()


class JobRowDelegate(_SkinnedDelegate):
    """A job history row (INT-064): the state's icon in its tone, the title over the
    environment, API and start time, and the state as a chip at the right."""

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(super().sizeHint(option, index).width(), _JOB_ROW)

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        tone = str(index.data(CHIP_ROLE) or "neutral")
        rect = option.rect.adjusted(SPACING["m"], 0, -SPACING["s"], 0)
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            name = str(index.data(ICON_ROLE) or "")
            if name:
                picture = icons.pixmap(name, chip_colors(self._skin, tone)[0], _ROW_ICON)
                painter.drawPixmap(rect.x(), rect.center().y() - _ROW_ICON // 2, picture)
            painter.setFont(option.font)
            state = str(index.data(STATE_ROLE) or "")
            chip_x = self._chip(painter, rect, state, tone, rect.right()) if state else rect.right()
            text_x = rect.x() + _ROW_ICON + SPACING["s"]
            room = max(0, chip_x - SPACING["s"] - text_x)
            half = rect.height() // 2
            title_font = QFont(option.font)
            title_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(title_font)
            painter.setPen(QColor(self._skin.tokens.text))
            title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            painter.drawText(
                QRect(text_x, rect.y() + 4, room, half - 4),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, room),
            )
            painter.setFont(option.font)
            painter.setPen(QColor(self._skin.tokens.muted))
            detail = str(index.data(DETAIL_ROLE) or "")
            painter.drawText(
                QRect(text_x, rect.y() + half + 2, room, half - 4),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop),
                option.fontMetrics.elidedText(detail, Qt.TextElideMode.ElideRight, room),
            )
        finally:
            painter.restore()


class TimelineDelegate(_SkinnedDelegate):
    """A journal event on the timeline (INT-064): a rail with a dot in the state's tone, the
    state and its time, what happened, and the counts under it."""

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(super().sizeHint(option, index).width(), _TIMELINE_ROW)

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        tone = str(index.data(CHIP_ROLE) or "neutral")
        fg = chip_colors(self._skin, tone)[0]
        rect = option.rect.adjusted(SPACING["m"], 0, -SPACING["m"], 0)
        rail_x = rect.x() + _RAIL_DOT // 2
        dot_y = rect.y() + SPACING["s"] + 4
        last = index.row() == index.model().rowCount() - 1
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(self._skin.tokens.border))
            pen.setWidth(2)
            painter.setPen(pen)
            top = rect.y() if index.row() > 0 else dot_y
            bottom = dot_y if last else rect.bottom() + 1
            painter.drawLine(rail_x, top, rail_x, bottom)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fg))
            painter.drawEllipse(
                rail_x - _RAIL_DOT // 2, dot_y - _RAIL_DOT // 2, _RAIL_DOT, _RAIL_DOT
            )
            text_x = rect.x() + _RAIL_DOT + SPACING["m"]
            room = max(0, rect.right() - text_x)
            line = option.fontMetrics.height() + 2
            y = rect.y() + SPACING["xs"]
            title_font = QFont(option.font)
            title_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(title_font)
            painter.setPen(QColor(self._skin.tokens.text))
            state = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            painter.drawText(QRect(text_x, y, room, line), int(Qt.AlignmentFlag.AlignLeft), state)
            painter.setFont(option.font)
            painter.setPen(QColor(self._skin.tokens.muted))
            painter.drawText(
                QRect(text_x, y, room, line),
                int(Qt.AlignmentFlag.AlignRight),
                str(index.data(TIME_ROLE) or ""),
            )
            painter.setPen(QColor(self._skin.tokens.text))
            what = str(index.data(DETAIL_ROLE) or "")
            painter.drawText(
                QRect(text_x, y + line, room, line),
                int(Qt.AlignmentFlag.AlignLeft),
                option.fontMetrics.elidedText(what, Qt.TextElideMode.ElideRight, room),
            )
            painter.setPen(QColor(self._skin.tokens.muted))
            painter.drawText(
                QRect(text_x, y + 2 * line, room, line),
                int(Qt.AlignmentFlag.AlignLeft),
                str(index.data(COUNTS_ROLE) or ""),
            )
        finally:
            painter.restore()


class RecordsModel(QAbstractTableModel):
    """The Records tab's rows (INT-064): row number, outcome, Salesforce ID and error codes,
    filtered by outcome. A model, so a job of many rows lists without a widget per cell."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._all: tuple[RecordLine, ...] = ()
        self._shown: tuple[RecordLine, ...] = ()
        self._keep: frozenset[str] = frozenset()
        self._skin: Skin = SKINS[SkinId.STANDARD]

    def set_lines(self, lines: tuple[RecordLine, ...]) -> None:
        self.beginResetModel()
        self._all = lines
        self._filter()
        self.endResetModel()

    def set_filter(self, keep: frozenset[str]) -> None:
        self.beginResetModel()
        self._keep = keep
        self._filter()
        self.endResetModel()

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        if self._shown:
            self.dataChanged.emit(self.index(0, 1), self.index(len(self._shown) - 1, 1))

    def _filter(self) -> None:
        keep = self._keep
        self._shown = self._all if not keep else tuple(r for r in self._all if r.outcome in keep)

    @property
    def total(self) -> int:
        return len(self._all)

    @override
    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 - Qt's signature
        return 0 if parent.isValid() else len(self._shown)

    @override
    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 - Qt's signature
        return 0 if parent.isValid() else len(_RECORD_HEADERS)

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if orientation is Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return _RECORD_HEADERS[section]
        return None

    @override
    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        line = self._shown[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return (f"{line.row:,}", line.outcome, line.record_id or "—", line.errors)[column]
        if role == Qt.ItemDataRole.ForegroundRole and column == 1:
            return QColor(chip_colors(self._skin, line.tone)[0])
        if role == Qt.ItemDataRole.TextAlignmentRole and column == 0:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole and column == 3 and line.errors:
            return line.errors
        return None


class JobsPage(QWidget):
    """The workspace's jobs and one job's outcome, over a ``JobsPresenter``."""

    message = Signal(str)
    #: How many jobs are live, for the header's Activity button.
    liveChanged = Signal(int)
    #: INT-131: Review in Advisor was pressed for this job.
    reviewRequested = Signal(str)
    #: INT-133: a "Where rows went" group asked for the step that holds its rows.
    stepRequested = Signal(str)

    def __init__(self, presenter: JobsPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("jobsPage")
        self.presenter = presenter
        self._filling = False
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self.tiles: list[tuple[QLabel, QLabel]] = []
        self._tile_icons: list[QLabel] = []
        self._saved_job: str | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._tick)
        #: INT-132: Keep watching runs on its own worker, one job at a time, in order.
        self._watcher = Worker("keep-watching", self)
        self._watcher.done.connect(self._watch_done)
        self._watcher.failed.connect(self._watch_failed)
        self._watch_queue: list[str] = []
        self._build()
        # F5 reads the jobs again (INT-083); only while this page shows.
        components.add_key(self, "F5", lambda: self.refresh())
        self._paint_tile_icons()
        self._show_list()
        self._show_detail()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_title())
        self._column = column
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "jobsSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_list())
        splitter.addWidget(self._build_detail())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 840])
        column.addWidget(splitter, 1)

    def _build_title(self) -> QWidget:
        """The title row (INT-064): the mark, Jobs and how many the workspace holds."""
        row_widget = components.named(QWidget(), "jobsTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        mark = _icon_label("jobsMark", "upload", mark=True)  # INT-087: Load's icon
        mark.setAccessibleName("Load")
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        # INT-080: step 6 of the strip and the rail, so the page is named Load.
        names.addWidget(components.label("Load", "jobsPageTitle", "pageTitle"))
        self._what = _label("", "jobsWhat", "muted")
        names.addWidget(self._what)
        row.addLayout(names, 1)
        return row_widget

    def _build_list(self) -> QWidget:
        panel, layout = _card("jobsListCard", "Job history")
        top = QHBoxLayout()
        top.addWidget(components.label("Job history", "jobsHeading", "panel"))
        top.addStretch(1)
        self._filter = components.named(QComboBox(), "jobsFilter", "Show jobs")
        for key, text in _FILTERS:
            self._filter.addItem(text, key)
        self._filter.activated.connect(lambda _i: self._show_list())
        top.addWidget(self._filter)
        layout.addLayout(top)
        # INT-127, INT-132: what reopening the workspace settled, over the list.
        self._notice = _label("", "jobsNotice", "warning")
        self._notice.setVisible(False)
        layout.addWidget(self._notice)
        self._search = components.named(QLineEdit(), "jobsSearch", "Search jobs")
        self._search.setPlaceholderText("Search jobs")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(lambda _t: self._apply_search())
        layout.addWidget(self._search)
        self._list = _table("jobsList", "Jobs", ["Job"])
        self._list.horizontalHeader().setVisible(False)
        self._list.setShowGrid(False)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        components.set_row_height(self._list, _JOB_ROW)
        self._row_delegate = JobRowDelegate(self._list)
        self._list.setItemDelegate(self._row_delegate)
        self._list.currentCellChanged.connect(lambda *_: self._picked())
        # Double-click or Enter on a job shows its errors (INT-083).
        self._list.setToolTip("Double-click a job or press Enter to see its errors.")
        self._list.itemActivated.connect(lambda _item: self._show_errors())
        components.open_on_enter(self._list)
        self._empty = components.attach_empty_state(self._list, "No jobs yet", "")
        layout.addWidget(self._list, 1)
        self._closing = _label(CLOSING_NOTE, "jobsClosingNote", "small")
        layout.addWidget(self._closing)
        panel.setMinimumWidth(300)
        return panel

    def _build_detail(self) -> QWidget:
        panel = QWidget()
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_header())
        self._tabs = components.named(QTabBar(), "jobTabs", "Job details")
        self._tabs.setDocumentMode(True)
        self._tabs.setProperty("underline", True)
        self._tabs.setDrawBase(False)
        for words in _TABS:
            self._tabs.addTab(words)
        column.addWidget(self._tabs, 0, Qt.AlignmentFlag.AlignLeft)
        self._pages = components.named(QStackedWidget(), "jobTabPages")
        self._pages.addWidget(self._build_overview())
        self._pages.addWidget(self._build_errors())
        self._drop_off = DropOffPanel()
        self._drop_off.actionRequested.connect(self._drop_off_action)
        self._pages.addWidget(self._drop_off)
        self._pages.addWidget(self._build_records())
        self._pages.addWidget(self._build_timeline())
        self._pages.addWidget(self._build_artifacts())
        self._tabs.currentChanged.connect(self._pages.setCurrentIndex)
        column.addWidget(self._pages, 1)
        return panel

    def _build_header(self) -> QWidget:
        """The selected job and its outcome (INT-064): title, state chip, API and Cancel;
        the headline, the counts and the next actions."""
        card, layout = _card("jobHeader", "The selected job")
        top = QHBoxLayout()
        top.setSpacing(SPACING["s"])
        self._title = components.label("Pick a job", "jobTitle", "title")
        top.addWidget(self._title, 0, Qt.AlignmentFlag.AlignVCenter)
        self._state = components.label("", "jobState")
        top.addWidget(self._state, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        self._cancel = components.button("Cancel job", "jobCancel", icon="x")
        self._cancel.setToolTip("Asks Salesforce to stop a running Bulk job.")
        self._cancel.clicked.connect(self._cancel_clicked)
        top.addWidget(self._cancel)
        self._keep_watching = components.button(
            "Keep watching", "jobKeepWatching", icon="refresh-cw"
        )
        self._keep_watching.setToolTip(KEEP_WATCHING_TIP)
        self._keep_watching.clicked.connect(self._keep_watching_clicked)
        top.addWidget(self._keep_watching)
        layout.addLayout(top)
        self._api = _label("", "jobApi", "muted")
        layout.addWidget(self._api)
        # INT-127, INT-132: why a reopened Bulk job is as it is, and what watching said.
        self._recovery_note = _label("", "jobRecoveryNote")
        self._recovery_note.setVisible(False)
        layout.addWidget(self._recovery_note)
        self._watch_note = _label("", "jobWatchNote", "small")
        self._watch_note.setVisible(False)
        layout.addWidget(self._watch_note)
        outcome = components.named(QFrame(), "jobOutcomeCard")
        inner = QVBoxLayout(outcome)
        inner.setContentsMargins(0, SPACING["s"], 0, 0)
        inner.setSpacing(2)
        self._outcome = _label("", "jobOutcome", "panel")
        self._outcome_line = _label("", "jobOutcomeLine")
        self._accounting = _label("", "jobsAccounting", "small")
        inner.addWidget(self._outcome)
        inner.addWidget(self._outcome_line)
        inner.addWidget(self._accounting)
        bar = QHBoxLayout()
        bar.setSpacing(SPACING["s"])
        self._review = components.button("Review errors", "jobReviewErrors", icon="clipboard-list")
        self._review.clicked.connect(lambda: self._tabs.setCurrentIndex(1))
        self._retry = components.button(
            "Create retry table…", "jobRetry", primary=True, icon="redo-2"
        )
        self._retry.setToolTip(RETRY_NOTE)
        self._retry.clicked.connect(self._retry_clicked)
        bar.addWidget(self._review)
        bar.addWidget(self._retry)
        divider = components.named(QFrame(), "jobSaveDivider")
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setProperty("separator", True)
        divider.setFixedWidth(1)
        bar.addWidget(divider)
        self._save_successes = components.button(
            "Save successes…", "jobSaveSuccesses", icon="download"
        )
        self._save_successes.clicked.connect(lambda: self._save_clicked(ResultFileKind.SUCCESSES))
        self._save_failures = components.button(
            "Save failures…", "jobSaveFailures", icon="download"
        )
        self._save_failures.clicked.connect(lambda: self._save_clicked(ResultFileKind.FAILURES))
        bar.addWidget(self._save_successes)
        bar.addWidget(self._save_failures)
        # INT-131 (board 32): opens the job's failure review in the Load Advisor. Nothing
        # goes to the Advisor unless it is pressed.
        self._advisor = components.button(
            "Review in Advisor", "jobReviewInAdvisor", icon="lightbulb"
        )
        self._advisor.clicked.connect(self._advisor_clicked)
        bar.addWidget(self._advisor)
        bar.addStretch(1)
        inner.addLayout(bar)
        self._retry_note = _label(RETRY_NOTE, "jobRetryNote", "small")
        inner.addWidget(self._retry_note)
        self._save_note = _label(SAVE_NOTE, "jobSaveNote", "small")
        self._save_note.setWordWrap(True)
        inner.addWidget(self._save_note)
        self._saved = components.named(QFrame(), "jobSaved", "Saved results")
        saved = QHBoxLayout(self._saved)
        saved.setContentsMargins(SPACING["s"], SPACING["xs"], SPACING["s"], SPACING["xs"])
        saved.setSpacing(SPACING["s"])
        saved.addWidget(_icon_label("jobSavedIcon", "circle-check"))
        saved_title = _label("Saved", "jobSavedTitle")
        bold = saved_title.font()
        bold.setBold(True)
        saved_title.setFont(bold)
        saved.addWidget(saved_title)
        self._saved_text = _label("", "jobSavedText")
        self._saved_text.setWordWrap(True)
        saved.addWidget(self._saved_text, 1)
        self._show_folder = components.button("Show in folder", "jobShowFolder", icon="folder-open")
        self._show_folder.clicked.connect(self._show_folder_clicked)
        saved.addWidget(self._show_folder)
        self._saved.setHidden(True)
        inner.addWidget(self._saved)
        layout.addWidget(outcome)
        return card

    def _build_overview(self) -> QWidget:
        scroll = components.named(QScrollArea(), "jobOverviewScroll", "Overview")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = components.named(QWidget(), "jobOverview")
        scroll.setWidget(page)
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        card, layout = _card("jobFacts", "Where the job went")
        facts = QGridLayout()
        facts.setHorizontalSpacing(SPACING["m"])
        facts.setVerticalSpacing(SPACING["xs"])
        self._target = _label("", "jobTarget")
        self._target.setWordWrap(False)
        self._badge = components.label("", "jobTargetBadge", "small")
        self._org = _label("", "jobOrg", "muted")
        self._hash = _label("", "jobPlanHash", "muted")
        self._approved = _label("", "jobApproved", "muted")
        target = QHBoxLayout()
        target.setSpacing(SPACING["s"])
        target.addWidget(self._target, 0, Qt.AlignmentFlag.AlignVCenter)
        target.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignVCenter)
        target.addStretch(1)
        for row, col, caption in ((0, 0, "Target"), (1, 0, "Org ID"), (1, 2, "Plan hash")):
            facts.addWidget(
                components.label(caption, f"jobCaption_{caption}", "small"),
                row,
                col,
                Qt.AlignmentFlag.AlignTop,
            )
        facts.addLayout(target, 0, 1, 1, 3)
        facts.addWidget(self._org, 1, 1)
        facts.addWidget(self._hash, 1, 3)
        facts.setColumnStretch(1, 1)
        facts.setColumnStretch(3, 1)
        layout.addLayout(facts)
        layout.addWidget(self._approved)
        column.addWidget(card)
        column.addLayout(self._build_tiles())
        self._distribution = components.named(
            DistributionBar(), "jobDistribution", "Rows by outcome"
        )
        column.addWidget(self._distribution)
        column.addWidget(self._build_stages())
        parts, parts_layout = _card("jobParts", "Parts of this load")
        self._parts_heading = components.label("", "jobPartsHeading", "small")
        self._parts = _label("", "jobPartLines", "muted")
        parts_layout.addWidget(self._parts_heading)
        parts_layout.addWidget(self._parts)
        self._parts_card = parts
        parts.setVisible(False)
        column.addWidget(parts)
        column.addWidget(self._build_said())
        column.addStretch(1)
        return scroll

    def _build_said(self) -> QFrame:
        """INT-124, board 28: what Salesforce said about each part, the hints, and its
        message closed behind Show message until asked."""
        card, layout = _card("jobSaid", "What Salesforce said about each part")
        layout.addWidget(
            components.label("What Salesforce said about each part", "jobSaidTitle", "panel")
        )
        layout.addWidget(components.label("Read when each part finished", "jobSaidSub", "small"))
        self._said = _table("jobSaidTable", "What Salesforce said", list(_SAID_HEADERS))
        self._said.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._said.currentCellChanged.connect(lambda *_: self._pick_message())
        layout.addWidget(self._said)
        self._said_hints = _label("", "jobSaidHints")
        layout.addWidget(self._said_hints)
        message = components.named(QFrame(), "jobSaidMessageBox")
        box = QVBoxLayout(message)
        box.setContentsMargins(0, SPACING["s"], 0, 0)
        box.setSpacing(SPACING["xs"])
        top = QHBoxLayout()
        top.setSpacing(SPACING["s"])
        self._said_heading = components.label("", "jobSaidMessageHeading", "panel")
        self._said_button = components.button(SHOW_MESSAGE, "jobSaidShowMessage", flat=True)
        self._said_button.clicked.connect(self._toggle_message)
        top.addWidget(self._said_heading)
        top.addStretch(1)
        top.addWidget(self._said_button)
        box.addLayout(top)
        box.addWidget(_label(SAID_MESSAGE_NOTE, "jobSaidMessageNote", "small"))
        self._said_message = _label("", "jobSaidMessage")
        self._said_message.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._said_message.setVisible(False)
        box.addWidget(self._said_message)
        self._said_box = message
        layout.addWidget(message)
        layout.addWidget(_label(SAID_BLANK_NOTE, "jobSaidBlankNote", "small"))
        layout.addWidget(_label(SAID_CALL_NOTE, "jobSaidCallNote", "small"))
        self._said_card = card
        self._said_rows: tuple[DiagnosisRow, ...] = ()
        self._said_job: str | None = None
        card.setVisible(False)
        return card

    def _build_tiles(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["m"])
        for name, words in _TILES:
            tile = components.card(f"jobTile_{name}", words)
            layout = QVBoxLayout(tile)
            layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
            layout.setSpacing(2)
            top = QHBoxLayout()
            top.setSpacing(SPACING["s"])
            icon = components.named(QLabel(), f"jobTileIcon_{name}")
            icon.setFixedSize(_TILE_ICON_SIZE, _TILE_ICON_SIZE)
            caption = components.label(words, f"jobTileLabel_{name}", "muted")
            top.addWidget(icon)
            top.addWidget(caption, 1)
            layout.addLayout(top)
            count = components.label("-", f"jobTileCount_{name}", "metric")
            layout.addWidget(count)
            self.tiles.append((count, caption))
            self._tile_icons.append(icon)
            row.addWidget(tile, 1)
        return row

    def _build_stages(self) -> QWidget:
        """The stages strip (INT-064): Approved → Sending → Running → Collecting results →
        the outcome, each a chip once reached, with its time under it."""
        card, layout = _card("jobStages", "How far the job got")
        layout.addWidget(components.label("Progress", "jobStagesTitle", "panel"))
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        self._stages: list[tuple[QLabel, QLabel]] = []
        for index in range(_STAGE_CELLS):
            if index:
                row.addWidget(_icon_label(f"jobStageArrow_{index}", "arrow-right"))
            cell = QVBoxLayout()
            cell.setSpacing(2)
            name = components.label("", f"jobStage_{index}")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            at = components.label("", f"jobStageAt_{index}", "small")
            at.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(name, 0, Qt.AlignmentFlag.AlignHCenter)
            cell.addWidget(at, 0, Qt.AlignmentFlag.AlignHCenter)
            row.addLayout(cell, 1)
            self._stages.append((name, at))
        layout.addLayout(row)
        return card

    def _build_errors(self) -> QWidget:
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "jobErrorsSplitter")
        splitter.setChildrenCollapsible(False)
        card, layout = _card("jobErrorsCard", "Errors")
        layout.addWidget(components.label("Errors by code", "jobErrorsHeading", "panel"))
        self._errors = _table(
            "jobErrors", "Errors by code", ["Error", "Rows", "What it usually means"]
        )
        self._errors.setWordWrap(True)
        self._errors.currentCellChanged.connect(lambda *_: self._show_meaning())
        self._errors.currentCellChanged.connect(lambda *_: self._show_rows())
        layout.addWidget(self._errors, 1)
        self._errors_note = _label("", "jobErrorsNote", "muted")
        layout.addWidget(self._errors_note)
        splitter.addWidget(card)
        side, rows = _card("jobErrorDetail", "The selected error")
        self._meaning = _label("", "jobErrorMeaning", "panel")
        rows.addWidget(self._meaning)
        self._rows = _table("jobRows", "Rows with the selected error", ["Row", "Values"])
        rows.addWidget(self._rows, 1)
        self._shown = components.label("", "jobRowsShown", "small")
        rows.addWidget(self._shown)
        self._values_note = _label(VALUES_NOTE, "jobValuesNote", "small")
        rows.addWidget(self._values_note)
        values = QHBoxLayout()
        self._reveal = components.button(REVEAL_TEXT, "jobReveal", flat=True)
        self._reveal.clicked.connect(self._reveal_clicked)
        values.addWidget(self._reveal)
        values.addStretch(1)
        rows.addLayout(values)
        splitter.addWidget(side)
        splitter.setSizes([460, 380])
        return splitter

    def _build_records(self) -> QWidget:
        card, layout = _card("jobRecordsCard", "Records")
        top = QHBoxLayout()
        top.addWidget(components.label("Every row of the plan", "jobRecordsTitle", "panel"))
        top.addStretch(1)
        self._records_filter = components.named(QComboBox(), "jobRecordsFilter", "Show rows")
        for words, _keep_outcomes in _RECORD_FILTERS:
            self._records_filter.addItem(words)
        self._records_filter.currentIndexChanged.connect(self._filter_records)
        top.addWidget(self._records_filter)
        layout.addLayout(top)
        self._records_model = RecordsModel(self)
        self._records = components.named(QTableView(), "jobRecords", "Rows and their outcome")
        self._records.setModel(self._records_model)
        self._records.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._records.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        components.style_table(self._records)
        self._records.verticalHeader().setVisible(False)
        self._records.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._records, 1)
        self._records_shown = components.label("", "jobRecordsShown", "small")
        layout.addWidget(self._records_shown)
        self._records_note = _label("", "jobRecordsNote", "muted")
        layout.addWidget(self._records_note)
        return card

    def _build_timeline(self) -> QWidget:
        card, layout = _card("jobTimelineCard", "Timeline")
        layout.addWidget(components.label("What happened, in order", "jobTimelineTitle", "panel"))
        self._timeline = components.named(QListWidget(), "jobTimeline", "The job's timeline")
        self._timeline_delegate = TimelineDelegate(self._timeline)
        self._timeline.setItemDelegate(self._timeline_delegate)
        self._timeline.setFrameShape(QFrame.Shape.NoFrame)
        self._timeline.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        layout.addWidget(self._timeline, 1)
        return card

    def _build_artifacts(self) -> QWidget:
        card, layout = _card("jobArtifactsCard", "Artifacts")
        layout.addWidget(components.label("Kept in this workspace", "jobArtifactsTitle", "panel"))
        self._artifacts = _table("jobArtifacts", "Result files", ["File", "Rows", "Stored as"])
        layout.addWidget(self._artifacts, 1)
        self._retention = _label("", "jobRetention", "warning")
        layout.addWidget(self._retention)
        return card

    # -- skin ---------------------------------------------------------------------------

    def set_skin(self, skin: Skin) -> None:
        """Take the window's skin for what the page paints itself (INT-064): the history
        rows, the tile icons, the quality bar, the timeline and the records' outcomes."""
        self._skin = skin
        self._row_delegate.set_skin(skin)
        self._timeline_delegate.set_skin(skin)
        self._distribution.set_colors(GridColors.for_skin(skin))
        self._drop_off.set_colors(GridColors.for_skin(skin))
        self._records_model.set_skin(skin)
        qt_theme.recolor(self, skin)
        self._paint_tile_icons()
        self._list.viewport().update()
        self._timeline.viewport().update()

    def skin(self) -> Skin:
        return self._skin

    def _paint_tile_icons(self) -> None:
        for label, name, tone in zip(self._tile_icons, _TILE_ICONS, _TILE_TONES, strict=True):
            label.setPixmap(icons.pixmap(name, chip_colors(self._skin, tone)[0], _TILE_ICON_SIZE))

    # -- presenter to widgets -----------------------------------------------------------

    def set_plan_panel(self, panel: QWidget) -> None:
        """INT-088: Plan this load sits under the title, above the job history."""
        self._column.insertWidget(1, panel)

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        self.presenter.show_workspace(workspace_id, client_id)
        self._show_list()
        self._show_detail()
        # INT-132: with the setting on, watch each job left running, one after another.
        queued = [job for job in self.presenter.auto_watch_ids if job not in self._watch_queue]
        self._watch_queue.extend(queued)
        self._watch_next()

    # -- Keep watching (INT-132) ------------------------------------------------------------

    def _keep_watching_clicked(self) -> None:
        detail = self.presenter.detail
        if detail is None or not detail.can_watch:
            return
        if detail.job_id not in self._watch_queue:
            self._watch_queue.insert(0, detail.job_id)
        self._watch_next()

    def _watch_next(self) -> None:
        if self._watcher.busy or self.presenter.watching is not None:
            return
        while self._watch_queue:
            job_id = self._watch_queue.pop(0)
            call = self.presenter.start_watching(job_id)
            if call is None:
                continue
            if not self._watcher.start(call):  # the window is closing
                self.presenter.watching = None
                self.presenter.watch_message = ""
                return
            self.refresh()
            return

    def _watch_done(self, _outcome: object) -> None:
        self._watch_ended(None)

    def _watch_failed(self, error: object) -> None:
        self._watch_ended(error if isinstance(error, BaseException) else None)

    def _watch_ended(self, error: BaseException | None) -> None:
        self._watcher.finish()
        job_id = self.presenter.watching
        if job_id is not None:
            self.presenter.watch_ended(job_id, error)
        if error is not None and self.presenter.watch_message:
            self.message.emit(self.presenter.watch_message)
        self._show_list()
        self._show_detail()
        self._watch_next()

    def _show_errors(self) -> None:
        """A double-clicked or Entered job opens on its errors, as Review errors does."""
        if self._review.isVisible() and self._review.isEnabled():
            self._review.click()

    def refresh(self) -> None:
        """Read the journal again; the selected job stays selected."""
        self.presenter.refresh()
        self._show_list()
        self._show_detail()

    def show_job(self, job_id: str) -> None:
        """Read the journal again and open ``job_id`` (INT-098): after a run on the Load step,
        Job history lists the new job and its counts and errors show at once."""
        self.presenter.refresh()
        try:
            self.presenter.select(job_id)
        except DataLoaderError as error:
            self.message.emit(str(error))
        self._show_list()
        self._show_detail()

    def _show_list(self) -> None:
        p = self.presenter
        choice = str(self._filter.currentData() or "all")
        rows = [row for row in p.rows if _keep(row, choice)]
        selected = p.detail.job_id if p.detail is not None else None
        self._filling = True
        try:
            self._list.setRowCount(len(rows))
            current = -1
            for index, row in enumerate(rows):
                item = QTableWidgetItem(row.title)
                item.setData(Qt.ItemDataRole.UserRole, row.job_id)
                detail = " · ".join(
                    part for part in (row.environment, row.api, row.created) if part
                )
                item.setData(DETAIL_ROLE, detail)
                item.setData(STATE_ROLE, row.state_word)
                item.setData(CHIP_ROLE, row.chip)
                item.setData(ICON_ROLE, row.icon)
                item.setData(
                    Qt.ItemDataRole.AccessibleTextRole, f"{row.title}, {row.state_word}, {detail}"
                )
                item.setToolTip(f"{row.title}\n{row.state_word}\n{detail}")
                self._list.setItem(index, 0, item)
                if row.job_id == selected:
                    current = index
            self._list.setCurrentCell(current, 0)
        finally:
            self._filling = False
        self._apply_search()
        self._notice.setText(p.notice)
        self._notice.setVisible(bool(p.notice))
        self._empty.set_text(p.empty_text)
        live = p.live_count
        if p.workspace_id is None:
            self._what.setText("")
        else:
            count = len(p.rows)
            words = f"{count:,} {'job' if count == 1 else 'jobs'} in this workspace"
            self._what.setText(f"{words} · {live:,} running" if live else words)
        if live and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.liveChanged.emit(live)

    def _apply_search(self) -> None:
        """Hide the history rows that don't match every word of the search (INT-064)."""
        text = self._search.text()
        by_id = {row.job_id: row for row in self.presenter.rows}
        for index in range(self._list.rowCount()):
            item = self._list.item(index, 0)
            row = by_id.get(str(item.data(Qt.ItemDataRole.UserRole))) if item else None
            self._list.setRowHidden(index, row is None or not matches(row, text))

    def _picked(self) -> None:
        if self._filling:
            return
        row = self._list.currentRow()
        item = self._list.item(row, 0) if row >= 0 else None
        if item is None:
            return
        job_id = str(item.data(Qt.ItemDataRole.UserRole))
        try:
            self.presenter.select(job_id)
        except DataLoaderError as error:
            self.message.emit(str(error))
        self._show_detail()

    def _show_detail(self) -> None:
        detail = self.presenter.detail
        self._cancel.setEnabled(detail is not None and detail.can_cancel)
        self._cancel.setVisible(detail is not None and detail.can_cancel)
        self._keep_watching.setEnabled(detail is not None and detail.can_watch)
        self._keep_watching.setVisible(detail is not None and detail.can_watch)
        self._recovery_note.setText(detail.recovery_note if detail is not None else "")
        self._recovery_note.setVisible(detail is not None and bool(detail.recovery_note))
        self._watch_note.setText(detail.watch_note if detail is not None else "")
        self._watch_note.setVisible(detail is not None and bool(detail.watch_note))
        self._retry.setEnabled(detail is not None and detail.can_retry)
        self._review.setEnabled(detail is not None and detail.error_rows > 0)
        self._review.setText(self._review_words(detail))
        self._show_save(detail)
        self._advisor.setEnabled(detail is not None and not detail.review_off)
        if detail is None:
            self._drop_off.show_view(None, NO_TRACE)
        else:
            self._drop_off.show_view(detail.drop_off, detail.drop_off_note)
        self._advisor.setToolTip(detail.review_tip if detail is not None else REVIEW_RUNNING)
        self._show_tabs(detail)
        if detail is None:
            self._title.setText("Pick a job")
            for widget in (self._state, self._api, self._target, self._badge, self._org):
                widget.setText("")
            self._state.setProperty("chip", None)
            _repolish(self._state)
            self._outcome.setText("")
            self._outcome_line.setText("")
            self._hash.setText("")
            self._approved.setText("")
            for count, _caption in self.tiles:
                count.setText("-")
                count.setProperty("tileTone", None)
                _repolish(count)
            self._accounting.setText("")
            self._distribution.set_segments(())
            self._distribution.setHidden(True)
            self._show_stages(detail)
            self._errors.setRowCount(0)
            self._errors_note.setText("")
            self._show_meaning()
            self._rows.setRowCount(0)
            self._shown.setText("")
            self._reveal.setEnabled(False)
            self._show_records(detail)
            self._timeline.clear()
            self._artifacts.setRowCount(0)
            self._retention.setText("")
            self._retention.setVisible(False)
            self._show_parts(detail)
            self._show_said(detail)
            return
        self._title.setText(detail.title)
        self._state.setText(detail.state_text)
        self._state.setProperty("tone", detail.tone)
        self._state.setProperty("chip", detail.chip)
        self._state.setAccessibleName(f"State: {detail.state_text[2:]}")
        _repolish(self._state)
        self._api.setText(detail.api_text)
        self._outcome.setText(detail.outcome)
        self._outcome_line.setText(detail.outcome_line)
        self._outcome_line.setVisible(bool(detail.outcome_line))
        self._target.setText(detail.target)
        badge = f"⚠ {detail.target_badge}" if detail.production else detail.target_badge
        self._badge.setText(badge)
        self._badge.setProperty("role", "warning" if detail.production else "small")
        self._org.setText(detail.org_id)
        self._hash.setText(detail.plan_hash)
        self._approved.setText(detail.approved)
        counts = detail.counts
        values = (counts.planned, counts.committed, counts.failed, counts.not_sent, counts.unknown)
        for index, ((count, _caption), value) in enumerate(zip(self.tiles, values, strict=True)):
            count.setText(f"{value:,}" if not detail.live or value else "-")
            tone = _TILE_TONES[index] if index and value and not detail.live else None
            count.setProperty("tileTone", tone if tone != "neutral" else None)
            _repolish(count)
        self._accounting.setText(detail.accounting)
        self._distribution.set_segments(detail.distribution)
        self._distribution.setHidden(not detail.distribution)
        self._distribution.setAccessibleDescription(
            f"{counts.committed:,} committed, {counts.failed:,} failed, "
            f"{counts.not_sent:,} not sent, {counts.unknown:,} unknown"
        )
        self._show_stages(detail)
        self._fill_errors(detail)
        self._show_records(detail)
        self._fill_timeline(detail)
        self._fill_artifacts(detail)
        self._retention.setText(detail.retention_note)
        self._retention.setVisible(bool(detail.retention_note))
        self._show_parts(detail)
        self._show_said(detail)

    def _show_said(self, detail: JobDetail | None) -> None:
        """Fill the card from the detail; the message is closed again each time."""
        rows = detail.diagnoses if detail is not None else ()
        self._said_rows = rows
        self._close_message()
        self._said.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, text in enumerate(row.cells()):
                self._said.setItem(index, column, QTableWidgetItem(text))
        self._said.resizeColumnsToContents()
        frame = 2 * self._said.frameWidth()
        height = self._said.horizontalHeader().height() + frame
        height += sum(self._said.rowHeight(index) for index in range(len(rows)))
        self._said.setFixedHeight(height)
        hints = detail.diagnosis_hints if detail is not None else ()
        self._said_hints.setText("\n".join(hints))
        self._said_hints.setVisible(bool(hints))
        self._said_card.setVisible(bool(rows))
        first = next((i for i, row in enumerate(rows) if row.has_message), None)
        self._said_box.setVisible(first is not None)
        self._pick_message(first)

    def _pick_message(self, index: int | None = None) -> None:
        """Name the part whose message the box offers: the selected row when it has one,
        else the first row that has one."""
        if index is None:
            current = self._said.currentRow()
            if 0 <= current < len(self._said_rows) and self._said_rows[current].has_message:
                index = current
            else:
                index = next((i for i, row in enumerate(self._said_rows) if row.has_message), None)
        job = None if index is None else self._said_rows[index].job_id
        if job == self._said_job:
            return
        self._close_message()
        self._said_job = job
        if index is None:
            self._said_heading.setText("")
            return
        row = self._said_rows[index]
        who = "This job" if row.part == "This job" else f"Part {row.part.split(' of ', 1)[0]}"
        self._said_heading.setText(f"{who}: Salesforce's message")

    def _close_message(self) -> None:
        self._said_message.setText("")
        self._said_message.setVisible(False)
        self._said_button.setText(SHOW_MESSAGE)

    def _toggle_message(self) -> None:
        if self._said_message.isVisible() or self._said_job is None:
            self._close_message()
            return
        try:
            text = self.presenter.diagnosis_message(self._said_job)
        except DataLoaderError as error:
            self._said_heading.setText(str(error))
            return
        if text is None:
            return
        self._said_message.setText(text)
        self._said_message.setVisible(True)
        self._said_button.setText(HIDE_MESSAGE)

    def _show_parts(self, detail: JobDetail | None) -> None:
        heading = detail.parts_heading if detail is not None else ""
        self._parts_heading.setText(heading)
        self._parts.setText("\n".join(detail.parts) if detail is not None else "")
        self._parts_card.setVisible(bool(heading))

    @staticmethod
    def _review_words(detail: JobDetail | None) -> str:
        if detail is None or detail.error_rows <= 0:
            return "Review errors"
        rows = detail.error_rows
        return f"Review {rows:,} {'error' if rows == 1 else 'errors'}"

    def _show_tabs(self, detail: JobDetail | None) -> None:
        """Each tab's name with how many it holds once a job is picked (INT-064)."""
        if detail is None:
            counts: tuple[int | None, ...] = (None,) * len(_TABS)
        else:
            counts = (
                None,
                len(detail.groups),
                None,
                len(detail.records),
                len(detail.timeline),
                len(detail.artifacts),
            )
        for index, (words, count) in enumerate(zip(_TABS, counts, strict=True)):
            self._tabs.setTabText(index, words if count is None else f"{words} ({count:,})")

    def _show_stages(self, detail: JobDetail | None) -> None:
        stages = detail.stages if detail is not None else ()
        for index, (name, at) in enumerate(self._stages):
            stage = stages[index] if index < len(stages) else None
            name.setText(stage.name if stage else "")
            name.setProperty("chip", stage.tone if stage and stage.reached else None)
            name.setProperty("role", None if stage and stage.reached else "muted")
            name.setToolTip(stage.at if stage else "")
            at.setText(stage.at if stage else "")
            _repolish(name)

    def _fill_errors(self, detail: JobDetail) -> None:
        self._filling = True
        try:
            self._errors.setRowCount(len(detail.groups))
            for index, group in enumerate(detail.groups):
                code = (
                    group.code_text
                    if group.field is None
                    else (f"{group.code_text} ({group.field})")
                )
                for column, text in enumerate((code, f"{len(group.rows):,}", group.meaning)):
                    item = QTableWidgetItem(text)
                    item.setToolTip(text)
                    self._errors.setItem(index, column, item)
            if detail.groups:
                self._errors.setCurrentCell(0, 0)
        finally:
            self._filling = False
        self._errors.resizeColumnToContents(0)
        self._errors.resizeColumnToContents(1)
        self._errors.setColumnWidth(0, min(self._errors.columnWidth(0), _ERROR_WIDTH))
        self._errors.resizeRowsToContents()
        self._errors_note.setText(detail.errors_note)
        self._errors_note.setVisible(bool(detail.errors_note))
        self._show_meaning()
        self._show_rows()

    def _show_records(self, detail: JobDetail | None) -> None:
        lines = detail.records if detail is not None else ()
        self._records_model.set_lines(lines)
        self._records.resizeColumnsToContents()
        self._records.horizontalHeader().setStretchLastSection(True)
        note = detail.records_note if detail is not None else ""
        self._records_note.setText(note)
        self._records_note.setVisible(bool(note))
        self._show_records_count()

    def _filter_records(self, index: int) -> None:
        if 0 <= index < len(_RECORD_FILTERS):
            self._records_model.set_filter(_RECORD_FILTERS[index][1])
        self._show_records_count()

    def _show_records_count(self) -> None:
        model = self._records_model
        if model.total == 0:
            self._records_shown.setText("")
            return
        shown = model.rowCount()
        self._records_shown.setText(
            f"Showing {shown:,} of {model.total:,} rows. Field values stay hidden here."
        )

    def _fill_timeline(self, detail: JobDetail) -> None:
        self._timeline.clear()
        for line in detail.timeline:
            item = QListWidgetItem(line.state)
            item.setData(TIME_ROLE, line.at)
            item.setData(DETAIL_ROLE, line.what)
            item.setData(COUNTS_ROLE, line.counts)
            item.setData(CHIP_ROLE, line.tone)
            spoken = ", ".join(
                part for part in (line.state, line.at, line.what, line.counts) if part
            )
            item.setData(Qt.ItemDataRole.AccessibleTextRole, spoken)
            item.setToolTip(spoken)
            self._timeline.addItem(item)

    def _fill_artifacts(self, detail: JobDetail) -> None:
        self._artifacts.setRowCount(len(detail.artifacts))
        for index, line in enumerate(detail.artifacts):
            for column, text in enumerate((line.kind, f"{line.rows:,}", line.stored_as)):
                item = QTableWidgetItem(text)
                if column == 1:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self._artifacts.setItem(index, column, item)
        self._artifacts.resizeColumnsToContents()

    def _show_meaning(self) -> None:
        detail = self.presenter.detail
        index = self._errors.currentRow()
        if detail is None or not 0 <= index < len(detail.groups):
            self._meaning.setText("")
            self._meaning.setVisible(False)
            return
        group = detail.groups[index]
        self._meaning.setText(f"{group.code_text}: {group.meaning}")
        self._meaning.setVisible(True)

    def _show_rows(self, revealed: RevealedRows | None = None) -> None:
        if self._filling and revealed is None:
            return
        detail = self.presenter.detail
        index = self._errors.currentRow()
        if detail is None or not (0 <= index < len(detail.groups)):
            self._rows.setColumnCount(2)
            self._rows.setHorizontalHeaderLabels(["Row", "Values"])
            self._rows.setRowCount(0)
            self._shown.setText("")
            self._reveal.setEnabled(False)
            return
        group = detail.groups[index]
        self._reveal.setEnabled(True)
        if revealed is None:
            self._rows.setColumnCount(2)
            self._rows.setHorizontalHeaderLabels(["Row", "Values"])
            self._rows.setRowCount(len(group.rows))
            for number, row in enumerate(group.rows):
                self._rows.setItem(number, 0, QTableWidgetItem(f"{row:,}"))
                self._rows.setItem(number, 1, QTableWidgetItem(_HIDDEN))
            count = len(group.rows)
            self._shown.setText(f"{count:,} {'row' if count == 1 else 'rows'}. Values are hidden.")
            return
        headers = ["Row", *revealed.columns]
        self._rows.setColumnCount(len(headers))
        self._rows.setHorizontalHeaderLabels(headers)
        self._rows.setRowCount(len(revealed.rows))
        for number, (row, cells) in enumerate(revealed.rows):
            self._rows.setItem(number, 0, QTableWidgetItem(f"{row:,}"))
            for column, text in enumerate(cells, start=1):
                self._rows.setItem(number, column, QTableWidgetItem(text))
        more = f" {revealed.more:,} more not shown." if revealed.more else ""
        self._shown.setText(f"Showing values on this computer only.{more}")

    def _show_save(self, detail: JobDetail | None) -> None:
        """Each Save button on or off, with its rows or why it is off (INT-130)."""
        for kind, button in (
            (ResultFileKind.SUCCESSES, self._save_successes),
            (ResultFileKind.FAILURES, self._save_failures),
        ):
            if detail is None:
                button.setEnabled(False)
                button.setToolTip("")
                continue
            button.setEnabled(not detail.save.off(kind))
            button.setToolTip(detail.save.tip(kind))
        shared = (
            detail.save.successes_off
            if detail is not None and detail.save.successes_off == detail.save.failures_off
            else ""
        )
        self._save_note.setText(shared or SAVE_NOTE)
        if detail is None or self._saved_job != detail.job_id:
            self._saved.setHidden(True)

    # -- actions ------------------------------------------------------------------------

    def pick_save_file(
        self, title: str, name: str, excel: bool
    ) -> tuple[Path, ResultFormat] | None:
        """Where to save and as what, starting in Documents with ``name``; the window asks
        before replacing a file. Excel is offered only when ``excel``. Tests replace this."""
        start = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        filters = [_CSV_FILTER, _XLSX_FILTER] if excel else [_CSV_FILTER]
        path, chosen = QFileDialog.getSaveFileName(
            self, title, str(Path(start) / name), ";;".join(filters), _CSV_FILTER
        )
        if not path:
            return None
        fmt = ResultFormat.XLSX if chosen == _XLSX_FILTER else ResultFormat.CSV
        suffix = f".{fmt.value}"
        if not path.lower().endswith(suffix):
            path = path.removesuffix(".csv") + suffix
        return Path(path), fmt

    def _save_clicked(self, kind: ResultFileKind) -> None:
        detail = self.presenter.detail
        if detail is None or detail.save.off(kind):
            return
        rows = detail.save.rows(kind)
        words = f"{rows:,} row" if rows == 1 else f"{rows:,} rows"
        picked = self.pick_save_file(
            f"Save {kind.value} ({words})",
            self.presenter.save_name(kind),
            detail.save.excel(kind),
        )
        if picked is None:
            return
        path, fmt = picked
        try:
            line = self.presenter.save_results(kind, path, fmt)
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error))
            return
        self._saved_text.setText(line)
        self._saved_job = detail.job_id
        self._saved.setHidden(False)
        self.message.emit(f"Saved. {line}")

    def open_folder(self, folder: Path) -> None:
        """Open ``folder`` in the system's file browser; tests replace this."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _show_folder_clicked(self) -> None:
        path = self.presenter.saved_path
        if path is not None:
            self.open_folder(path.parent)

    def confirm(self, text: str) -> bool:
        answer = QMessageBox.question(self, "DataLoader++", text)
        return answer == QMessageBox.StandardButton.Yes

    def _cancel_clicked(self) -> None:
        if not self.confirm(CANCEL_CONFIRM):
            return
        try:
            words = self.presenter.cancel()
        except DataLoaderError as error:
            words = str(error)
        self._show_list()
        self._show_detail()
        self.message.emit(words)

    def _advisor_clicked(self) -> None:
        detail = self.presenter.detail
        if detail is not None and not detail.review_off:
            self.reviewRequested.emit(detail.job_id)

    def _drop_off_action(self, action: str) -> None:
        """INT-133: a group's button opens what already holds its rows."""
        detail = self.presenter.detail
        if detail is None:
            return
        if action == DropAction.VALIDATE:
            self.stepRequested.emit("validate")
        elif action == DropAction.ADVISOR:
            if detail.review_off:
                self.message.emit(detail.review_off)
            else:
                self.reviewRequested.emit(detail.job_id)
        elif action == DropAction.RETRY and detail.can_retry:
            self._retry_clicked()

    def _retry_clicked(self) -> None:
        try:
            words = self.presenter.create_retry()
        except DataLoaderError as error:
            words = str(error)
        self.message.emit(words)

    def _reveal_clicked(self) -> None:
        index = self._errors.currentRow()
        if index < 0:
            return
        confirmed = False
        if self.presenter.needs_reveal_confirm():
            if not self.confirm(REVEAL_CONFIRM):
                return
            confirmed = True
        try:
            shown = self.presenter.reveal(index, confirmed=confirmed)
        except (DataLoaderError, PermissionError) as error:
            self.message.emit(str(error))
            return
        self._show_rows(shown)

    def _tick(self) -> None:
        """Refresh on the timer only while the page is on screen."""
        if self.isVisible():
            self.refresh()
        else:
            self._timer.stop()

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self.presenter.live_count:
            self._timer.start()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.shutdown()
        super().closeEvent(event)

    def shutdown(self) -> None:
        self._timer.stop()
        self._watch_queue.clear()
        self._watcher.shutdown()


__all__ = [
    "CHIP_ROLE",
    "COUNTS_ROLE",
    "DETAIL_ROLE",
    "ICON_ROLE",
    "REFRESH_MS",
    "STATE_ROLE",
    "TIME_ROLE",
    "JobRowDelegate",
    "JobsPage",
    "RecordsModel",
    "TimelineDelegate",
]
