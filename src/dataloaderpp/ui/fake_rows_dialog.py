"""The Make up rows dialog on the Import page (INT-135, boards 39 and 40).

Left: the object, how many rows, which fields, whose names and addresses, and the seed.
Right: what those choices fill and leave out, redrawn as they change, so a missing
required field shows before any row is made. Making runs off the window's thread; when it
ends the dialog shows what was made (board 40 A), with Continue to Profile.

The dialog shows field names, kinds and counts, never a made-up value.
"""

from __future__ import annotations

import threading
from typing import Final

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.fake_data import DEFAULT_LOCALE, LOCALES, MAX_ROWS, MAX_SEED, MIN_ROWS
from dataloaderpp.core.fake_data import FakeRequest as _Request
from dataloaderpp.ui import components
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.fake_rows_view import (
    ALL_REQUIRED,
    COUNTRIES,
    DEFAULT_ROWS,
    FOOTER_NOTE,
    Blocked,
    FakeRowsPresenter,
    Made,
    Preview,
    draw_seed,
)
from dataloaderpp.ui.skins import SPACING

_JOIN_SECONDS: Final = 30.0
_PAGES: Final = ("choose", "blocked", "made")
_FORM_WIDTH: Final = 300
_DETAIL_WIDTH: Final = 230
_COUNT_CHARS: Final = 6


class _Bridge(QObject):
    """Carries a make or a Refresh schema from its worker thread to the dialog."""

    done = Signal(object)
    failed = Signal(object)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    return made


def _chip(text: str, name: str, tone: str = "neutral") -> QLabel:
    chip = components.label(text, name)
    chip.setProperty("chip", tone)
    return chip


