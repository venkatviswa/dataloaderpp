"""The Prepare page (INT-018), laid out as the approved mockup 03.

Left, the applied steps (on/off box, summary, warning) with Undo, Redo, Move up, Move down,
+ Add step, Replay all, Save recipe and Export recipe. Centre, the selected step's preview
on the sample, then the duplicate groups that need a survivor. Right, the step editor.
Widgets show only what the ``PreparePresenter`` holds and pass clicks to it (GUI-01);
changed and untouched cells carry ▲ and ⚠ in words, not color alone (GUI-05).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, override

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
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
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES
from dataloaderpp.ui import components
from dataloaderpp.ui.prepare_view import (
    ADD_GROUPS,
    STATUS_NOTE,
    FieldKind,
    FieldSpec,
    PreparePresenter,
)
from dataloaderpp.ui.skins import SPACING

type AnyIndex = QModelIndex | QPersistentModelIndex

_TESTS: Final = ("is_null", "not_null", "equals", "not_equals", "matches", "not_matches")


def _named[W: QWidget](widget: W, name: str, accessible: str | None = None) -> W:
    return components.named(widget, name, accessible)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    return components.label(text, name, role)


def _button(text: str, name: str, icon: str | None = None) -> QPushButton:
    return components.button(text, name, icon=icon, accessible=text.rstrip("…"))


def _panel(name: str, accessible: str) -> QFrame:
    return components.card(name, accessible)


def _card_layout(panel: QFrame) -> QVBoxLayout:
    column = QVBoxLayout(panel)
    column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
    column.setSpacing(SPACING["s"])
    return column


#: Prepare's side panels open at their drawn widths (mockup 03); with less room they shrink
#: to what their buttons need, never further, so the page fits 1,440 px beside the
#: Environment Manager and the context pane (INT-054).
STEPS_WIDTH: Final = 290
EDITOR_WIDTH: Final = 280
CENTRE_MIN_WIDTH: Final = 240


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


class StepDiffModel(QAbstractTableModel):
    """The step preview: row number, then each column before and after, as text."""

    def __init__(self) -> None:
        super().__init__()
        self._headers: tuple[str, ...] = ()
        self._rows: list[tuple[str, ...]] = []

    def set_rows(self, headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
        self.beginResetModel()
        self._headers = headers if rows or headers else ()
        self._rows = list(rows)
        self.endResetModel()

    @override
    def rowCount(self, parent: AnyIndex = QModelIndex()) -> int:  # noqa: B008 - Qt API
        return 0 if parent.isValid() else len(self._rows)

    @override
    def columnCount(self, parent: AnyIndex = QModelIndex()) -> int:  # noqa: B008 - Qt API
        return 0 if parent.isValid() else len(self._headers)

    @override
    def data(self, index: AnyIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.AccessibleTextRole,
        ):
            return None
        row, column = index.row(), index.column()
        if not (0 <= row < len(self._rows) and 0 <= column < len(self._headers)):
            return None
        return self._rows[row][column]

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._headers[section] if 0 <= section < len(self._headers) else None
        return str(section + 1) if 0 <= section < len(self._rows) else None


def _choose_import_path() -> Path | None:
    chosen, _ = QFileDialog.getOpenFileName(None, "Import recipe", "", "Recipe (*.json)")
    return Path(chosen) if chosen else None


def _read_recipe_file(path: Path) -> bytes | None:
    """At most one byte over the recipe limit, so the parser can refuse a larger file
    without reading it all; None when the file can't be read."""
    try:
        with path.open("rb") as file:
            return file.read(MAX_RECIPE_BYTES + 1)
    except OSError:
        return None


def _choose_export_path(name: str) -> Path | None:
    chosen, _ = QFileDialog.getSaveFileName(None, "Export recipe", name, "Recipe (*.json)")
    return Path(chosen) if chosen else None


