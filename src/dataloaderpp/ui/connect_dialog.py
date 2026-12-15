"""The Connect and Rebind dialogs and the controller that runs their sign-ins (INT-023).

Laid out as mockup 04 (docs/diagrams/mockups/04-connect-verify.md). Every sign-in, test,
rebind and disconnect runs on ``ConnectionController``'s worker, never on the window's
thread (GUI-04). The controller outlives the dialogs: closing a dialog while a browser
sign-in waits answers its questions with a no, and a sign-in that still finishes after
Cancel is removed and its token revoked. There is no password or token field (CON-13); the
consumer key is the External Client App's public client ID and is never kept.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication, QMouseEvent, QShowEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.application.environments import SignInOutcome
from dataloaderpp.core.bindings import OrgIdentity
from dataloaderpp.ui import components, icons
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.components import BUTTON_ICON, ICON_PROPERTY
from dataloaderpp.ui.connect_view import (
    ADMIN_NOTE,
    CANCELLED,
    METHODS,
    ConnectPresenter,
    Method,
    StepState,
    StepTrack,
    bind_explanation,
    org_facts,
    org_match,
    rebind_text,
    same_org,
    sign_in_steps,
    step_icon,
    technical_details,
)
from dataloaderpp.ui.skins import SPACING, Skin, step_colors
from dataloaderpp.ui.theme import PAGE_MARK_ICON
from dataloaderpp.ui.workers import Worker

WAITING: Final = "↻ Connecting… waiting for your browser"
WORKING: Final = "↻ Connecting…"
CANCELLING: Final = (
    "Cancelling. If your browser is still on the sign-in page, close that tab; nothing is kept."
)
BUSY: Final = "Another sign-in or test is still running. Try again when it finishes."


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


class ConnectionController(QObject):
    """Runs one connect, test, rebind or disconnect at a time on a worker thread."""

    #: A leaf's connection state changed; its environment ID.
    changed = Signal(str)
    #: A short message for the status bar.
    message = Signal(str)
    #: A job ended: its environment ID and whether it succeeded.
    finished = Signal(str, bool)

    def __init__(self, presenter: ConnectPresenter, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._presenter = presenter
        self._worker = Worker("connections", self)
        self._worker.done.connect(self._done)
        self._worker.failed.connect(self._failed)
        self._cancel = threading.Event()
        self._job: tuple[str, Callable[[object], str], str] | None = None
        self._errors: dict[str, str] = {}

    @property
    def presenter(self) -> ConnectPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        """True from the start of a job until its result is shown in the window."""
        return self._worker.busy or self._job is not None

    def error_kind(self, environment_id: str) -> str | None:
        """The kind of error the last job on this leaf ended with (INT-061's technical
        details): the error's class name only, never what it carried."""
        return self._errors.get(environment_id)

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def ask[T](self, question: Callable[[], T], default: T) -> T:
        """A question from the running job to the person, unless they cancelled."""
        if self._cancel.is_set():
            return default
        return self._worker.ask(question, default)

    def _start(
        self,
        environment_id: str,
        job: Callable[[], object],
        finish: Callable[[object], str],
        verb: str,
    ) -> bool:
        if self.busy:
            self.message.emit(BUSY)
            return False
        self._cancel.clear()
        self._errors.pop(environment_id, None)
        self._job = (environment_id, finish, verb)
        if not self._worker.start(job):
            self._job = None  # the window is closing
            return False
        return True

    def connect_leaf(
        self,
        environment_id: str,
        method: Method,
        *,
        alias: str = "",
        consumer_key: str = "",
        my_domain: str = "",
        prompt: object,
        confirm: Callable[[OrgIdentity], bool],
    ) -> bool:
        """Sign in to a leaf; ``confirm`` runs on the window's thread for a first binding."""
        presenter = self._presenter

        def confirm_here(identity: OrgIdentity) -> bool:
            return self.ask(lambda: confirm(identity), default=False)

        def job() -> object:
            return presenter.connect(
                environment_id,
                method,
                alias=alias,
                consumer_key=consumer_key,
                my_domain=my_domain,
                prompt=prompt,  # type: ignore[arg-type]
                confirm=confirm_here,
            )

        def finish(outcome: object) -> str:
            assert isinstance(outcome, SignInOutcome)  # noqa: S101 - the job's own result
            if self._cancel.is_set():
                presenter.discard(outcome.profile_id)
                presenter.book.cancelled(environment_id)
                return CANCELLED
            presenter.book.connected(outcome)
            return presenter.book.leaf(environment_id).message

        if not self._start(environment_id, job, finish, "connect"):
            return False
        presenter.book.connecting(environment_id)
        self.changed.emit(environment_id)
        return True

    def test(self, environment_id: str, profile_id: str | None = None) -> bool:
        presenter = self._presenter

        def finish(test: object) -> str:
            presenter.book.tested(test)  # type: ignore[arg-type]
            return presenter.book.leaf(environment_id).message

        return self._start(
            environment_id, lambda: presenter.test(environment_id, profile_id), finish, "test"
        )

    def disconnect_leaf(self, environment_id: str) -> bool:
        presenter = self._presenter

        def finish(_count: object) -> str:
            presenter.book.disconnected(environment_id)
            return presenter.book.leaf(environment_id).message

        return self._start(
            environment_id, lambda: presenter.disconnect(environment_id), finish, "disconnect"
        )

    def rebind(
        self, environment_id: str, profile_id: str, confirm: Callable[[OrgIdentity], bool]
    ) -> bool:
        presenter = self._presenter

        def job() -> object:
            return presenter.rebind(
                profile_id, lambda identity: self.ask(lambda: confirm(identity), default=False)
            )

        def finish(outcome: object) -> str:
            presenter.book.rebound(outcome)  # type: ignore[arg-type]
            return presenter.book.leaf(environment_id).message

        return self._start(environment_id, job, finish, "rebind")

    def cancel(self) -> None:
        """Stop asking the person anything; a sign-in that still finishes is removed."""
        self._cancel.set()

    def _done(self, outcome: object) -> None:
        self._worker.finish()
        job, self._job = self._job, None
        if job is None:
            return
        environment_id, finish, _verb = job
        try:
            words = finish(outcome)
        except Exception as error:  # noqa: BLE001 - a failed clean-up is worded like any failure
            self._failed_for(environment_id, error)
            return
        self.changed.emit(environment_id)
        self.message.emit(words)
        self.finished.emit(environment_id, not self._cancel.is_set())

    def _failed(self, error: object) -> None:
        self._worker.finish()
        job, self._job = self._job, None
        if job is None:
            return
        self._failed_for(job[0], error if isinstance(error, BaseException) else RuntimeError())

    def _failed_for(self, environment_id: str, error: BaseException) -> None:
        book = self._presenter.book
        if self._cancel.is_set():
            book.cancelled(environment_id)
        else:
            book.failed(environment_id, error)
            self._errors[environment_id] = type(error).__name__
        self.changed.emit(environment_id)
        self.message.emit(book.leaf(environment_id).message)
        self.finished.emit(environment_id, False)

    def shutdown(self) -> None:
        self._cancel.set()
        self._worker.shutdown()


