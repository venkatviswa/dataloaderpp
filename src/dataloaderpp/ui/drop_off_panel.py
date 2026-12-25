"""The Load page's "Where rows went" tab (INT-133, boards 37 and 38).

Draws a ``DropOffView``: the headline and whether every row is accounted for, the strip of
rows after each stage, then each group of rows that left with a bar against the largest
group and the one place that already holds its rows. Painted bars follow the skin; every
number is also in the row's words for screen readers. No value is ever shown.
"""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.ui import components
from dataloaderpp.ui.design.tokens import SIZE
from dataloaderpp.ui.drop_off_view import ACTION_TEXT, DropAction, DropLine, DropOffView
from dataloaderpp.ui.grid.colors import DEFAULT_COLORS, GridColors
from dataloaderpp.ui.skins import SPACING

PRIVACY: Final = "Counts, reasons and field names only, never a value"
_BAR_WIDTH: Final = 260


class DropBar(QWidget):
    """One group's bar: its share of the largest group, in the warning color, or the danger
    color for rows Salesforce turned away."""

    def __init__(self, share: float, *, danger: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._share = max(0.0, min(1.0, share))
        self._danger = danger
        self._colors = DEFAULT_COLORS
        self.setFixedSize(_BAR_WIDTH, SIZE.metric_bar + 4)

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.update()

    def share(self) -> float:
        return self._share

    def danger(self) -> bool:
        return self._danger

    @override
    def sizeHint(self) -> QSize:
        return QSize(_BAR_WIDTH, SIZE.metric_bar + 4)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            height = SIZE.metric_bar
            y = (self.height() - height) / 2
            radius = height / 2
            painter.setBrush(QColor(self._colors.track))
            painter.drawRoundedRect(QRectF(0, y, self.width(), height), radius, radius)
            if self._share > 0:
                painter.setBrush(
                    QColor(self._colors.danger if self._danger else self._colors.warning)
                )
                width = max(height, self.width() * self._share)
                painter.drawRoundedRect(QRectF(0, y, width, height), radius, radius)
        finally:
            painter.end()


def _clear(layout: QLayout) -> None:
    while (item := layout.takeAt(0)) is not None:
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        elif (inner := item.layout()) is not None:
            _clear(inner)


def _spoken(line: DropLine) -> str:
    where = ACTION_TEXT.get(line.action, line.kept)
    return f"{line.rows_text} rows: {line.text}" + (f". {where}" if where else "")


class DropOffPanel(QFrame):
    """The tab's card. ``actionRequested`` carries a ``DropAction`` value when a group's
    button is pressed; the Jobs page turns it into the page that holds the rows."""

    actionRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        components.named(self, "jobDropOff", "Where rows went")
        self.setProperty("panel", True)
        self._colors = DEFAULT_COLORS
        self._bars: list[DropBar] = []
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        column.setSpacing(SPACING["s"])
        top = QHBoxLayout()
        self.headline = components.label("", "dropOffHeadline", "panel")
        self.headline.setWordWrap(True)
        top.addWidget(self.headline, 1)
        self.chip = components.label("", "dropOffChip")
        top.addWidget(self.chip)
        column.addLayout(top)
        self.privacy = components.label(PRIVACY, "dropOffPrivacy", "small")
        column.addWidget(self.privacy)
        self.empty = components.label("", "dropOffEmpty", "muted")
        self.empty.setWordWrap(True)
        column.addWidget(self.empty)
        self._strip = QHBoxLayout()
        self._strip.setSpacing(SPACING["xs"])
        column.addLayout(self._strip)
        heading = QHBoxLayout()
        self.groups_heading = components.label("", "dropOffGroupsHeading", "panel")
        heading.addWidget(self.groups_heading, 1)
        self.scale = components.label("", "dropOffScale", "small")
        heading.addWidget(self.scale)
        column.addLayout(heading)
        holder = QWidget()
        self._grid = QGridLayout(holder)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(SPACING["s"])
        self._grid.setVerticalSpacing(SPACING["xs"])
        self._grid.setColumnStretch(2, 1)
        scroll = components.named(QScrollArea(), "dropOffGroups", "Groups of rows that left")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(holder)
        column.addWidget(scroll, 1)
        self._notes = QVBoxLayout()
        column.addLayout(self._notes)
        self.show_view(None, "")

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        for bar in self._bars:
            bar.set_colors(colors)

    def bars(self) -> tuple[DropBar, ...]:
        return tuple(self._bars)

    def show_view(self, view: DropOffView | None, note: str) -> None:
        for layout in (self._strip, self._grid, self._notes):
            _clear(layout)
        self._bars = []
        shown = view is not None
        for widget in (self.headline, self.chip, self.privacy, self.groups_heading, self.scale):
            widget.setVisible(shown)
        self.empty.setVisible(not shown)
        self.empty.setText(note)
        if view is None:
            return
        self.headline.setText(view.headline)
        self.chip.setText(view.chip)
        self.chip.setProperty("chip", "success" if view.accounted else "warning")
        self.chip.style().unpolish(self.chip)
        self.chip.style().polish(self.chip)
        self._fill_strip(view)
        self.groups_heading.setText(view.groups_heading)
        self.scale.setText(view.scale_note)
        self._fill_groups(view)
        for index, text in enumerate(view.notes):
            line = components.label(f"Note: {text}", f"dropOffNote_{index}", "muted")
            line.setWordWrap(True)
            self._notes.addWidget(line)

    def _fill_strip(self, view: DropOffView) -> None:
        for index, box in enumerate(view.strip):
            if box.dropped is not None:
                arrow = components.label(
                    f"{box.dropped_text} \u2192".strip(), f"dropOffArrow_{index}"
                )
                arrow.setProperty("role", "warning" if box.dropped else "muted")
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self._strip.addWidget(arrow)
            card = components.card(
                f"dropOffBox_{index}", f"{box.label}: {box.rows_text} {box.caption}"
            )
            cell = QVBoxLayout(card)
            cell.setContentsMargins(SPACING["s"], SPACING["xs"], SPACING["s"], SPACING["xs"])
            cell.setSpacing(0)
            cell.addWidget(components.label(box.label, f"dropOffBoxLabel_{index}", "overline"))
            cell.addWidget(components.label(box.rows_text, f"dropOffBoxRows_{index}", "metric"))
            cell.addWidget(components.label(box.caption, f"dropOffBoxCaption_{index}", "muted"))
            self._strip.addWidget(card, 1)

    def _fill_groups(self, view: DropOffView) -> None:
        row = 0
        for g_index, group in enumerate(view.groups):
            heading = components.label(group.heading, f"dropOffGroup_{g_index}", "panel")
            self._grid.addWidget(heading, row, 0, 1, 4)
            row += 1
            for l_index, line in enumerate(group.lines):
                key = f"{g_index}_{l_index}"
                count = components.label(line.rows_text, f"dropOffCount_{key}")
                count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                count.setAccessibleName(_spoken(line))
                bar = DropBar(line.share, danger=line.action is DropAction.ADVISOR)
                bar.setObjectName(f"dropOffBar_{key}")
                bar.setAccessibleName(_spoken(line))
                bar.set_colors(self._colors)
                self._bars.append(bar)
                text = components.label(line.text, f"dropOffText_{key}")
                text.setWordWrap(True)
                if line.unexplained:
                    text.setProperty("role", "warning")
                self._grid.addWidget(count, row, 0)
                self._grid.addWidget(bar, row, 1)
                self._grid.addWidget(text, row, 2)
                if line.action is DropAction.NONE:
                    self._grid.addWidget(
                        components.label(line.kept, f"dropOffKept_{key}", "muted"), row, 3
                    )
                else:
                    press = components.button(
                        ACTION_TEXT[line.action], f"dropOffAction_{key}", flat=True
                    )
                    press.clicked.connect(
                        lambda _=False, action=line.action: self.actionRequested.emit(action.value)
                    )
                    self._grid.addWidget(press, row, 3)
                row += 1
        self._grid.setRowStretch(row, 1)
