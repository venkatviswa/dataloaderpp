"""The Load Advisor page (INT-043), re-laid in the Dec 15 visual standard by INT-065.

The title row carries the page mark, Load Advisor, the line that it only advises, and Get
advice as the page's one primary. Left, describe the load: one row per object with its
record count and operation, where each count is typed or measured from a workspace table,
the saved mappings as a shortcut, the target picked in the tree (or none, for offline
advice) and the schema snapshot checkbox. Right, the advice scrolls: the heading with the
mode and the summary; the decision summary (execution order, the API per object, the
estimated API calls, what blocks and the warning categories); three cards that open and
close, 01 Load order, 02 API recommendation (a table, one row per object) and 03 Risks
(blocks, warnings and what was not checked), each with Show rule IDs; and every line with
its rules in a closed card. "Create draft plan" stays off with its reason until plans are
made from the window. Widgets show only what the ``AdvisorPresenter`` holds (GUI-01);
advice that reads the target runs on a worker thread, so a sign-in never freezes the
window (GUI-04). Nothing here writes to Salesforce.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Operation
from dataloaderpp.ui import components, icons
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.advisor_view import (
    DETERMINISM_NOTE,
    DRAFT_PLAN_REASON,
    EXPORT_KINDS,
    EXPORT_NOTE,
    NO_ADVICE,
    READ_ONLY_NOTE,
    REVIEW_THAT_JOB,
    RULES_NOTE,
    SNAPSHOT_TEXT,
    AdviceCard,
    AdviceRow,
    AdviceView,
    AdvisorPresenter,
    DecisionView,
    operations,
)
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.failure_review_panel import FailureReviewPanel
from dataloaderpp.ui.failure_review_view import (
    SEGMENT_PLAN,
    SEGMENT_REVIEW,
    FailureReviewPresenter,
)
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, chip_colors
from dataloaderpp.ui.workers import Worker

_MAX_RECORDS: Final = 2_000_000_000
_SCENARIO_HEADERS: Final = ["Object", "Records", "Operation", "Count"]
_ADVICE_HEADERS: Final = ["Section", "State", "Advice"]
_RECORDS_WIDTH: Final = 104
_OPERATION_WIDTH: Final = 112
_ROW_HEIGHT: Final = 40
_SCENARIO_WIDTH: Final = 460
_FILTERS: Final = {"markdown": "Markdown (*.md)", "json": "JSON (*.json)"}
WHAT_LINE: Final = "Rule-based advice · nothing is written to Salesforce"
SHOW_RULES: Final = "Show rule IDs"
HIDE_RULES: Final = "Hide rule IDs"
LINES_TITLE: Final = "All lines with rule IDs"
#: The decision summary's rows (INT-065): key, caption, Lucide icon and the icon's tone.
_DECISION: Final = (
    ("order", "Execution order", "layers", "info"),
    ("api", "API per object", "zap", "info"),
    ("calls", "Estimated API calls", "hash", "neutral"),
    ("blocking", "Blocking issues", "x", "danger"),
    ("warnings", "Warning categories", "triangle-alert", "warning"),
)
_DECISION_ICON: Final = 18
_API_HEADERS: Final = ["#", "Object", "Operation", "Records", "API", "Jobs", "Batches", "Requests"]
_NUMBER_COLUMNS: Final = frozenset({0, 3, 5, 6, 7})


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def _table(name: str, accessible: str, headers: list[str]) -> QTableWidget:
    table = components.named(QTableWidget(0, len(headers)), name, accessible)
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    components.style_table(table)
    table.verticalHeader().setVisible(False)
    return table


def _fit(table: QTableWidget, *, stretch: int) -> None:
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    for column in range(table.columnCount()):
        mode = (
            QHeaderView.ResizeMode.Stretch
            if column == stretch
            else QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(column, mode)


def _item(text: str, *, editable: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setToolTip(text)
    flags = item.flags()
    if not editable:
        flags &= ~Qt.ItemFlag.ItemIsEditable
    item.setFlags(flags)
    return item


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


def _chip(widget: QLabel, tone: str | None) -> None:
    widget.setProperty("chip", tone)
    _repolish(widget)


def _clear(layout: QVBoxLayout) -> None:
    """Take every widget out of ``layout`` now, so a lookup never finds the old ones."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