class _Prompt:
    """The browser sign-in's prompt, answered by the Connect dialog while it is open."""

    def __init__(self, dialog: ConnectDialog) -> None:
        self._dialog: ConnectDialog | None = dialog

    def drop(self) -> None:
        self._dialog = None

    def show(self, url: str, *, opened: bool) -> None:
        dialog = self._dialog
        if dialog is not None:
            dialog.controller.ask(lambda: dialog.show_address(url, opened=opened), None)

    def ask_redirect(self) -> str | None:
        dialog = self._dialog
        if dialog is None:
            return None
        return dialog.controller.ask(dialog.ask_redirect, None)


class _MethodCard(QFrame):
    """One way to sign in, as a card: a click anywhere on an enabled card picks it."""

    def __init__(self, radio: QRadioButton, name: str) -> None:
        super().__init__()
        components.named(self, name)
        self.setProperty("panel", True)
        self.setProperty("methodCard", True)
        self.setProperty("selected", False)
        self._radio = radio

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.isEnabled() and event.button() is Qt.MouseButton.LeftButton:
            self._radio.setChecked(True)
            self._radio.setFocus()
        super().mousePressEvent(event)


def _icon_label(icon: str, name: str, *, mark: bool = False) -> QLabel:
    made = components.label("", name)
    made.setProperty("pageMark" if mark else "inlineIcon", True)
    made.setProperty(ICON_PROPERTY, icon)
    size = PAGE_MARK_ICON if mark else BUTTON_ICON
    made.setFixedSize(size + 4, size + 4)
    made.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return made


