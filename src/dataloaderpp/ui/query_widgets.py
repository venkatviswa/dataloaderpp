"""The SOQL workbench's editor (INT-060, EXP-02, GUI-01).

``SoqlEditor`` is a plain-text editor with line numbers in a gutter, a monospace font,
SOQL tokens colored in the skin's colors and a completion list of SOQL words and the
objects and fields the page has already read (Ctrl+Space, or after two letters). What
counts as a token and which words are offered live in ``soql_syntax``; this module only
draws them.

``BulkPanel`` (INT-123) draws boards 26 and 27: the confirm panel before a Bulk query job,
the running card, and the refusal before any job exists.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, override

from PySide6.QtCore import QRect, QSize, QStringListModel, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCompleter,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.ui import components
from dataloaderpp.ui.query_view import (
    BULK_ABOUT,
    BULK_COST,
    BULK_LEAVE,
    BULK_REFUSED_TITLE,
    BULK_REFUSES,
    BULK_STAGES,
    BULK_TITLE,
    BulkCard,
    BulkReview,
)
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, soql_colors
from dataloaderpp.ui.soql_syntax import TokenKind, completions, tokens

#: Letters typed before the completion list opens by itself.
_AUTO_AFTER: Final = 2
#: Space either side of the line numbers.
_GUTTER_PAD: Final = 8
_KEYS_FOR_POPUP: Final = frozenset(
    {
        Qt.Key.Key_Enter,
        Qt.Key.Key_Return,
        Qt.Key.Key_Escape,
        Qt.Key.Key_Tab,
        Qt.Key.Key_Backtab,
    }
)


class SoqlHighlighter(QSyntaxHighlighter):
    """Colors one line at a time from ``soql_syntax.tokens``."""

    def __init__(self, document: QTextDocument, colors: dict[TokenKind, str]) -> None:
        super().__init__(document)
        self._formats: dict[TokenKind, QTextCharFormat] = {}
        self.set_colors(colors)

    def set_colors(self, colors: dict[TokenKind, str]) -> None:
        self._formats = {}
        for kind, color in colors.items():
            made = QTextCharFormat()
            made.setForeground(QColor(color))
            if kind is TokenKind.KEYWORD:
                made.setFontWeight(600)
            self._formats[kind] = made
        self.rehighlight()

    @override
    def highlightBlock(self, text: str) -> None:
        for token in tokens(text):
            self.setFormat(token.start, token.length, self._formats[token.kind])


class _Gutter(QWidget):
    """The line numbers, painted by the editor."""

    def __init__(self, editor: SoqlEditor) -> None:
        super().__init__(editor)
        self.setObjectName("soqlGutter")
        self._editor = editor

    @override
    def sizeHint(self) -> QSize:
        return QSize(self._editor.gutter_width(), 0)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        self._editor.paint_gutter(event)


class SoqlEditor(QPlainTextEdit):
    """A SOQL editor with line numbers, highlighting and completion."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(font.StyleHint.Monospace)
        font.setFixedPitch(True)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._skin = SKINS[SkinId.STANDARD]
        self._gutter = _Gutter(self)
        self._highlighter = SoqlHighlighter(self.document(), soql_colors(self._skin))
        self._words: Callable[[], tuple[tuple[str, ...], tuple[str, ...]]] = lambda: ((), ())
        self._model = QStringListModel(self)
        self._completer = QCompleter(self._model, self)
        self._completer.setWidget(self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.activated.connect(self.insert_completion)
        self._popup().setObjectName("soqlCompletions")
        self.blockCountChanged.connect(lambda _count: self._fit_gutter())
        self.updateRequest.connect(self._scroll_gutter)
        self._fit_gutter()

    # -- skin and words -----------------------------------------------------------------

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        self._highlighter.set_colors(soql_colors(skin))
        self._gutter.update()

    def set_word_source(self, words: Callable[[], tuple[tuple[str, ...], tuple[str, ...]]]) -> None:
        """Where completion finds objects and fields: a call that returns (objects,
        fields), asked each time the list opens."""
        self._words = words

    def completer(self) -> QCompleter:
        return self._completer

    def _popup(self) -> QAbstractItemView:
        popup = self._completer.popup()
        if popup is None:  # a QCompleter always makes its list; Qt's types allow None
            raise RuntimeError("the completion list is missing")
        return popup

    # -- gutter -------------------------------------------------------------------------

    def gutter_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        return _GUTTER_PAD * 2 + self.fontMetrics().horizontalAdvance("9") * max(2, digits)

    def _fit_gutter(self) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _scroll_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        area = self.contentsRect()
        self._gutter.setGeometry(QRect(area.left(), area.top(), self.gutter_width(), area.height()))

    def paint_gutter(self, event: QPaintEvent) -> None:
        t = self._skin.tokens
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), QColor(t.band))
        painter.setPen(QColor(t.muted))
        painter.setFont(self.font())
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        offset = self.contentOffset()
        top = round(self.blockBoundingGeometry(block).translated(offset).top())
        height = self.fontMetrics().height()
        width = self._gutter.width() - _GUTTER_PAD
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible():
                painter.drawText(
                    0, top, width, height, Qt.AlignmentFlag.AlignRight, str(number + 1)
                )
            top += round(self.blockBoundingRect(block).height())
            block = block.next()
            number += 1
        painter.end()

    # -- completion ---------------------------------------------------------------------

    def _prefix(self) -> str:
        cursor = self.textCursor()
        text = cursor.block().text()[: cursor.positionInBlock()]
        start = len(text)
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
            start -= 1
        return text[start:]

    def complete_now(self, *, at_least: int = 1) -> None:
        """Open the completion list for the word before the cursor, or close it when
        nothing fits."""
        prefix = self._prefix()
        popup = self._popup()
        objects, fields = self._words()
        offered = (
            completions(prefix, objects=objects, fields=fields) if len(prefix) >= (at_least) else ()
        )
        if not offered or offered == (prefix,):
            popup.hide()
            return
        self._model.setStringList(list(offered))
        self._completer.setCompletionPrefix(prefix)
        popup.setCurrentIndex(self._completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.setWidth(
            popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width() + 16
        )
        self._completer.complete(rect)

    def insert_completion(self, word: str) -> None:
        """Replace the word before the cursor with ``word``."""
        prefix = self._prefix()
        cursor = self.textCursor()
        cursor.movePosition(
            QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(prefix)
        )
        cursor.insertText(word)
        self.setTextCursor(cursor)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        popup = self._popup()
        if popup.isVisible() and event.key() in _KEYS_FOR_POPUP:
            event.ignore()
            return
        control = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if control and event.key() == Qt.Key.Key_Space:
            self.complete_now()
            return
        super().keyPressEvent(event)
        typed = event.text()
        if typed and (typed.isalnum() or typed == "_"):
            self.complete_now(at_least=_AUTO_AFTER)
        elif popup.isVisible():
            self.complete_now(at_least=1)


class BulkPanel(QFrame):
    """Board 26's confirm panel and board 27's running and refused states for a Bulk
    query job (INT-123). It only draws what the presenter worded and passes its buttons on
    as signals; the page runs the work."""

    start = Signal()
    dismiss = Signal()
    removeOrder = Signal()
    runHere = Signal()
    editQuery = Signal()
    cancelJob = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("bulkPanel")
        self.setAccessibleName("Bulk query job")
        self.setProperty("panel", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["s"])
        top = QHBoxLayout()
        self._title = components.label("", "bulkTitle", "panel")
        top.addWidget(self._title)
        self._chip = components.label("", "bulkChip")
        self._chip.setVisible(False)
        top.addWidget(self._chip)
        top.addStretch(1)
        self._job = components.label("", "bulkJob", "muted")
        top.addWidget(self._job)
        self._cancel = components.button("Cancel job", "bulkCancel")
        self._cancel.setToolTip("Stops the job at Salesforce. Nothing is kept.")
        self._cancel.clicked.connect(self.cancelJob)
        top.addWidget(self._cancel)
        layout.addLayout(top)
        self._about = _wrapped("", "bulkAbout", "muted")
        layout.addWidget(self._about)
        stages = QHBoxLayout()
        stages.setSpacing(SPACING["m"])
        self._stages = [components.label(name, f"bulkStage{i}", "small") for i, name in
                        enumerate(BULK_STAGES)]  # fmt: skip
        for stage in self._stages:
            stages.addWidget(stage)
        stages.addStretch(1)
        self._stage_row = QWidget()
        self._stage_row.setLayout(stages)
        layout.addWidget(self._stage_row)
        self._bar = components.named(QProgressBar(), "bulkProgress", "Bulk job progress")
        self._bar.setTextVisible(False)
        self._bar.setMaximumHeight(8)
        layout.addWidget(self._bar)
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING["m"])
        grid.setVerticalSpacing(SPACING["xs"])
        self._names: list[QLabel] = []
        self._values: list[QLabel] = []
        for index in range(_BULK_ROWS):
            name = components.label("", f"bulkFactLabel{index}", "muted")
            value = _wrapped("", f"bulkFactValue{index}")
            grid.addWidget(name, index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value, index, 1)
            self._names.append(name)
            self._values.append(value)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        self._note = _wrapped("", "bulkNote", "small")
        layout.addWidget(self._note)
        hint_row = QHBoxLayout()
        self._hint = _wrapped("", "bulkHint", "warning")
        hint_row.addWidget(self._hint, 1)
        self._remove = components.button("Remove ORDER BY", "bulkRemoveOrder", flat=True)
        self._remove.clicked.connect(self.removeOrder)
        hint_row.addWidget(self._remove, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(hint_row)
        self._message = _wrapped("", "bulkMessage")
        layout.addWidget(self._message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._edit = components.button("Edit query", "bulkEdit")
        self._edit.clicked.connect(self.editQuery)
        self._here = components.button("Run here instead", "bulkRunHere", primary=True)
        self._here.clicked.connect(self.runHere)
        self._later = components.button("Not now", "bulkNotNow")
        self._later.clicked.connect(self.dismiss)
        self._go = components.button("Start Bulk job", "bulkStart", primary=True)
        self._go.clicked.connect(self.start)
        for widget in (self._edit, self._here, self._later, self._go):
            buttons.addWidget(widget)
        layout.addLayout(buttons)
        self.setVisible(False)

    @property
    def state(self) -> str:
        return str(self.property("bulkState") or "")

    def _show(self, state: str, *, title: str, visible: tuple[QWidget, ...]) -> None:
        self.setProperty("bulkState", state)
        self._title.setText(title)
        every = (self._chip, self._job, self._cancel, self._about, self._stage_row, self._bar,
                 self._note, self._hint, self._remove, self._message, self._edit, self._here,
                 self._later, self._go)  # fmt: skip
        for widget in every:
            widget.setVisible(widget in visible)
        self.setVisible(True)

    def _facts(self, lines: tuple[tuple[str, str], ...]) -> None:
        for index, (name, value) in enumerate(zip(self._names, self._values, strict=True)):
            shown = lines[index] if index < len(lines) else ("", "")
            name.setText(shown[0])
            value.setText(shown[1])
            name.setVisible(bool(shown[0]))
            value.setVisible(bool(shown[0]))

    def show_review(self, review: BulkReview) -> None:
        """Board 26: what the job will read and cost, before it exists."""
        shown: list[QWidget] = [self._about, self._note, self._later, self._go]
        self._about.setText(BULK_ABOUT)
        self._facts(review.lines)
        self._note.setText(f"{BULK_COST} {BULK_LEAVE}")
        if review.hint:
            self._hint.setText(review.hint)
            shown.append(self._hint)
            if review.can_remove_order:
                shown.append(self._remove)
        if review.start_reason:
            self._message.setText(f"✗ {review.start_reason}")
            shown.append(self._message)
        self._go.setEnabled(review.start_reason is None)
        self._show("review", title=BULK_TITLE, visible=tuple(shown))

    def show_refused(self, review: BulkReview) -> None:
        """Board 27, bottom: refused before any job exists."""
        self._chip.setText("No job created")
        self._chip.setProperty("chip", "warning")
        self._facts(())
        self._message.setText(f"{review.refusal} {BULK_REFUSES}")
        self._show(
            "refused",
            title=BULK_REFUSED_TITLE,
            visible=(self._chip, self._message, self._edit, self._here),
        )
        _repolish(self._chip)

    def show_card(self, card: BulkCard) -> None:
        """Board 27, top: the running job."""
        self._job.setText(f"Job {card.job_id}")
        for index, stage in enumerate(self._stages):
            stage.setProperty("stepActive", index == card.stage)
            stage.setEnabled(index <= card.stage)
            _repolish(stage)
        if card.fraction is None:
            self._bar.setRange(0, 0)
        else:
            self._bar.setRange(0, 1000)
            self._bar.setValue(round(card.fraction * 1000))
        self._facts(card.lines)
        self._cancel.setEnabled(True)
        self._show(
            "running",
            title=card.title,
            visible=(self._job, self._cancel, self._stage_row, self._bar),
        )

    def show_starting(self, review: BulkReview) -> None:
        """The moment between Start and the job's first answer."""
        self._job.setText("Creating the job…")
        self._facts((("Records", review.records_text),))
        self._bar.setRange(0, 0)
        for index, stage in enumerate(self._stages):
            stage.setProperty("stepActive", index == 0)
            stage.setEnabled(index == 0)
            _repolish(stage)
        self._show(
            "running",
            title=f"Bulk query job: {review.object_name}",
            visible=(self._job, self._cancel, self._stage_row, self._bar),
        )

    def cancelling(self) -> None:
        self._cancel.setEnabled(False)
        self._job.setText("Cancelling…")

    def show_failed(self, words: str) -> None:
        self._facts(())
        self._message.setText(words)
        self._show("failed", title="Bulk query job", visible=(self._message, self._later))
        self._later.setText("Close")

    def close_panel(self) -> None:
        self._later.setText("Not now")
        self.setProperty("bulkState", "")
        self.setVisible(False)


#: The fact rows the Bulk panel can show: board 26's five, board 27's five.
_BULK_ROWS: Final = 6


def _wrapped(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


__all__ = ["BulkPanel", "SoqlEditor", "SoqlHighlighter"]
