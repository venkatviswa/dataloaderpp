"""The Load Advisor page (INT-043), laid out as the approved mockup 09.

Left, describe the load: one row per object with its record count and operation, where
each count is typed or measured from a workspace table, the saved mappings as a shortcut,
the target picked in the tree (or none, for offline advice) and the schema snapshot
checkbox, then Get advice. Right, the advice: a heading with the mode, each line with its
state and the check or estimate it cites, what was not checked, and the exports. "Create
draft plan" stays off with its reason until plans are made from the window. Widgets show
only what the ``AdvisorPresenter`` holds (GUI-01); advice that reads the target runs on a
worker thread, so a sign-in never freezes the window (GUI-04). Nothing here writes to
Salesforce.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Operation
from dataloaderpp.ui import components
from dataloaderpp.ui.advisor_view import (
    DETERMINISM_NOTE,
    DRAFT_PLAN_REASON,
    EXPORT_KINDS,
    EXPORT_NOTE,
    READ_ONLY_NOTE,
    RULES_NOTE,
    SNAPSHOT_TEXT,
    AdviceView,
    AdvisorPresenter,
    operations,
)
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.skins import SPACING
from dataloaderpp.ui.workers import Worker

_MAX_RECORDS: Final = 2_000_000_000
_SCENARIO_HEADERS: Final = ["Object", "Records", "Operation", "Count"]
_ADVICE_HEADERS: Final = ["Section", "State", "Advice"]
_RECORDS_WIDTH: Final = 104
_OPERATION_WIDTH: Final = 112
_ROW_HEIGHT: Final = 40
_SCENARIO_WIDTH: Final = 460
_FILTERS: Final = {"markdown": "Markdown (*.md)", "json": "JSON (*.json)"}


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


def _count_item(counted: str, table: str | None) -> QTableWidgetItem:
    item = _item(counted)
    item.setToolTip(f"Measured from {table}" if table else "Typed by you")
    return item


class AdvisorPage(QWidget):
    """Load advice for a described scenario, over an ``AdvisorPresenter``."""

    message = Signal(str)

    def __init__(self, presenter: AdvisorPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("advisorPage")
        self._presenter = presenter
        self._filling = False
        self._worker = Worker("advisor", self)
        self._worker.done.connect(self._advice_done)
        self._worker.failed.connect(self._advice_failed)
        self._build()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(components.label("Load Advisor", "advTitle", "title"))
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "advSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_scenario())
        splitter.addWidget(self._build_advice())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([480, 560])
        column.addWidget(splitter, 1)

    def _build_scenario(self) -> QWidget:
        panel = components.card("advScenario", "Describe the load")
        panel.setMinimumWidth(_SCENARIO_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        layout.addWidget(components.label("Describe the load", "advScenarioTitle", "heading"))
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
        self._rows.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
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
        self._advise = components.button("Get advice", "advGo", primary=True, icon="lightbulb")
        self._advise.clicked.connect(self.get_advice)
        layout.addWidget(self._advise, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(_label(READ_ONLY_NOTE, "advReadOnly", "small"))
        return panel

    def _build_advice(self) -> QWidget:
        panel = components.card("advAdvice", "Advice")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        self._heading = _label("", "advHeading", "heading")
        layout.addWidget(self._heading)
        facts = QHBoxLayout()
        facts.setSpacing(SPACING["s"])
        self._mode = components.label("", "advMode", "small")
        self._mode.setProperty("badge", True)
        self._summary = _label("", "advSummary", "muted")
        facts.addWidget(self._mode)
        facts.addWidget(self._summary, 1)
        layout.addLayout(facts)
        self._lines = _table("advLines", "Advice lines", _ADVICE_HEADERS)
        self._lines.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._lines.setWordWrap(True)
        _fit(self._lines, stretch=2)
        self._lines.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._lines.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._lines.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        components.attach_empty_state(
            self._lines, "No advice yet", "Describe the load and choose Get advice."
        )
        layout.addWidget(self._lines, 1)
        box = components.card("advNotChecked", "Not checked")
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(SPACING["s"], SPACING["s"], SPACING["s"], SPACING["s"])
        box_layout.addWidget(components.label("Not checked", "advNotCheckedTitle", "muted"))
        self._not_checked = _label("", "advNotCheckedText", "small")
        box_layout.addWidget(self._not_checked)
        self._not_checked_box = box
        layout.addWidget(box)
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
        return panel

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> AdvisorPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        return self._worker.busy

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if self.busy:
            return
        self._presenter.set_workspace(workspace_id, client_id)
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
        self._lines.setRowCount(0)
        if view is not None:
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
        not_checked = view.not_checked if view else ()
        self._not_checked.setText("\n".join(f"? {row.text}" for row in not_checked))
        self._not_checked_box.setHidden(not not_checked)
        has_advice = view is not None
        for button in (self._export_md, self._export_json):
            button.setEnabled(has_advice and not self.busy)
            button.setToolTip(
                "Saves every line with what it cites; no record values."
                if has_advice
                else "Get advice first."
            )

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
        self.refresh()

    def _advice_failed(self, error: object) -> None:
        self._worker.finish()
        self.message.emit(
            failure_text(error) if isinstance(error, BaseException) else "The advice failed."
        )
        self.refresh()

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