def _header(icon: str, mark_name: str, title: QLabel, under: QLabel | None) -> QHBoxLayout:
    """The dialog's head: the mark, the title and the line under it."""
    row = QHBoxLayout()
    row.setSpacing(SPACING["m"])
    row.addWidget(_icon_label(icon, mark_name, mark=True), 0, Qt.AlignmentFlag.AlignTop)
    words = QVBoxLayout()
    words.setSpacing(SPACING["xs"])
    words.addWidget(title)
    if under is not None:
        words.addWidget(under)
    row.addLayout(words, 1)
    return row


def _window_skin(widget: QWidget) -> Skin | None:
    """The skin of the window a dialog belongs to, to draw its icons in."""
    parent = widget.parentWidget()
    while parent is not None:
        skin = getattr(parent, "skin", None)
        if isinstance(skin, Skin):
            return skin
        parent = parent.parentWidget()
    return None


def _fit(dialog: QDialog) -> None:
    """Grow or shrink the dialog to what its shown state needs, keeping its width."""
    layout = dialog.layout()
    if layout is None:
        return
    layout.activate()
    width = dialog.width()
    height = (
        layout.totalHeightForWidth(width)
        if layout.hasHeightForWidth()
        else layout.totalSizeHint().height()
    )
    dialog.resize(width, max(height, layout.totalMinimumSize().height()))


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


_METHOD_ICONS: Final = {
    Method.BROWSER: "shield-check",
    Method.SF_CLI: "server",
    Method.JWT: "file-text",
}
_CONNECT: Final = "Connect and verify"
_TRY_AGAIN: Final = "Try again"


