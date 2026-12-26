"""The step strip at the top of every step page, drawn as the approved Dec 16 step-flow
mockups draw it (INT-087, GUI-01, GUI-05).

Seven pills in a row, joined by short lines. Each pill shows a badge, the step's icon and its
name: a green badge with a tick for a done step, a dash for one skipped on the way, a blue
ring round the number for the step that is next and a grey ring for one to do. The page you
are on is a tinted pill with a filled badge and the word "here". Shapes and words differ,
so color is never the only signal, and each pill has the step's one tooltip.

It is Home's `StepTracker` with ``clickable`` on, so it keeps that widget's progress,
keyboard and ``chosen`` signal; only the drawing and where a click lands differ.
"""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QToolTip, QWidget

from dataloaderpp.ui import icons
from dataloaderpp.ui.home_view import STEP_ICONS, STEPS, Step, StepState, step_tip
from dataloaderpp.ui.home_widgets import StepTracker, TrackerColors

#: Sizes from the mockup, in pixels.
_PILL_H: Final = 26
_BADGE: Final = 18
_ICON: Final = 14
_PAD_LEFT: Final = 4
_PAD_RIGHT: Final = 10
_SPACE: Final = 7
_LINK_MIN: Final = 10
_LINK_MAX: Final = 28
_HERE: Final = "here"
#: The tint behind the page you're on: the accent at about 11%.
_TINT_ALPHA: Final = 28
TICK: Final = "✓"
SKIP: Final = "\N{EN DASH}"


