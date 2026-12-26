"""The Quick Load page (INT-044 part 2), in the Dec 15 visual standard (mockup 10).

The title row carries the page mark, Quick Load and the context line every step shows: the
breadcrumb, the environment's type and the org ID, verified once a check signs in (QL-01).
Under it, a production target or a workspace in strict privacy mode shows as its own
blocked banner, and a note says so when the tree shows another environment than the one
the load is on (ENV-08). The stepper names the five steps; the step's own panel follows.

1. Target: the object, the operation and, for upsert, the external ID key.
2. File: a CSV or XLSX, imported on a worker.
3. Mapping: one row per column of the file, each with the field it fills or Not mapped.
4. Check: sign in and check, on a worker: tiles for the mapping, rows, API, budget and the
   Load Advisor, the reasons that block, and the advisor's lines with their rule IDs.
5. Approve and run: the load summary beside the execution safeguards, the load settings,
   the warnings, then "Type … to approve" right above "Run <operation> on <environment>".

One bottom row serves the first four steps: Back and the step's one primary button. At the
approval the primary is Run itself, right under the typed code, with the note that closing
the app won't stop a sent job. Run is on only when the typed phrase matches and the window
can send batches; otherwise its reason shows under it. Widgets show only what the ``QuickLoadPresenter`` holds (GUI-01).

A step that runs on the worker keeps the workspace and environment it started with
(INT-072). A workspace or environment change that arrives meanwhile waits and is applied
when the step ends. An import or check whose workspace moved is set aside, and so is a
check when the tree moved off the load's environment, so approval needs a fresh check. A
run's outcome is always shown before the change applies.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QCoreApplication, Qt, Signal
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
    QLineEdit,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Operation
from dataloaderpp.ui import components
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.quick_load_view import (
    APPROVAL_NOTE,
    NOT_MAPPED,
    OPERATIONS,
    PRODUCTION_ACK,
    RUN_MOVED,
    SENT_NOTE,
    SET_ASIDE_ENVIRONMENT,
    SET_ASIDE_WORKSPACE,
    TONE_NAMES,
    UNKNOWN_ACCEPT,
    UNKNOWN_CONTINUE,
    UNKNOWN_NOTE,
    WAIT_WORKSPACE,
    ApprovalView,
    QuickLoadPresenter,
    StepIndex,
)
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId
from dataloaderpp.ui.workers import Worker

WHAT_LINE: Final = "One object, one file, five steps"
_FILE_FILTER: Final = "Data files (*.csv *.xlsx)"
_STEP_HINTS: Final = (
    "Pick the object and what to do with its records.",
    "Choose a CSV or XLSX file. It is imported into this workspace; nothing is sent.",
    "Check which field each column fills. Leave a column out with Not mapped.",
    "Sign in and check the file against the org, read-only: rows, API budget and advice.",
    "Read the plan, type the code, then run.",
)
_NEXT_WORDS: Final = ("Next: choose file", "Choose file…", "Save mapping", "Run check", "")
_NEXT_ICONS: Final = ("arrow-right", "upload", "save", "shield-check", "play")
_ROW_HEIGHT: Final = 40


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


def _chip(widget: QLabel, tone: str | None) -> None:
    widget.setProperty("chip", tone)
    _repolish(widget)


def _clear(layout: QVBoxLayout | QGridLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


def _panel(name: str, title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = components.card(name, title)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
    layout.setSpacing(SPACING["s"])
    layout.addWidget(components.label(title, f"{name}Title", "panel"))
    return frame, layout


class QuickLoadPage(QWidget):
    """The five steps of Quick Load over a ``QuickLoadPresenter``."""

    message = Signal(str)

    def __init__(self, presenter: QuickLoadPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("quickLoadPage")
        self._presenter = presenter
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self._pending = ""
        self._queued_workspace: tuple[str | None, str | None] | None = None
        self._queued_environment: tuple[str | None, str] | None = None
        self._worker = Worker("quick_load", self)
        self._worker.done.connect(self._job_done)
        self._worker.failed.connect(self._job_failed)
        self._build()
        self._fill_target()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_title())
        column.addWidget(self._build_banner())
        self._tree_note = _label("", "qlTreeNote", "small")
        self._tree_note.setProperty("chip", "warning")
        column.addWidget(self._tree_note)
        column.addWidget(self._build_stepper())
        self._hint = _label("", "qlHint", "muted")
        column.addWidget(self._hint)
        self._stack = components.named(QStackedWidget(), "qlSteps")
        self._stack.addWidget(self._build_target())
        self._stack.addWidget(self._build_file())
        self._stack.addWidget(self._build_mapping())
        self._stack.addWidget(self._build_check())
        self._stack.addWidget(self._build_run())
        column.addWidget(self._stack, 1)
        column.addWidget(self._build_bottom())

    def _build_title(self) -> QWidget:
        holder = components.named(QWidget(), "qlTitleRow")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        mark = components.named(QLabel(), "qlMark", "Quick Load")
        mark.setProperty("pageMark", True)
        components.set_icon(mark, "zap")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label("Quick Load", "qlTitle", "pageTitle"))
        self._context = _label("", "qlContext", "muted")
        names.addWidget(self._context)
        row.addLayout(names, 1)
        self._over = components.button("Start over", "qlStartOver", flat=True, icon="refresh-cw")
        self._over.clicked.connect(self.start_over)
        row.addWidget(self._over, 0, Qt.AlignmentFlag.AlignVCenter)
        return holder

    def _build_banner(self) -> QWidget:
        self._banner = components.card("qlBlocked", "Quick Load can't run here")
        self._banner.setProperty("banner", True)
        row = QHBoxLayout(self._banner)
        row.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        row.setSpacing(SPACING["s"])
        self._banner_chip = components.label("", "qlBlockedChip")
        row.addWidget(self._banner_chip, 0, Qt.AlignmentFlag.AlignTop)
        self._banner_text = _label("", "qlBlockedText")
        row.addWidget(self._banner_text, 1)
        return self._banner

    def _build_stepper(self) -> QWidget:
        holder = components.named(QWidget(), "qlStepper", "Steps")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["s"])
        self._steps: list[QLabel] = []
        for number in range(1, 6):
            step = components.label("", f"qlStep_{number}")
            self._steps.append(step)
            row.addWidget(step)
            if number < 5:
                line = components.named(QFrame(), f"qlStepLine_{number}")
                line.setFrameShape(QFrame.Shape.HLine)
                row.addWidget(line, 1)
        return holder

    def _build_target(self) -> QWidget:
        frame, layout = _panel("qlTargetCard", "Target")
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING["m"])
        grid.setVerticalSpacing(SPACING["s"])
        self._object = components.named(QComboBox(), "qlObject", "Object")
        self._object.setEditable(True)
        self._object.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._object.setMinimumContentsLength(24)
        self._object.currentTextChanged.connect(self._object_changed)
        self._operation = components.named(QComboBox(), "qlOperation", "Operation")
        for operation in OPERATIONS:
            self._operation.addItem(operation.value.capitalize(), operation.value)
        self._operation.currentIndexChanged.connect(self._operation_changed)
        self._key = components.named(QComboBox(), "qlKey", "External ID key")
        self._key.setPlaceholderText("Pick an external ID field")
        for row, (caption, widget) in enumerate(
            (("Object", self._object), ("Operation", self._operation), ("Upsert key", self._key))
        ):
            grid.addWidget(components.label(caption, f"qlCaption_{row}", "muted"), row, 0)
            grid.addWidget(widget, row, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addWidget(
            _label(
                "Delete and other operations are in the workbench.",
                "qlTargetNote",
                "small",
            )
        )
        layout.addStretch(1)
        return frame

    def _build_file(self) -> QWidget:
        frame, layout = _panel("qlFileCard", "File")
        self._file = _label("No file chosen yet.", "qlFile")
        layout.addWidget(self._file)
        layout.addWidget(
            _label("CSV or XLSX (first sheet). UTF-8 recommended.", "qlFileNote", "small")
        )
        layout.addStretch(1)
        return frame

    def _build_mapping(self) -> QWidget:
        frame, layout = _panel("qlMappingCard", "Mapping")
        self._map_summary = _label("", "qlMapSummary", "muted")
        layout.addWidget(self._map_summary)
        self._map = components.named(QTableWidget(0, 3), "qlMap", "Columns and fields")
        self._map.setHorizontalHeaderLabels(["Column in file", "Fills field", "Match parent by"])
        self._map.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._map.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        components.style_table(self._map)
        self._map.verticalHeader().setVisible(False)
        # The rows hold field pickers, so they keep their height (INT-075).
        components.set_row_height(self._map, _ROW_HEIGHT, follows_density=False)
        header = self._map.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._map, 1)
        return frame

    def _build_check(self) -> QWidget:
        scroll = components.named(QScrollArea(), "qlCheckScroll", "Check")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = components.named(QWidget(), "qlCheck")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, SPACING["s"], 0)
        layout.setSpacing(SPACING["m"])
        self._tiles = QGridLayout()
        self._tiles.setHorizontalSpacing(SPACING["s"])
        self._tiles.setVerticalSpacing(SPACING["s"])
        layout.addLayout(self._tiles)
        self._reasons_card, reasons = _panel("qlReasons", "What blocks this load")
        self._reasons = QVBoxLayout()
        self._reasons.setSpacing(SPACING["xs"])
        reasons.addLayout(self._reasons)
        layout.addWidget(self._reasons_card)
        self._unknown_card, unknown = _panel("qlUnknown", "Results the check could not settle")
        unknown.addWidget(_label(UNKNOWN_NOTE, "qlUnknownNote", "small"))
        self._unknown = QVBoxLayout()
        self._unknown.setSpacing(SPACING["xs"])
        unknown.addLayout(self._unknown)
        self._unknown_accept = components.named(
            QCheckBox(UNKNOWN_ACCEPT), "qlUnknownAccept", UNKNOWN_ACCEPT
        )
        self._unknown_accept.toggled.connect(self._accept_toggled)
        unknown.addWidget(self._unknown_accept)
        layout.addWidget(self._unknown_card)
        advice_card, advice = _panel("qlAdvice", "Load Advisor")
        advice.addWidget(
            _label("Read-only advice for this object, with its rule IDs.", "qlAdviceNote", "small")
        )
        self._advice = QVBoxLayout()
        self._advice.setSpacing(SPACING["xs"])
        advice.addLayout(self._advice)
        layout.addWidget(advice_card)
        self._check_empty = _label(
            "Run the check to see the rows, the API budget and the advice.", "qlCheckEmpty", "muted"
        )
        layout.addWidget(self._check_empty)
        layout.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _build_run(self) -> QWidget:
        scroll = components.named(QScrollArea(), "qlRunScroll", "Approve and run")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = components.named(QWidget(), "qlRun")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, SPACING["s"], 0)
        layout.setSpacing(SPACING["m"])
        # INT-074: one plain sentence on what Run does, then two balanced columns: what
        # runs on the left (summary, settings), what guards it and the approval on the
        # right (safeguards, warnings, the typed code, then Run).
        self._execution = _label("", "qlExecution", "panel")
        self._execution.setWordWrap(True)
        layout.addWidget(self._execution)
        columns = QHBoxLayout()
        columns.setSpacing(SPACING["m"])
        left = components.named(QWidget(), "qlRunLeft")
        left_column = QVBoxLayout(left)
        left_column.setContentsMargins(0, 0, 0, 0)
        left_column.setSpacing(SPACING["m"])
        right = components.named(QWidget(), "qlRunRight")
        right_column = QVBoxLayout(right)
        right_column.setContentsMargins(0, 0, 0, 0)
        right_column.setSpacing(SPACING["m"])
        summary_card, summary = _panel("qlSummary", "Load summary")
        self._summary = QGridLayout()
        self._summary.setHorizontalSpacing(SPACING["m"])
        self._summary.setVerticalSpacing(SPACING["xs"])
        summary.addLayout(self._summary)
        left_column.addWidget(summary_card)
        settings_card, settings = _panel("qlSettings", "Load settings")
        self._settings = QVBoxLayout()
        self._settings.setSpacing(2)
        settings.addLayout(self._settings)
        left_column.addWidget(settings_card)
        left_column.addStretch(1)
        guard_card, guard = _panel("qlSafeguards", "Execution safeguards")
        self._safeguards = QVBoxLayout()
        self._safeguards.setSpacing(SPACING["xs"])
        guard.addLayout(self._safeguards)
        right_column.addWidget(guard_card)
        self._warnings_card, warnings = _panel("qlWarnings", "Warnings to review")
        self._warnings = QVBoxLayout()
        self._warnings.setSpacing(SPACING["xs"])
        warnings.addLayout(self._warnings)
        right_column.addWidget(self._warnings_card)
        approve_card, approve = _panel("qlApprove", "Approve")
        approve.addWidget(_label(APPROVAL_NOTE, "qlApprovalNote", "small"))
        # INT-148, board 45: a production target needs this box before the code.
        self._ack = components.named(QCheckBox(PRODUCTION_ACK), "qlProductionAck", PRODUCTION_ACK)
        self._ack.toggled.connect(self._ack_changed)
        approve.addWidget(self._ack)
        self._ack_note = _label("", "qlProductionNote", "small")
        approve.addWidget(self._ack_note)
        self._type_line = _label("", "qlTypeLine")
        approve.addWidget(self._type_line)
        self._typed = components.named(QLineEdit(), "qlTyped", "Confirmation code")
        self._typed.setPlaceholderText("Type the code shown above")
        self._typed.textChanged.connect(self._typed_changed)
        approve.addWidget(self._typed)
        self._run_button = components.button("", "qlRun", primary=True, icon="play")
        self._run_button.clicked.connect(self.next_step)
        approve.addWidget(self._run_button, 0, Qt.AlignmentFlag.AlignLeft)
        self._note = _label(SENT_NOTE, "qlSentNote", "small")
        approve.addWidget(self._note)
        self._run_reason = _label("", "qlRunReason", "small")
        approve.addWidget(self._run_reason)
        self._outcome = _label("", "qlOutcome")
        approve.addWidget(self._outcome)
        right_column.addWidget(approve_card)
        right_column.addStretch(1)
        columns.addWidget(left, 1)
        columns.addWidget(right, 1)
        layout.addLayout(columns)
        layout.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _build_bottom(self) -> QWidget:
        holder = components.named(QWidget(), "qlBottom")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        self._back = components.button("Back", "qlBack")
        self._back.clicked.connect(self.back)
        row.addWidget(self._back)
        row.addStretch(1)
        self._next = components.button("", "qlNext", primary=True, icon="arrow-right")
        self._next.clicked.connect(self.next_step)
        row.addWidget(self._next)
        return holder

    # -- skin -----------------------------------------------------------------------------

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        qt_theme.recolor(self, skin)

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> QuickLoadPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        """A step is running, or its result has not reached the page yet."""
        return self._worker.busy or bool(self._pending)

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        """Open a workspace; while a step runs, it waits for the step to end (INT-072)."""
        if self.busy:
            wanted = (workspace_id, client_id)
            if wanted == self._open_workspace():
                self._queued_workspace = None
            elif wanted != self._queued_workspace:
                self._queued_workspace = wanted
                self.message.emit(WAIT_WORKSPACE)
            return
        self._presenter.set_workspace(workspace_id, client_id)
        self._fill_target()
        self.refresh()

    def set_environment(self, environment_id: str | None, label: str) -> None:
        """Follow the tree's environment; while a step runs, it waits (INT-072)."""
        if self.busy:
            self._queued_environment = (environment_id, label)
            return
        if self._presenter.set_environment(environment_id, label):
            self._fill_target()
        self.refresh()

    def _open_workspace(self) -> tuple[str | None, str | None]:
        return self._presenter.workspace_id, self._presenter.client_id

    def _workspace_moved(self) -> bool:
        queued = self._queued_workspace
        return queued is not None and queued != self._open_workspace()

    def _environment_moved(self) -> bool:
        queued = self._queued_environment
        return queued is not None and queued[0] != self._presenter.load_environment_id

    def _apply_queued(self) -> None:
        """The changes that arrived while the step ran, the environment first so a new
        workspace starts on the tree's environment."""
        environment, self._queued_environment = self._queued_environment, None
        workspace, self._queued_workspace = self._queued_workspace, None
        if environment is not None:
            self.set_environment(*environment)
        if workspace is not None:
            self.show_workspace(*workspace)

    def start_over(self) -> None:
        if self.busy:
            return
        self._presenter.start_over()
        self._fill_target()
        self.refresh()

    def back(self) -> None:
        if self.busy:
            return
        self._presenter.back()
        if self._presenter.step is StepIndex.TARGET:
            self._fill_target()
        self.refresh()

    def next_step(self) -> None:
        if self.busy:
            return
        step = self._presenter.step
        try:
            if step is StepIndex.TARGET:
                self._choose_target()
            elif step is StepIndex.FILE:
                self._choose_file()
            elif step is StepIndex.MAP:
                version = self._presenter.save_mapping()
                self.message.emit(f"Mapping saved as version {version}.")
            elif step is StepIndex.CHECK and self._presenter.awaiting_unknown:
                if self._unknown_accept.isChecked() and self._presenter.accept_unknown():
                    self.message.emit("Unknown results accepted. The plan is drafted.")
            elif step is StepIndex.CHECK:
                self._run_check()
            else:
                self._run()
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()

    def pick_file(self) -> str:
        """Where the file is; tests replace this."""
        path, _chosen = QFileDialog.getOpenFileName(self, "Choose a file to load", "", _FILE_FILTER)
        return path

    def wait(self) -> None:
        """Wait for a running import, check or run, and its result (tests)."""
        self._worker.finish()
        QCoreApplication.processEvents()

    def shutdown(self) -> None:
        self._worker.shutdown()

    # -- steps ----------------------------------------------------------------------------

    def _fill_target(self) -> None:
        current = self._object.currentText()
        self._object.blockSignals(True)
        self._object.clear()
        self._object.addItems(list(self._presenter.objects()))
        self._object.setCurrentText(current)
        self._object.blockSignals(False)
        self._object_changed(current)

    def _object_changed(self, name: str) -> None:
        self._key.clear()
        self._key.addItems(list(self._presenter.key_fields(name.strip())))
        self._operation_changed()

    def _operation_changed(self) -> None:
        upsert = self._operation.currentData() == Operation.UPSERT.value
        self._key.setEnabled(upsert and self._key.count() > 0)

    def _choose_target(self) -> None:
        operation = Operation(self._operation.currentData())
        key = self._key.currentText() or None
        if self._presenter.choose_target(self._object.currentText(), operation, key):
            target = self._presenter.target
            if target is not None:
                self.message.emit(
                    f"Loading {target.object_name} on {self._presenter.environment_label}."
                )

    def _choose_file(self) -> None:
        path = self.pick_file()
        if not path:
            return
        job = self._presenter.import_job(Path(path))
        if self._worker.start(job):
            self._pending = "import"
            self.message.emit(f"Importing {Path(path).name}…")

    def _run_check(self) -> None:
        job = self._presenter.check_job()
        if self._worker.start(job):
            self._pending = "check"
            self.message.emit("Signing in to check the file against the org…")

    def _run(self) -> None:
        job = self._presenter.approve_and_start(
            self._typed.text(), production_acknowledged=self._ack.isChecked()
        )
        self.message.emit(f"Approved. Job {job.header.id} is sending…")
        run = self._presenter.run_job()
        if self._worker.start(run):
            self._pending = "run"

    def _job_done(self, outcome: object) -> None:
        self._worker.finish()
        pending, self._pending = self._pending, ""
        if pending in ("import", "check") and self._workspace_moved():
            said = SET_ASIDE_WORKSPACE.format(step=pending)
        elif pending == "check" and self._environment_moved():
            self._presenter.drop_check()
            said = SET_ASIDE_ENVIRONMENT
        else:
            said = self._apply(pending, outcome)
        self._settle(pending, said)

    def _apply(self, pending: str, outcome: object) -> str:
        """Take the step's result; what to say about it."""
        try:
            if pending == "import":
                self._presenter.imported(outcome)  # type: ignore[arg-type]
                return f"Imported {self._presenter.file_text}."
            if pending == "check":
                drafted = self._presenter.checked(outcome)  # type: ignore[arg-type]
                if drafted:
                    return "The check passed and the plan is drafted."
                if self._presenter.awaiting_unknown:
                    return "The check left results unknown. Read them and confirm to go on."
                return "The check found what blocks this load."
            if pending == "run" and isinstance(outcome, str):
                self._presenter.ran(outcome)
                return outcome
        except DataLoaderError as error:
            return str(error)
        return ""

    def _settle(self, pending: str, said: str) -> None:
        """Say how the step ended, show it, then apply what waited for it. A run's outcome
        is said even when Quick Load then moves to another workspace."""
        if pending == "run" and self._workspace_moved():
            said = f"{said} {RUN_MOVED}".strip()
        if said:
            self.message.emit(said)
        self.refresh()
        self._apply_queued()

    def _job_failed(self, error: object) -> None:
        self._worker.finish()
        pending, self._pending = self._pending, ""
        said = failure_text(error) if isinstance(error, BaseException) else "The step failed."
        self._settle(pending, said)

    def _field_chosen(self, source: str, box: QComboBox) -> None:
        value = box.currentText()
        try:
            self._presenter.set_field(source, None if value == NOT_MAPPED else value)
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()

    def _accept_toggled(self) -> None:
        self.refresh()

    def _typed_changed(self) -> None:
        self._show_run_button(self._presenter.approval())

    def _ack_changed(self) -> None:
        """Unticking cancels what was typed; the code box opens only once it's ticked."""
        if not self._ack.isChecked():
            self._typed.clear()
        self.refresh()

    # -- painting -------------------------------------------------------------------------

    def refresh(self) -> None:
        p = self._presenter
        step = p.step
        self._context.setText(p.context_text())
        blocked = p.blocked
        self._banner.setVisible(blocked is not None)
        if blocked is not None:
            self._banner_chip.setText(blocked.title)
            _chip(self._banner_chip, "warning")
            self._banner_text.setText(blocked.text)
        note = p.tree_note
        self._tree_note.setText(note)
        self._tree_note.setVisible(bool(note))
        for label, view in zip(self._steps, p.steps(), strict=True):
            mark = "✓" if view.state == "done" else str(view.number)
            label.setText(f"{mark}  {view.name}")
            label.setAccessibleName(f"Step {view.number}, {view.name}, {view.state}")
            _chip(label, {"done": "success", "current": "info"}.get(view.state, "neutral"))
        self._hint.setText(_STEP_HINTS[step])
        self._stack.setCurrentIndex(int(step))
        self._fill_file()
        if p.plan is None:
            if self._typed.text():
                self._typed.clear()
            self._ack.setChecked(False)
        if step is StepIndex.MAP:
            self._fill_map()
        if step in (StepIndex.CHECK, StepIndex.RUN):
            self._fill_check()
        approval = p.approval()
        if step is StepIndex.RUN:
            self._fill_run(approval)
        self._back.setEnabled(step is not StepIndex.TARGET and not self.busy and p.job is None)
        self._over.setEnabled(not self.busy)
        running = step is StepIndex.RUN
        self._next.setVisible(not running)
        self._run_button.setText(p.run_label())
        if running:
            self._show_run_button(approval)
        else:
            awaiting = p.awaiting_unknown
            self._next.setText(UNKNOWN_CONTINUE if awaiting else _NEXT_WORDS[step])
            components.set_icon(self._next, "arrow-right" if awaiting else _NEXT_ICONS[step])
            qt_theme.recolor(self._next, self._skin)
            self._next.setEnabled(
                not self.busy
                and p.workspace_id is not None
                and blocked is None
                and (not awaiting or self._unknown_accept.isChecked())
            )

    def _fill_file(self) -> None:
        text = self._presenter.file_text
        self._file.setText(text or "No file chosen yet.")

    def _fill_map(self) -> None:
        rows = self._presenter.map_rows()
        choices = [NOT_MAPPED, *self._presenter.field_choices()]
        self._map_summary.setText(self._presenter.map_summary())
        self._map.setRowCount(len(rows))
        for index, row in enumerate(rows):
            source = QTableWidgetItem(row.source)
            source.setToolTip(row.source)
            self._map.setItem(index, 0, source)
            box = components.named(QComboBox(), f"qlField_{index}", f"Field for {row.source}")
            box.addItems(choices)
            if row.mapped and row.target not in choices:
                box.addItem(row.target)
            box.setCurrentText(row.target)
            box.currentTextChanged.connect(
                lambda _text, s=row.source, b=box: self._field_chosen(s, b)
            )
            self._map.setCellWidget(index, 1, box)
            self._fill_parent(index, row.source)

    def _fill_parent(self, index: int, source: str) -> None:
        """The Match parent by box on a lookup row; a dash elsewhere (INT-116)."""
        choices = self._presenter.parent_choices(source)
        if not choices:
            self._map.removeCellWidget(index, 2)
            dash = QTableWidgetItem("\u2013")
            dash.setToolTip("Only a lookup field matches a parent")
            self._map.setItem(index, 2, dash)
            return
        box = components.named(QComboBox(), f"qlParent_{index}", f"How {source} finds its parent")
        for words, value in choices:
            box.addItem(words, value)
        box.setCurrentIndex(max(0, box.findData(self._presenter.parent_value(source))))
        box.currentIndexChanged.connect(lambda _i, s=source, b=box: self._parent_chosen(s, b))
        self._map.setCellWidget(index, 2, box)

    def _parent_chosen(self, source: str, box: QComboBox) -> None:
        value = box.currentData()
        if isinstance(value, str):
            self._presenter.set_parent_key(source, value)
        self.refresh()

    def _fill_check(self) -> None:
        p = self._presenter
        _clear(self._tiles)
        tiles = p.tiles()
        for index, tile in enumerate(tiles):
            cell = components.card(f"qlTile_{tile.key}", tile.caption)
            inner = QVBoxLayout(cell)
            inner.setContentsMargins(SPACING["s"], SPACING["s"], SPACING["s"], SPACING["s"])
            inner.setSpacing(2)
            inner.addWidget(components.label(tile.caption, f"qlTileCaption_{tile.key}", "muted"))
            value = components.label(tile.value, f"qlTileValue_{tile.key}")
            value.setProperty("chip", TONE_NAMES[tile.tone])
            inner.addWidget(value, 0, Qt.AlignmentFlag.AlignLeft)
            self._tiles.addWidget(cell, index // 3, index % 3)
            cell.show()
        _clear(self._reasons)
        reasons = p.reasons()
        for index, reason in enumerate(reasons):
            line = _label(reason, f"qlReason_{index}")
            self._reasons.addWidget(line)
            line.show()
        self._reasons_card.setVisible(bool(reasons))
        _clear(self._unknown)
        awaiting = p.awaiting_unknown
        for index, text in enumerate(p.unknowns() if awaiting else ()):
            line = _label(text, f"qlUnknownLine_{index}")
            self._unknown.addWidget(line)
            line.show()
        if not awaiting and self._unknown_accept.isChecked():
            self._unknown_accept.blockSignals(True)
            self._unknown_accept.setChecked(False)
            self._unknown_accept.blockSignals(False)
        self._unknown_card.setVisible(awaiting)
        _clear(self._advice)
        for index, (tone, word, text, rules) in enumerate(p.advisor_lines()):
            holder = components.named(QWidget(), f"qlAdviceLine_{index}")
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(SPACING["s"])
            chip = components.label(word, f"qlAdviceState_{index}")
            chip.setProperty("chip", TONE_NAMES[tone])
            row.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(_label(text, f"qlAdviceText_{index}"), 1)
            row.addWidget(_label(rules, f"qlAdviceRules_{index}", "small"), 0)
            self._advice.addWidget(holder)
            holder.show()
        self._check_empty.setVisible(not tiles)

    def _fill_run(self, approval: ApprovalView | None) -> None:
        for layout in (self._summary, self._safeguards, self._settings, self._warnings):
            _clear(layout)
        self._execution.setText(approval.execution if approval is not None else "")
        if approval is None:
            return
        for row, line in enumerate(approval.summary):
            self._summary.addWidget(
                components.label(line.caption, f"qlSumCaption_{row}", "muted"), row, 0
            )
            value = _label(line.value, f"qlSumValue_{row}")
            self._summary.addWidget(value, row, 1)
        self._summary.setColumnStretch(1, 1)
        for index, guard in enumerate(approval.safeguards):
            chip = components.label(guard.text, f"qlGuard_{index}")
            chip.setProperty("chip", TONE_NAMES[guard.tone])
            self._safeguards.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        for index, text in enumerate(approval.settings):
            self._settings.addWidget(_label(text, f"qlSetting_{index}", "small"))
        for index, text in enumerate(approval.warnings):
            self._warnings.addWidget(_label(text, f"qlWarning_{index}"))
        self._warnings_card.setVisible(bool(approval.warnings))
        self._type_line.setText(f"Type {approval.phrase} to approve")
        self._ack.setVisible(approval.production)
        self._ack_note.setVisible(approval.production)
        self._ack_note.setText(approval.production_note)
        outcome = self._presenter.outcome
        job = self._presenter.job
        self._outcome.setText(
            outcome or (f"Job {job.header.id} started. Jobs shows the outcome." if job else "")
        )
        self._outcome.setVisible(bool(self._outcome.text()))
        acknowledged = self._ack.isChecked() or not approval.production
        self._ack.setEnabled(job is None and approval.can_run)
        self._typed.setEnabled(job is None and approval.can_run and acknowledged)

    def _show_run_button(self, approval: ApprovalView | None) -> None:
        if approval is None:
            self._run_button.setEnabled(False)
            return
        typed_ok = self._presenter.typed_matches(
            self._typed.text(), acknowledged=self._ack.isChecked()
        )
        started = self._presenter.job is not None
        self._run_button.setEnabled(approval.can_run and typed_ok and not self.busy and not started)
        self._run_reason.setText(approval.reason)
        self._run_reason.setVisible(bool(approval.reason))
        self._run_button.setToolTip(
            approval.reason
            or ("" if typed_ok else _approve_hint(approval.production, self._ack.isChecked()))
        )


def _approve_hint(production: bool, acknowledged: bool) -> str:
    if production and not acknowledged:
        return f"Tick {PRODUCTION_ACK}, then type the code"
    return "Type the code to approve"


__all__ = ["QuickLoadPage"]