class ConnectDialog(QDialog):
    """Connect one environment leaf, in one state at a time (INT-061): pick how to sign in,
    watch the steps while it verifies, or see where it stopped and why."""

    def __init__(
        self,
        controller: ConnectionController,
        environment_id: str,
        crumb: str,
        declared: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("connectDialog")
        self.setWindowTitle(f"Connect {crumb}")
        self.setMinimumWidth(560)
        self._controller = controller
        self._environment_id = environment_id
        self._crumb = crumb
        self._prompt = _Prompt(self)
        self._running = False
        self._skin: Skin | None = None
        self._track = StepTrack(Method.BROWSER)
        controller.finished.connect(self._finished)
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["l"], SPACING["l"], SPACING["l"], SPACING["l"])
        column.setSpacing(SPACING["m"])
        column.addLayout(
            _header(
                "key-round",
                "connectMark",
                _label(f"Connect {crumb}", "connectTitle", "title"),
                _label(declared, "connectDeclared", "muted"),
            )
        )
        column.addWidget(self._choose_panel())
        self._confirm_loop: QEventLoop | None = None
        self._confirmed = False
        self._org_id = ""
        column.addWidget(self._steps_panel())
        self._confirm = self._confirm_panel()
        self._confirm.setHidden(True)
        column.addWidget(self._confirm)
        column.addWidget(self._result_panel())
        column.addStretch(1)
        bar = QHBoxLayout()
        self._back = components.button("Back to sign-in options", "connectBack", flat=True)
        self._back.clicked.connect(self.back)
        bar.addWidget(self._back)
        bar.addStretch(1)
        self._cancel = components.button("Cancel", "connectCancel")
        self._cancel.clicked.connect(self._cancel_clicked)
        self._go = components.button(_CONNECT, "connectGo", primary=True)
        self._go.setDefault(True)
        self._go.clicked.connect(self.start)
        bar.addWidget(self._cancel)
        bar.addWidget(self._go)
        column.addLayout(bar)
        for field in (self._key, self._domain, self._alias):
            field.textChanged.connect(lambda _text: self._update())
        self._show_state("choose")
        self._update()

    @property
    def controller(self) -> ConnectionController:
        return self._controller

    # The three states

    def _choose_panel(self) -> QWidget:
        """How to sign in: one card for each method, the picked card's fields on it."""
        panel = components.named(QWidget(), "connectChoose")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["s"])
        column.addWidget(_label("How do you want to sign in?", "connectQuestion", "heading"))
        self._methods = QButtonGroup(self)
        self._fields: dict[Method, QWidget] = {}
        self._cards: dict[Method, _MethodCard] = {}
        for index, choice in enumerate(METHODS):
            value = choice.method.value
            radio = components.named(QRadioButton(choice.title), f"method_{value}")
            radio.setEnabled(choice.enabled)
            radio.setProperty("unavailable", not choice.enabled)
            self._methods.addButton(radio, index)
            card = _MethodCard(radio, f"methodCard_{value}")
            card.setEnabled(choice.enabled)
            self._cards[choice.method] = card
            inside = QVBoxLayout(card)
            inside.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
            inside.setSpacing(SPACING["xs"])
            top = QHBoxLayout()
            top.setSpacing(SPACING["s"])
            top.addWidget(_icon_label(_METHOD_ICONS[choice.method], f"methodIcon_{value}"))
            top.addWidget(radio)
            top.addStretch(1)
            if not choice.enabled:
                chip = components.label("V1", f"methodChip_{value}")
                chip.setProperty("chip", "neutral")
                top.addWidget(chip)
            inside.addLayout(top)
            hint = _label(choice.hint, f"hint_{value}", "muted")
            hint.setProperty("unavailable", not choice.enabled)
            hint.setContentsMargins(BUTTON_ICON + 4 + SPACING["s"], 0, 0, 0)
            inside.addWidget(hint)
            fields = self._method_fields(choice.method)
            if fields is not None:
                self._fields[choice.method] = fields
                inside.addWidget(fields)
            column.addWidget(card)
        self._methods.button(0).setChecked(True)
        self._methods.idToggled.connect(lambda _id, _on: self._update())
        self._problem = _label("", "connectProblem", "warning")
        self._problem.setHidden(True)
        column.addWidget(self._problem)
        return panel

    def _steps_panel(self) -> QFrame:
        """The sign-in's steps, each with its mark, and the line on what it waits for."""
        panel = components.card("connectSteps", "Sign-in steps")
        column = QVBoxLayout(panel)
        column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        column.setSpacing(SPACING["s"])
        self._progress = _label("", "connectProgress", "muted")
        column.addWidget(self._progress)
        self._step_rows: list[tuple[QFrame, QLabel, QLabel]] = []
        for index in range(max(len(sign_in_steps(m)) for m in Method)):
            row = components.named(QFrame(), f"step_{index}")
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(SPACING["s"])
            mark = components.label("", f"step_{index}_icon")
            mark.setFixedSize(BUTTON_ICON + 4, BUTTON_ICON + 4)
            text = components.label("", f"step_{index}_text")
            line.addWidget(mark)
            line.addWidget(text, 1)
            column.addWidget(row)
            self._step_rows.append((row, mark, text))
        self._address = _label("", "connectAddress", "muted")
        self._address.setHidden(True)
        column.addWidget(self._address)
        return panel

    def _result_panel(self) -> QFrame:
        """Where the sign-in stopped: the words, the admin note and the technical details."""
        panel = components.card("connectResultCard", "Why it stopped")
        panel.setProperty("tone", "warning")
        self._result_card = panel
        column = QVBoxLayout(panel)
        column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        column.setSpacing(SPACING["s"])
        top = QHBoxLayout()
        top.setSpacing(SPACING["s"])
        top.addWidget(
            _icon_label("triangle-alert", "connectResultIcon"), 0, Qt.AlignmentFlag.AlignTop
        )
        self._result = _label("", "connectResult")
        top.addWidget(self._result, 1)
        column.addLayout(top)
        actions = QHBoxLayout()
        self._admin = components.button("What to send your admin", "adminNoteButton", flat=True)
        self._admin.setHidden(True)
        self._admin.clicked.connect(self._copy_admin_note)
        self._details_toggle = components.button(
            "Technical details", "detailsToggle", flat=True, icon="chevron-down"
        )
        self._details_toggle.clicked.connect(self._toggle_details)
        actions.addWidget(self._admin)
        actions.addWidget(self._details_toggle)
        actions.addStretch(1)
        column.addLayout(actions)
        self._details = _label("", "connectDetails", "small")
        self._details.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._details.setHidden(True)
        column.addWidget(self._details)
        return panel

    def _show_state(self, state: str) -> None:
        """``choose``, ``verifying`` or ``stopped``; only that state's parts are shown."""
        self._state = state
        self.findChild(QWidget, "connectChoose").setHidden(state != "choose")  # type: ignore[union-attr]
        self.findChild(QFrame, "connectSteps").setHidden(state == "choose")  # type: ignore[union-attr]
        self._result_card.setHidden(state != "stopped")
        if state != "stopped":
            self._details.setHidden(True)
        self._back.setHidden(state != "stopped")
        self._go.setHidden(state == "verifying")
        self._go.setText(_TRY_AGAIN if state == "stopped" else _CONNECT)
        self._paint_steps()
        _fit(self)

    def back(self) -> None:
        """From where it stopped back to the sign-in options."""
        if self._running:
            return
        self._track.reset()
        self._show_state("choose")
        self._update()

    def _toggle_details(self) -> None:
        self._details.setHidden(not self._details.isHidden())
        _fit(self)

    def _paint_steps(self) -> None:
        """Each step's words and mark in the skin: done in green, the one in progress in the
        accent, a stop in amber, the rest muted."""
        steps, states = self._track.steps, self._track.states
        skin = self._skin
        colors = step_colors(skin) if skin is not None else None
        for index, (row, mark, text) in enumerate(self._step_rows):
            shown = index < len(steps)
            row.setHidden(not shown)
            if not shown:
                continue
            state = states[index]
            row.setProperty("state", state.value)
            text.setText(steps[index].text)
            text.setProperty("role", "muted" if state is StepState.WAITING else None)
            text.setProperty("stepActive", state is StepState.ACTIVE)
            _repolish(text)
            if colors is not None:
                mark.setPixmap(icons.pixmap(step_icon(state), colors[state.value], BUTTON_ICON))

    # Skin

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        qt_theme.recolor(self, skin)
        self._paint_steps()

    def showEvent(self, event: QShowEvent) -> None:
        skin = _window_skin(self)
        if skin is not None and skin is not self._skin:
            self.set_skin(skin)
        super().showEvent(event)
        _fit(self)

    # The org confirmation (ENV-11)

    def _confirm_panel(self) -> QWidget:
        """The first-bind question, inside this dialog rather than a second window: the org
        the sign-in reached, its ID to copy, and a box to type it back (ENV-11)."""
        panel = components.card("orgConfirm", "Confirm the org")
        column = QVBoxLayout(panel)
        column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        column.setSpacing(SPACING["s"])
        column.addWidget(_label("Bind this environment to an org?", "orgConfirmTitle", "heading"))
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        form = QFormLayout()
        form.setVerticalSpacing(SPACING["s"])
        row = QHBoxLayout()
        self._org_shown = components.named(QLineEdit(), "orgIdShown", "Org ID the sign-in reached")
        self._org_shown.setReadOnly(True)
        self._org_shown.setFont(mono)
        copy = components.button("Copy", "orgIdCopy", flat=True)
        copy.clicked.connect(self._copy_org)
        row.addWidget(self._org_shown, 1)
        row.addWidget(copy)
        form.addRow("Org ID", row)
        self._org_facts: dict[str, QLabel] = {}
        for name in ("Type", "Edition", "Instance"):
            fact = _label("", f"orgFact{name}")
            self._org_facts[name] = fact
            form.addRow(name, fact)
        column.addLayout(form)
        self._bind_why = _label("", "orgConfirmWhy", "muted")
        column.addWidget(self._bind_why)
        self._org_typed = components.named(QLineEdit(), "orgIdTyped", "Type the org ID")
        self._org_typed.setFont(mono)
        self._org_typed.setPlaceholderText("Type or paste the org ID")
        self._org_typed.textChanged.connect(self._org_typed_changed)
        self._org_typed.returnPressed.connect(lambda: self._answer_confirm(True))
        column.addWidget(self._org_typed)
        self._org_match = _label("", "orgIdMatch", "muted")
        self._org_match.setHidden(True)
        column.addWidget(self._org_match)
        bar = QHBoxLayout()
        bar.addStretch(1)
        refuse = components.button("Not this org", "orgRefuse")
        refuse.clicked.connect(lambda: self._answer_confirm(False))
        self._bind = components.button("Bind to this org", "orgBind", primary=True)
        self._bind.setEnabled(False)
        self._bind.clicked.connect(lambda: self._answer_confirm(True))
        bar.addWidget(refuse)
        bar.addWidget(self._bind)
        column.addLayout(bar)
        return panel

    def _copy_org(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._org_id)

    def _org_typed_changed(self, text: str) -> None:
        ok, words = org_match(text, self._org_id)
        self._bind.setEnabled(ok)
        self._org_match.setText(words)
        self._org_match.setProperty("role", "success" if ok else "warning")
        self._org_match.setHidden(not words)
        _repolish(self._org_match)

    def _answer_confirm(self, yes: bool) -> None:
        if yes and not org_match(self._org_typed.text(), self._org_id)[0]:
            return
        self._confirmed = yes
        loop = self._confirm_loop
        if loop is not None:
            loop.quit()

    def _method_fields(self, method: Method) -> QWidget | None:
        indent = BUTTON_ICON + 4 + SPACING["s"]
        if method is Method.BROWSER:
            box = components.named(QWidget(), "browserFields")
            form = QFormLayout(box)
            form.setContentsMargins(indent, SPACING["xs"], 0, 0)
            self._key = components.named(QLineEdit(), "consumerKey", "Consumer key")
            self._key.setPlaceholderText("From the client's External Client App")
            self._domain = components.named(QLineEdit(), "myDomain", "My Domain (optional)")
            self._domain.setPlaceholderText("Optional, for example acme.my.salesforce.com")
            form.addRow("Consumer key", self._key)
            form.addRow("My Domain", self._domain)
            return box
        if method is Method.SF_CLI:
            box = components.named(QWidget(), "sfCliFields")
            form = QFormLayout(box)
            form.setContentsMargins(indent, SPACING["xs"], 0, 0)
            self._alias = components.named(QLineEdit(), "sfAlias", "Alias")
            self._alias.setPlaceholderText("The sf alias or username")
            form.addRow("Alias", self._alias)
            return box
        return None

    def method(self) -> Method:
        return METHODS[self._methods.checkedId()].method

    def set_method(self, method: Method) -> None:
        index = next(i for i, choice in enumerate(METHODS) if choice.method is method)
        self._methods.button(index).setChecked(True)

    def _update(self) -> None:
        chosen = self.method()
        for method, card in self._cards.items():
            if card.property("selected") is not (method is chosen):
                card.setProperty("selected", method is chosen)
                _repolish(card)
        for method, fields in self._fields.items():
            fields.setHidden(method is not chosen)
            fields.setEnabled(not self._running)
        problem = self._controller.presenter.problem(
            chosen, alias=self._alias.text(), consumer_key=self._key.text()
        )
        self._go.setEnabled(problem is None and not self._running)
        self._go.setToolTip(problem or "")

    # Connecting

    def start(self) -> None:
        """Connect and verify, on the controller's worker."""
        chosen = self.method()
        problem = self._controller.presenter.problem(
            chosen, alias=self._alias.text(), consumer_key=self._key.text()
        )
        if problem is not None:
            self._show(self._problem, problem)
            return
        started = self._controller.connect_leaf(
            self._environment_id,
            chosen,
            alias=self._alias.text(),
            consumer_key=self._key.text(),
            my_domain=self._domain.text(),
            prompt=self._prompt,
            confirm=self._confirm_step,
        )
        if not started:
            self._show(self._problem, BUSY)
            return
        self._running = True
        self._problem.setHidden(True)
        self._address.setHidden(True)
        self._admin.setHidden(True)
        self._track = StepTrack(chosen)
        self._track.start()
        self._show(self._progress, WAITING if chosen is Method.BROWSER else WORKING)
        self._show_state("verifying")
        self._update()

    def _confirm_step(self, identity: OrgIdentity) -> bool:
        """The sign-in reached an org: mark the step, then ask (tests replace the asking)."""
        self._track.org_reached()
        self._paint_steps()
        yes = self.ask_confirm(identity)
        if yes:
            self._track.confirmed()
            self._paint_steps()
        return yes

    def _show(self, label: QLabel, text: str) -> None:
        label.setText(text)
        label.setHidden(not text)

    def show_address(self, url: str, *, opened: bool) -> None:
        """The browser step is done; the address is shown only when no browser opened."""
        self._track.browser_opened()
        self._paint_steps()
        self._show(self._progress, WORKING)
        if not opened:
            self._show(
                self._address,
                f"No browser opened. Open this address to sign in:\n{url}",
            )

    def _finished(self, environment_id: str, ok: bool) -> None:
        if environment_id != self._environment_id or not self._running:
            return
        self._running = False
        self._progress.setHidden(True)
        self._address.setHidden(True)
        leaf = self._controller.presenter.book.leaf(environment_id)
        if ok:
            self._track.finish()
            self._prompt.drop()
            self.accept()
            return
        self._track.stop()
        self._show(self._result, leaf.message)
        self._admin.setHidden(not leaf.blocked_app)
        rows = technical_details(self.method(), leaf, self._controller.error_kind(environment_id))
        self._details.setText("\n".join(f"{name}: {value}" for name, value in rows))
        self._show_state("stopped")
        self._update()

    def _cancel_clicked(self) -> None:
        if self._running:
            self._controller.cancel()
            self._show(self._progress, CANCELLING)
        self._prompt.drop()
        self.reject()

    def reject(self) -> None:
        self._answer_confirm(False)
        if self._running:
            self._controller.cancel()
        self._prompt.drop()
        super().reject()

    def _copy_admin_note(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(ADMIN_NOTE)
        self._show(self._result, f"Copied for your admin: {ADMIN_NOTE}")

    # Questions to the person; tests replace these.

    def ask_confirm(self, identity: OrgIdentity) -> bool:
        """Type the org ID back before a first binding, in this dialog (ENV-11). Runs on the
        window's thread and waits in a local event loop until the person answers or closes
        the dialog; only an exact 15 or 18 character match binds."""
        self._org_id = identity.org_id
        self._org_shown.setText(identity.org_id)
        for name, value in org_facts(identity):
            self._org_facts[name].setText(value)
        self._bind_why.setText(bind_explanation(self._crumb))
        self._org_typed.clear()
        self._org_typed_changed("")
        self._confirm.setHidden(False)
        self._go.setDefault(False)
        self._bind.setDefault(True)
        self._org_typed.setFocus()
        _fit(self)
        self._confirmed = False
        loop = QEventLoop(self)
        self._confirm_loop = loop
        try:
            loop.exec()
        finally:
            self._confirm_loop = None
            self._confirm.setHidden(True)
            self._bind.setDefault(False)
            self._go.setDefault(True)
            _fit(self)
        return self._confirmed and same_org(self._org_typed.text(), identity.org_id)

    def ask_redirect(self) -> str | None:
        """No redirect arrived: the address the browser ended on, or None to give up."""
        text, ok = QInputDialog.getText(
            self,
            "Paste the browser address",
            "The browser didn't come back. Paste the address it ended on, or leave this "
            "empty if you fixed it in the browser.",
        )
        return text if ok else None


class RebindDialog(QDialog):
    """Review and rebind one leaf whose org changed (ENV-12): the warning on its own card,
    the plans that stay blocked, then the profile and the new org ID (INT-061)."""

    def __init__(
        self,
        controller: ConnectionController,
        environment_id: str,
        crumb: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("rebindDialog")
        self.setWindowTitle(f"Rebind {crumb}")
        self.setMinimumWidth(560)
        self._controller = controller
        self._environment_id = environment_id
        self._crumb = crumb
        self._running = False
        self._skin: Skin | None = None
        presenter = controller.presenter
        leaf = presenter.book.leaf(environment_id)
        self._new_org = leaf.org_id
        controller.finished.connect(self._finished)
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["l"], SPACING["l"], SPACING["l"], SPACING["l"])
        column.setSpacing(SPACING["m"])
        column.addLayout(
            _header(
                "refresh-cw", "rebindMark", _label(f"Rebind {crumb}", "rebindTitle", "title"), None
            )
        )
        warning = components.card("rebindWarning", "Why a rebind is needed")
        warning.setProperty("tone", "warning")
        line = QHBoxLayout(warning)
        line.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        line.setSpacing(SPACING["s"])
        line.addWidget(
            _icon_label("triangle-alert", "rebindWarningIcon"), 0, Qt.AlignmentFlag.AlignTop
        )
        line.addWidget(_label(rebind_text(crumb, leaf.org_id), "rebindText"), 1)
        column.addWidget(warning)
        plans = components.card("rebindPlansCard", "Saved plans")
        inside = QVBoxLayout(plans)
        inside.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        inside.setSpacing(SPACING["s"])
        blocked = presenter.blocked_plans(environment_id)
        heading = (
            f"{len(blocked)} saved plan(s) that target it stay blocked:"
            if blocked
            else "No saved plans target it."
        )
        inside.addWidget(_label(heading, "blockedHeading", "heading" if blocked else "muted"))
        self._plans = components.named(QListWidget(), "blockedPlans", "Blocked plans")
        for row in blocked:
            self._plans.addItem(row.text)
        self._plans.setHidden(not blocked)
        self._plans.setMaximumHeight(120)
        inside.addWidget(self._plans)
        column.addWidget(plans)
        form_card = components.card("rebindFormCard", "Sign in to the new org")
        form = QFormLayout(form_card)
        form.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        form.setSpacing(SPACING["s"])
        self._profile = components.named(QComboBox(), "rebindProfile", "Sign-in profile")
        for profile_id, name in presenter.profile_choices(environment_id):
            self._profile.addItem(name, profile_id)
        form.addRow("Sign in with", self._profile)
        self._typed = components.named(QLineEdit(), "rebindOrg", "New org ID")
        self._typed.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._typed.setPlaceholderText("Type the new org ID to confirm")
        form.addRow("New org ID", self._typed)
        column.addWidget(form_card)
        self._result = _label("", "rebindResult", "muted")
        self._result.setHidden(True)
        column.addWidget(self._result)
        column.addStretch(1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        cancel = components.button("Cancel", "rebindCancel")
        cancel.clicked.connect(self.reject)
        self._go = components.button("Rebind", "rebindGo", primary=True)
        self._go.clicked.connect(self.start)
        bar.addWidget(cancel)
        bar.addWidget(self._go)
        column.addLayout(bar)
        self._typed.textChanged.connect(lambda _t: self._update())
        self._update()

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        qt_theme.recolor(self, skin)

    def showEvent(self, event: QShowEvent) -> None:
        skin = _window_skin(self)
        if skin is not None and skin is not self._skin:
            self.set_skin(skin)
        super().showEvent(event)
        _fit(self)

    def _update(self) -> None:
        typed = self._typed.text()
        ready = self._profile.count() > 0 and (
            same_org(typed, self._new_org) if self._new_org else bool(typed.strip())
        )
        self._go.setEnabled(ready and not self._running)

    def start(self) -> None:
        profile_id = self._profile.currentData()
        if not isinstance(profile_id, str):
            return
        typed = self._typed.text()

        def confirm(identity: OrgIdentity) -> bool:
            return same_org(typed, identity.org_id)

        if not self._controller.rebind(self._environment_id, profile_id, confirm):
            self._result.setText(BUSY)
            self._result.setHidden(False)
            return
        self._running = True
        self._result.setText(WORKING)
        self._result.setHidden(False)
        self._update()

    def _finished(self, environment_id: str, ok: bool) -> None:
        if environment_id != self._environment_id or not self._running:
            return
        self._running = False
        if ok:
            self.accept()
            return
        self._result.setText(self._controller.presenter.book.leaf(environment_id).message)
        self._update()


__all__ = [
    "BUSY",
    "CANCELLING",
    "WAITING",
    "ConnectDialog",
    "ConnectionController",
    "RebindDialog",
]
