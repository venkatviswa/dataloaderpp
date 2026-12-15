"""The Jobs page (INT-042), laid out as the approved mockup 08.

Left, the workspace's jobs with their state in words and a symbol, a filter, and the note
that closing the app doesn't stop jobs already sent. Right, the selected job: its title,
state and API with Cancel job; its own target, org ID, plan hash and approval; five tiles
(rows in plan, committed, failed, not sent, unknown) and the line that adds them up; the
errors by code with what each usually means and the rows of the selected error, shown by
row number only until the user confirms Reveal; Create retry table and the note that a
retry is a new plan to review and approve. Widgets show only what the ``JobsPresenter``
holds (GUI-01). While a job is live, a timer reads the journal again; nothing here sends a
request to Salesforce.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QHideEvent, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.application.jobs import RevealedRows
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.ui import components
from dataloaderpp.ui.jobs_view import (
    CANCEL_CONFIRM,
    CLOSING_NOTE,
    RETRY_NOTE,
    REVEAL_CONFIRM,
    REVEAL_TEXT,
    VALUES_NOTE,
    JobDetail,
    JobRow,
    JobsPresenter,
)
from dataloaderpp.ui.skins import SPACING

#: How often the page reads the journal again while a job is live, in milliseconds.
REFRESH_MS: Final = 5000
_TILES: Final = (
    ("planned", "Rows in plan"),
    ("committed", "Committed"),
    ("failed", "Failed"),
    ("not_sent", "Not sent"),
    ("unknown", "Unknown"),
)
_FILTERS: Final = (
    ("all", "All"),
    ("live", "Live"),
    ("attention", "Needs a look"),
    ("done", "Done"),
)
_HIDDEN: Final = "Hidden"
_ERROR_WIDTH: Final = 300


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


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


def _fit(table: QTableWidget, *, stretch: int) -> None:
    """Stretch one column and fit the others to their text."""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    for column in range(table.columnCount()):
        mode = (
            QHeaderView.ResizeMode.Stretch
            if column == stretch
            else QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(column, mode)


def _keep(row: JobRow, choice: str) -> bool:
    if choice == "live":
        return row.live
    if choice == "attention":
        return row.tone in ("attention", "negative")
    if choice == "done":
        return not row.live and row.tone in ("positive", "neutral")
    return True


class JobsPage(QWidget):
    """The workspace's jobs and one job's outcome, over a ``JobsPresenter``."""

    message = Signal(str)
    #: How many jobs are live, for the header's Activity button.
    liveChanged = Signal(int)

    def __init__(self, presenter: JobsPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("jobsPage")
        self.presenter = presenter
        self._filling = False
        self.tiles: list[tuple[QLabel, QLabel]] = []
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._tick)
        self._build()
        self._show_list()
        self._show_detail()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "jobsSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_list())
        splitter.addWidget(self._build_detail())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 820])
        column.addWidget(splitter, 1)

    def _build_list(self) -> QWidget:
        panel = components.card("jobsListCard", "Jobs")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        top = QHBoxLayout()
        top.addWidget(components.label("Jobs", "jobsHeading", "heading"))
        top.addStretch(1)
        self._filter = components.named(QComboBox(), "jobsFilter", "Show jobs")
        for key, text in _FILTERS:
            self._filter.addItem(text, key)
        self._filter.activated.connect(lambda _i: self._show_list())
        top.addWidget(self._filter)
        layout.addLayout(top)
        self._list = _table("jobsList", "Jobs", ["Job", "Environment", "State", "Started"])
        _fit(self._list, stretch=0)
        self._list.currentCellChanged.connect(lambda *_: self._picked())
        self._empty = components.attach_empty_state(self._list, "No jobs yet", "")
        layout.addWidget(self._list, 1)
        self._closing = _label(CLOSING_NOTE, "jobsClosingNote", "small")
        layout.addWidget(self._closing)
        panel.setMinimumWidth(320)
        return panel

    def _build_detail(self) -> QWidget:
        panel = QWidget()
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_header())
        column.addLayout(self._build_tiles())
        self._accounting = _label("", "jobsAccounting", "muted")
        column.addWidget(self._accounting)
        column.addWidget(self._build_errors(), 1)
        return panel

    def _build_header(self) -> QWidget:
        card = components.card("jobHeader", "The selected job")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        top = QHBoxLayout()
        self._title = components.label("Pick a job", "jobTitle", "title")
        self._state = components.label("", "jobState", "heading")
        self._state.setWordWrap(True)
        top.addWidget(self._title, 1)
        self._cancel = components.button("Cancel job", "jobCancel", icon="x")
        self._cancel.setToolTip("Asks Salesforce to stop a running Bulk job.")
        self._cancel.clicked.connect(self._cancel_clicked)
        top.addWidget(self._cancel)
        layout.addLayout(top)
        layout.addWidget(self._state)
        self._api = _label("", "jobApi", "muted")
        layout.addWidget(self._api)
        facts = QGridLayout()
        facts.setHorizontalSpacing(SPACING["m"])
        facts.setVerticalSpacing(SPACING["xs"])
        self._target = _label("", "jobTarget")
        self._badge = components.label("", "jobTargetBadge", "small")
        self._org = _label("", "jobOrg", "muted")
        self._hash = _label("", "jobPlanHash", "muted")
        self._approved = _label("", "jobApproved", "muted")
        self._target.setWordWrap(False)
        target = QHBoxLayout()
        target.setSpacing(SPACING["s"])
        target.addWidget(self._target, 0, Qt.AlignmentFlag.AlignVCenter)
        target.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignVCenter)
        target.addStretch(1)
        for row, column, caption in (
            (0, 0, "Target"),
            (1, 0, "Org ID"),
            (1, 2, "Plan hash"),
        ):
            facts.addWidget(
                components.label(caption, f"jobCaption_{caption}", "small"),
                row,
                column,
                Qt.AlignmentFlag.AlignTop,
            )
        facts.addLayout(target, 0, 1, 1, 3)
        facts.addWidget(self._org, 1, 1)
        facts.addWidget(self._hash, 1, 3)
        facts.setColumnStretch(1, 1)
        facts.setColumnStretch(3, 1)
        layout.addLayout(facts)
        layout.addWidget(self._approved)
        return card

    def _build_tiles(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["m"])
        for name, words in _TILES:
            tile = components.card(f"jobTile_{name}", words)
            layout = QVBoxLayout(tile)
            layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
            count = components.label("-", f"jobTileCount_{name}", "title")
            caption = components.label(words, f"jobTileLabel_{name}", "muted")
            layout.addWidget(count)
            layout.addWidget(caption)
            self.tiles.append((count, caption))
            row.addWidget(tile, 1)
        return row

    def _build_errors(self) -> QWidget:
        card = components.card("jobErrorsCard", "Errors")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.addWidget(components.label("Errors", "jobErrorsHeading", "heading"))
        self._errors = _table(
            "jobErrors", "Errors by code", ["Error", "Rows", "What it usually means"]
        )
        self._errors.setWordWrap(True)
        self._errors.currentCellChanged.connect(lambda *_: self._show_meaning())
        self._errors.currentCellChanged.connect(lambda *_: self._show_rows())
        layout.addWidget(self._errors, 2)
        self._meaning = _label("", "jobErrorMeaning", "muted")
        layout.addWidget(self._meaning)
        self._errors_note = _label("", "jobErrorsNote", "muted")
        layout.addWidget(self._errors_note)
        self._rows = _table("jobRows", "Rows with the selected error", ["Row", "Values"])
        layout.addWidget(self._rows, 3)
        self._shown = components.label("", "jobRowsShown", "small")
        layout.addWidget(self._shown)
        self._values_note = _label(VALUES_NOTE, "jobValuesNote", "small")
        layout.addWidget(self._values_note)
        values = QHBoxLayout()
        self._reveal = components.button(REVEAL_TEXT, "jobReveal", flat=True)
        self._reveal.clicked.connect(self._reveal_clicked)
        values.addWidget(self._reveal)
        values.addStretch(1)
        layout.addLayout(values)
        bar = QHBoxLayout()
        self._retry = components.button(
            "Create retry table…", "jobRetry", primary=True, icon="redo-2"
        )
        self._retry.setToolTip(RETRY_NOTE)
        self._retry.clicked.connect(self._retry_clicked)
        bar.addWidget(self._retry)
        self._retry_note = _label(RETRY_NOTE, "jobRetryNote", "small")
        bar.addWidget(self._retry_note, 1)
        layout.addLayout(bar)
        self._retention = _label("", "jobRetention", "warning")
        layout.addWidget(self._retention)
        return card

    # -- presenter to widgets -----------------------------------------------------------

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        self.presenter.show_workspace(workspace_id, client_id)
        self._show_list()
        self._show_detail()

    def refresh(self) -> None:
        """Read the journal again; the selected job stays selected."""
        self.presenter.refresh()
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
                cells = (row.title, row.environment, row.state_text, row.created)
                for column, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setData(Qt.ItemDataRole.UserRole, row.job_id)
                    if column == 2:
                        item.setData(Qt.ItemDataRole.AccessibleTextRole, text[2:])
                    self._list.setItem(index, column, item)
                if row.job_id == selected:
                    current = index
            self._list.setCurrentCell(current, 0)
        finally:
            self._filling = False
        self._list.resizeColumnsToContents()
        self._empty.set_text(p.empty_text)
        if p.live_count and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.liveChanged.emit(p.live_count)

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
        self._retry.setEnabled(detail is not None and detail.can_retry)
        if detail is None:
            self._title.setText("Pick a job")
            for widget in (self._state, self._api, self._target, self._badge, self._org):
                widget.setText("")
            self._hash.setText("")
            self._approved.setText("")
            for count, _caption in self.tiles:
                count.setText("-")
            self._accounting.setText("")
            self._errors.setRowCount(0)
            self._errors_note.setText("")
            self._show_meaning()
            self._rows.setRowCount(0)
            self._shown.setText("")
            self._reveal.setEnabled(False)
            self._retention.setText("")
            return
        self._title.setText(detail.title)
        self._state.setText(detail.state_text)
        self._state.setProperty("tone", detail.tone)
        self._api.setText(detail.api_text)
        self._target.setText(detail.target)
        badge = f"⚠ {detail.target_badge}" if detail.production else detail.target_badge
        self._badge.setText(badge)
        self._badge.setProperty("role", "warning" if detail.production else "small")
        self._org.setText(detail.org_id)
        self._hash.setText(detail.plan_hash)
        self._approved.setText(detail.approved)
        counts = detail.counts
        values = (counts.planned, counts.committed, counts.failed, counts.not_sent, counts.unknown)
        for (count, _caption), value in zip(self.tiles, values, strict=True):
            count.setText(f"{value:,}" if not detail.live or value else "-")
        self._accounting.setText(detail.accounting)
        self._fill_errors(detail)
        self._retention.setText(detail.retention_note)
        self._retention.setVisible(bool(detail.retention_note))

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

    # -- actions ------------------------------------------------------------------------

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


__all__ = ["REFRESH_MS", "JobsPage"]
