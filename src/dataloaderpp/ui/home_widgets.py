"""Home's painted step tracker (INT-057), drawn as the Dec 15 concept draws it.

Seven circles joined by a line, each step's name under its circle: a tick in a filled circle
for done, a ring with a dot for the step that is next, a dash for a skipped step and an
empty circle for one to do. The shapes differ, so color is never the only signal, and the
tooltip and accessible description say every state in words (GUI-05).

INT-080: the same strip heads every step page, as Venkat asked on Dec 16 ("May be that
wizard image can continue to all pages so that we know what step they are on"). There it
marks the page you're on (its name in bold and underlined) and opens a step when you click
it or pick it with the arrow keys and Enter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, override

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from dataloaderpp.ui.home_view import STEPS, Progress, Step, StepState
from dataloaderpp.ui.skins import Skin, card_muted

_DOT: Final = 22
_GAP: Final = 6
_SLOT_MIN: Final = 76


@dataclass(frozen=True, slots=True)
class TrackerColors:
    text: str
    muted: str
    accent: str
    accent_text: str
    success: str
    border: str

    @classmethod
    def for_skin(cls, skin: Skin) -> TrackerColors:
        t = skin.tokens
        return cls(
            text=t.text,
            # The tracker sits on the tinted Continue card (INT-057).
            muted=card_muted(skin),
            accent=t.accent,
            accent_text=t.accent_text,
            success=t.success,
            # Its circles are graphics and need 3:1 on the tint; the card's muted does.
            border=card_muted(skin),
        )


#: Before a window applies its skin.
DEFAULT_TRACKER = TrackerColors(
    text="#0f172a",
    muted="#64748b",
    accent="#2563eb",
    accent_text="#ffffff",
    success="#15803d",
    border="#cbd5e1",
)


class StepTracker(QWidget):
    """The seven steps of the guided start for one workspace.

    With ``clickable`` it is the step strip at the top of each step page (INT-080): it
    marks the page shown and emits ``chosen`` with the step picked.
    """

    chosen = Signal(object)

    def __init__(self, parent: QWidget | None = None, *, clickable: bool = False) -> None:
        super().__init__(parent)
        self._colors = DEFAULT_TRACKER
        self._states: tuple[StepState, ...] = (StepState.TODO,) * len(STEPS)
        self._clickable = clickable
        self._here: Step | None = None
        self._cursor = 0
        self._description = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if clickable:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_colors(self, colors: TrackerColors) -> None:
        self._colors = colors
        self.update()

    def colors(self) -> TrackerColors:
        return self._colors

    def show_progress(self, progress: Progress) -> None:
        self._states = progress.states
        self._description = progress.description
        self._describe()
        self.update()

    def states(self) -> tuple[StepState, ...]:
        return self._states

    def set_here(self, step: Step | None) -> None:
        """Mark the step whose page is shown (the strip only)."""
        self._here = step
        if step is not None:
            self._cursor = STEPS.index(step)
        self._describe()
        self.update()

    def here(self) -> Step | None:
        return self._here

    def step_center(self, step: Step) -> QPoint:
        """Where the step's circle is drawn, in this widget's coordinates."""
        slot = self.width() / len(STEPS)
        return QPoint(int(slot * STEPS.index(step) + slot / 2), int(_DOT / 2 + 1))

    def _describe(self) -> None:
        text = self._description
        if self._here is not None:
            text = (
                f"You're on {self._here.value}. {text}"
                if text
                else f"You're on {self._here.value}."
            )
        self.setToolTip(text)
        self.setAccessibleDescription(text)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self._clickable or event.button() is not Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        slot = self.width() / len(STEPS)
        index = min(max(int(event.position().x() // slot), 0), len(STEPS) - 1)
        self._cursor = index
        self.chosen.emit(STEPS[index])

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if not self._clickable:
            super().keyPressEvent(event)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            self._cursor = min(max(self._cursor + step, 0), len(STEPS) - 1)
            self.update()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit(STEPS[self._cursor])
        else:
            super().keyPressEvent(event)

    @override
    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.update()

    def _label_font(self) -> QFont:
        font = QFont(self.font())
        font.setPointSizeF(max(font.pointSizeF() - 1, 7))
        return font

    @override
    def sizeHint(self) -> QSize:
        height = _DOT + _GAP + QFontMetrics(self._label_font()).height() + 2
        return QSize(_SLOT_MIN * len(STEPS), height)

    @override
    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, painter: QPainter) -> None:
        c = self._colors
        slot = self.width() / len(STEPS)
        centers = [QPointF(slot * i + slot / 2, _DOT / 2 + 1) for i in range(len(STEPS))]
        for i in range(len(STEPS) - 1):
            reached = self._states[i + 1] in (StepState.DONE, StepState.SKIPPED)
            painter.setPen(QPen(QColor(c.success if reached else c.border), 2))
            painter.drawLine(
                QPointF(centers[i].x() + _DOT / 2 + 4, centers[i].y()),
                QPointF(centers[i + 1].x() - _DOT / 2 - 4, centers[i + 1].y()),
            )
        font = self._label_font()
        metrics = QFontMetrics(font)
        for index, (center, step, state) in enumerate(
            zip(centers, STEPS, self._states, strict=True)
        ):
            self._paint_dot(painter, center, state)
            # On the strip the page shown stands out; on Home, the step that is next.
            stands_out = step is self._here if self._clickable else state is StepState.CURRENT
            bold = QFont(font)
            bold.setWeight(QFont.Weight.DemiBold if stands_out else font.weight())
            bold.setUnderline(self._clickable and stands_out)
            painter.setFont(bold)
            plain = c.text if state is StepState.DONE else c.muted
            color = c.accent if stands_out else plain
            painter.setPen(QColor(color))
            text = metrics.elidedText(step.value, Qt.TextElideMode.ElideRight, int(slot) - 4)
            box = QRectF(center.x() - slot / 2, _DOT + _GAP, slot, metrics.height() + 2)
            painter.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)
            if self._clickable and self.hasFocus() and index == self._cursor:
                ring = QPen(QColor(c.accent), 1, Qt.PenStyle.DashLine)
                painter.setPen(ring)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(
                    QRectF(center.x() - slot / 2 + 2, 0.5, slot - 4, self.height() - 1), 4, 4
                )

    def _paint_dot(self, painter: QPainter, center: QPointF, state: StepState) -> None:
        c = self._colors
        radius = _DOT / 2 - 1
        match state:
            case StepState.DONE:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(c.success))
                painter.drawEllipse(center, radius, radius)
                tick = QPainterPath(QPointF(center.x() - 5, center.y()))
                tick.lineTo(center.x() - 1.5, center.y() + 3.5)
                tick.lineTo(center.x() + 5, center.y() - 3.5)
                pen = QPen(QColor(c.accent_text), 2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(tick)
            case StepState.CURRENT:
                painter.setPen(QPen(QColor(c.accent), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(center, radius, radius)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(c.accent))
                painter.drawEllipse(center, 4, 4)
            case StepState.SKIPPED:
                painter.setPen(QPen(QColor(c.border), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(center, radius, radius)
                painter.setPen(QPen(QColor(c.muted), 2))
                painter.drawLine(
                    QPointF(center.x() - 4, center.y()), QPointF(center.x() + 4, center.y())
                )
            case StepState.TODO:
                painter.setPen(QPen(QColor(c.border), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(center, radius, radius)