class StepStrip(StepTracker):
    """The clickable step strip (INT-080), in the INT-087 look."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, clickable=True)
        self._icons: dict[tuple[str, str], QPixmap] = {}

    # -- what each pill says ------------------------------------------------------------

    def tip_for(self, step: Step) -> str:
        return step_tip(step)

    def icon_for(self, step: Step) -> str:
        return STEP_ICONS[step]

    def badge(self, step: Step) -> str:
        """The badge's words: a tick when done, a dash when skipped, else the number."""
        state = self.states()[STEPS.index(step)]
        if state is StepState.DONE:
            return TICK
        if state is StepState.SKIPPED:
            return SKIP
        return str(STEPS.index(step) + 1)

    def marked_here(self) -> tuple[Step, ...]:
        here = self.here()
        return () if here is None else (here,)

    # -- where each pill sits -----------------------------------------------------------

    def _fonts(self) -> tuple[QFont, QFont, QFont]:
        """The name, the name of the page you're on, and the small "here"."""
        plain = QFont(self.font())
        strong = QFont(plain)
        strong.setWeight(QFont.Weight.DemiBold)
        small = QFont(strong)
        small.setPointSizeF(max(plain.pointSizeF() - 2, 7))
        return plain, strong, small

    def _widths(self) -> list[float]:
        plain, strong, small = self._fonts()
        widths: list[float] = []
        for step in STEPS:
            here = step is self.here()
            text = QFontMetrics(strong if here else plain).horizontalAdvance(step.value)
            extra = QFontMetrics(small).horizontalAdvance(_HERE) + 3 if here else 0
            widths.append(_PAD_LEFT + _BADGE + _SPACE + _ICON + _SPACE + text + extra + _PAD_RIGHT)
        return widths

    def _pills(self) -> list[QRectF]:
        widths = self._widths()
        spare = self.width() - sum(widths)
        link = min(max(spare / (len(STEPS) - 1), _LINK_MIN), _LINK_MAX)
        top = (self.height() - _PILL_H) / 2
        rects: list[QRectF] = []
        x = 0.0
        for width in widths:
            rects.append(QRectF(x, top, width, _PILL_H))
            x += width + link
        return rects

    def pill_rect(self, step: Step) -> QRect:
        return self._pills()[STEPS.index(step)].toRect()

    @override
    def step_center(self, step: Step) -> QPoint:
        return self._pills()[STEPS.index(step)].center().toPoint()

    def step_at(self, pos: QPoint) -> Step | None:
        point = QPointF(pos)
        for step, rect in zip(STEPS, self._pills(), strict=True):
            if rect.contains(point):
                return step
        return None

    def tip_at(self, pos: QPoint) -> str | None:
        step = self.step_at(pos)
        return None if step is None else self.tip_for(step)

    @override
    def sizeHint(self) -> QSize:
        width = sum(self._widths()) + _LINK_MIN * (len(STEPS) - 1)
        return QSize(int(width) + 1, _PILL_H + 4)

    @override
    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    # -- input --------------------------------------------------------------------------

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        step = self.step_at(event.position().toPoint())
        if step is None:
            event.ignore()
            return
        self._cursor = STEPS.index(step)
        self.chosen.emit(step)

    @override
    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            tip = self.tip_at(event.pos())
            if tip is None:
                QToolTip.hideText()
                event.ignore()
            else:
                QToolTip.showText(event.globalPos(), tip, self)
            return True
        return super().event(event)

    # -- drawing ------------------------------------------------------------------------

    def _icon(self, name: str, color: str) -> QPixmap:
        key = (name, color)
        if key not in self._icons:
            self._icons[key] = icons.pixmap(name, color, _ICON)
        return self._icons[key]

    @override
    def set_colors(self, colors: TrackerColors) -> None:
        self._icons.clear()
        super().set_colors(colors)

    @override
    def _paint(self, painter: QPainter) -> None:
        c = self.colors()
        pills = self._pills()
        states = self.states()
        for i in range(len(STEPS) - 1):
            reached = states[i + 1] in (StepState.DONE, StepState.SKIPPED)
            pen = QPen(QColor(c.success if reached else c.border), 1.5)
            painter.setPen(pen)
            y = pills[i].center().y()
            painter.drawLine(QPointF(pills[i].right() + 2, y), QPointF(pills[i + 1].left() - 2, y))
        plain, strong, small = self._fonts()
        for index, (step, rect, state) in enumerate(zip(STEPS, pills, states, strict=True)):
            here = step is self.here()
            if here:
                tint = QColor(c.accent)
                tint.setAlpha(_TINT_ALPHA)
                painter.setBrush(tint)
                painter.setPen(QPen(QColor(c.accent), 1.5))
                painter.drawRoundedRect(rect.adjusted(0.75, 0.75, -0.75, -0.75), 13, 13)
            color = c.accent if here else (c.text if state is StepState.DONE else c.muted)
            badge = QRectF(rect.left() + _PAD_LEFT, rect.center().y() - _BADGE / 2, _BADGE, _BADGE)
            self._paint_badge(painter, badge, step, state, here=here)
            icon_x = badge.right() + _SPACE
            painter.drawPixmap(
                QPointF(icon_x, rect.center().y() - _ICON / 2), self._icon(STEP_ICONS[step], color)
            )
            text_x = icon_x + _ICON + _SPACE
            font = strong if here else plain
            painter.setFont(font)
            painter.setPen(QColor(color))
            name_w = QFontMetrics(font).horizontalAdvance(step.value)
            painter.drawText(
                QRectF(text_x, rect.top(), name_w + 1, rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                step.value,
            )
            if here:
                painter.setFont(small)
                painter.drawText(
                    QRectF(text_x + name_w + 3, rect.top(), rect.right() - text_x, rect.height()),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    _HERE,
                )
            if self.hasFocus() and index == self._cursor:
                painter.setPen(QPen(QColor(c.accent), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 14, 14)

    def _paint_badge(
        self, painter: QPainter, box: QRectF, step: Step, state: StepState, *, here: bool
    ) -> None:
        c = self.colors()
        inner = box.adjusted(0.75, 0.75, -0.75, -0.75)
        if state is StepState.DONE:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c.success))
            painter.drawEllipse(inner)
            centre = box.center()
            tick = QPainterPath(QPointF(centre.x() - 4, centre.y()))
            tick.lineTo(centre.x() - 1, centre.y() + 3)
            tick.lineTo(centre.x() + 4, centre.y() - 3)
            pen = QPen(QColor(c.accent_text), 1.75)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
            return
        if here:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c.accent))
            ink = c.accent_text
        else:
            ring = c.accent if state is StepState.CURRENT else c.border
            painter.setPen(QPen(QColor(ring), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ink = c.accent if state is StepState.CURRENT else c.muted
        painter.drawEllipse(inner)
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        font.setPointSizeF(max(font.pointSizeF() - 3, 7))
        painter.setFont(font)
        painter.setPen(QColor(ink))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.badge(step))
