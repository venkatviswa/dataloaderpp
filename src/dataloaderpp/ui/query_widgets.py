"""The SOQL workbench's editor (INT-060, EXP-02, GUI-01).

``SoqlEditor`` is a plain-text editor with line numbers in a gutter, a monospace font,
SOQL tokens colored in the skin's colors and a completion list of SOQL words and the
objects and fields the page has already read (Ctrl+Space, or after two letters). What
counts as a token and which words are offered live in ``soql_syntax``; this module only
draws them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, override

from PySide6.QtCore import QRect, QSize, QStringListModel, Qt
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
from PySide6.QtWidgets import QAbstractItemView, QCompleter, QPlainTextEdit, QWidget

from dataloaderpp.ui.skins import SKINS, Skin, SkinId, soql_colors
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


__all__ = ["SoqlEditor", "SoqlHighlighter"]
