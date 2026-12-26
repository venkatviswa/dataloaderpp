"""The Mask page (INT-144): step 4 of 7, laid out as boards 41 to 43.

The title row carries the page mark, Mask, the line that nothing is sent to Salesforce, and
Scan table as the page's one primary. Three segments follow. Fields (board 41) picks the
table and its Salesforce object, lists the fields that need a choice or have one, and opens
a side panel for the selected field: what the scan found as redacted shapes, the
classification and strategy, Save to policy and Undo; Run masking sits under the table.
Policy (board 42) shows the client's rules file, the starter policies (off until reviewed),
the policy's settings, the masking key, and the last run. Gate (board 43) checks the masked
table, lists the nine checks, approves it, and turns strict privacy on for the client or
for this workspace.

Widgets show only what the ``MaskPresenter`` holds (GUI-01). Scanning, masking and the
gate run on a worker thread, so a large table never freezes the window (GUI-04). No record
value is shown: the evidence is shapes in which every digit is 9.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.privacy_policy import (
    FreeTextDefault,
    PolicyClassification,
    PolicyMode,
    Strategy,
    UnknownFieldAction,
)
from dataloaderpp.ui import components
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.mask_view import (
    APPROVE_FREEZE,
    EVIDENCE_NOTE,
    FREE_TEXT_WORDS,
    MODE_WORDS,
    NOTHING_SENT,
    ROTATE_NOTE,
    STRICT_EXPLAINED,
    STRICT_REFUSES,
    UNKNOWN_WORDS,
    MaskPresenter,
    classification_choices,
    strategy_choices,
)
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, chip_colors
from dataloaderpp.ui.workers import Worker

WHAT_LINE: Final = "Find personal data and swap it for made-up values · " + NOTHING_SENT
SEGMENTS: Final = (("fields", "Fields"), ("policy", "Policy"), ("gate", "Gate"))
_FIELD_HEADERS: Final = ["Field", "Found", "Evidence", "Classification", "Strategy", "Status"]
_STARTER_HEADERS: Final = ["Starter", "Covers", "State"]
_CHECK_HEADERS: Final = ["Check", "State", "Detail"]
_PANEL_WIDTH: Final = 340
_TONES: Final = {"Blocks": "danger", "Covered": "success", "Passed": "success", "Review": "warning"}
_FILTER: Final = "Policy file (*.toml)"
_FIXTURE_FILTER: Final = "Fixture file (*.toml)"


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
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    components.style_table(table)
    table.verticalHeader().setVisible(False)
    header = table.horizontalHeader()
    header.setStretchLastSection(True)
    for column in range(len(headers) - 1):
        header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
    return table


def _item(text: str, tone: str | None = None, skin: Skin | None = None) -> QTableWidgetItem:
    """A read-only cell; a toned one (Blocks, Covered, Passed, Review) takes the tone's
    readable text color in the current skin."""
    item = QTableWidgetItem(text)
    item.setToolTip(text)
    if tone is not None and skin is not None:
        item.setData(Qt.ItemDataRole.UserRole, tone)
        item.setForeground(QColor(chip_colors(skin, tone)[0]))
    return item


def _fit_rows(table: QTableWidget, rows: int) -> None:
    """Show ``rows`` rows without an inner scroll bar (boards 42 and 43 list them all)."""
    height = table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
    height += sum(table.rowHeight(row) for row in range(min(rows, table.rowCount())))
    table.setMinimumHeight(height + 2)


def _card(name: str, title: str) -> tuple[QWidget, QVBoxLayout]:
    panel = components.card(name, title)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
    layout.setSpacing(SPACING["s"])
    layout.addWidget(components.label(title, f"{name}Title", "panel"))
    return panel, layout


def _scroll(widget: QWidget, name: str) -> QScrollArea:
    area = components.named(QScrollArea(), name)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidget(widget)
    return area


def _combo[E](name: str, accessible: str, choices: dict[E, str]) -> QComboBox:
    combo = components.named(QComboBox(), name, accessible)
    for value, words in choices.items():
        combo.addItem(words, str(value))
    return combo


def _value[E: StrEnum](combo: QComboBox, kind: type[E]) -> E | None:
    """The picked choice; Qt hands a string enum back as a plain string."""
    data = combo.currentData()
    try:
        return kind(data) if isinstance(data, str) else None
    except ValueError:
        return None


def _pick(combo: QComboBox, value: object) -> None:
    index = combo.findData(str(value) if isinstance(value, StrEnum) else value)
    if index >= 0:
        combo.setCurrentIndex(index)


class MaskPage(QWidget):
    """Review, mask, check and approve one table, over a ``MaskPresenter``."""

    message = Signal(str)
    #: The workspace's step progress changed (a masked table or an approval was made).
    changed = Signal()

    def __init__(self, presenter: MaskPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("maskPage")
        self._presenter = presenter
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self._filling = False
        self._selected: str | None = None
        self._worker = Worker("mask", self)
        self._after: Callable[[object], str] | None = None
        self._worker.done.connect(self._job_done)
        self._worker.failed.connect(self._job_failed)
        self._build()
        self.refresh()

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> MaskPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        return self._worker.busy

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        qt_theme.recolor(self, skin)
        self.refresh()

    def show_workspace(self, workspace_id: str | None, scope: str | None) -> None:
        if self.busy:
            return
        try:
            self._presenter.show_workspace(workspace_id, scope)
        except DataLoaderError as error:
            self.message.emit(str(error))
        self._selected = None
        self.refresh()

    def show_segment(self, key: str) -> None:
        self._segments[key].setChecked(True)

    def wait(self) -> None:
        """Wait for a running scan, run or check (tests)."""
        self._worker.finish()

    def shutdown(self) -> None:
        self._worker.shutdown()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_title())
        column.addWidget(self._build_segments())
        self._views = components.named(QStackedWidget(), "maskViews")
        self._views.addWidget(self._build_fields())
        self._views.addWidget(_scroll(self._build_policy(), "maskPolicyScroll"))
        self._views.addWidget(_scroll(self._build_gate(), "maskGateScroll"))
        column.addWidget(self._views, 1)
        self._segments["fields"].setChecked(True)

    def _build_title(self) -> QWidget:
        holder = components.named(QWidget(), "maskTitleRow")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        mark = components.named(QLabel(), "maskPageMark", "Mask")
        mark.setProperty("pageMark", True)
        components.set_icon(mark, "shield")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label("Mask", "maskTitle", "pageTitle"))
        names.addWidget(_label(WHAT_LINE, "maskWhat", "muted"))
        row.addLayout(names, 1)
        self._scan = components.button("Scan table", "maskScan", primary=True, icon="search")
        self._scan.clicked.connect(self.scan)
        components.add_shortcut(self._scan, "Ctrl+Return", "Ctrl+Enter")
        row.addWidget(self._scan, 0, Qt.AlignmentFlag.AlignVCenter)
        return holder

    def _build_segments(self) -> QWidget:
        holder = components.named(QWidget(), "maskSegments")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        group = QButtonGroup(self)
        self._segments: dict[str, QPushButton] = {}
        for index, (key, words) in enumerate(SEGMENTS):
            button = components.button(words, f"maskSegment_{key}")
            button.setCheckable(True)
            button.setProperty("segment", True)
            button.toggled.connect(
                lambda on, at=index: self._views.setCurrentIndex(at) if on else None
            )
            group.addButton(button)
            row.addWidget(button)
            self._segments[key] = button
        row.addStretch(1)
        return holder

    def _build_fields(self) -> QWidget:
        """Board 41: the table, its object, the fields and the side panel."""
        holder = components.named(QWidget(), "maskFieldsView")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["s"])
        picks = QHBoxLayout()
        picks.setSpacing(SPACING["s"])
        picks.addWidget(components.label("Table", "maskTableCaption", "muted"))
        self._tables = components.named(QComboBox(), "maskTable", "Table to mask")
        self._tables.currentIndexChanged.connect(self._table_picked)
        picks.addWidget(self._tables, 1)
        picks.addWidget(components.label("Salesforce object", "maskObjectCaption", "muted"))
        self._object = components.named(QComboBox(), "maskObject", "Salesforce object")
        self._object.setEditable(True)
        self._object.activated.connect(self._object_picked)
        line = self._object.lineEdit()
        if line is not None:
            line.editingFinished.connect(self._object_picked)
        picks.addWidget(self._object, 1)
        self._only_blocking = components.named(
            QCheckBox("Only fields that block"), "maskOnlyBlocking"
        )
        self._only_blocking.toggled.connect(lambda _on: self._fill_rows())
        picks.addWidget(self._only_blocking)
        column.addLayout(picks)
        self._header = _label("", "maskHeader", "heading")
        column.addWidget(self._header)
        self._coverage = _label("", "maskCoverage", "muted")
        column.addWidget(self._coverage)
        self._warning = _label("", "maskWarning", "warning")
        column.addWidget(self._warning)
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "maskSplitter")
        splitter.setChildrenCollapsible(False)
        left = QWidget()
        left_column = QVBoxLayout(left)
        left_column.setContentsMargins(0, 0, 0, 0)
        left_column.setSpacing(SPACING["xs"])
        self._rows = _table("maskRows", "Fields to mask", _FIELD_HEADERS)
        self._rows.itemSelectionChanged.connect(self._row_picked)
        left_column.addWidget(self._rows, 1)
        self._kept = _label("", "maskKept", "muted")
        left_column.addWidget(self._kept)
        run_row = QHBoxLayout()
        self._add_fixtures = components.button(
            "Add fixture file…", "maskAddFixtures", flat=True, icon="file-text"
        )
        self._add_fixtures.clicked.connect(self._fixtures_clicked)
        run_row.addWidget(self._add_fixtures)
        self._fixture_sets = _label("", "maskFixtureSets", "small")
        run_row.addWidget(self._fixture_sets, 1)
        self._run = components.button("Run masking", "maskRun", primary=True, icon="shield")
        self._run.clicked.connect(self.run)
        run_row.addWidget(self._run)
        left_column.addLayout(run_row)
        self._run_reason = _label("", "maskRunReason", "small")
        left_column.addWidget(self._run_reason)
        splitter.addWidget(left)
        splitter.addWidget(self._build_side())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        column.addWidget(splitter, 1)
        return holder

    def _build_side(self) -> QWidget:
        panel, layout = _card("maskSide", "Field")
        panel.setMinimumWidth(_PANEL_WIDTH)
        self._side_field = _label("Pick a field.", "maskSideField", "heading")
        layout.addWidget(self._side_field)
        facts = QFormLayout()
        facts.setSpacing(SPACING["xs"])
        self._found_as = _label("", "maskFoundAs")
        self._matched = _label("", "maskMatched", "small")
        self._salesforce = _label("", "maskSalesforce", "small")
        facts.addRow("Found as", self._found_as)
        facts.addRow("Scan", self._matched)
        facts.addRow("Salesforce", self._salesforce)
        layout.addLayout(facts)
        self._evidence = _label("", "maskEvidence")
        self._evidence.setProperty("mono", True)
        layout.addWidget(self._evidence)
        layout.addWidget(_label(EVIDENCE_NOTE, "maskEvidenceNote", "small"))
        self._classification = components.named(QComboBox(), "maskClassification", "Classification")
        for value, words in classification_choices():
            self._classification.addItem(words, str(value))
        self._classification.currentIndexChanged.connect(self._classification_picked)
        layout.addWidget(components.label("Classification", "maskClassificationCaption", "muted"))
        layout.addWidget(self._classification)
        self._strategy = components.named(QComboBox(), "maskStrategy", "Strategy")
        layout.addWidget(components.label("Strategy", "maskStrategyCaption", "muted"))
        layout.addWidget(self._strategy)
        self._fixture_line = _label("", "maskFixtureLine", "small")
        layout.addWidget(self._fixture_line)
        self._source = _label("", "maskRuleSource", "small")
        layout.addWidget(self._source)
        self._findings = _label("", "maskFindings", "warning")
        layout.addWidget(self._findings)
        buttons = QHBoxLayout()
        self._save = components.button("Save to policy", "maskSave", primary=True)
        self._save.clicked.connect(self.save_rule)
        self._undo = components.button("Undo", "maskUndo", flat=True)
        self._undo.clicked.connect(self.undo_rule)
        buttons.addWidget(self._save)
        buttons.addWidget(self._undo)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addStretch(1)
        return panel

    def _build_policy(self) -> QWidget:
        """Board 42: the client's rules file, starters, settings, key and last run."""
        holder = components.named(QWidget(), "maskPolicyView")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        self._policy_line = _label("", "maskPolicyLine", "heading")
        column.addWidget(self._policy_line)
        files = QHBoxLayout()
        self._export = components.button("Export policy file…", "maskExport", icon="download")
        self._export.clicked.connect(self._export_clicked)
        self._import = components.button("Import policy file…", "maskImport", icon="upload")
        self._import.clicked.connect(self._import_clicked)
        files.addWidget(self._export)
        files.addWidget(self._import)
        files.addStretch(1)
        column.addLayout(files)

        panel, layout = _card("maskStarters", "Starter policies")
        layout.addWidget(
            _label(
                "Each starter is a draft: review every rule, then set the mode to Strict "
                "sandbox before it can approve a table.",
                "maskStartersNote",
                "small",
            )
        )
        self._starters = _table("maskStarterRows", "Starter policies", _STARTER_HEADERS)
        self._starters.itemSelectionChanged.connect(self._refresh_buttons)
        layout.addWidget(self._starters)
        self._use_starter = components.button("Start from this starter", "maskUseStarter")
        self._use_starter.clicked.connect(self._starter_clicked)
        layout.addWidget(self._use_starter, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(panel)

        panel, layout = _card("maskSettings", "Settings")
        form = QFormLayout()
        self._mode = _combo("maskMode", "Mode", MODE_WORDS)
        self._unknown = _combo("maskUnknown", "Unknown fields", UNKNOWN_WORDS)
        self._free_text = _combo("maskFreeText", "Free text", FREE_TEXT_WORDS)
        form.addRow("Mode", self._mode)
        form.addRow("A field the policy doesn't name", self._unknown)
        form.addRow("Free text without a rule", self._free_text)
        for combo in (self._mode, self._unknown, self._free_text):
            combo.currentIndexChanged.connect(self._settings_picked)
        layout.addLayout(form)
        column.addWidget(panel)

        panel, layout = _card("maskKey", "Masking key")
        self._key_line = _label("", "maskKeyLine")
        layout.addWidget(self._key_line)
        keys = QHBoxLayout()
        self._create_key = components.button("Make the key", "maskCreateKey", icon="key-round")
        self._create_key.clicked.connect(self._create_key_clicked)
        self._rotate = components.button("Rotate key…", "maskRotate", flat=True)
        self._rotate.clicked.connect(self._ask_rotate)
        keys.addWidget(self._create_key)
        keys.addWidget(self._rotate)
        keys.addStretch(1)
        layout.addLayout(keys)
        self._rotate_box = components.named(QWidget(), "maskRotateBox")
        confirm = QVBoxLayout(self._rotate_box)
        confirm.setContentsMargins(0, 0, 0, 0)
        confirm.addWidget(_label(ROTATE_NOTE, "maskRotateNote", "warning"))
        confirm_row = QHBoxLayout()
        self._rotate_now = components.button("Rotate the key", "maskRotateNow")
        self._rotate_now.setProperty("danger", True)
        self._rotate_now.clicked.connect(self._rotate_clicked)
        cancel = components.button("Cancel", "maskRotateCancel", flat=True)
        cancel.clicked.connect(lambda: self._rotate_box.setVisible(False))
        confirm_row.addWidget(self._rotate_now)
        confirm_row.addWidget(cancel)
        confirm_row.addStretch(1)
        confirm.addLayout(confirm_row)
        self._rotate_box.setVisible(False)
        layout.addWidget(self._rotate_box)
        column.addWidget(panel)

        panel, layout = _card("maskLastRun", "Last run")
        self._last_run = _label("No run yet.", "maskLastRunLines")
        layout.addWidget(self._last_run)
        column.addWidget(panel)
        column.addStretch(1)
        return holder

    def _build_gate(self) -> QWidget:
        """Board 43: the gate's checks, approval and strict privacy."""
        holder = components.named(QWidget(), "maskGateView")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        panel, layout = _card("maskGate", "Privacy gate")
        self._banner = _label("", "maskGateBanner", "heading")
        layout.addWidget(self._banner)
        self._verify = components.button(
            "Check with the privacy gate", "maskVerify", primary=True, icon="shield-check"
        )
        self._verify.clicked.connect(self.verify)
        layout.addWidget(self._verify, 0, Qt.AlignmentFlag.AlignLeft)
        self._checks = _table("maskChecks", "Gate checks", _CHECK_HEADERS)
        layout.addWidget(self._checks)
        column.addWidget(panel)

        panel, layout = _card("maskApprove", "Approve")
        layout.addWidget(_label(APPROVE_FREEZE, "maskApproveNote", "small"))
        self._reviewer = components.named(QLineEdit(), "maskReviewer", "Reviewer")
        self._reviewer.setPlaceholderText("Your name")
        self._reviewer.setMaxLength(80)
        self._reviewer.textChanged.connect(lambda _t: self._refresh_buttons())
        layout.addWidget(self._reviewer)
        self._reviewed = components.named(
            QCheckBox("I reviewed every field marked Review"), "maskReviewed"
        )
        self._reviewed.toggled.connect(lambda _on: self._refresh_buttons())
        layout.addWidget(self._reviewed)
        self._approve = components.button("Approve masked table", "maskApproveButton")
        self._approve.clicked.connect(self.approve)
        layout.addWidget(self._approve, 0, Qt.AlignmentFlag.AlignLeft)
        self._approve_reason = _label("", "maskApproveReason", "small")
        layout.addWidget(self._approve_reason)
        column.addWidget(panel)

        panel, layout = _card("maskStrict", "Strict privacy")
        layout.addWidget(_label(STRICT_EXPLAINED, "maskStrictNote", "small"))
        self._strict_client = components.named(
            QCheckBox("On for every workspace of this client"), "maskStrictClient"
        )
        self._strict_workspace = components.named(
            QCheckBox("On for this workspace only"), "maskStrictWorkspace"
        )
        self._strict_client.toggled.connect(self._strict_client_toggled)
        self._strict_workspace.toggled.connect(self._strict_workspace_toggled)
        layout.addWidget(self._strict_client)
        layout.addWidget(self._strict_workspace)
        self._strict_line = _label("", "maskStrictLine")
        layout.addWidget(self._strict_line)
        layout.addWidget(components.label("While it is on", "maskRefusesCaption", "muted"))
        for index, line in enumerate(STRICT_REFUSES):
            layout.addWidget(_label(line, f"maskRefuses_{index}", "small"))
        column.addWidget(panel)
        column.addStretch(1)
        return holder

    # -- filling ------------------------------------------------------------------------

    def refresh(self) -> None:
        self._filling = True
        try:
            self._fill_picks()
            self._fill_rows()
            self._fill_side()
            self._fill_policy()
            self._fill_gate()
        finally:
            self._filling = False
        self._refresh_buttons()

    def _fill_picks(self) -> None:
        p = self._presenter
        self._tables.clear()
        for option in p.tables():
            self._tables.addItem(option.label, option.artifact_id)
        if p.source_id is not None:
            _pick(self._tables, p.source_id)
        self._object.clear()
        self._object.addItems(list(p.objects()))
        self._object.setCurrentText(p.object_name)
        self._header.setText(p.header())
        self._coverage.setText(p.coverage_line())
        warning = p.warning()
        self._warning.setText(warning)
        self._warning.setVisible(bool(warning))

    def _fill_rows(self) -> None:
        rows = self._presenter.rows(only_blocking=self._only_blocking.isChecked())
        blocker = self._rows.blockSignals(True)
        self._rows.setRowCount(len(rows))
        selected_row = -1
        for index, row in enumerate(rows):
            field = row.field + (" · changed by you" if row.changed else "")
            cells = (field, row.found, row.evidence, row.classification, row.strategy)
            for column, text in enumerate(cells):
                item = _item(text)
                item.setData(Qt.ItemDataRole.UserRole + 1, row.field)
                self._rows.setItem(index, column, item)
            self._rows.setItem(index, 5, _item(row.status, _TONES[row.status], self._skin))
            if row.field == self._selected:
                selected_row = index
        if selected_row >= 0:
            self._rows.selectRow(selected_row)
        self._rows.blockSignals(blocker)
        kept = self._presenter.kept_line()
        self._kept.setText(kept)
        self._kept.setVisible(bool(kept))

    def _fill_side(self) -> None:
        detail = None if self._selected is None else self._presenter.detail(self._selected)
        shown = detail is not None
        for widget in (self._classification, self._strategy, self._save, self._undo):
            widget.setEnabled(shown)
        if detail is None:
            self._side_field.setText("Pick a field.")
            for label in (
                self._found_as,
                self._matched,
                self._salesforce,
                self._evidence,
                self._fixture_line,
                self._source,
                self._findings,
            ):
                label.setText("")
            self._findings.setVisible(False)
            return
        self._side_field.setText(detail.field)
        self._found_as.setText(detail.found_as)
        self._matched.setText(detail.matched or "No detector matched.")
        self._salesforce.setText(detail.salesforce)
        self._evidence.setText("\n".join(detail.evidence) or "No shapes kept.")
        _pick(self._classification, detail.classification)
        self._fill_strategies(detail.classification, detail.strategy)
        self._fixture_line.setText(self._presenter.fixture_line(detail.field))
        self._source.setText(detail.source)
        self._findings.setText("\n".join(detail.findings))
        self._findings.setVisible(bool(detail.findings))
        self._undo.setEnabled(detail.changed)

    def _fill_strategies(
        self, classification: PolicyClassification | None, strategy: Strategy | None
    ) -> None:
        blocker = self._strategy.blockSignals(True)
        self._strategy.clear()
        for value, words in strategy_choices(classification):
            self._strategy.addItem(words, str(value))
        if strategy is not None:
            _pick(self._strategy, strategy)
        self._strategy.blockSignals(blocker)

    def _fill_policy(self) -> None:
        p = self._presenter
        self._policy_line.setText(p.policy_line())
        starters = p.starters()
        self._starters.setRowCount(len(starters))
        for index, row in enumerate(starters):
            title = _item(row.title)
            title.setData(Qt.ItemDataRole.UserRole + 1, row.name)
            self._starters.setItem(index, 0, title)
            self._starters.setItem(index, 1, _item(row.covers))
            self._starters.setItem(index, 2, _item(row.state))
        _fit_rows(self._starters, len(starters))
        settings = p.settings()
        if settings is not None:
            mode, unknown, free_text = settings
            _pick(self._mode, mode)
            _pick(self._unknown, unknown)
            _pick(self._free_text, free_text)
        self._key_line.setText(p.key_line())
        self._last_run.setText("\n".join(p.run_lines()) or "No run yet.")
        self._fixture_sets.setText(
            "Fixture sets: " + ", ".join(p.fixture_sets()) if p.fixture_sets() else ""
        )

    def _fill_gate(self) -> None:
        view = self._presenter.gate_view()
        self._banner.setText(view.banner)
        self._checks.setRowCount(len(view.checks))
        for index, check in enumerate(view.checks):
            self._checks.setItem(index, 0, _item(check.check))
            self._checks.setItem(index, 1, _item(check.state, _TONES.get(check.state), self._skin))
            self._checks.setItem(index, 2, _item(" ".join(check.lines)))
        _fit_rows(self._checks, len(view.checks))
        # The note above the button already says what approving does.
        self._approve_reason.setText("" if view.can_approve else view.reason)
        self._approve_reason.setVisible(not view.can_approve)
        self._approve.setProperty("gateCanApprove", view.can_approve)
        client, workspace = (False, False)
        if self._presenter.workspace_id is not None:
            client, workspace = self._presenter.strict()
        for box, on in ((self._strict_client, client), (self._strict_workspace, workspace)):
            blocker = box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(blocker)
        self._strict_workspace.setEnabled(not client)
        self._strict_line.setText(
            self._presenter.strict_line() if self._presenter.workspace_id else ""
        )

    def _refresh_buttons(self) -> None:
        p = self._presenter
        busy = self.busy
        has_policy = p.policy() is not None
        has_workspace = p.workspace_id is not None
        self._scan.setEnabled(not busy and p.source_id is not None)
        ok, reason = p.can_run()
        self._run.setEnabled(not busy and ok)
        self._run.setToolTip(reason)
        self._run_reason.setText(reason)
        self._verify.setEnabled(not busy and p.masked_id is not None and has_policy)
        can_approve = bool(self._approve.property("gateCanApprove"))
        self._approve.setEnabled(not busy and can_approve and bool(self._reviewer.text().strip()))
        self._use_starter.setEnabled(
            has_workspace and not has_policy and bool(self._starters.selectedItems())
        )
        for widget in (self._mode, self._unknown, self._free_text, self._export):
            widget.setEnabled(has_policy)
        self._import.setEnabled(has_workspace)
        self._create_key.setEnabled(has_policy and not p.has_key())
        self._rotate.setEnabled(has_policy and p.has_key())
        self._strict_client.setEnabled(has_workspace)
        self._add_fixtures.setEnabled(has_workspace)

    # -- field review -------------------------------------------------------------------

    def _table_picked(self, index: int) -> None:
        if self._filling or index < 0:
            return
        artifact_id = self._tables.itemData(index)
        if isinstance(artifact_id, str):
            self._presenter.set_source(artifact_id)
            self._selected = None
            self.refresh()

    def _object_picked(self) -> None:
        if self._filling:
            return
        name = self._object.currentText().strip()
        if name and name != self._presenter.object_name:
            self._presenter.set_object(name)
            self.refresh()

    def _row_picked(self) -> None:
        items = self._rows.selectedItems()
        field = items[0].data(Qt.ItemDataRole.UserRole + 1) if items else None
        self._selected = field if isinstance(field, str) else None
        self._filling = True
        try:
            self._fill_side()
        finally:
            self._filling = False

    def select_field(self, field: str) -> None:
        for row in range(self._rows.rowCount()):
            item = self._rows.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole + 1) == field:
                self._rows.selectRow(row)
                return

    def _classification_picked(self, _index: int) -> None:
        if self._filling:
            return
        value = _value(self._classification, PolicyClassification)
        if value is not None:
            self._fill_strategies(value, _value(self._strategy, Strategy))

    def save_rule(self) -> None:
        classification = _value(self._classification, PolicyClassification)
        strategy = _value(self._strategy, Strategy)
        if self._selected is None or classification is None:
            return
        if strategy is None:
            self.message.emit("Pick a strategy for this field.")
            return
        try:
            policy = self._presenter.set_rule(self._selected, classification, strategy)
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit(f"Saved to the policy, now version {policy.policy_version}.")
        self.refresh()

    def undo_rule(self) -> None:
        if self._selected is None:
            return
        try:
            self._presenter.undo(self._selected)
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit("Put back the rule this field had before.")
        self.refresh()

    def pick_fixture_path(self) -> str:
        """Where the fixture file is; tests replace this."""
        path, _chosen = QFileDialog.getOpenFileName(self, "Add fixture file", "", _FIXTURE_FILTER)
        return path

    def _fixtures_clicked(self) -> None:
        path = self.pick_fixture_path()
        if not path:
            return
        try:
            found = self._presenter.add_fixtures(Path(path))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "That fixture file couldn't be read.")
            return
        self.message.emit(f"Added {len(found.values):,} approved fixtures from {found.set_id}.")
        self.refresh()

    # -- background jobs ----------------------------------------------------------------

    def _start(self, job: Callable[[], object], note: str, after: Callable[[object], str]) -> None:
        if self.busy:
            return
        self._after = after
        if self._worker.start(job):
            self.message.emit(note)
            self._refresh_buttons()

    def _job_done(self, outcome: object) -> None:
        self._worker.finish()
        after, self._after = self._after, None
        if after is not None:
            self.message.emit(after(outcome))
        self.refresh()
        self.changed.emit()

    def _job_failed(self, error: object) -> None:
        self._worker.finish()
        self._after = None
        self.message.emit(
            failure_text(error) if isinstance(error, BaseException) else "That didn't finish."
        )
        self.refresh()

    def scan(self) -> None:
        self._start(
            self._presenter.scan,
            "Scanning every value of the table…",
            lambda _o: "Scan finished. " + self._presenter.coverage_line() + ".",
        )

    def run(self) -> None:
        def after(outcome: object) -> str:
            lines = self._presenter.run_lines()
            if outcome is None:
                return lines[-1] if lines else "No table was made."
            return "Masked into a new table. Check it with the privacy gate next."

        self._start(self._presenter.run, "Masking the table…", after)

    def verify(self) -> None:
        def after(_outcome: object) -> str:
            self.show_segment("gate")
            return self._presenter.gate_view().banner

        self._start(self._presenter.verify, "Checking the masked table…", after)

    def approve(self) -> None:
        try:
            self._presenter.approve(self._reviewer.text(), reviewed=self._reviewed.isChecked())
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit("Approved. This masked table can be loaded in strict mode.")
        self.refresh()
        self.changed.emit()

    # -- policy -------------------------------------------------------------------------

    def _starter_clicked(self) -> None:
        items = self._starters.selectedItems()
        if not items:
            return
        first = self._starters.item(items[0].row(), 0)
        name = None if first is None else first.data(Qt.ItemDataRole.UserRole + 1)
        if not isinstance(name, str):
            return
        try:
            policy = self._presenter.start_policy(name)
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit(f"Started {policy.policy_id} as a draft. Review each rule before use.")
        self.refresh()

    def _settings_picked(self, _index: int) -> None:
        if self._filling:
            return
        try:
            policy = self._presenter.set_settings(
                mode=_value(self._mode, PolicyMode),
                unknown_field_action=_value(self._unknown, UnknownFieldAction),
                free_text_default=_value(self._free_text, FreeTextDefault),
            )
        except DataLoaderError as error:
            self.message.emit(str(error))
            self.refresh()
            return
        self.message.emit(f"Policy settings saved, now version {policy.policy_version}.")
        self.refresh()

    def _create_key_clicked(self) -> None:
        try:
            self._presenter.create_key()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit("Made the masking key and kept it in the keychain.")
        self.refresh()

    def _ask_rotate(self) -> None:
        self._rotate_box.setVisible(True)

    def _rotate_clicked(self) -> None:
        self._rotate_box.setVisible(False)
        try:
            policy = self._presenter.rotate_key()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        self.message.emit(f"Rotated the key. The namespace is now {policy.identity_namespace}.")
        self.refresh()

    def pick_export_path(self) -> str:
        """Where to save the policy file; tests replace this."""
        path, _chosen = QFileDialog.getSaveFileName(
            self, "Export policy file", "masking-policy.toml", _FILTER
        )
        return path

    def pick_import_path(self) -> str:
        """Which policy file to take; tests replace this."""
        path, _chosen = QFileDialog.getOpenFileName(self, "Import policy file", "", _FILTER)
        return path

    def _export_clicked(self) -> None:
        path = self.pick_export_path()
        if not path:
            return
        try:
            Path(path).write_text(self._presenter.export_text(), encoding="utf-8")
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "The export failed.")
            return
        self.message.emit(f"Saved the policy file as {Path(path).name}.")

    def _import_clicked(self) -> None:
        path = self.pick_import_path()
        if not path:
            return
        try:
            policy = self._presenter.import_file(Path(path))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "That policy file couldn't be read.")
            return
        self.message.emit(f"Took the policy file, now version {policy.policy_version}.")
        self.refresh()

    # -- strict privacy -----------------------------------------------------------------

    def _strict_client_toggled(self, on: bool) -> None:
        if self._filling:
            return
        try:
            self._presenter.set_client_strict(on)
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()
        self.changed.emit()

    def _strict_workspace_toggled(self, on: bool) -> None:
        if self._filling:
            return
        try:
            self._presenter.set_workspace_strict(on)
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()
        self.changed.emit()


__all__ = ["MaskPage"]