def _row_widget(
    row: AdviceRow, index: int, key: str, review: Callable[[], None] | None = None
) -> QWidget:
    """One advice line in a card: its state as a chip, the words, and its rules (hidden
    until Show rule IDs)."""
    holder = components.named(QWidget(), f"advLine_{key}_{index}")
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, SPACING["xs"], 0, SPACING["xs"])
    line.setSpacing(SPACING["s"])
    if row.state_text:
        state = components.label(row.state_text, f"advLineState_{key}_{index}")
        state.setProperty("chip", "neutral" if row.tone == "muted" else row.tone)
        line.addWidget(state, 0, Qt.AlignmentFlag.AlignTop)
    words = QVBoxLayout()
    words.setSpacing(2)
    section = "" if key == "api" or key == "order" else f"{row.section}: "
    words.addWidget(_label(f"{section}{row.text}", f"advLineText_{key}_{index}"))
    rules = _label(f"Rules {row.citation}", f"advLineRules_{key}_{index}", "small")
    rules.setProperty("ruleIds", True)
    rules.setToolTip(", ".join(row.rules))
    rules.setVisible(False)
    words.addWidget(rules)
    line.addLayout(words, 1)
    if review is not None:
        # INT-131 (board 32): a past-failure warning opens that job's review.
        button = components.button(REVIEW_THAT_JOB, f"advLineReview_{key}_{index}", flat=True)
        button.clicked.connect(review)
        line.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
    return holder


