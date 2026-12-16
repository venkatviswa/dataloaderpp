"""Prepare's painted step cards (INT-059), drawn as the Dec 15 concept draws them, the
step editor's column list and choice buttons (INT-090) and the filter's condition cards
(INT-091).

Each applied step is a card: a number badge, the step's summary, a second line when the
step waits for a survivor, and a status mark at the right: a tick in a circle when the step
is on, a dashed circle when it is off and a warning triangle while it waits. The marks
differ in shape, so color is never the only signal, and the item keeps its words and its
check state for screen readers (GUI-05). A click on the mark switches the step on or off,
as the box did; Space still does it from the keyboard.
"""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.transforms import NO_VALUE_TESTS
from dataloaderpp.ui import icons
from dataloaderpp.ui.components import RowDelegate
from dataloaderpp.ui.prepare_view import VALUE_HINTS
from dataloaderpp.ui.skins import SKINS, Skin, SkinId, blend

type _Index = QModelIndex | QPersistentModelIndex

#: The role holding the step's summary without its number ("Trim spaces: Name").
SUMMARY_ROLE: Final = Qt.ItemDataRole.UserRole + 1
#: The role holding the step's number (1 for the first).
NUMBER_ROLE: Final = Qt.ItemDataRole.UserRole + 2
#: The role holding the waiting line ("⚠ 1 group needs a survivor"), or "".
WARNING_ROLE: Final = Qt.ItemDataRole.UserRole + 3

#: Card height with one line and with the waiting line, gaps included.
ONE_LINE: Final = 52
TWO_LINES: Final = 70
_GAP: Final = 3
_PAD: Final = 12
_BADGE: Final = 24
_MARK: Final = 20
_RADIUS: Final = 8


def _is_on(state: object) -> bool:
    return state in {Qt.CheckState.Checked, Qt.CheckState.Checked.value}


