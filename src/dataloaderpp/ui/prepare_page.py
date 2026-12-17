"""The Prepare page (INT-018), laid out as the Dec 15 concept since INT-059.

A title row with the table and recipe pickers and the page's actions (Undo, Redo, Import,
Export and Save recipe). Left, the applied steps as cards (number, summary, waiting line and
an on/off status mark) with Move up, Move down, + Add step and Replay all. Centre, the
selected step's preview on the sample, changed cells tinted, then the duplicate groups that
need a survivor in a warning card. Right, the step editor with labels above its fields.
Widgets show only what the ``PreparePresenter`` holds and pass clicks to it (GUI-01);
changed and untouched cells carry ▲ and ⚠ in words, not color alone (GUI-05).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, override

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QHideEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES
from dataloaderpp.ui import components
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.design.tokens import SPACE
from dataloaderpp.ui.prepare_view import (
    CHOOSE,
    STATUS_NOTE,
    FieldKind,
    FieldSpec,
    PreparePresenter,
    condition_rows,
)
from dataloaderpp.ui.prepare_widgets import (
    NUMBER_ROLE,
    SUMMARY_ROLE,
    WARNING_ROLE,
    ChoiceButtons,
    ColumnList,
    ConditionCards,
    StepCardDelegate,
    TintDelegate,
)
from dataloaderpp.ui.skins import (
    SKINS,
    SPACING,
    Skin,
    SkinId,
    changed_cell_color,
    warning_card_color,
)

type AnyIndex = QModelIndex | QPersistentModelIndex


def _named[W: QWidget](widget: W, name: str, accessible: str | None = None) -> W:
    return components.named(widget, name, accessible)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    return components.label(text, name, role)


def _button(text: str, name: str, icon: str | None = None) -> QPushButton:
    return components.button(text, name, icon=icon, accessible=text.rstrip("…"))


def _panel(name: str, accessible: str) -> QFrame:
    return components.card(name, accessible)


def _pane(name: str, accessible: str, side: str) -> QFrame:
    """A plain column beside the preview, set off by one line (INT-059)."""
    frame = _named(QFrame(), name, accessible)
    frame.setProperty("pane", side)
    return frame


def _card_layout(panel: QFrame) -> QVBoxLayout:
    column = QVBoxLayout(panel)
    column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
    column.setSpacing(SPACING["s"])
    return column


#: Prepare's side panes open at their drawn widths (the Dec 15 concept); with less room
#: they shrink to what their buttons need, never further, so the page fits 1,440 px beside
#: the context pane (INT-054, INT-059).
STEPS_WIDTH: Final = 300
EDITOR_WIDTH: Final = 320
CENTRE_MIN_WIDTH: Final = 240
#: The trash column of a value map or condition table, in pixels.
_TRASH_WIDTH: Final = 40


#: How long the editor waits after typing before it previews the step (INT-090).
DRAFT_DELAY_MS: Final = 250
DROP_TITLE: Final = "Drop rows?"
DROP_TEXT: Final = (
    "A step in this recipe drops the rows that fail it. Replay all and leave those rows "
    "out of the new table?"
)


def _confirm_drop(parent: QWidget) -> bool:
    answer = QMessageBox.question(
        parent,
        DROP_TITLE,
        DROP_TEXT,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    return answer == QMessageBox.StandardButton.Yes


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


class StepDiffModel(QAbstractTableModel):
    """The step preview: row number, then each column before and after, as text."""

    def __init__(self) -> None:
        super().__init__()
        self._headers: tuple[str, ...] = ()
        self._rows: list[tuple[str, ...]] = []
        self._tints: dict[tuple[int, int], str] = {}

    def set_rows(
        self,
        headers: tuple[str, ...],
        rows: list[tuple[str, ...]],
        tints: dict[tuple[int, int], str] | None = None,
    ) -> None:
        """Show ``rows``; ``tints`` maps (row, column) to a cell's background (INT-059)."""
        self.beginResetModel()
        self._headers = headers if rows or headers else ()
        self._rows = list(rows)
        self._tints = dict(tints or {})
        self.endResetModel()

    @override
    def rowCount(self, parent: AnyIndex = QModelIndex()) -> int:  # noqa: B008 - Qt API
        return 0 if parent.isValid() else len(self._rows)

    @override
    def columnCount(self, parent: AnyIndex = QModelIndex()) -> int:  # noqa: B008 - Qt API
        return 0 if parent.isValid() else len(self._headers)

    @override
    def data(self, index: AnyIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if index.isValid() and role == Qt.ItemDataRole.BackgroundRole:
            tint = self._tints.get((index.row(), index.column()))
            return None if tint is None else QColor(tint)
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
    #: The page showed new state; the window recomputes the step footer (INT-086).
    changed = Signal()
    #: Continue to Map (INT-079): the table Map should open with.

    def __init__(self, presenter: PreparePresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("preparePage")
        self._presenter = presenter
        self._syncing = False
        self._field_widgets: dict[str, QWidget] = {}
        self._shown_fields: list[str] = []
        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.setInterval(DRAFT_DELAY_MS)
        self._draft_timer.timeout.connect(self.flush_draft)
        self.confirm_drop: Callable[[], bool] = lambda: _confirm_drop(self)
        self._group_combos: dict[int, QComboBox] = {}
        self.choose_export_path: Callable[[str], Path | None] = _choose_export_path
        self.choose_import_path: Callable[[], Path | None] = _choose_import_path
        self._skin = SKINS[SkinId.STANDARD]
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["l"], SPACING["m"], SPACING["l"], SPACING["s"])
        column.setSpacing(SPACING["s"])
        column.addWidget(self._build_title())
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

    def _build_title(self) -> QWidget:
        """The page's title row (INT-059): the mark and title, the table and recipe pickers
        under the title, and the page's actions with Save recipe as the one primary."""
        row_widget = _named(QWidget(), "prepareTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, SPACING["s"])
        row.setSpacing(SPACE.section - 4)
        # A picture, not a control: the theme paints the icon in the skin's accent.
        mark = _named(QLabel(), "prepareMark", "Prepare")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "wand-sparkles")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(_label("Prepare", "prepareTitle", "pageTitle"))
        line = QHBoxLayout()
        line.setSpacing(SPACE.component)
        self._tables = _named(QComboBox(), "tableCombo", "Table")
        self._tables.setProperty("compact", True)
        self._tables.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._tables.setMinimumContentsLength(16)
        self._tables.setToolTip("The table this recipe runs on")
        self._tables.currentIndexChanged.connect(self._table_chosen)
        line.addWidget(self._tables)
        line.addWidget(_label("·", "pickerDot", "muted"))
        self._recipes = _named(QComboBox(), "recipeCombo", "Recipe")
        self._recipes.setProperty("compact", True)
        self._recipes.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._recipes.setMinimumContentsLength(12)
        self._recipes.setToolTip("Open a saved recipe or start a new one")
        self._recipes.currentIndexChanged.connect(self._recipe_chosen)
        line.addWidget(self._recipes)
        line.addStretch(1)
        names.addLayout(line)
        row.addLayout(names, 1)
        actions = QHBoxLayout()
        actions.setSpacing(SPACE.component)
        self._undo = _button("Undo", "undoButton", "undo-2")
        self._undo.clicked.connect(lambda: self._act(self._presenter.undo, editor=True))
        components.add_shortcut(self._undo, "Ctrl+Z")
        self._redo = _button("Redo", "redoButton", "redo-2")
        self._redo.clicked.connect(lambda: self._act(self._presenter.redo, editor=True))
        components.add_shortcut(self._redo, "Ctrl+Shift+Z")
        self._import = _button("Import…", "importButton", "download")
        self._import.setAccessibleName("Import recipe")
        self._import.setToolTip("Import a recipe file someone shared with you")
        self._import.clicked.connect(self._import_clicked)
        self._export = _button("Export…", "exportButton", "upload")
        self._export.setAccessibleName("Export recipe")
        self._export.setToolTip("Save this recipe as a file to share")
        self._export.clicked.connect(self._export_clicked)
        self._save = _button("Save recipe", "saveButton", "save")
        self._save.setProperty("primary", True)
        self._save.clicked.connect(lambda: self._act(self._presenter.save, show=True))
        components.add_shortcut(self._save, "Ctrl+S")
        for button in (self._undo, self._redo, self._import, self._export, self._save):
            actions.addWidget(button)
        row.addLayout(actions)
        return row_widget

    def _build_steps(self) -> QFrame:
        panel = _pane("stepsPanel", "Applied steps", "left")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, SPACING["s"], SPACING["l"], 0)
        column.setSpacing(SPACING["s"])
        head = QHBoxLayout()
        self._title = _label("", "stepsTitle", "panel")
        self._title.setWordWrap(True)
        head.addWidget(self._title, 1)
        self._up = components.icon_button("arrow-up", "moveUpButton", "Move up")
        self._up.clicked.connect(lambda: self._move(-1))
        self._down = components.icon_button("arrow-down", "moveDownButton", "Move down")
        self._down.clicked.connect(lambda: self._move(1))
        head.addWidget(self._up, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(self._down, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(head)
        self._name = _named(QLineEdit(), "recipeNameEdit", "Recipe name")
        self._name.setPlaceholderText("Recipe name")
        self._name.textChanged.connect(self._name_changed)
        column.addWidget(self._name)
        self._steps = _named(QListWidget(), "stepsList", "Applied steps")
        self._steps.setProperty("bars", True)
        self._steps.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._steps.setUniformItemSizes(False)
        self._cards = StepCardDelegate(self._steps)
        self._steps.setItemDelegate(self._cards)
        self._steps.currentRowChanged.connect(self._step_chosen)
        self._steps.itemChanged.connect(self._step_toggled)
        self._steps.setMouseTracking(True)
        column.addWidget(self._steps, 1)
        self._no_steps = _label("", "emptyStepsNote", "muted")
        self._no_steps.setWordWrap(True)
        column.addWidget(self._no_steps)
        actions = QHBoxLayout()
        add = _named(QToolButton(), "addStepButton", "Add step")
        add.setText("+ Add step ▾")
        add.setProperty("arrowInText", True)
        add.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        add.setMenu(self._build_add_menu(add))
        actions.addWidget(add)
        self._replay = _button("Replay all", "replayButton", "play")
        self._replay.clicked.connect(self._replay_clicked)
        actions.addWidget(self._replay)
        actions.addStretch(1)
        column.addLayout(actions)
        return panel

    def _build_add_menu(self, parent: QWidget) -> QMenu:
        """One menu with a search box, a section per group and a line on each step
        (INT-090); typing hides the steps that don't match."""
        menu = _named(QMenu(parent), "addStepMenu")
        search = _named(QLineEdit(), "addStepSearch", "Search steps")
        search.setPlaceholderText("Search steps")
        search.setClearButtonEnabled(True)
        holder = QWidgetAction(menu)
        holder.setDefaultWidget(search)
        menu.addAction(holder)
        self._add_search = search
        self._add_actions: list[tuple[str, Any]] = []
        for group, entries in self._presenter.add_menu():
            section = menu.addSection(group)
            self._add_actions.append(("", section))
            for label, op, help_text in entries:
                action = menu.addAction(f"{label}\t{help_text}")
                action.setObjectName(f"addStep_{op}")
                action.setToolTip(help_text)
                action.triggered.connect(lambda _checked=False, o=op: self.add_step(o))
                self._add_actions.append((op, action))
        search.textChanged.connect(self._filter_add_menu)
        menu.aboutToShow.connect(search.clear)
        return menu

    def _filter_add_menu(self, text: str) -> None:
        shown = {op for _, entries in self._presenter.add_menu(text) for _, op, _ in entries}
        section = None
        any_shown = False
        for op, action in self._add_actions:
            if not op:
                if section is not None:
                    section.setVisible(any_shown)
                section, any_shown = action, False
                continue
            action.setVisible(op in shown)
            any_shown |= op in shown
        if section is not None:
            section.setVisible(any_shown)

    def _build_centre(self) -> QWidget:
        centre = _named(QWidget(), "prepareCentre")
        centre.setMinimumWidth(CENTRE_MIN_WIDTH)
        column = QVBoxLayout(centre)
        column.setContentsMargins(SPACING["l"], SPACING["s"], SPACING["l"], 0)
        column.setSpacing(SPACING["s"])
        head = QHBoxLayout()
        self._preview_title = _label("", "previewTitle", "panel")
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
        self._spaces_note = _label("", "spacesNote", "muted")
        self._spaces_note.setWordWrap(True)
        column.addWidget(self._spaces_note)
        self._preview_error = _label("", "previewError", "warning")
        self._preview_error.setWordWrap(True)
        column.addWidget(self._preview_error)
        self._model = StepDiffModel()
        self._preview = _named(QTableView(), "previewTable", "Step preview")
        self._preview.setModel(self._model)
        self._preview.setTabKeyNavigation(False)
        self._preview.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._preview.horizontalHeader().setStretchLastSection(True)
        header = self._preview.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._header_menu)
        components.style_table(self._preview)
        self._preview.setItemDelegate(TintDelegate(self._preview))
        self._preview_empty = components.attach_empty_state(
            self._preview, "No preview yet", "Add a step or pick one to see what it changes."
        )
        column.addWidget(self._preview, 3)
        self._groups_panel = _panel("groupsPanel", "Duplicate groups")
        groups = _card_layout(self._groups_panel)
        head = QHBoxLayout()
        head.setSpacing(SPACING["s"])
        icon = _named(QLabel(), "groupsIcon")
        icon.setProperty(components.ICON_PROPERTY, "triangle-alert")
        icon.setProperty("inlineIcon", True)
        icon.setFixedSize(20, 20)
        head.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        self._groups_title = _label("", "groupsTitle", "panel")
        self._groups_title.setWordWrap(True)
        head.addWidget(self._groups_title, 1)
        groups.addLayout(head)
        self._groups_form = QFormLayout()
        groups.addLayout(self._groups_form)
        self._groups_note = _label("", "groupsNote", "muted")
        self._groups_note.setWordWrap(True)
        groups.addWidget(self._groups_note)
        column.addWidget(self._groups_panel, 1)
        return centre

    def _build_editor(self) -> QFrame:
        panel = _pane("editorPanel", "Step editor", "right")
        column = QVBoxLayout(panel)
        column.setContentsMargins(SPACING["l"], SPACING["s"], 0, 0)
        column.setSpacing(SPACING["s"])
        self._editor_title = _label("", "editorTitle", "panel")
        self._editor_title.setWordWrap(True)
        column.addWidget(self._editor_title)
        scroll = _named(QScrollArea(), "editorScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._form_host = _named(QWidget(), "editorForm")
        self._form = QFormLayout(self._form_host)
        self._form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self._form.setContentsMargins(0, 0, SPACING["xs"], 0)
        scroll.setWidget(self._form_host)
        column.addWidget(scroll, 1)
        self._editor_error = _label("", "editorError", "warning")
        self._editor_error.setWordWrap(True)
        column.addWidget(self._editor_error)
        buttons = QHBoxLayout()
        self._apply = _button("Apply", "applyButton")
        self._apply.setProperty("primary", True)
        self._apply.clicked.connect(self._apply_clicked)
        components.add_shortcut(self._apply, "Ctrl+Return", "Ctrl+Enter")
        self._cancel = _button("Cancel", "cancelButton")
        self._cancel.clicked.connect(lambda: self._act(self._presenter.cancel, editor=True))
        components.add_shortcut(self._cancel, "Esc")
        self._delete = components.button("Delete step", "deleteButton", flat=True, icon="trash-2")
        self._delete.clicked.connect(lambda: self._act(self._presenter.delete_step, editor=True))
        for button in (self._apply, self._cancel):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self._delete)
        column.addLayout(buttons)
        return panel

    # The step editor's fields

    def _field(self, spec: FieldSpec) -> QWidget:
        name = f"field_{spec.name}"
        if spec.kind is FieldKind.CHECK:
            box = _named(QCheckBox(spec.label), name, spec.label)
            box.setChecked(bool(spec.value))
            return box
        if spec.kind is FieldKind.CHOICE and spec.choice_notes:
            buttons = _named(
                ChoiceButtons(spec.choices, spec.choice_labels, spec.choice_notes, str(spec.value)),
                name,
                spec.label,
            )
            buttons.chosen.connect(self._draft_edited)
            return buttons
        if spec.kind is FieldKind.CHOICE:
            combo = _named(QComboBox(), name, spec.label)
            for value, text in zip(spec.choices, spec.choice_labels, strict=True):
                combo.addItem(text, value)
            combo.setCurrentIndex(max(combo.findData(spec.value), 0))
            combo.currentIndexChanged.connect(self._draft_edited)
            return combo
        if spec.kind is FieldKind.COLUMN:
            combo = _named(QComboBox(), name, spec.label)
            combo.addItems(list(spec.choices))
            combo.setPlaceholderText(CHOOSE)
            combo.setCurrentIndex(combo.findText(str(spec.value or "")))
            combo.currentIndexChanged.connect(self._draft_edited)
            return combo
        if spec.kind is FieldKind.COLUMNS:
            return self._columns_field(spec)
        if spec.kind is FieldKind.CONDITIONS:
            return self._conditions_field(spec)
        if spec.kind is FieldKind.MAP:
            return self._table_field(spec)
        edit = _named(QLineEdit(), name, spec.label)
        if spec.kind is FieldKind.LIST:
            edit.setText(", ".join(str(v) for v in spec.value or []))
            edit.setPlaceholderText("Separate names with commas")
        else:
            edit.setText("" if spec.value is None else str(spec.value))
        edit.textChanged.connect(self._draft_edited)
        return edit

    def _columns_field(self, spec: FieldSpec) -> QWidget:
        """A checkable list of the columns at the step, with the picked names under it in
        the order they were ticked (INT-090)."""
        host = _named(QWidget(), f"host_{spec.name}")
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["xs"])
        picked = [str(v) for v in spec.value or []]
        listing = _named(ColumnList(spec.choices, picked), f"field_{spec.name}", spec.label)
        column.addWidget(listing)
        note = _label("", f"picked_{spec.name}", "muted")
        note.setWordWrap(True)
        column.addWidget(note)

        def show_picked() -> None:
            names = listing.picked()
            note.setText("Picked: " + ", ".join(names) if names else "None picked yet")

        show_picked()
        listing.picked_changed.connect(show_picked)
        listing.picked_changed.connect(self._draft_edited)
        return host

    def _conditions_field(self, spec: FieldSpec) -> QWidget:
        """The filter's condition cards and, under them, what the filter does to the
        sample (INT-091)."""
        host = _named(QWidget(), f"host_{spec.name}")
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["xs"])
        conditions = [tuple(str(cell) for cell in row) for row in spec.value or []]
        cards = _named(
            ConditionCards(
                self._presenter.step_columns(),
                condition_rows(conditions),  # type: ignore[arg-type]
                conditions,  # type: ignore[arg-type]
            ),
            f"field_{spec.name}",
            spec.label,
        )
        cards.edited.connect(self._draft_edited)
        column.addWidget(cards)
        total = _label("", "filterTotal", "muted")
        total.setWordWrap(True)
        column.addWidget(total)
        return host

    def _table_field(self, spec: FieldSpec) -> QWidget:
        host = _named(QWidget(), f"host_{spec.name}")
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        headers = ["From", "To"]
        table = _named(QTableWidget(0, len(headers) + 1), f"field_{spec.name}", spec.label)
        table.setProperty("dataColumns", len(headers))
        table.setHorizontalHeaderLabels([*headers, ""])
        table.setTabKeyNavigation(False)
        table.setShowGrid(False)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        for index in range(len(headers)):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(len(headers), QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(len(headers), _TRASH_WIDTH)
        table.verticalHeader().setDefaultSectionSize(components.ROW_HEIGHT)
        table.setMinimumHeight(120)
        for row in spec.value or []:
            self._add_table_row(table, [str(cell) for cell in row])
        table.itemChanged.connect(self._draft_edited)
        table.model().rowsRemoved.connect(self._draft_edited)
        column.addWidget(table)
        add = _button("+ Add mapping", "addMappingButton")
        add.setAccessibleName("Add mapping")
        add.clicked.connect(lambda: self._add_blank_row(table, ["", ""]))
        column.addWidget(add)
        return host

    def _add_blank_row(self, table: QTableWidget, blank: list[str]) -> None:
        self._add_table_row(table, blank)
        qt_theme.recolor(table, self._skin)

    @staticmethod
    def _add_table_row(table: QTableWidget, cells: list[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for index, text in enumerate(cells):
            table.setItem(row, index, QTableWidgetItem(text))
        trash = components.icon_button("trash-2", "removeRowButton", "Remove this row")
        trash.setProperty("flat", True)
        trash.setFixedSize(_TRASH_WIDTH - 8, components.ROW_HEIGHT - 8)
        trash.clicked.connect(lambda: PreparePage._remove_table_row(table, trash))
        table.setCellWidget(row, len(cells), trash)

    @staticmethod
    def _remove_table_row(table: QTableWidget, trash: QWidget) -> None:
        trash_column = table.columnCount() - 1
        for row in range(table.rowCount()):
            if table.cellWidget(row, trash_column) is trash:
                table.removeRow(row)
                return

    def _read(self, spec: FieldSpec) -> Any:
        widget = self._field_widgets[spec.name]
        if isinstance(widget, ColumnList):
            return widget.picked()
        if isinstance(widget, ChoiceButtons):
            return widget.value()
        if isinstance(widget, ConditionCards):
            return widget.conditions()
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        if isinstance(widget, QComboBox):
            if spec.kind is FieldKind.CHOICE:
                return widget.currentData()
            return widget.currentText().strip()
        if isinstance(widget, QTableWidget):
            columns = int(widget.property("dataColumns") or widget.columnCount())
            return [
                tuple(
                    "" if (item := widget.item(r, c)) is None else item.text()
                    for c in range(columns)
                )
                for r in range(widget.rowCount())
            ]
        text = widget.text() if isinstance(widget, QLineEdit) else ""
        if spec.kind is FieldKind.LIST:
            return _split(text)
        if spec.kind is FieldKind.NUMBER:
            stripped = text.strip()
            return int(stripped) if stripped.lstrip("-").isdigit() else (stripped or None)
        return text

    def _rebuild_editor(self) -> None:
        self._draft_timer.stop()
        while self._form.rowCount():
            self._form.removeRow(0)
        self._field_widgets = {}
        p = self._presenter
        self._shown_fields = [spec.name for spec in p.form()]
        for spec in p.form():
            widget = self._field(spec)
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(self._draft_edited)
            self._field_widgets[spec.name] = (
                widget.findChild(QTableWidget, f"field_{spec.name}")
                or widget.findChild(ColumnList, f"field_{spec.name}")
                or widget.findChild(ConditionCards, f"field_{spec.name}")
                or widget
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
        self._apply.setText(p.apply_label() if p.editing() else "Apply")
        self._apply.setAccessibleName(self._apply.text())
        self._delete.setVisible(p.can_delete())
        self._delete.setEnabled(p.can_delete())
        # The fields are new widgets: paint their icons (the rows' trash buttons) in the skin.
        qt_theme.recolor(self._form_host, self._skin)

    # Showing

    def set_skin(self, skin: Skin) -> None:
        """Take the window's skin for what the page paints itself (INT-059): the step cards
        and the tinted preview cells."""
        self._skin = skin
        self._cards.set_skin(skin)
        self._steps.viewport().update()
        self._show_preview()

    def show_workspace(self, workspace_id: str | None, active_client: str | None) -> None:
        """Show ``workspace_id``'s tables. When it is already shown, read its tables again so
        one imported since shows up (INT-110); the open table and recipe stay as they are."""
        if workspace_id == self._presenter.workspace_id and workspace_id is not None:
            if self._presenter.reload_tables():
                self.refresh()
            return
        self._act(lambda: self._presenter.set_workspace(workspace_id, active_client), editor=True)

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
            item.setData(SUMMARY_ROLE, row.summary)
            item.setData(NUMBER_ROLE, row.number)
            item.setData(WARNING_ROLE, row.warning)
            state = "On" if row.enabled else "Off"
            hint = f"{state}. Click the mark at the right, or press Space, to switch the step."
            item.setToolTip(f"{row.warning}\n{hint}" if row.warning else hint)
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
        self._changed_only_text.setVisible(bool(p.changed_only_text()))
        self._changed_only.setEnabled(p.changed_only_available())
        self._sample.setText(p.sample_note())
        self._spaces_note.setText(p.spaces_note())
        self._spaces_note.setVisible(bool(p.spaces_note()))
        self._preview_error.setText(p.preview_error())
        self._preview_error.setVisible(bool(p.preview_error()))
        rows = p.preview_rows()
        changed, flagged = changed_cell_color(self._skin), warning_card_color(self._skin)
        tints: dict[tuple[int, int], str] = {}
        for number, row in enumerate(rows):
            tints.update({(number, cell): changed for cell in row.changed_cells})
            tints.update({(number, cell): flagged for cell in row.flagged_cells})
        self._model.set_rows(p.preview_columns(), [row.cells for row in rows], tints)
        cards = self._field_widgets.get("conditions")
        if isinstance(cards, ConditionCards):
            cards.set_counts(p.condition_counts())
            total = self.findChild(QLabel, "filterTotal")
            if total is not None:
                total.setText(p.filter_total())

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

    @property
    def presenter(self) -> PreparePresenter:
        return self._presenter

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

    def _read_fields(self) -> None:
        for spec in self._presenter.form():
            if spec.name in self._field_widgets:
                self._presenter.set_field(spec.name, self._read(spec))

    @override
    def hideEvent(self, event: QHideEvent) -> None:
        """A hidden page previews nothing: Apply reads the fields again anyway."""
        self._draft_timer.stop()
        super().hideEvent(event)

    def _draft_edited(self, *_args: object) -> None:
        """A field changed: preview the step shortly, once typing pauses (INT-090)."""
        if self._presenter.editing():
            self._draft_timer.start()

    def flush_draft(self) -> None:
        """Read the fields into the step being edited and preview it now; the form is
        rebuilt only when the set of fields that apply changes."""
        self._draft_timer.stop()
        if not self._presenter.editing():
            return
        self._read_fields()
        if [spec.name for spec in self._presenter.form()] != self._shown_fields:
            self._rebuild_editor()
        self._presenter.preview_draft()
        self._show_preview()

    def _apply_clicked(self) -> None:
        self._draft_timer.stop()
        self._read_fields()
        self._act(self._presenter.apply, editor=True)

    def _replay_clicked(self) -> None:
        allow = False
        if self._presenter.replay_drops_rows():
            if not self.confirm_drop():
                return
            allow = True
        self._act(lambda: self._presenter.replay(allow_drop=allow), show=True)

    def _header_menu(self, point: QPoint) -> None:
        header = self._preview.horizontalHeader()
        column = self._presenter.header_column(header.logicalIndexAt(point))
        if column is None:
            return
        self.column_menu(column).popup(header.mapToGlobal(point))

    def column_menu(self, column: str) -> QMenu:
        """The steps a preview column's right-click offers, each opening with the column
        picked (INT-090)."""
        menu = _named(QMenu(self), "columnStepsMenu")
        for label, op in self._presenter.column_suggestions(column):
            action = menu.addAction(label)
            action.setObjectName(f"columnStep_{op}")
            action.triggered.connect(lambda _c=False, o=op: self.add_step(o, column))
        return menu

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