class _AdviceCard(QFrame):
    """A recommendation card that opens and closes (INT-065), with Show rule IDs."""

    def __init__(
        self,
        key: str,
        title: str,
        skin_of: Callable[[], Skin],
        *,
        rules: bool = True,
        open_: bool = True,
        review_of: Callable[[AdviceRow], Callable[[], None] | None] | None = None,
    ) -> None:
        super().__init__()
        self._skin_of = skin_of
        self._review_of = review_of
        self._rules_shown = False
        components.named(self, f"advCard_{key}", title)
        self.setProperty("panel", True)
        self.key = key
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        column.setSpacing(SPACING["xs"])
        top = QHBoxLayout()
        top.setSpacing(SPACING["s"])
        self.toggle = components.button(
            title, f"advCardToggle_{key}", flat=True, icon="arrow-right"
        )
        self.toggle.setProperty("cardToggle", True)
        self.toggle.setToolTip("Open or close this card")
        self.toggle.clicked.connect(self._flip)
        top.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        self.chip = components.label("", f"advCardChip_{key}")
        top.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        self.rules: QPushButton | None = None
        if rules:
            self.rules = components.button(SHOW_RULES, f"advCardRules_{key}", flat=True)
            self.rules.clicked.connect(lambda: self._show_rules(not self._rules_shown))
            top.addWidget(self.rules, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(top)
        self.body = components.named(QWidget(), f"advCardBody_{key}")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(SPACING["xs"])
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        column.addWidget(self.body)
        self._opened(open_)

    def _flip(self) -> None:
        self._opened(not self.body.isVisibleTo(self))

    def _opened(self, opened: bool) -> None:
        self.body.setVisible(opened)
        components.set_icon(self.toggle, "chevron-down" if opened else "arrow-right")
        qt_theme.recolor(self.toggle, self._skin_of())

    def _show_rules(self, shown: bool) -> None:
        self._rules_shown = shown
        if self.rules is not None:
            self.rules.setText(HIDE_RULES if shown else SHOW_RULES)
        for label in self.findChildren(QLabel):
            if label.property("ruleIds"):
                label.setVisible(shown)

    def fill(self, card: AdviceCard) -> None:
        _chip(self.chip, card.tone)
        self.chip.setText(card.chip)
        _clear(self.rows)
        for index, row in enumerate(card.rows):
            review = self._review_of(row) if self._review_of is not None else None
            widget = _row_widget(row, index, self.key, review)
            self.rows.addWidget(widget)
            widget.show()
        self._show_rules(self._rules_shown)


def _count_item(counted: str, table: str | None) -> QTableWidgetItem:
    item = _item(counted)
    item.setToolTip(f"Measured from {table}" if table else "Typed by you")
    return item


class AdvisorPage(QWidget):
    """Load advice for a described scenario, over an ``AdvisorPresenter``."""

    message = Signal(str)

    #: INT-131: Back to the job from the failure review: show this job on the Load page.
    jobRequested = Signal(str)

    def __init__(
        self,
        presenter: AdvisorPresenter,
        parent: QWidget | None = None,
        review: FailureReviewPresenter | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("advisorPage")
        self._presenter = presenter
        self._review_presenter = review
        self.review: FailureReviewPanel | None = None
        self._filling = False
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self._shown: AdviceView | None = None
        self._decision_icons: list[tuple[QLabel, str, str]] = []
        self._worker = Worker("advisor", self)
        #: A workspace picked while advice ran, applied when it ends (review fix).
        self._next_workspace: tuple[str | None, str | None] | None = None
        self._worker.done.connect(self._advice_done)
        self._worker.failed.connect(self._advice_failed)
        self._build()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_title())
        column.addWidget(self._build_segments())
        self._views = components.named(QStackedWidget(), "advViews")
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "advSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_scenario())
        splitter.addWidget(self._build_advice())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([480, 760])
        self._views.addWidget(splitter)
        if self._review_presenter is not None:
            self.review = FailureReviewPanel(self._review_presenter)
            self.review.message.connect(self.message)
            self.review.backRequested.connect(self.jobRequested)
            self._views.addWidget(self.review)
        column.addWidget(self._views, 1)
        self._segment_plan.setChecked(True)
        self._segments.setHidden(self.review is None)

    def _build_segments(self) -> QWidget:
        """INT-131 (board 31): Plan a load or Review a finished job."""
        self._segments = components.named(QWidget(), "advSegments")
        row = QHBoxLayout(self._segments)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._segment_plan = components.button(SEGMENT_PLAN, "advSegmentPlan")
        self._segment_review = components.button(SEGMENT_REVIEW, "advSegmentReview")
        group = QButtonGroup(self)
        for button in (self._segment_plan, self._segment_review):
            button.setCheckable(True)
            button.setProperty("segment", True)
            group.addButton(button)
            row.addWidget(button)
        row.addStretch(1)
        self._segment_review.toggled.connect(self._segment_toggled)
        return self._segments

    def _segment_toggled(self, review: bool) -> None:
        self._views.setCurrentIndex(1 if review and self.review is not None else 0)
        self._advise.setHidden(review)

    @property
    def reviewing(self) -> bool:
        return self._views.currentIndex() == 1

    def show_plan(self) -> None:
        self._segment_plan.setChecked(True)

    def open_review(self, job_id: str) -> None:
        """Open a finished job's failure review (Review in Advisor, Review that job)."""
        if self.review is None:
            return
        self._segment_review.setChecked(True)
        self.review.open_job(job_id)

    def _review_of(self, row: AdviceRow) -> Callable[[], None] | None:
        if self.review is None:
            return None
        job_id = self._presenter.review_job(row)
        if job_id is None:
            return None
        return lambda: self.open_review(job_id)

    def _build_title(self) -> QWidget:
        """The title row (INT-065): the mark, Load Advisor, what it does, Get advice."""
        row_widget = components.named(QWidget(), "advTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        mark = components.named(QLabel(), "advMark", "Load Advisor")
        mark.setProperty("pageMark", True)
        components.set_icon(mark, "lightbulb")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label("Load Advisor", "advTitle", "pageTitle"))
        names.addWidget(_label(WHAT_LINE, "advWhat", "muted"))
        row.addLayout(names, 1)
        self._advise = components.button("Get advice", "advGo", primary=True, icon="lightbulb")
        self._advise.clicked.connect(self.get_advice)
        components.add_shortcut(self._advise, "Ctrl+Return", "Ctrl+Enter")
        row.addWidget(self._advise, 0, Qt.AlignmentFlag.AlignVCenter)
        return row_widget

    def _build_scenario(self) -> QWidget:
        panel = components.card("advScenario", "Describe the load")
        panel.setMinimumWidth(_SCENARIO_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        layout.addWidget(components.label("Describe the load", "advScenarioTitle", "panel"))
        self._rows = _table("advRows", "Objects to load", _SCENARIO_HEADERS)
        self._rows.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self._rows.itemChanged.connect(self._name_edited)
        self._rows.itemSelectionChanged.connect(self._show_buttons)
        _fit(self._rows, stretch=0)
        header = self._rows.horizontalHeader()
        for column, width in ((1, _RECORDS_WIDTH), (2, _OPERATION_WIDTH)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self._rows.setColumnWidth(column, width)
        # The rows hold a number box and a picker, so they keep their height (INT-075).
        components.set_row_height(self._rows, _ROW_HEIGHT, follows_density=False)
        layout.addWidget(self._rows, 1)
        self._counts = _label("", "advCounts", "small")
        layout.addWidget(self._counts)
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        self._add = components.button("Add object", "advAdd", icon="plus")
        self._add.clicked.connect(self._add_row)
        self._remove = components.icon_button("trash-2", "advRemove", "Remove the selected row")
        self._remove.clicked.connect(self._remove_row)
        self._mappings = components.button("Use saved mappings", "advMappings", flat=True)
        self._mappings.clicked.connect(self._use_mappings)
        row.addWidget(self._add)
        row.addWidget(self._remove)
        row.addStretch(1)
        row.addWidget(self._mappings)
        layout.addLayout(row)
        count_row = QHBoxLayout()
        count_row.setSpacing(SPACING["s"])
        self._table_choice = components.named(QComboBox(), "advTable", "Table to count")
        self._table_choice.setPlaceholderText("Pick a workspace table")
        self._table_choice.setMinimumContentsLength(18)
        self._table_choice.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._count = components.button("Count from table", "advCount", icon="table-2")
        self._count.clicked.connect(self._count_from_table)
        count_row.addWidget(self._table_choice, 1)
        count_row.addWidget(self._count)
        layout.addLayout(count_row)
        target = QGridLayout()
        target.setHorizontalSpacing(SPACING["s"])
        target.addWidget(components.label("Target", "advTargetCaption", "muted"), 0, 0)
        self._target = _label("", "advTarget")
        target.addWidget(self._target, 0, 1)
        target.setColumnStretch(1, 1)
        layout.addLayout(target)
        self._snapshot = components.named(QCheckBox(SNAPSHOT_TEXT), "advSnapshot")
        self._snapshot.setToolTip(
            "Reads the target's cached metadata with no request. Turn it off to sign in "
            "and read describes and API limits."
        )
        self._snapshot.toggled.connect(self._snapshot_toggled)
        layout.addWidget(self._snapshot)
        layout.addWidget(_label(READ_ONLY_NOTE, "advReadOnly", "small"))
        return panel

    def _build_advice(self) -> QWidget:
        scroll = components.named(QScrollArea(), "advAdviceScroll", "Advice")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = components.named(QWidget(), "advAdvice")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, SPACING["s"], 0)
        layout.setSpacing(SPACING["m"])
        head = QVBoxLayout()
        head.setSpacing(SPACING["xs"])
        top = QHBoxLayout()
        top.setSpacing(SPACING["s"])
        self._heading = _label("", "advHeading", "panel")
        top.addWidget(self._heading, 1)
        self._mode = components.label("", "advMode")
        self._mode.setProperty("chip", "info")
        top.addWidget(self._mode, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(top)
        self._summary = _label("", "advSummary", "muted")
        head.addWidget(self._summary)
        layout.addLayout(head)
        layout.addWidget(self._build_empty())
        layout.addWidget(self._build_decision())
        self._cards = {
            key: _AdviceCard(key, f"{number}  {title}", self.skin, review_of=self._review_of)
            for key, number, title in (
                ("order", "01", "Load order"),
                ("api", "02", "API recommendation"),
                ("risks", "03", "Risks"),
            )
        }
        self._api_table = _table("advApiTable", "API per object", _API_HEADERS)
        self._api_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        _fit(self._api_table, stretch=1)
        self._api_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._api_table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        api = self._cards["api"]
        api.body_layout.addWidget(self._api_table)
        for card in self._cards.values():
            card.body_layout.addLayout(card.rows)
        self._cards["risks"].body_layout.addWidget(self._build_not_checked())
        for card in self._cards.values():
            layout.addWidget(card)
        self._lines_card = _AdviceCard("lines", LINES_TITLE, self.skin, rules=False, open_=False)
        self._lines_card.chip.setHidden(True)
        self._lines = _table("advLines", "Advice lines", _ADVICE_HEADERS)
        self._lines.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._lines.setWordWrap(True)
        _fit(self._lines, stretch=2)
        self._lines.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._lines.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._lines.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._lines.setMinimumHeight(320)
        self._lines_card.body_layout.addWidget(self._lines)
        layout.addWidget(self._lines_card)
        buttons = QHBoxLayout()
        buttons.setSpacing(SPACING["s"])
        self._draft = components.button("Create draft plan from this advice", "advDraft")
        self._draft.setEnabled(False)
        self._draft.setToolTip(DRAFT_PLAN_REASON)
        self._export_md = components.button("Export Markdown", "advExportMd", icon="download")
        self._export_md.clicked.connect(lambda: self._export("markdown"))
        self._export_json = components.button("Export JSON", "advExportJson", icon="download")
        self._export_json.clicked.connect(lambda: self._export("json"))
        buttons.addWidget(self._draft)
        buttons.addStretch(1)
        buttons.addWidget(self._export_md)
        buttons.addWidget(self._export_json)
        layout.addLayout(buttons)
        footer = components.named(QFrame(), "advFooter")
        notes = QVBoxLayout(footer)
        notes.setContentsMargins(0, 0, 0, 0)
        notes.addWidget(_label(DETERMINISM_NOTE, "advDeterminism", "small"))
        notes.addWidget(_label(EXPORT_NOTE, "advExportNote", "small"))
        layout.addWidget(footer)
        layout.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _build_empty(self) -> QWidget:
        self._empty = components.card("advEmptyCard", "No advice yet")
        row = QHBoxLayout(self._empty)
        row.setContentsMargins(SPACING["l"], SPACING["l"], SPACING["l"], SPACING["l"])
        row.setSpacing(SPACING["m"])
        icon = components.named(QLabel(), "advEmptyIcon")
        icon.setProperty("inlineIcon", True)
        components.set_icon(icon, "lightbulb")
        icon.setFixedSize(18, 18)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(components.label("No advice yet", "advEmptyTitle", "heading"))
        words.addWidget(_label(NO_ADVICE, "advEmptyHint", "muted"))
        row.addLayout(words, 1)
        return self._empty

    def _build_decision(self) -> QWidget:
        """The decision summary (INT-065): one row per decision, its icon in its tone."""
        self._decision = components.card("advDecision", "Decision summary")
        layout = QVBoxLayout(self._decision)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        layout.addWidget(components.label("Decision summary", "advDecisionTitle", "panel"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING["m"])
        grid.setVerticalSpacing(SPACING["s"])
        self._decision_values: dict[str, QLabel] = {}
        for index, (key, caption, icon_name, tone) in enumerate(_DECISION):
            icon = components.named(QLabel(), f"advDecIcon_{key}")
            icon.setFixedSize(_DECISION_ICON, _DECISION_ICON)
            self._decision_icons.append((icon, icon_name, tone))
            grid.addWidget(icon, index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(
                components.label(caption, f"advDecCaption_{key}", "muted"),
                index,
                1,
                Qt.AlignmentFlag.AlignTop,
            )
            value = _label("", f"advDec{key.title()}")
            self._decision_values[key] = value
            if key == "order":
                cell = QHBoxLayout()
                cell.setSpacing(SPACING["s"])
                cell.addWidget(value)
                self._order_note = components.label("", "advDecOrderNote")
                cell.addWidget(self._order_note)
                cell.addStretch(1)
                grid.addLayout(cell, index, 2)
            elif key in ("blocking", "warnings"):
                cell = QHBoxLayout()
                cell.addWidget(value)
                cell.addStretch(1)
                grid.addLayout(cell, index, 2)
            else:
                grid.addWidget(value, index, 2)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)
        self._paint_decision_icons()
        return self._decision

    def _build_not_checked(self) -> QWidget:
        box = components.named(QFrame(), "advNotChecked", "Not checked")
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, SPACING["s"], 0, 0)
        box_layout.setSpacing(2)
        box_layout.addWidget(components.label("Not checked", "advNotCheckedTitle", "muted"))
        self._not_checked = _label("", "advNotCheckedText", "small")
        box_layout.addWidget(self._not_checked)
        self._not_checked_box = box
        return box

    # -- skin ---------------------------------------------------------------------------

    def set_skin(self, skin: Skin) -> None:
        """Take the window's skin for what the page paints itself (INT-065): the decision
        icons and the cards' open and closed marks."""
        self._skin = skin
        qt_theme.recolor(self, skin)
        self._paint_decision_icons()

    def skin(self) -> Skin:
        return self._skin

    def _paint_decision_icons(self) -> None:
        for label, name, tone in self._decision_icons:
            label.setPixmap(icons.pixmap(name, chip_colors(self._skin, tone)[0], _DECISION_ICON))

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> AdvisorPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        return self._worker.busy

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if self.busy:
            self._next_workspace = (workspace_id, client_id)
            return
        self._next_workspace = None
        self._presenter.set_workspace(workspace_id, client_id)
        if self.review is not None:
            self.review.presenter.set_workspace(workspace_id, client_id)
            self.review.refresh()
        self.refresh()

    def set_environment(self, environment_id: str | None, label: str) -> None:
        if self.busy:
            return
        self._presenter.set_environment(environment_id, label)
        self.refresh()

    def refresh(self) -> None:
        p = self._presenter
        self._filling = True
        try:
            selected = self._selected_row()
            self._fill_rows()
            if 0 <= selected < self._rows.rowCount():
                self._rows.selectRow(selected)
            current = self._table_choice.currentData()
            self._table_choice.clear()
            for artifact_id, text in p.table_choices():
                self._table_choice.addItem(text, artifact_id)
            index = self._table_choice.findData(current) if current is not None else -1
            self._table_choice.setCurrentIndex(index)
            self._snapshot.setChecked(p.snapshot)
        finally:
            self._filling = False
        self._counts.setText(p.counts_line)
        self._counts.setHidden(not p.counts_line)
        self._target.setText(p.target_text)
        self._snapshot.setEnabled(p.environment_id is not None and not self.busy)
        busy = self.busy
        for widget in (self._add, self._mappings, self._rows):
            widget.setEnabled(not busy)
        self._advise.setEnabled(not busy)
        self._advise.setText("Getting advice…" if busy else "Get advice")
        self._advise.setToolTip(
            "Signs in to the target and reads describes and API limits; nothing is written."
            if p.needs_sign_in
            else "Works from the counts and any cached metadata; no request is made."
        )
        self._show_buttons()
        self._show_advice(p.view)

    def _fill_rows(self) -> None:
        rows = self._presenter.rows
        self._rows.setRowCount(len(rows))
        for index, row in enumerate(rows):
            self._rows.setItem(index, 0, _item(row.name, editable=True))
            records = self._rows.cellWidget(index, 1)
            if not isinstance(records, QSpinBox):
                records = components.named(QSpinBox(), f"advRecords{index}", "Record count")
                records.setRange(0, _MAX_RECORDS)
                records.setGroupSeparatorShown(True)
                records.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
                records.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                records.valueChanged.connect(
                    lambda value, box=records: self._records_edited(box, value)
                )
                self._rows.setCellWidget(index, 1, records)
            records.blockSignals(True)
            records.setValue(row.records)
            records.blockSignals(False)
            operation = self._rows.cellWidget(index, 2)
            if not isinstance(operation, QComboBox):
                operation = components.named(QComboBox(), f"advOperation{index}", "Operation")
                for choice in operations():
                    operation.addItem(choice.value.title(), choice.value)
                operation.activated.connect(lambda _i, box=operation: self._operation_edited(box))
                self._rows.setCellWidget(index, 2, operation)
            operation.blockSignals(True)
            operation.setCurrentIndex(operation.findData(row.operation.value))
            operation.blockSignals(False)
            self._rows.setItem(index, 3, _count_item(row.counted_text, row.table))

    def _selected_row(self) -> int:
        rows = self._rows.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _row_of(self, widget: QWidget, column: int) -> int:
        for index in range(self._rows.rowCount()):
            if self._rows.cellWidget(index, column) is widget:
                return index
        return -1

    def _show_buttons(self) -> None:
        busy = self.busy
        selected = self._selected_row() >= 0
        self._remove.setEnabled(selected and not busy)
        self._count.setEnabled(selected and self._table_choice.count() > 0 and not busy)
        self._count.setToolTip(
            "Takes the selected row's count from the table: the count is then measured."
            if self._table_choice.count()
            else "No workspace table has a row count yet."
        )

    def _show_advice(self, view: AdviceView | None) -> None:
        p = self._presenter
        self._heading.setText(view.heading if view else "Advice")
        self._mode.setText(view.mode_text if view else p.mode.value.title())
        self._mode.setHidden(view is None)
        self._summary.setText(p.summary)
        has_advice = view is not None
        self._empty.setHidden(has_advice)
        decision = view.decision if view is not None else None
        self._decision.setHidden(decision is None)
        for card in self._cards.values():
            card.setHidden(not view or not view.cards)
        self._lines_card.setHidden(not has_advice)
        if view is not self._shown:
            self._shown = view
            self._fill_lines(view)
            if decision is not None:
                self._fill_decision(decision)
            if view is not None:
                for advice_card in view.cards:
                    self._cards[advice_card.key].fill(advice_card)
                self._fill_api(decision)
        not_checked = view.not_checked if view else ()
        self._not_checked.setText("\n".join(f"? {row.text}" for row in not_checked))
        self._not_checked_box.setHidden(not not_checked)
        for button in (self._export_md, self._export_json):
            button.setEnabled(has_advice and not self.busy)
            button.setToolTip(
                "Saves every line with what it cites; no record values."
                if has_advice
                else "Get advice first."
            )

    def _fill_lines(self, view: AdviceView | None) -> None:
        self._lines.setRowCount(0)
        if view is None:
            return
        self._lines.setRowCount(len(view.rows))
        previous = ""
        for index, row in enumerate(view.rows):
            section = "" if row.section == previous else row.section
            previous = row.section
            state = f"{row.symbol} {row.state_text}".strip()
            cells = (section, state, f"{row.text}\nCites {row.citation}")
            for column, text in enumerate(cells):
                item = _item(text)
                if column == 1:
                    item.setData(Qt.ItemDataRole.UserRole, row.tone)
                self._lines.setItem(index, column, item)
        self._lines.resizeRowsToContents()

    def _fill_decision(self, decision: DecisionView) -> None:
        values = self._decision_values
        values["order"].setText(decision.order_text)
        self._order_note.setText(decision.order_note_text)
        _chip(self._order_note, "warning" if decision.order_note == "two passes" else "neutral")
        values["api"].setText(decision.api_text)
        values["calls"].setText(decision.calls_text)
        values["blocking"].setText(decision.blocking_text)
        _chip(values["blocking"], "danger" if decision.blocking else "success")
        values["warnings"].setText(decision.warnings_text)
        _chip(values["warnings"], "warning" if decision.warning_kinds else "success")

    def _fill_api(self, decision: DecisionView | None) -> None:
        table = self._api_table
        choices = decision.choices if decision is not None else ()
        table.setRowCount(len(choices))
        for index, choice in enumerate(choices):
            cells = (
                str(choice.step),
                choice.name,
                choice.operation,
                f"{choice.records:,}",
                choice.api,
                f"{choice.jobs:,}" if choice.jobs else "-",
                f"{choice.batches:,}" if choice.batches else "-",
                f"{choice.requests:,}",
            )
            for column, text in enumerate(cells):
                item = _item(text)
                if column in _NUMBER_COLUMNS:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if column == 4:
                    item.setToolTip(f"Rules {', '.join(choice.rules)}")
                table.setItem(index, column, item)
        header = table.horizontalHeader().height() or 32
        table.setFixedHeight(header + components.ROW_HEIGHT * max(len(choices), 1) + 4)

    # -- editing the scenario -----------------------------------------------------------

    def _name_edited(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 0:
            return
        self._presenter.set_name(item.row(), item.text())
        self._after_edit()

    def _records_edited(self, box: QSpinBox, value: int) -> None:
        index = self._row_of(box, 1)
        if index < 0:
            return
        self._presenter.set_records(index, value)
        self._after_edit()

    def _operation_edited(self, box: QComboBox) -> None:
        index = self._row_of(box, 2)
        if index < 0:
            return
        self._presenter.set_operation(index, Operation(str(box.currentData())))
        self._after_edit()

    def _after_edit(self) -> None:
        self._filling = True
        try:
            for index, row in enumerate(self._presenter.rows):
                self._rows.setItem(index, 3, _count_item(row.counted_text, row.table))
        finally:
            self._filling = False
        self._counts.setText(self._presenter.counts_line)
        self._counts.setHidden(not self._presenter.counts_line)
        self._show_advice(self._presenter.view)

    def _add_row(self) -> None:
        try:
            index = self._presenter.add_row()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.refresh()
        self._rows.selectRow(index)
        self._rows.setCurrentCell(index, 0)
        item = self._rows.item(index, 0)
        if item is not None:
            self._rows.editItem(item)

    def _remove_row(self) -> None:
        index = self._selected_row()
        if index < 0:
            return
        self._presenter.remove_row(index)
        self.refresh()

    def _use_mappings(self) -> None:
        try:
            added = self._presenter.use_saved_mappings()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit(
            "No saved mapping adds an object that isn't listed."
            if not added
            else f"Added {added} object{'s' if added != 1 else ''} from saved mappings."
        )
        self.refresh()

    def _count_from_table(self) -> None:
        index = self._selected_row()
        artifact = self._table_choice.currentData()
        if index < 0 or not isinstance(artifact, str):
            self.message.emit("Pick a row and a table to count from.")
            return
        try:
            self._presenter.count_from_table(index, artifact)
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.refresh()

    def _snapshot_toggled(self, checked: bool) -> None:
        if self._filling:
            return
        self._presenter.set_snapshot(checked)
        self.refresh()

    # -- advice -------------------------------------------------------------------------

    def get_advice(self) -> None:
        """Get advice; reading the target runs on a worker thread."""
        if self.busy:
            return
        try:
            job = self._presenter.advice_job()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        if not self._worker.start(job):
            return
        self.message.emit(
            "Signing in to read describes and API limits…"
            if self._presenter.needs_sign_in
            else "Getting advice…"
        )
        self.refresh()

    def _advice_done(self, outcome: object) -> None:
        self._worker.finish()
        if isinstance(outcome, tuple):
            view = self._presenter.show(outcome)
            self.message.emit(f"{view.mode_text} advice: {self._presenter.summary}")
        self._take_next_workspace()

    def _advice_failed(self, error: object) -> None:
        self._worker.finish()
        self.message.emit(
            failure_text(error) if isinstance(error, BaseException) else "The advice failed."
        )
        self._take_next_workspace()

    def _take_next_workspace(self) -> None:
        """Show a workspace picked while advice ran (it refreshes), else just refresh."""
        picked, self._next_workspace = self._next_workspace, None
        if picked is None:
            self.refresh()
            return
        self.show_workspace(*picked)

    def wait(self) -> None:
        """Wait for running advice (tests)."""
        self._worker.finish()

    def shutdown(self) -> None:
        self._worker.shutdown()

    # -- exports (ADV-11) ---------------------------------------------------------------

    def pick_export_path(self, kind: str) -> str:
        """Where to save; tests replace this."""
        path, _chosen = QFileDialog.getSaveFileName(
            self, "Export advice", EXPORT_KINDS[kind], _FILTERS[kind]
        )
        return path

    def _export(self, kind: str) -> None:
        path = self.pick_export_path(kind)
        if not path:
            return
        try:
            self.message.emit(self._presenter.export(kind, Path(path)))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "The export failed.")

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.message.emit(RULES_NOTE)


__all__ = ["AdvisorPage"]
