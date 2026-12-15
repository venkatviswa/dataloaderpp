"""The Map page (INT-031), laid out as the approved mockup 06.

Top, the table and target (object, operation, upsert key) with Open, Import .sdl or Excel,
Auto-suggest and Save. Middle, the grid: one row per source column with its target field,
how the match was made, the confidence and a note. Right, the selected row's target field
facts, a picker to change it and the mapping's checks. Widgets show only what the
``MappingPresenter`` holds and pass clicks to it (GUI-01). Everything here reads the
workspace and the metadata cache, so nothing runs on a worker or touches the network.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.ui import components
from dataloaderpp.ui.mapping_view import NOT_MAPPED, OPERATIONS, REVIEW_NOTE, MappingPresenter
from dataloaderpp.ui.skins import SPACING

HEADERS: Final = ("Source column", "Target field", "Match", "Confidence", "Note")
_READINESS_WORDS: Final = {
    Readiness.PASS_LOCAL: "✓ The mapping passes its checks.",
    Readiness.WARNING: "⚠ The mapping has warnings.",
    Readiness.UNKNOWN: "? Some checks need the object's metadata.",
    Readiness.BLOCKED: "✗ The mapping can't be used yet.",
}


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


class MappingPage(QWidget):
    """The mapping editor over a ``MappingPresenter``."""

    #: A short message for the status bar.
    message = Signal(str)
    #: A mapping version was saved: its ID (the Validate page lists it).
    saved = Signal(str)

    def __init__(self, presenter: MappingPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("mappingPage")
        self._presenter = presenter
        self._filling = False
        self._build()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(components.label("Map", "mapTitle", "title"))
        column.addWidget(self._build_header())
        self._banner = _label("", "mapBanner", "muted")
        column.addWidget(self._banner)
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "mapSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_grid())
        splitter.addWidget(self._build_details())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([820, 320])
        column.addWidget(splitter, 1)
        self._status = _label("", "mapStatus", "small")
        column.addWidget(self._status)

    def _build_header(self) -> QWidget:
        panel = components.card("mapHeader", "Table and target")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        top = QHBoxLayout()
        self._table = _combo("mapTable", "Table to map")
        self._table.setMinimumContentsLength(16)
        self._table.activated.connect(self._table_chosen)
        self._object = _searchable(_combo("mapObject", "Target object"), "Object")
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
        top.addWidget(self._table, 2)
        top.addWidget(components.label("→", "mapArrow", "muted"))
        top.addWidget(self._object, 2)
        top.addWidget(self._operation, 1)
        top.addWidget(components.label("on", "mapOn", "muted"))
        top.addWidget(self._external, 2)
        layout.addLayout(top)
        actions = QHBoxLayout()
        self._saved = _combo("mapSaved", "Open a saved mapping")
        self._saved.setPlaceholderText("Open saved mapping")
        self._saved.activated.connect(self._open_saved)
        self._import = components.button("Import .sdl or Excel", "mapImport", icon="upload")
        self._import.setToolTip(
            "Reads a Data Loader .sdl file or a mapping sheet; nothing is saved."
        )
        self._import.clicked.connect(self._import_clicked)
        self._suggest = components.button("Auto-suggest", "mapSuggest", icon="wand-sparkles")
        self._suggest.setToolTip("Proposes a field for each column not mapped yet.")
        self._suggest.clicked.connect(self._suggest_clicked)
        self._save = components.button("Save mapping v1", "mapSave", primary=True)
        self._save.clicked.connect(self._save_clicked)
        actions.addWidget(self._saved, 1)
        actions.addStretch(1)
        for widget in (self._import, self._suggest, self._save):
            actions.addWidget(widget)
        layout.addLayout(actions)
        return panel

    def _build_grid(self) -> QWidget:
        panel = components.card("mapGridCard", "Columns")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        self._chips = _label("", "mapChips", "muted")
        layout.addWidget(self._chips)
        self._grid = components.named(QTableWidget(0, len(HEADERS)), "mapGrid", "Mapping")
        self._grid.setHorizontalHeaderLabels(list(HEADERS))
        self._grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        components.style_table(self._grid)
        header = self._grid.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        self._grid.verticalHeader().setVisible(False)
        self._grid.itemSelectionChanged.connect(self._row_selected)
        components.attach_empty_state(
            self._grid, "No table chosen", "Pick a table above to list its columns."
        )
        layout.addWidget(self._grid, 1)
        layout.addWidget(_label(REVIEW_NOTE, "mapReviewNote", "small"))
        return panel

    def _build_details(self) -> QWidget:
        panel = components.card("mapDetails", "Target field")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        self._fact_title = components.label("Details", "mapFactTitle", "heading")
        layout.addWidget(self._fact_title)
        self._facts = _label("Pick a row to see its target field.", "mapFacts", "muted")
        layout.addWidget(self._facts)
        layout.addWidget(components.label("Map this column to", "mapTargetLabel"))
        self._target = _searchable(
            _combo("mapTarget", "Target field for the selected column"), "Field"
        )
        self._target.activated.connect(lambda _i: self._target_field_chosen())
        layout.addWidget(self._target)
        self._accept = components.button("Keep this suggestion", "mapAccept", flat=True)
        self._accept.clicked.connect(self._accept_clicked)
        layout.addWidget(self._accept, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(components.label("Checks", "mapChecksTitle", "heading"))
        self._checks = _label("", "mapChecks")
        layout.addWidget(self._checks)
        layout.addStretch(1)
        panel.setMinimumWidth(260)
        return panel

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> MappingPresenter:
        return self._presenter

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        self._presenter.set_workspace(workspace_id, client_id)
        self.refresh()

    def set_environment(self, environment_id: str | None, label: str) -> None:
        self._presenter.set_environment(environment_id, label)
        self.refresh()

    def choose_table(self, artifact_id: str) -> None:
        index = self._table.findData(artifact_id)
        if index >= 0:
            self._table.setCurrentIndex(index)
            self._table_chosen(index)

    def refresh(self) -> None:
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
            self._fill_combo(self._saved, p.saved(), None)
            self._fill_grid()
        finally:
            self._filling = False
        self._banner.setText(p.banner())
        self._chips.setText(p.chips() if p.rows else "")
        reason = p.can_save()
        self._save.setText(p.save_label())
        self._save.setEnabled(reason is None)
        self._save.setToolTip(reason or "Keeps this mapping as a new numbered version.")
        self._suggest.setEnabled(p.describe is not None and bool(p.rows))
        self._import.setEnabled(bool(p.object_name) and p.table_id is not None)
        self._show_checks()
        self._show_status()
        self._row_selected()

    # -- filling ------------------------------------------------------------------------

    @staticmethod
    def _fill_combo(box: QComboBox, items: list[tuple[str, str]], current: str | None) -> None:
        box.clear()
        for value, text in items:
            box.addItem(text, value)
        box.setCurrentIndex(box.findData(current) if current is not None else -1)

    def _fill_grid(self) -> None:
        rows = self._presenter.rows
        selected = self._selected_source()
        self._grid.setRowCount(len(rows))
        for index, row in enumerate(rows):
            cells = (row.source, row.target or NOT_MAPPED, row.match, row.confidence, row.note)
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 1 and row.target is None:
                    item.setData(Qt.ItemDataRole.ToolTipRole, "Not mapped: left out of the load")
                self._grid.setItem(index, col, item)
        for index, row in enumerate(rows):
            if row.source == selected:
                self._grid.selectRow(index)
        self._grid.resizeColumnsToContents()

    def _show_checks(self) -> None:
        readiness, lines = self._presenter.check_lines()
        if self._presenter.describe is None or not self._presenter.rows:
            self._checks.setText("")
            return
        text = "\n".join([_READINESS_WORDS[readiness], *lines[:12]])
        if len(lines) > 12:
            text += f"\n…and {len(lines) - 12} more"
        self._checks.setText(text)

    def _show_status(self) -> None:
        p = self._presenter
        parts = []
        if p.describe is not None:
            parts.append(f"{p.object_name} metadata from the cache")
        status = p.status()
        if status:
            parts.append(status)
        self._status.setText(" · ".join(parts))

    def _selected_source(self) -> str | None:
        items = self._grid.selectedItems()
        if not items:
            return None
        first = self._grid.item(items[0].row(), 0)
        return first.text() if first is not None else None

    def _row_selected(self) -> None:
        source = self._selected_source()
        p = self._presenter
        self._target.setEnabled(source is not None and p.describe is not None)
        row = next((r for r in p.rows if r.source == source), None)
        self._accept.setEnabled(
            row is not None and row.target is not None and row.score is not None
        )
        if source is None:
            self._fact_title.setText("Details")
            self._facts.setText("Pick a row to see its target field.")
            return
        heading, facts = p.field_facts(source)
        self._fact_title.setText(heading)
        self._facts.setText("\n".join(f"{label}: {value}" for label, value in facts))
        self._filling = True
        try:
            self._target.clear()
            self._target.addItems(list(p.target_choices()))
            self._target.setCurrentText(row.target if row and row.target else NOT_MAPPED)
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
        source = self._selected_source()
        if self._filling or source is None:
            return
        chosen = self._target.currentText().strip()
        if chosen != NOT_MAPPED and chosen not in self._presenter.target_choices():
            self.message.emit(f"{chosen} isn't a field this operation can fill.")
            return
        self._presenter.set_target(source, chosen)
        self.refresh()

    def _accept_clicked(self) -> None:
        source = self._selected_source()
        if source is not None:
            self._presenter.accept(source)
            self.refresh()

    def _suggest_clicked(self) -> None:
        self.message.emit(self._presenter.auto_suggest())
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
            "Mappings (*.sdl *.xlsx);;Data Loader mapping (*.sdl);;Excel (*.xlsx)",
        )
        return path

    def _import_clicked(self) -> None:
        path = self.pick_import_file()
        if not path:
            return
        try:
            self.message.emit(self._presenter.import_file(path))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "That file couldn't be read.")
        self.refresh()


__all__ = ["HEADERS", "MappingPage"]
