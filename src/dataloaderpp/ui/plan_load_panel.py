"""Plan this load (INT-088): the Load step's panel for a table Validate handed on.

Validate's Continue to Load keeps the clean rows as a new table and opens this panel with
it and the mapping version the checks ran against. The panel runs Quick Load's own check
(signed in, read-only, on a worker), shows the plan, its safeguards and settings, and asks
for the typed approval. The step footer's Run, where Continue sits on the other steps,
approves by that code and hands the job to the same runner as `dlpp run`. Nothing is sent
before the typed approval (a production target asks for an acknowledgement first, INT-148),
and the rows left out stay out.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QCoreApplication, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.ui import components
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.quick_load_view import (
    APPROVAL_NOTE,
    PRODUCTION_ACK,
    SENT_NOTE,
    TONE_NAMES,
    UNKNOWN_ACCEPT,
    UNKNOWN_CONTINUE,
    ApprovalView,
    QuickLoadPresenter,
    StepIndex,
)
from dataloaderpp.ui.settings_view import DELETE_JOB_DATA, locked_delete_note
from dataloaderpp.ui.skins import SPACING
from dataloaderpp.ui.validation_view import HandOff
from dataloaderpp.ui.workers import Worker

#: The footer's note while the plan waits on the typed approval (the mockup's words).
NOTHING_SENT: Final = "Nothing is sent until you type the approval and press Run."
#: How the plan's warnings chip ends ("1 warning to review"), as quick_load_view words it.
WARNINGS_CHIP: Final = "to review"
TO_CHECK: Final = (
    "Check signs in to the target, read-only, and checks the rows, the API budget and the "
    "load settings. Then the plan is frozen for your approval."
)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def _setting(text: str, name: str) -> QWidget:
    """A load setting as a line of text; the job data delete a strict workspace locks on is
    a ticked box no one can change, with the reason under it (board 44)."""
    note = locked_delete_note(text)
    if note is None:
        return _label(text, name, "small")
    holder = components.named(QWidget(), name)
    column = QVBoxLayout(holder)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    box = components.named(QCheckBox(DELETE_JOB_DATA), f"{name}Box")
    box.setChecked(True)
    box.setEnabled(False)
    column.addWidget(box)
    column.addWidget(_label(note, f"{name}Note", "small"))
    return holder


def _clear(layout: QVBoxLayout | QGridLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


class PlanLoadPanel(QFrame):
    """The plan for a validated table, over a Quick Load presenter of its own."""

    message = Signal(str)
    #: The plan's state moved: the step footer's Run follows it.
    changed = Signal()
    #: A run ended: the job's ID, so Job history can open it (INT-098).
    ran = Signal(str)

    def __init__(self, presenter: QuickLoadPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("planLoad")
        self.setAccessibleName("Plan this load")
        self.setProperty("panel", True)
        self._presenter = presenter
        self._open = False
        self._pending = ""
        self._queued: tuple[str | None, str | None] | None = None
        #: A hand-off that came while a check or run was going: it opens when that ends.
        self._queued_hand_off: HandOff | None = None
        self._warnings_folded = False
        self._worker = Worker("plan_load", self)
        self._worker.done.connect(self._job_done)
        self._worker.failed.connect(self._job_failed)
        self._build()
        self.refresh()

    # -- layout ---------------------------------------------------------------------------

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        outer.setSpacing(SPACING["s"])
        outer.addWidget(components.label("Plan this load", "planLoadTitle", "panel"))
        columns = QHBoxLayout()
        columns.setSpacing(SPACING["l"])
        left = QVBoxLayout()
        left.setSpacing(SPACING["s"])
        self._summary = QGridLayout()
        self._summary.setHorizontalSpacing(SPACING["m"])
        self._summary.setVerticalSpacing(SPACING["xs"])
        left.addLayout(self._summary)
        self._settings_title = components.label("Load settings", "planLoadSettingsTitle", "muted")
        left.addWidget(self._settings_title)
        self._settings = QVBoxLayout()
        self._settings.setSpacing(2)
        left.addLayout(self._settings)
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(SPACING["s"])
        self._state = _label("", "planLoadState")
        right.addWidget(self._state)
        self._check = components.button("Check and plan", "planLoadCheck", primary=True)
        self._check.clicked.connect(self._run_check)
        right.addWidget(self._check, 0, Qt.AlignmentFlag.AlignLeft)
        self._reasons = QVBoxLayout()
        self._reasons.setSpacing(SPACING["xs"])
        right.addLayout(self._reasons)
        self._unknown = QVBoxLayout()
        self._unknown.setSpacing(SPACING["xs"])
        right.addLayout(self._unknown)
        self._accept = components.named(QCheckBox(UNKNOWN_ACCEPT), "planLoadAcceptBox")
        self._accept.toggled.connect(self._accept_toggled)
        right.addWidget(self._accept)
        self._accept_button = components.button(UNKNOWN_CONTINUE, "planLoadAccept")
        self._accept_button.clicked.connect(self._accept_unknown)
        right.addWidget(self._accept_button, 0, Qt.AlignmentFlag.AlignLeft)
        self._guards = QVBoxLayout()
        self._guards.setSpacing(SPACING["xs"])
        right.addLayout(self._guards)
        self._warnings_box = components.named(QWidget(), "planLoadWarnings")
        self._warnings_box.setAccessibleName("Warnings to review")
        warn = QVBoxLayout(self._warnings_box)
        warn.setContentsMargins(0, 0, 0, 0)
        warn.setSpacing(SPACING["xs"])
        warn.addWidget(components.label("Warnings to review", "planLoadWarningsTitle", "muted"))
        self._warnings = QVBoxLayout()
        self._warnings.setSpacing(2)
        warn.addLayout(self._warnings)
        right.addWidget(self._warnings_box)
        self._approve = components.named(QWidget(), "planLoadApprove")
        approve = QVBoxLayout(self._approve)
        approve.setContentsMargins(0, 0, 0, 0)
        approve.setSpacing(SPACING["xs"])
        approve.addWidget(_label(APPROVAL_NOTE, "planLoadApprovalNote", "small"))
        # INT-148, board 45: a production target needs this box before the code.
        self._ack = components.named(
            QCheckBox(PRODUCTION_ACK), "planLoadProductionAck", PRODUCTION_ACK
        )
        self._ack.toggled.connect(self._ack_changed)
        approve.addWidget(self._ack)
        self._ack_note = _label("", "planLoadProductionNote", "small")
        approve.addWidget(self._ack_note)
        self._type_line = _label("", "planLoadTypeLine")
        approve.addWidget(self._type_line)
        self._typed = components.named(QLineEdit(), "planLoadTyped", "Confirmation code")
        self._typed.setPlaceholderText("Type the code shown above")
        self._typed.textChanged.connect(lambda _text: self.changed.emit())
        approve.addWidget(self._typed)
        approve.addWidget(_label(SENT_NOTE, "planLoadSentNote", "small"))
        right.addWidget(self._approve)
        self._outcome = _label("", "planLoadOutcome")
        right.addWidget(self._outcome)
        right.addStretch(1)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        outer.addLayout(columns)

    # -- what the shell asks --------------------------------------------------------------

    @property
    def presenter(self) -> QuickLoadPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        return self._worker.busy

    @property
    def is_open(self) -> bool:
        """A validated table is planned here; the footer shows Run."""
        return self._open and self._presenter.from_validate

    def open_hand_off(self, handed: HandOff) -> None:
        """Validate's clean rows and mapping version, planned here. While a check or run
        is going the hand-off waits for it to end, so its result stays with the table it
        was for and a run is still reported for the job that ran."""
        if self.busy:
            self._queued_hand_off = handed
            going = "load is sending" if self._pending == "run" else "check is running"
            self.message.emit(f"A {going}. The new validated rows open here when it ends.")
            return
        self._typed.clear()
        self._ack.setChecked(False)
        self._warnings_folded = False
        self._open = True
        try:
            reached = self._presenter.plan_validated(
                handed.table, handed.mapping, handed.version, excluded=handed.excluded
            )
        except DataLoaderError as error:
            self._open = False
            self.message.emit(str(error))
            reached = False
        if reached:
            self.message.emit("The validated rows are ready to plan. Check signs in, read-only.")
        self.refresh()

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if self.busy:
            now = self._queued[0] if self._queued is not None else self._presenter.workspace_id
            if workspace_id != now:
                # A hand-off made before the switch was for the workspace left behind.
                self._queued_hand_off = None
            self._queued = (workspace_id, client_id)
            return
        if workspace_id != self._presenter.workspace_id:
            self._open = False
            self._typed.clear()
            self._ack.setChecked(False)
        self._presenter.set_workspace(workspace_id, client_id)
        self.refresh()

    def set_environment(self, environment_id: str | None, label: str) -> None:
        self._presenter.set_environment(environment_id, label)
        self.refresh()

    def run_label(self) -> str:
        return self._presenter.run_label()

    def can_run(self) -> bool:
        """Run is on only with a plan, a runner, the typed code and no job yet."""
        approval = self._presenter.approval()
        return (
            self.is_open
            and approval is not None
            and approval.can_run
            and not self.busy
            and self._presenter.job is None
            and self._presenter.typed_matches(
                self._typed.text(), acknowledged=self._ack.isChecked()
            )
        )

    def footer_note(self) -> str:
        p = self._presenter
        if p.job is not None:
            return SENT_NOTE
        approval = p.approval()
        if approval is not None and approval.reason:
            return approval.reason
        if approval is None:
            return "Check and plan first, then type the approval."
        return NOTHING_SENT

    def _ack_changed(self) -> None:
        """Unticking cancels what was typed; the code box opens only once it's ticked."""
        if not self._ack.isChecked():
            self._typed.clear()
        self.refresh()

    def run(self) -> None:
        """Approve by the typed code, then hand the job to the runner on a worker."""
        if not self.can_run():
            return
        try:
            job = self._presenter.approve_and_start(
                self._typed.text(), production_acknowledged=self._ack.isChecked()
            )
            work = self._presenter.run_job()
        except DataLoaderError as error:
            self.message.emit(str(error))
            self.refresh()
            return
        self.message.emit(f"Approved. Job {job.header.id} is sending…")
        if self._worker.start(work):
            self._pending = "run"
        self.refresh()

    def wait(self) -> None:
        """Wait for a running check or run, and its result (tests)."""
        self._worker.finish()
        QCoreApplication.processEvents()

    def shutdown(self) -> None:
        self._worker.shutdown()

    # -- the worker -----------------------------------------------------------------------

    def _run_check(self) -> None:
        try:
            job = self._presenter.check_job()
        except DataLoaderError as error:
            self.message.emit(str(error))
            return
        if self._worker.start(job):
            self._pending = "check"
            self.message.emit("Signing in to check the validated rows against the org…")
            self.refresh()

    def _job_done(self, outcome: object) -> None:
        self._worker.finish()
        pending, self._pending = self._pending, ""
        said = ""
        try:
            if pending == "check":
                drafted = self._presenter.checked(outcome)  # type: ignore[arg-type]
                if drafted:
                    said = "The check passed and the plan is frozen. Type the code to approve."
                elif self._presenter.awaiting_unknown:
                    said = "The check left results unknown. Read them and confirm to go on."
                else:
                    said = "The check found what blocks this load."
            elif pending == "run" and isinstance(outcome, str):
                self._presenter.ran(outcome)
                said = outcome
                ran = self._presenter.job
                if ran is not None:
                    self.ran.emit(ran.header.id)
        except DataLoaderError as error:
            said = str(error)
        self._settle(said)

    def _job_failed(self, error: object) -> None:
        self._worker.finish()
        self._pending = ""
        said = failure_text(error) if isinstance(error, BaseException) else "The step failed."
        self._settle(said)

    def _settle(self, said: str) -> None:
        if said:
            self.message.emit(said)
        queued, self._queued = self._queued, None
        if queued is not None:
            self.show_workspace(*queued)
        handed, self._queued_hand_off = self._queued_hand_off, None
        if handed is not None:
            self.open_hand_off(handed)
            return
        self.refresh()

    def _accept_toggled(self) -> None:
        self.refresh()

    def _accept_unknown(self) -> None:
        if not self._accept.isChecked():
            return
        try:
            self._presenter.accept_unknown()
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()

    def _toggle_warnings(self) -> None:
        self._warnings_folded = not self._warnings_folded
        self._warnings_box.setVisible(not self._warnings_folded)
        if not self._warnings_folded:
            self._scroll_to(self._warnings_box)

    def _scroll_to(self, widget: QWidget) -> None:
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(widget)
                return
            parent = parent.parentWidget()

    # -- painting -------------------------------------------------------------------------

    def _state_text(self, approval: ApprovalView | None) -> str:
        blocked = self._presenter.blocked
        if blocked is not None:
            return f"{blocked.title}. {blocked.text}"
        if self.busy and self._pending == "check":
            return "Checking…"
        return TO_CHECK if approval is None else approval.execution

    def refresh(self) -> None:
        p = self._presenter
        self.setVisible(self.is_open)
        if not self.is_open:
            self.changed.emit()
            return
        approval = p.approval()
        lines = approval.summary if approval is not None else p.plan_lines()
        _clear(self._summary)
        for row, line in enumerate(lines):
            self._summary.addWidget(
                components.label(line.caption, f"planLoadCaption_{row}", "muted"), row, 0
            )
            self._summary.addWidget(_label(line.value, f"planLoadValue_{row}"), row, 1)
        self._summary.setColumnStretch(1, 1)
        _clear(self._settings)
        settings = approval.settings if approval is not None else ()
        for index, text in enumerate(settings):
            self._settings.addWidget(_setting(text, f"planLoadSetting_{index}"))
        self._settings_title.setVisible(bool(settings))
        at_check = p.step is StepIndex.CHECK and p.blocked is None
        self._check.setVisible(at_check and not p.awaiting_unknown)
        self._check.setEnabled(not self.busy)
        self._state.setText(self._state_text(approval))
        _clear(self._reasons)
        reasons = p.reasons() if approval is None and p.check is not None else ()
        for index, reason in enumerate(reasons):
            self._reasons.addWidget(_label(reason, f"planLoadReason_{index}"))
        _clear(self._unknown)
        awaiting = p.awaiting_unknown
        for index, text in enumerate(p.unknowns() if awaiting else ()):
            self._unknown.addWidget(_label(text, f"planLoadUnknown_{index}"))
        self._accept.setVisible(awaiting)
        self._accept_button.setVisible(awaiting)
        self._accept_button.setEnabled(awaiting and self._accept.isChecked())
        _clear(self._guards)
        warnings = approval.warnings if approval is not None else ()
        for index, guard in enumerate(approval.safeguards if approval is not None else ()):
            chip: QWidget
            if warnings and guard.text.endswith(WARNINGS_CHIP):
                # INT-098: the warnings chip folds and opens the list under the chips.
                chip = components.button(guard.text, "planLoadWarningsChip")
                chip.setToolTip("Show or hide the warnings")
                chip.clicked.connect(self._toggle_warnings)
            else:
                chip = components.label(guard.text, f"planLoadGuard_{index}")
            chip.setProperty("chip", TONE_NAMES[guard.tone])
            self._guards.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        _clear(self._warnings)
        for index, text in enumerate(warnings):
            self._warnings.addWidget(_label(text, f"planLoadWarning_{index}", "small"))
        self._warnings_box.setVisible(bool(warnings) and not self._warnings_folded)
        self._approve.setVisible(approval is not None)
        if approval is not None:
            self._type_line.setText(f"Type {approval.phrase} to approve")
            self._ack.setVisible(approval.production)
            self._ack_note.setVisible(approval.production)
            self._ack_note.setText(approval.production_note)
            self._ack.setEnabled(p.job is None and approval.can_run)
            acknowledged = self._ack.isChecked() or not approval.production
            self._typed.setEnabled(p.job is None and approval.can_run and acknowledged)
        job = p.job
        outcome = p.outcome or (
            f"Job {job.header.id} started. Past jobs below show the outcome." if job else ""
        )
        self._outcome.setText(outcome)
        self._outcome.setVisible(bool(outcome))
        self.changed.emit()


__all__ = ["NOTHING_SENT", "PlanLoadPanel"]