class FakeRowsDialog(QDialog):
    """Make up rows for one object, for the open workspace and the environment picked in
    the tree."""

    #: Connect to the environment (board 40 C): the window opens its Connect dialog.
    connectRequested = Signal(str)

    def __init__(
        self,
        presenter: FakeRowsPresenter,
        *,
        workspace_id: str,
        workspace_client: str | None,
        active_client: str | None,
        environment_id: str | None,
        label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("makeUpRowsDialog")
        self.setWindowTitle("Make up rows for one object")
        self.setModal(True)
        self._presenter = presenter
        self._workspace = (workspace_id, workspace_client, active_client)
        self._environment = environment_id
        self._label_text = label
        self._preview: Preview | None = None
        self._worker: threading.Thread | None = None
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._work_done)
        self._bridge.failed.connect(self._work_failed)
        #: What was made, once the make has ended (board 40 A).
        self.made: Made | None = None
        #: Whether the person pressed Continue to Profile.
        self.to_profile = False
        outer = QVBoxLayout(self)
        outer.setSpacing(SPACING["m"])
        outer.addLayout(self._build_header())
        self._pages = components.named(QStackedWidget(), "makeUpRowsPages")
        self._pages.addWidget(self._build_choose())
        self._pages.addWidget(self._build_blocked())
        self._pages.addWidget(self._build_made())
        outer.addWidget(self._pages, 1)
        self._message = _label("", "makeUpRowsMessage", "supporting")
        self._message.setVisible(False)
        outer.addWidget(self._message)
        self.resize(900, 600)
        self._load_objects()

    # Building

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        title = components.label("Make up rows for one object", "makeUpRowsTitle", "section")
        row.addWidget(title)
        self._saved = _chip("", "schemaSavedChip", "info")
        self._saved.setVisible(False)
        row.addWidget(self._saved)
        row.addStretch(1)
        return row

    def _build_choose(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        body = QHBoxLayout()
        body.setSpacing(SPACING["l"])
        body.addWidget(self._build_form())
        body.addWidget(self._build_preview(), 1)
        column.addLayout(body, 1)
        column.addWidget(_label(FOOTER_NOTE, "makeUpRowsNote", "supporting"))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = components.button("Cancel", "makeUpRowsCancel", accessible="Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self._make = components.button(
            "Make rows",
            "makeRowsButton",
            accessible="Make rows",
            primary=True,
            icon="wand-sparkles",
        )
        self._make.clicked.connect(self.make)
        buttons.addWidget(self._make)
        column.addLayout(buttons)
        return page

    def _build_form(self) -> QWidget:
        form = QWidget()
        form.setFixedWidth(_FORM_WIDTH)
        column = QVBoxLayout(form)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["s"])
        column.addWidget(components.label("Object", "objectLabel", "overline"))
        self._object = components.named(QComboBox(), "fakeObjectCombo", "Object")
        self._object.currentIndexChanged.connect(lambda _i: self._redraw())
        column.addWidget(self._object)
        column.addWidget(components.label("Rows", "rowsLabel", "overline"))
        self._rows = components.named(QSpinBox(), "fakeRowsSpin", "Rows")
        self._rows.setRange(MIN_ROWS, MAX_ROWS)
        self._rows.setGroupSeparatorShown(True)
        self._rows.setValue(DEFAULT_ROWS)
        self._rows.valueChanged.connect(lambda _v: self._name_make_button())
        column.addWidget(self._rows)
        column.addWidget(_label(f"{MIN_ROWS} to {MAX_ROWS:,}", "rowsHint", "muted"))
        column.addWidget(components.label("Fields to fill", "fieldsLabel", "overline"))
        self._every = components.named(
            QRadioButton("Every field we can fill"), "fillEveryField", "Every field we can fill"
        )
        self._every.setToolTip("Best for testing Map and Validate")
        self._required = components.named(
            QRadioButton("Only what a record needs"),
            "fillRequiredOnly",
            "Only what a record needs",
        )
        self._required.setToolTip("Required fields alone")
        group = QButtonGroup(form)
        group.addButton(self._every)
        group.addButton(self._required)
        self._every.setChecked(True)
        self._every.toggled.connect(lambda _on: self._redraw())
        column.addWidget(self._every)
        column.addWidget(_label("Best for testing Map and Validate", "everyHint", "muted"))
        column.addWidget(self._required)
        column.addWidget(_label("Required fields alone", "requiredHint", "muted"))
        column.addWidget(components.label("Names and addresses", "localeLabel", "overline"))
        self._locale = components.named(QComboBox(), "fakeLocaleCombo", "Names and addresses")
        for code in LOCALES:
            self._locale.addItem(COUNTRIES[code], code)
        self._locale.setCurrentIndex(LOCALES.index(DEFAULT_LOCALE))
        column.addWidget(self._locale)
        column.addWidget(components.label("Seed", "seedLabel", "overline"))
        self._seed = components.named(QLineEdit(str(draw_seed())), "fakeSeedEdit", "Seed")
        self._seed.setValidator(QIntValidator(0, MAX_SEED, self._seed))
        self._seed.textChanged.connect(lambda _t: self._name_make_button())
        column.addWidget(self._seed)
        column.addWidget(_label("Same seed, same rows", "seedHint", "muted"))
        column.addStretch(1)
        return form

    def _build_preview(self) -> QWidget:
        scroll = components.named(QScrollArea(), "fakePreviewScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel = components.named(QFrame(), "fakePreview", "What the rows fill")
        panel.setProperty("panel", True)
        column = QVBoxLayout(panel)
        column.setSpacing(SPACING["s"])
        self._fills = components.label("", "fillsTitle", "section")
        column.addWidget(self._fills)
        self._fills_grid = QGridLayout()
        self._fills_grid.setHorizontalSpacing(SPACING["m"])
        column.addLayout(self._fills_grid)
        self._leaves = components.label("", "leavesTitle", "section")
        column.addWidget(self._leaves)
        self._leaves_grid = QGridLayout()
        self._leaves_grid.setHorizontalSpacing(SPACING["m"])
        column.addLayout(self._leaves_grid)
        self._verdict = _label("", "requiredVerdict", "supporting")
        column.addWidget(self._verdict)
        self._problem = _label("", "previewProblem", "warning")
        column.addWidget(self._problem)
        self._refresh = components.button(
            "Refresh schema", "refreshSchemaButton", accessible="Refresh schema", icon="refresh-cw"
        )
        self._refresh.clicked.connect(self.refresh_schema)
        column.addWidget(self._refresh, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        scroll.setWidget(panel)
        return scroll

    def _build_blocked(self) -> QWidget:
        page = components.named(QFrame(), "fakeBlocked")
        page.setProperty("panel", True)
        column = QVBoxLayout(page)
        column.setSpacing(SPACING["m"])
        column.addStretch(1)
        self._blocked_title = components.label("", "fakeBlockedTitle", "section")
        column.addWidget(self._blocked_title)
        self._blocked_text = _label("", "fakeBlockedText", "supporting")
        column.addWidget(self._blocked_text)
        row = QHBoxLayout()
        self._connect = components.button(
            "Connect", "fakeConnectButton", accessible="Connect", primary=True
        )
        self._connect.clicked.connect(self._connect_requested)
        row.addWidget(self._connect)
        close = components.button("Cancel", "fakeBlockedCancel", accessible="Cancel")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        row.addStretch(1)
        column.addLayout(row)
        column.addStretch(1)
        return page

    def _build_made(self) -> QWidget:
        page = components.named(QFrame(), "fakeMade", "Made-up rows")
        page.setProperty("panel", True)
        column = QVBoxLayout(page)
        column.setSpacing(SPACING["m"])
        self._made_title = components.label("", "fakeMadeTitle", "section")
        column.addWidget(self._made_title)
        chips = QHBoxLayout()
        chips.setSpacing(SPACING["xs"])
        self._made_chips = [_chip("", f"fakeMadeChip_{i}") for i in range(3)]
        self._made_chips[0].setProperty("chip", "info")
        for chip in self._made_chips:
            chips.addWidget(chip)
        chips.addStretch(1)
        column.addLayout(chips)
        self._made_summary = _label("", "fakeMadeSummary")
        column.addWidget(self._made_summary)
        self._made_missing = _label("", "fakeMadeMissing", "warning")
        column.addWidget(self._made_missing)
        self._made_facts = QGridLayout()
        self._made_facts.setHorizontalSpacing(SPACING["l"])
        column.addLayout(self._made_facts)
        column.addStretch(1)
        row = QHBoxLayout()
        again = components.button(
            "Make again with a new seed", "makeAgainButton", accessible="Make again with a new seed"
        )
        again.clicked.connect(self._make_again)
        row.addWidget(again)
        row.addStretch(1)
        done = components.button(
            "Continue to Profile",
            "fakeContinueButton",
            accessible="Continue to Profile",
            primary=True,
            icon="arrow-right",
        )
        done.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        done.clicked.connect(self._continue)
        row.addWidget(done)
        column.addLayout(row)
        return page

    # State

    @property
    def busy(self) -> bool:
        return self._worker is not None

    @property
    def page(self) -> str:
        return _PAGES[self._pages.currentIndex()]

    @property
    def preview(self) -> Preview | None:
        return self._preview

    def _load_objects(self) -> None:
        objects = self._presenter.objects(self._environment, self._label_text)
        if objects.blocked is not None:
            self._blocked_title.setText(objects.title)
            self._blocked_text.setText(objects.text)
            can_connect = objects.blocked is Blocked.NOT_SAVED
            self._connect.setVisible(can_connect)
            self._connect.setText(f"Connect to {self._label_text}")
            self._connect.setAccessibleName(self._connect.text())
            self._pages.setCurrentIndex(_PAGES.index("blocked"))
            return
        current = self._object.currentText()
        self._object.blockSignals(True)
        self._object.clear()
        self._object.addItems(list(objects.names))
        if current in objects.names:
            self._object.setCurrentText(current)
        self._object.blockSignals(False)
        self._pages.setCurrentIndex(_PAGES.index("choose"))
        self._redraw()

    def select_object(self, name: str) -> None:
        index = self._object.findText(name)
        if index >= 0:
            self._object.setCurrentIndex(index)

    def _redraw(self) -> None:
        environment, name = self._environment, self._object.currentText()
        if environment is None or not name:
            self._preview = None
            self._show_preview(Preview(name, problem="This environment lists no object."))
            return
        preview = self._presenter.preview(
            environment, self._label_text, name, required_only=self._required.isChecked()
        )
        self._preview = preview
        self._show_preview(preview)

    def _show_preview(self, preview: Preview) -> None:
        self._saved.setText(preview.saved)
        self._saved.setVisible(bool(preview.saved))
        has_plan = not preview.problem
        self._fills.setText(preview.fills_text if has_plan else "")
        self._leaves.setText(preview.leaves_text if has_plan else "")
        self._fills.setVisible(has_plan)
        self._leaves.setVisible(has_plan and preview.leave_count > 0)
        _fill_grid(
            self._fills_grid,
            [(", ".join(g.fields), g.made_as, "") for g in preview.filled],
            "filledRow",
        )
        _fill_grid(
            self._leaves_grid,
            [(g.text, str(len(g.fields)), g.why) for g in preview.left_out],
            "leftOutRow",
        )
        warning = preview.warning
        self._verdict.setText(warning or (ALL_REQUIRED if has_plan else ""))
        self._verdict.setProperty("role", "warning" if warning else "supporting")
        _repolish(self._verdict)
        self._verdict.setVisible(has_plan)
        self._problem.setText(preview.problem)
        self._problem.setVisible(bool(preview.problem))
        self._refresh.setVisible(preview.refresh)
        self._name_make_button()

    def _request(self) -> _Request | None:
        text = self._seed.text().strip()
        if not text.isdigit():
            return None
        try:
            return _Request(
                rows=self._rows.value(),
                seed=int(text),
                locale=str(self._locale.currentData()),
                required_only=self._required.isChecked(),
            )
        except DataLoaderError:
            return None

    def _name_make_button(self) -> None:
        preview = self._preview
        rows = f"{self._rows.value():,} row{'' if self._rows.value() == 1 else 's'}"
        anyway = preview is not None and bool(preview.required_missing)
        self._make.setText(f"Make {rows}" + (" anyway" if anyway else ""))
        self._make.setAccessibleName(self._make.text())
        ready = (
            preview is not None
            and preview.can_make
            and self._request() is not None
            and not self.busy
        )
        self._make.setEnabled(ready)
        self._make.setToolTip("" if ready else "Pick an object the app can fill and a seed.")

    # Actions

    def make(self) -> None:
        """Make the rows on a worker thread; the dialog shows what was made when it ends."""
        request, environment = self._request(), self._environment
        name = self._object.currentText()
        if self.busy or request is None or environment is None or not name:
            return
        workspace_id, workspace_client, active_client = self._workspace
        presenter = self._presenter

        def work() -> object:
            return presenter.make(
                workspace_id,
                workspace_client,
                environment,
                name,
                request,
                active_client=active_client,
            )

        self._start(work, f"Making {request.rows:,} rows for {name}…")

    def refresh_schema(self) -> None:
        """Read the picked object's fields through the saved sign-in, read-only."""
        environment = self._environment
        if self.busy or environment is None:
            return
        presenter, label, name = self._presenter, self._label_text, self._object.currentText()
        self._start(
            lambda: presenter.refresh_schema(environment, label, name),
            f"Reading {name}'s fields from {label}, read-only…",
        )

    def _start(self, job: object, line: str) -> None:
        bridge = self._bridge

        def work() -> None:
            try:
                result = job()  # type: ignore[operator]
            except BaseException as error:  # noqa: BLE001 - worded on the window's thread
                bridge.failed.emit(error)
                return
            bridge.done.emit(result)

        self._worker = threading.Thread(target=work, name="dlpp-fake-rows", daemon=True)
        self._worker.start()
        self._say(line)
        self._name_make_button()
        self._refresh.setEnabled(False)

    def _join(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.join(_JOIN_SECONDS)
        self._refresh.setEnabled(True)

    def wait(self) -> None:
        """Wait for a running make or refresh (tests and closing)."""
        worker = self._worker
        if worker is not None:
            worker.join(_JOIN_SECONDS)

    def _work_done(self, result: object) -> None:
        self._join()
        if isinstance(result, Made):
            self._show_made(result)
            return
        self._say(str(result))
        self._redraw()

    def _work_failed(self, error: object) -> None:
        self._join()
        self._say(failure_text(error) if isinstance(error, BaseException) else "That didn't work.")
        self._name_make_button()

    def _show_made(self, made: Made) -> None:
        self.made = made
        self._made_title.setText(f"{made.object_name}, made up")
        for chip, text in zip(self._made_chips, made.chips, strict=True):
            chip.setText(text)
        self._made_summary.setText(made.summary)
        self._made_missing.setText(made.missing_text)
        self._made_missing.setVisible(bool(made.missing_text))
        _fill_grid(self._made_facts, [(k, v, "") for k, v in made.facts], "madeFact")
        self._message.setVisible(False)
        self._pages.setCurrentIndex(_PAGES.index("made"))

    def _make_again(self) -> None:
        self._seed.setText(str(draw_seed()))
        self._pages.setCurrentIndex(_PAGES.index("choose"))
        self._redraw()
        self._say("A new seed is in. Make the rows again, or change the choices first.")

    def _continue(self) -> None:
        self.to_profile = True
        self.accept()

    def _connect_requested(self) -> None:
        if self._environment is not None:
            self.connectRequested.emit(self._environment)
        self.reject()

    def _say(self, text: str) -> None:
        self._message.setText(text)
        self._message.setVisible(bool(text))

    def done(self, result: int) -> None:
        self.wait()
        super().done(result)


def _repolish(widget: QWidget) -> None:
    """Apply a changed style property now."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


def _fill_grid(grid: QGridLayout, rows: list[tuple[str, str, str]], name: str) -> None:
    """Put ``rows`` (left text, right text, tooltip) into ``grid``, replacing what was there."""
    while grid.count():
        item = grid.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.deleteLater()
    for index, (left, right, tip) in enumerate(rows):
        first = _label(left, f"{name}_{index}")
        second = _label(right, f"{name}Detail_{index}", "muted")
        # A made-as line gets room to read on one line; a count stays narrow.
        second.setMinimumWidth(_DETAIL_WIDTH if len(right) > _COUNT_CHARS else 0)
        if tip:
            first.setToolTip(tip)
            second.setToolTip(tip)
        grid.addWidget(first, index, 0)
        grid.addWidget(second, index, 1)
    grid.setColumnStretch(0, 1)


__all__ = ["FakeRowsDialog"]
