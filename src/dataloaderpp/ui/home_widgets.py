"""Home's painted step tracker (INT-057), drawn as the Dec 15 concept draws it.

Six circles joined by a line, each step's name under its circle: a tick in a filled circle
for done, a ring with a dot for the step that is next, a dash for a skipped step and an
empty circle for one to do. The shapes differ, so color is never the only signal, and the
tooltip and accessible description say every state in words (GUI-05).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, override

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from dataloaderpp.ui.home_view import STEPS, Progress, StepState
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
    """The six steps of the guided start for one workspace."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = DEFAULT_TRACKER
        self._states: tuple[StepState, ...] = (StepState.TODO,) * len(STEPS)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_colors(self, colors: TrackerColors) -> None:
        self._colors = colors
        self.update()

    def colors(self) -> TrackerColors:
        return self._colors

    def show_progress(self, progress: Progress) -> None:
        self._states = progress.states
        self.setToolTip(progress.description)
        self.setAccessibleDescription(progress.description)
        self.update()

    def states(self) -> tuple[StepState, ...]:
        return self._states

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
        for center, step, state in zip(centers, STEPS, self._states, strict=True):
            self._paint_dot(painter, center, state)
            bold = QFont(font)
            bold.setWeight(QFont.Weight.DemiBold if state is StepState.CURRENT else font.weight())
            painter.setFont(bold)
            color = {
                StepState.DONE: c.text,
                StepState.CURRENT: c.accent,
            }.get(state, c.muted)
            painter.setPen(QColor(color))
            text = metrics.elidedText(step.value, Qt.TextElideMode.ElideRight, int(slot) - 4)
            box = QRectF(center.x() - slot / 2, _DOT + _GAP, slot, metrics.height() + 2)
            painter.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)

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