class StepCardDelegate(QStyledItemDelegate):
    """Paints each step of Prepare's list as a card in the current skin's colors."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._skin = SKINS[SkinId.STANDARD]

    @property
    def skin(self) -> Skin:
        return self._skin

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin

    @staticmethod
    def card_rect(rect: QRect) -> QRect:
        return rect.adjusted(0, _GAP, -1, -_GAP)

    @staticmethod
    def status_rect(rect: QRect) -> QRect:
        """Where the status mark sits in a row's ``rect``; a click there switches the step."""
        card = StepCardDelegate.card_rect(rect)
        top = card.top() + min(ONE_LINE - 2 * _GAP, card.height()) // 2 - _MARK // 2
        return QRect(card.right() - _PAD - _MARK, top, _MARK, _MARK)

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        warning = index.data(WARNING_ROLE)
        return QSize(option.rect.width(), TWO_LINES if warning else ONE_LINE)

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        t = self._skin.tokens
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        on = _is_on(index.data(Qt.ItemDataRole.CheckStateRole))
        warning = str(index.data(WARNING_ROLE) or "")
        summary = str(index.data(SUMMARY_ROLE) or index.data(Qt.ItemDataRole.DisplayRole) or "")
        number = str(index.data(NUMBER_ROLE) or index.row() + 1)
        panel = blend(t.panel, t.panel_alpha, t.window)
        background = t.selected if selected else (t.hover if hovered else panel)
        edge = t.accent if (selected or focused) else t.border
        card = self.card_rect(option.rect)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(edge), 2 if (selected or focused) else 1))
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(card.adjusted(1, 1, -1, -1), _RADIUS, _RADIUS)
        top = card.top() + (ONE_LINE - 2 * _GAP - _BADGE) // 2
        badge = QRect(card.left() + _PAD, top, _BADGE, _BADGE)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t.accent if selected else t.band))
        painter.drawRoundedRect(badge, 6, 6)
        bold = QFont(option.font)
        bold.setWeight(QFont.Weight.DemiBold)
        painter.setFont(bold)
        painter.setPen(QColor(t.accent_text if selected else t.text))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, number)
        mark = self.status_rect(option.rect)
        left = badge.right() + _PAD
        line = QRect(left, top, mark.left() - _PAD - left, _BADGE)
        words = QFont(option.font)
        if selected:
            words.setWeight(QFont.Weight.DemiBold)
        painter.setFont(words)
        painter.setPen(QColor(t.accent if selected else (t.text if on else t.muted)))
        shown = summary if on else f"{summary} · off"
        elided = QFontMetrics(words).elidedText(shown, Qt.TextElideMode.ElideRight, line.width())
        painter.drawText(line, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        if warning:
            note = QRect(left, line.bottom() + 2, line.width(), _BADGE - 4)
            painter.setFont(option.font)
            painter.setPen(QColor(t.text))
            text = QFontMetrics(option.font).elidedText(
                warning, Qt.TextElideMode.ElideRight, note.width()
            )
            painter.drawText(note, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        name, color = (
            ("triangle-alert", t.warning_bg if t.warning == t.panel else t.warning)
            if warning
            else (("circle-check", t.success) if on else ("circle-dashed", t.muted))
        )
        painter.drawPixmap(mark, icons.pixmap(name, color, _MARK))
        painter.restore()

    @override
    def editorEvent(
        self,
        event: QEvent,
        model: QAbstractItemModel,
        option: QStyleOptionViewItem,
        index: _Index,
    ) -> bool:
        if isinstance(event, QMouseEvent) and event.type() in {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
        }:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            inside = self.status_rect(option.rect).contains(event.position().toPoint())
            if not inside:
                return False
            if event.type() == QEvent.Type.MouseButtonRelease:
                checked = _is_on(index.data(Qt.ItemDataRole.CheckStateRole))
                new = Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked
                model.setData(index, new, Qt.ItemDataRole.CheckStateRole)
            return True
        return super().editorEvent(event, model, option, index)


class TintDelegate(RowDelegate):
    """The preview's cells (INT-059): the shared row look, plus the model's background
    tint painted under the text, which the stylesheet's item rules would otherwise hide.
    A selected or hovered cell keeps the stylesheet's own color."""

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        tint = index.data(Qt.ItemDataRole.BackgroundRole)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if isinstance(tint, QColor) and not selected:
            painter.save()
            painter.fillRect(option.rect, tint)
            painter.restore()
        super().paint(painter, option, index)


class ColumnList(QListWidget):
    """A step's columns as a checkable list (INT-090). The order of the ticks is kept, so
    Reorder and Join columns take the columns in the order they were picked."""

    picked_changed = Signal()

    def __init__(self, names: tuple[str, ...], picked: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self._order: list[str] = [name for name in picked if name in names]
        for name in names:
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = name in self._order
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.addItem(item)
        rows = max(min(len(names), 6), 2)
        self.setFixedHeight(rows * 28 + 6)
        self.itemChanged.connect(self._ticked)

    def _ticked(self, item: QListWidgetItem) -> None:
        name = item.text()
        if item.checkState() == Qt.CheckState.Checked and name not in self._order:
            self._order.append(name)
        elif item.checkState() != Qt.CheckState.Checked and name in self._order:
            self._order.remove(name)
        self.picked_changed.emit()

    def picked(self) -> list[str]:
        return list(self._order)

    def set_picked(self, names: list[str]) -> None:
        """Tick ``names`` in this order and untick the rest."""
        self.blockSignals(True)
        try:
            self._order = []
            for row in range(self.count()):
                item = self.item(row)
                item.setCheckState(Qt.CheckState.Unchecked)
            for name in names:
                for row in range(self.count()):
                    item = self.item(row)
                    if item.text() == name:
                        item.setCheckState(Qt.CheckState.Checked)
                        self._order.append(name)
        finally:
            self.blockSignals(False)
        self.picked_changed.emit()


class ChoiceButtons(QWidget):
    """A choice drawn as radio buttons, each with a one-line note under it (INT-090)."""

    chosen = Signal()

    def __init__(
        self,
        values: tuple[str, ...],
        labels: tuple[str, ...],
        notes: tuple[str, ...],
        current: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        self._group = QButtonGroup(self)
        self._values = values
        for index, (value, label, note) in enumerate(zip(values, labels, notes, strict=True)):
            button = QRadioButton(label)
            button.setObjectName(f"choice_{value}")
            button.setAccessibleName(label)
            button.setAccessibleDescription(note)
            button.setChecked(value == current)
            self._group.addButton(button, index)
            column.addWidget(button)
            if note:
                text = QLabel(note)
                text.setObjectName(f"note_{value}")
                text.setProperty("role", "muted")
                text.setWordWrap(True)
                text.setContentsMargins(24, 0, 0, 4)
                column.addWidget(text)
        if self._group.checkedId() < 0 and values:
            self._group.button(0).setChecked(True)
        self._group.idToggled.connect(lambda _id, on: self.chosen.emit() if on else None)

    def value(self) -> str:
        return self._values[max(self._group.checkedId(), 0)]

    def choose(self, value: str) -> None:
        self._group.button(self._values.index(value)).setChecked(True)


_NO_VALUE: Final = NO_VALUE_TESTS
_HINTS: Final = VALUE_HINTS


class ConditionCards(QWidget):
    """The filter's conditions, one card each: a column, a test in words, a value that
    shows only when the test takes one, a count of the sample rows it matches and a
    remove button; "+ Add condition" under the cards (INT-091)."""

    edited = Signal()

    def __init__(
        self,
        columns: tuple[str, ...],
        tests: list[tuple[str, str]],
        conditions: list[tuple[str, str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._columns = columns
        self._tests = tests
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._cards: list[QFrame] = []
        self._add = QPushButton("+ Add condition")
        self._add.setObjectName("addConditionButton")
        self._add.setAccessibleName("Add condition")
        self._add.clicked.connect(self._add_clicked)
        self._layout.addWidget(self._add)
        for condition in conditions or [("", "equals", "")]:
            self._add_card(condition)

    def _add_clicked(self) -> None:
        self._add_card(("", "equals", ""))
        self.edited.emit()

    def _add_card(self, condition: tuple[str, str, str]) -> None:
        column_name, test, value = condition
        card = QFrame()
        card.setProperty("conditionCard", True)
        card.setFrameShape(QFrame.Shape.StyledPanel)
        grid = QGridLayout(card)
        grid.setContentsMargins(8, 6, 8, 6)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        columns = QComboBox()
        columns.addItems(list(self._columns))
        columns.setPlaceholderText("Choose a column")
        columns.setCurrentIndex(columns.findText(column_name))
        tests = QComboBox()
        for code, words in self._tests:
            tests.addItem(words, code)
        tests.setCurrentIndex(max(tests.findData(test), 0))
        for box in (columns, tests):
            # Long column names or test words must not widen the editor past its panel.
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.setMinimumContentsLength(6)
        text = QLineEdit(value)
        count = QLabel("")
        count.setProperty("role", "muted")
        remove = QPushButton("Remove")
        remove.setProperty("flat", True)
        grid.addWidget(columns, 0, 0)
        grid.addWidget(tests, 0, 1)
        grid.addWidget(text, 1, 0, 1, 2)
        grid.addWidget(count, 2, 0)
        grid.addWidget(remove, 2, 1, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self._layout.insertWidget(len(self._cards), card)
        self._cards.append(card)
        columns.currentIndexChanged.connect(self.edited)
        tests.currentIndexChanged.connect(lambda _i: self._test_changed())
        text.textChanged.connect(self.edited)
        remove.clicked.connect(lambda: self._remove(card))
        self._renumber()

    def _test_changed(self) -> None:
        self._renumber()
        self.edited.emit()

    def _remove(self, card: QFrame) -> None:
        self._cards.remove(card)
        card.hide()
        card.deleteLater()
        self._renumber()
        self.edited.emit()

    @staticmethod
    def _parts(card: QFrame) -> tuple[QComboBox, QComboBox, QLineEdit, QLabel, QPushButton]:
        combos = card.findChildren(QComboBox)
        text = card.findChild(QLineEdit)
        count = card.findChild(QLabel)
        remove = card.findChild(QPushButton)
        if len(combos) != 2 or text is None or count is None or remove is None:
            raise LookupError(card.objectName())
        return combos[0], combos[1], text, count, remove

    def _renumber(self) -> None:
        for number, card in enumerate(self._cards, start=1):
            columns, tests, text, count, remove = self._parts(card)
            card.setObjectName(f"conditionCard_{number}")
            columns.setObjectName(f"conditionColumn_{number}")
            columns.setAccessibleName(f"Condition {number} column")
            tests.setObjectName(f"conditionTest_{number}")
            tests.setAccessibleName(f"Condition {number} test")
            text.setObjectName(f"conditionValue_{number}")
            text.setAccessibleName(f"Condition {number} value")
            count.setObjectName(f"conditionCount_{number}")
            remove.setObjectName(f"removeCondition_{number}")
            remove.setAccessibleName(f"Remove condition {number}")
            remove.setVisible(len(self._cards) > 1)
            code = str(tests.currentData() or "")
            text.setVisible(code not in _NO_VALUE)
            text.setPlaceholderText(_HINTS.get(code, "Value"))

    def conditions(self) -> list[tuple[str, str, str]]:
        found = []
        for card in self._cards:
            columns, tests, text, _count, _remove = self._parts(card)
            code = str(tests.currentData() or "")
            found.append((columns.currentText(), code, "" if code in _NO_VALUE else text.text()))
        return found

    def set_counts(self, counts: tuple[str, ...]) -> None:
        for index, card in enumerate(self._cards):
            self._parts(card)[3].setText(counts[index] if index < len(counts) else "")