class PreparePage(QWidget):
    """Build, preview and save a recipe on the open workspace's tables."""

    message = Signal(str)

    def __init__(self, presenter: PreparePresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("preparePage")
        self._presenter = presenter
        self._syncing = False
        self._field_widgets: dict[str, QWidget] = {}
        self._group_combos: dict[int, QComboBox] = {}
        self.choose_export_path: Callable[[str], Path | None] = _choose_export_path
        self.choose_import_path: Callable[[], Path | None] = _choose_import_path
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["l"], SPACING["m"], SPACING["l"], SPACING["s"])
        column.setSpacing(SPACING["s"])
        self._empty = _label("", "emptyNote", "muted")
        self._empty.setWordWrap(True)
        column.addWidget(self._empty)
        body = _named(QSplitter(Qt.Orientation.Horizontal), "prepareSplitter")
        body.addWidget(self._build_steps())
        body.addWidget(self._build_centre())
        body.addWidget(self._build_editor())
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setStretchFactor(2, 0)
        body.setChildrenCollapsible(False)
        body.setSizes([STEPS_WIDTH, 10_000, EDITOR_WIDTH])
        column.addWidget(body, 1)
        bottom = QHBoxLayout()
        self._message = _label("", "messageLabel")
        self._message.setWordWrap(True)
        bottom.addWidget(self._message, 1)
        note = _label(STATUS_NOTE, "statusNote", "muted")
        note.setWordWrap(True)
        bottom.addWidget(note)
        column.addLayout(bottom)
        self.refresh()
        self._rebuild_editor()

    # Building

    def _build_steps(self) -> QFrame:
        panel = _panel("stepsPanel", "Applied steps")
        column = _card_layout(panel)
        self._tables = _named(QComboBox(), "tableCombo", "Table")
        self._tables.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._tables.setMinimumContentsLength(16)
        self._tables.currentIndexChanged.connect(self._table_chosen)
        column.addWidget(self._tables)
        self._recipes = _named(QComboBox(), "recipeCombo", "Recipe")
        self._recipes.currentIndexChanged.connect(self._recipe_chosen)
        chooser = QHBoxLayout()
        chooser.addWidget(self._recipes, 1)
        self._import = _button("Import…", "importButton", "download")
        self._import.setAccessibleName("Import recipe")
        self._import.setToolTip("Import a recipe file someone shared with you")
        self._import.clicked.connect(self._import_clicked)
        chooser.addWidget(self._import)
        column.addLayout(chooser)
        self._name = _named(QLineEdit(), "recipeNameEdit", "Recipe name")
        self._name.setPlaceholderText("Recipe name")
        self._name.textChanged.connect(self._name_changed)
        column.addWidget(self._name)
        self._title = _label("", "stepsTitle", "heading")
        self._title.setWordWrap(True)
        column.addWidget(self._title)
        head = QHBoxLayout()
        self._undo = _button("Undo", "undoButton", "undo-2")
        self._undo.clicked.connect(lambda: self._act(self._presenter.undo, editor=True))
        self._redo = _button("Redo", "redoButton", "redo-2")
        self._redo.clicked.connect(lambda: self._act(self._presenter.redo, editor=True))
        head.addWidget(self._undo)
        head.addWidget(self._redo)
        head.addStretch(1)
        column.addLayout(head)
        self._steps = _named(QListWidget(), "stepsList", "Applied steps")
        self._steps.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._steps.currentRowChanged.connect(self._step_chosen)
        self._steps.itemChanged.connect(self._step_toggled)
        self._steps.setMouseTracking(True)
        column.addWidget(self._steps, 1)
        self._no_steps = _label("", "emptyStepsNote", "muted")
        self._no_steps.setWordWrap(True)
        column.addWidget(self._no_steps)
        moves = QHBoxLayout()
        self._up = _button("Move up", "moveUpButton")
        self._up.clicked.connect(lambda: self._move(-1))
        self._down = _button("Move down", "moveDownButton")
        self._down.clicked.connect(lambda: self._move(1))
        moves.addWidget(self._up)
        moves.addWidget(self._down)
        column.addLayout(moves)
        actions = QHBoxLayout()
        add = _named(QToolButton(), "addStepButton", "Add step")
        add.setText("+ Add step ▾")
        add.setProperty("arrowInText", True)
        add.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(add)
        for group, entries in ADD_GROUPS.items():
            sub = menu.addMenu(group)
            for text, op in entries:
                action = sub.addAction(text)
                action.triggered.connect(lambda _checked=False, o=op: self.add_step(o))
        add.setMenu(menu)
        actions.addWidget(add)
        self._replay = _button("Replay all", "replayButton", "play")
        self._replay.clicked.connect(lambda: self._act(self._presenter.replay, show=True))
        actions.addWidget(self._replay)
        column.addLayout(actions)
        footer = QHBoxLayout()
        self._save = _button("Save recipe", "saveButton")
        self._save.setProperty("primary", True)
        self._save.clicked.connect(lambda: self._act(self._presenter.save, show=True))
        self._export = _button("Export recipe…", "exportButton")
        self._export.clicked.connect(self._export_clicked)
        footer.addWidget(self._save)
        footer.addWidget(self._export)
        column.addLayout(footer)
        return panel

    def _build_centre(self) -> QWidget:
        centre = _named(QWidget(), "prepareCentre")
        centre.setMinimumWidth(CENTRE_MIN_WIDTH)
        column = QVBoxLayout(centre)
        column.setContentsMargins(SPACING["xs"], 0, SPACING["xs"], 0)
        column.setSpacing(SPACING["s"])
        head = QHBoxLayout()
        self._preview_title = _label("", "previewTitle", "heading")
        head.addWidget(self._preview_title, 1)
        self._changed_only = _named(QCheckBox("Changed only"), "changedOnlyCheck", "Changed only")
        self._changed_only.toggled.connect(self._changed_only_toggled)
        head.addWidget(self._changed_only)
        column.addLayout(head)
        counts = QHBoxLayout()
        counts.setSpacing(SPACING["m"])
        self._changed = _label("", "changedLabel")
        self._errors = _label("", "errorsLabel")
        self._alone = _label("", "aloneLabel")
        self._removed = _label("", "removedLabel")
        for widget in (self._changed, self._errors, self._alone, self._removed):
            counts.addWidget(widget)
        counts.addStretch(1)
        column.addLayout(counts)
        self._changed_only_text = _label("", "changedOnlyLabel", "muted")
        self._changed_only_text.setWordWrap(True)
        column.addWidget(self._changed_only_text)
        self._sample = _label("", "sampleLabel", "muted")
        column.addWidget(self._sample)
        self._preview_error = _label("", "previewError", "warning")
        self._preview_error.setWordWrap(True)
        column.addWidget(self._preview_error)
        self._model = StepDiffModel()
        self._preview = _named(QTableView(), "previewTable", "Step preview")
        self._preview.setModel(self._model)
        self._preview.setTabKeyNavigation(False)
        self._preview.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._preview.horizontalHeader().setStretchLastSection(True)
        components.style_table(self._preview)
        self._preview_empty = components.attach_empty_state(
            self._preview, "No preview yet", "Add a step or pick one to see what it changes."
        )
        column.addWidget(self._preview, 3)
        self._groups_panel = _panel("groupsPanel", "Duplicate groups")
        groups = _card_layout(self._groups_panel)
        self._groups_title = _label("", "groupsTitle", "heading")
        groups.addWidget(self._groups_title)
        self._groups_form = QFormLayout()
        groups.addLayout(self._groups_form)
        self._groups_note = _label("", "groupsNote", "muted")
        self._groups_note.setWordWrap(True)
        groups.addWidget(self._groups_note)
        column.addWidget(self._groups_panel, 1)
        return centre

    def _build_editor(self) -> QFrame:
        panel = _panel("editorPanel", "Step editor")
        column = _card_layout(panel)
        self._editor_title = _label("", "editorTitle", "heading")
        self._editor_title.setWordWrap(True)
        column.addWidget(self._editor_title)
        scroll = _named(QScrollArea(), "editorScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._form_host = _named(QWidget(), "editorForm")
        self._form = QFormLayout(self._form_host)
        scroll.setWidget(self._form_host)
        column.addWidget(scroll, 1)
        self._editor_error = _label("", "editorError", "warning")
        self._editor_error.setWordWrap(True)
        column.addWidget(self._editor_error)
        buttons = QHBoxLayout()
        self._apply = _button("Apply", "applyButton")
        self._apply.setProperty("primary", True)
        self._apply.clicked.connect(self._apply_clicked)
        self._cancel = _button("Cancel", "cancelButton")
        self._cancel.clicked.connect(lambda: self._act(self._presenter.cancel, editor=True))
        self._delete = _button("Delete step", "deleteButton")
        self._delete.clicked.connect(lambda: self._act(self._presenter.delete_step, editor=True))
        for button in (self._apply, self._cancel, self._delete):
            buttons.addWidget(button)
        column.addLayout(buttons)
        return panel

    # The step editor's fields

    def _field(self, spec: FieldSpec) -> QWidget:
        name = f"field_{spec.name}"
        if spec.kind is FieldKind.CHECK:
            box = _named(QCheckBox(spec.label), name, spec.label)
            box.setChecked(bool(spec.value))
            return box
        if spec.kind is FieldKind.CHOICE:
            combo = _named(QComboBox(), name, spec.label)
            for value, text in zip(spec.choices, spec.choice_labels, strict=True):
                combo.addItem(text, value)
            combo.setCurrentIndex(max(combo.findData(spec.value), 0))
            return combo
        if spec.kind is FieldKind.COLUMN:
            combo = _named(QComboBox(), name, spec.label)
            combo.setEditable(True)
            combo.addItems(["", *self._presenter.columns()])
            combo.setCurrentText(str(spec.value or ""))
            return combo
        if spec.kind in {FieldKind.MAP, FieldKind.CONDITIONS}:
            return self._table_field(spec)
        edit = _named(QLineEdit(), name, spec.label)
        if spec.kind in {FieldKind.COLUMNS, FieldKind.LIST}:
            edit.setText(", ".join(str(v) for v in spec.value or []))
            edit.setPlaceholderText("Separate names with commas")
        elif spec.kind is FieldKind.NUMBER:
            edit.setText("" if spec.value is None else str(spec.value))
        else:
            edit.setText("" if spec.value is None else str(spec.value))
        return edit

    def _table_field(self, spec: FieldSpec) -> QWidget:
        host = _named(QWidget(), f"host_{spec.name}")
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        mapping = spec.kind is FieldKind.MAP
        headers = ["From", "To"] if mapping else ["Column", "Test", "Value"]
        table = _named(QTableWidget(0, len(headers)), f"field_{spec.name}", spec.label)
        table.setHorizontalHeaderLabels(headers)
        table.setTabKeyNavigation(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.setMinimumHeight(120)
        for row in spec.value or []:
            self._add_table_row(table, [str(cell) for cell in row])
        column.addWidget(table)
        text = "+ Add mapping" if mapping else "+ Add condition"
        add = _button(text, "addMappingButton" if mapping else "addConditionButton")
        add.setAccessibleName(text.removeprefix("+ ").capitalize())
        blank = ["", ""] if mapping else ["", "equals", ""]
        add.clicked.connect(lambda: self._add_table_row(table, blank))
        column.addWidget(add)
        return host

    @staticmethod
    def _add_table_row(table: QTableWidget, cells: list[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for index, text in enumerate(cells):
            table.setItem(row, index, QTableWidgetItem(text))

    def _read(self, spec: FieldSpec) -> Any:
        widget = self._field_widgets[spec.name]
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        if isinstance(widget, QComboBox):
            if spec.kind is FieldKind.CHOICE:
                return widget.currentData()
            return widget.currentText().strip()
        if isinstance(widget, QTableWidget):
            return [
                tuple(
                    "" if (item := widget.item(r, c)) is None else item.text()
                    for c in range(widget.columnCount())
                )
                for r in range(widget.rowCount())
            ]
        text = widget.text() if isinstance(widget, QLineEdit) else ""
        if spec.kind in {FieldKind.COLUMNS, FieldKind.LIST}:
            return _split(text)
        if spec.kind is FieldKind.NUMBER:
            stripped = text.strip()
            return int(stripped) if stripped.lstrip("-").isdigit() else (stripped or None)
        return text

    def _rebuild_editor(self) -> None:
        while self._form.rowCount():
            self._form.removeRow(0)
        self._field_widgets = {}
        p = self._presenter
        for spec in p.form():
            widget = self._field(spec)
            self._field_widgets[spec.name] = (
                widget.findChild(QTableWidget, f"field_{spec.name}") or widget
            )
            if spec.kind is FieldKind.CHECK:
                self._form.addRow(widget)
            else:
                label = _named(QLabel(spec.label), f"label_{spec.name}")
                label.setBuddy(self._field_widgets[spec.name])
                self._form.addRow(label, widget)
        self._editor_title.setText(p.editor_title())
        self._editor_error.setText(p.message() if p.editing() else "")
        self._editor_error.setVisible(bool(self._editor_error.text()))
        for button in (self._apply, self._cancel):
            button.setEnabled(p.editing())
        self._delete.setEnabled(p.editing() and p.selected is not None and p.form() != [])

    # Showing

    def show_workspace(self, workspace_id: str | None, active_client: str | None) -> None:
        """Show ``workspace_id``'s tables; nothing changes when it is already shown."""
        if workspace_id == self._presenter.workspace_id and workspace_id is not None:
            return
        self._act(lambda: self._presenter.set_workspace(workspace_id, active_client), editor=True)

    def refresh(self) -> None:
        p = self._presenter
        self._syncing = True
        try:
            self._tables.clear()
            self._tables.addItems(p.table_labels())
            self._tables.setCurrentIndex(p.table_index if p.table_labels() else -1)
            self._recipes.clear()
            self._recipes.addItems(p.recipe_labels())
            self._recipes.setCurrentIndex(p.recipe_index)
            if self._name.text().strip() != p.recipe_name():
                self._name.setText(p.recipe_name())
            self._fill_steps()
            self._changed_only.setChecked(p.changed_only())
        finally:
            self._syncing = False
        empty = p.empty_text()
        self._empty.setText(empty)
        self._empty.setVisible(bool(empty))
        self._title.setText(p.recipe_title())
        self._no_steps.setText(p.empty_steps_text())
        self._no_steps.setVisible(bool(p.empty_steps_text()))
        self._undo.setEnabled(p.can_undo())
        self._redo.setEnabled(p.can_redo())
        has_steps = bool(p.steps())
        self._up.setEnabled(has_steps)
        self._down.setEnabled(has_steps)
        self._replay.setEnabled(p.can_save() and p.table_id is not None)
        self._save.setEnabled(p.can_save())
        self._export.setEnabled(p.can_save())
        self._import.setEnabled(p.can_import())
        self._show_preview()
        self._show_groups()

    def _fill_steps(self) -> None:
        rows = self._presenter.steps()
        if self._steps.count() != len(rows):
            self._steps.clear()
            for _ in rows:
                item = QListWidgetItem()
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                self._steps.addItem(item)
        for index, row in enumerate(rows):
            item = self._steps.item(index)
            text = row.text if not row.warning else f"{row.text}\n{row.warning}"
            item.setText(text)
            item.setCheckState(Qt.CheckState.Checked if row.enabled else Qt.CheckState.Unchecked)
        selected = self._presenter.selected
        self._steps.setCurrentRow(-1 if selected is None else selected)

    def _show_preview(self) -> None:
        p = self._presenter
        self._preview_title.setText(p.preview_title())
        changed, errors, alone = p.preview_counts()
        self._changed.setText(changed)
        self._errors.setText(errors)
        self._alone.setText(alone)
        self._removed.setText(p.removed_text())
        self._changed_only_text.setText(p.changed_only_text())
        self._sample.setText(p.sample_note())
        self._preview_error.setText(p.preview_error())
        self._preview_error.setVisible(bool(p.preview_error()))
        self._model.set_rows(p.preview_columns(), [row.cells for row in p.preview_rows()])

    def _show_groups(self) -> None:
        p = self._presenter
        groups = p.groups()
        self._groups_panel.setVisible(bool(p.groups_title()))
        self._groups_title.setText(p.groups_title())
        self._groups_note.setText(p.groups_note())
        if sorted(self._group_combos) == sorted(g.group_row for g in groups):
            for group in groups:
                combo = self._group_combos[group.group_row]
                combo.blockSignals(True)
                combo.setCurrentIndex(group.current)
                combo.blockSignals(False)
            return
        while self._groups_form.rowCount():
            row = self._groups_form.takeRow(0)
            for part in (row.labelItem, row.fieldItem):
                widget = None if part is None else part.widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
        self._group_combos = {}
        for group in groups:
            combo = _named(
                QComboBox(), f"survivor_{group.group_row}", f"Survivor for {group.label}"
            )
            combo.addItems(list(group.choices))
            combo.setCurrentIndex(group.current)
            combo.currentIndexChanged.connect(
                lambda index, g=group.group_row, rows=group.rows: self._picked(g, rows, index)
            )
            label = _label(f"{group.label} · {group.columns}", f"groupLabel_{group.group_row}")
            label.setBuddy(combo)
            self._groups_form.addRow(label, combo)
            self._group_combos[group.group_row] = combo

    # Actions

    def _act(
        self, action: Callable[[], object], *, editor: bool = False, show: bool = False
    ) -> None:
        try:
            action()
        except DataLoaderError as error:
            self.message.emit(error.message)
        self.refresh()
        if editor:
            self._rebuild_editor()
        if show:
            text = self._presenter.message()
            self._message.setText(text)
            self.message.emit(text)

    def add_step(self, op: str, column: str | None = None) -> None:
        self._act(lambda: self._presenter.add_step(op, column), editor=True)

    def open_table(self, artifact_id: str) -> None:
        self._act(lambda: self._presenter.open_table(artifact_id))

    def add_fix_step(self, artifact_id: str, column: str) -> None:
        self._presenter.open_table(artifact_id)
        self._act(lambda: self._presenter.add_fix_step(column), editor=True)

    def exclude_column(self, artifact_id: str, column: str) -> None:
        self._presenter.open_table(artifact_id)
        self._act(lambda: self._presenter.exclude_column(column), editor=True)

    def _apply_clicked(self) -> None:
        for spec in self._presenter.form():
            self._presenter.set_field(spec.name, self._read(spec))
        self._act(self._presenter.apply, editor=True)

    def _table_chosen(self, index: int) -> None:
        if not self._syncing and index >= 0:
            self._act(lambda: self._presenter.choose_table(index))

    def _recipe_chosen(self, index: int) -> None:
        if not self._syncing and index >= 0:
            self._act(lambda: self._presenter.choose_recipe(index), editor=True)

    def _name_changed(self, text: str) -> None:
        if not self._syncing:
            self._presenter.set_recipe_name(text)
            self._title.setText(self._presenter.recipe_title())

    def _step_chosen(self, row: int) -> None:
        if not self._syncing and row >= 0 and row != self._presenter.selected:
            self._act(lambda: self._presenter.select_step(row), editor=True)

    def _step_toggled(self, item: QListWidgetItem) -> None:
        if self._syncing:
            return
        row = self._steps.row(item)
        on = item.checkState() == Qt.CheckState.Checked
        steps = self._presenter.steps()
        if 0 <= row < len(steps) and steps[row].enabled != on:
            refused = self._presenter.toggle_step(row)
            if refused:
                self._message.setText(refused)
            self.refresh()

    def _move(self, by: int) -> None:
        selected = self._presenter.selected
        if selected is None:
            return
        self._act(lambda: self._presenter.move_step(selected, selected + by), editor=True)

    def _changed_only_toggled(self, on: bool) -> None:
        if not self._syncing:
            self._presenter.set_changed_only(on)
            self._show_preview()

    def _picked(self, group_row: int, rows: tuple[int, ...], index: int) -> None:
        if self._syncing or index <= 0:
            return
        self._act(lambda: self._presenter.pick_survivor(group_row, rows[index - 1]))

    def _import_clicked(self) -> None:
        source = self.choose_import_path()
        if source is None:
            return
        raw = _read_recipe_file(source)
        if raw is None:
            shown = "Couldn't read that file."
            self._message.setText(shown)
            self.message.emit(shown)
            return
        self._act(lambda: self._presenter.import_recipe(raw), editor=True, show=True)

    def _export_clicked(self) -> None:
        try:
            name = self._presenter.export_name()
            text = self._presenter.export_text()
        except ValueError:
            return
        target = self.choose_export_path(name)
        if target is None:
            return
        target.write_text(text, encoding="utf-8")
        shown = f"Exported the recipe to {target.name}."
        self._message.setText(shown)
        self.message.emit(shown)
