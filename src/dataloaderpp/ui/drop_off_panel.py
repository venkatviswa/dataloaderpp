"""The Load page's "Where rows went" tab (INT-133 boards 37 and 38; INT-150 boards 47 to 49).

Draws a ``DropOffView``: the headline and whether every row is accounted for, then one of
two views picked with radio buttons. Waterfall (the default): the stages on an axis of
rows lost, with each stage's groups of rows below it. Reasons: one line of the stages,
then every group ranked across stages, largest first. Each group has a bar against the
largest group and the one place that already holds its rows. Painted bars follow the
skin; every number is also in the row's words for screen readers. No value is ever shown.
"""

from __future__ import annotations

from typing import Final, override

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.ui import components
from dataloaderpp.ui.design.tokens import SIZE
from dataloaderpp.ui.drop_off_chart import WaterfallChart
from dataloaderpp.ui.drop_off_view import (
    ACTION_TEXT,
    DropAction,
    DropLine,
    DropOffView,
    ReasonRow,
)
from dataloaderpp.ui.grid.colors import DEFAULT_COLORS, GridColors
from dataloaderpp.ui.skins import SPACING

PRIVACY: Final = "Counts, reasons and field names only, never a value"
WATERFALL: Final = "Waterfall"
REASONS: Final = "Reasons"
REASON_HEADERS: Final = ("", "Rows", "", "Reason", "Stage", "Where the rows are")
_BAR_WIDTH: Final = 260
#: A reason's bar is never drawn shorter than this (board 48).
REASON_MINIMUM: Final = 3


class DropBar(QWidget):
    """One group's bar: its share of the largest group, in the warning color, or the danger
    color for rows Salesforce turned away."""

    def __init__(
        self,
        share: float,
        *,
        danger: bool,
        minimum: float | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._share = max(0.0, min(1.0, share))
        self._danger = danger
        self._minimum = minimum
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
                least = height if self._minimum is None else self._minimum
                width = max(least, self.width() * self._share)
                bar = QRectF(0, y, width, height)
                painter.drawRoundedRect(bar, min(radius, width / 2), radius)
                if self._danger and self._colors.contrast:
                    pattern = QBrush(QColor(self._colors.header), Qt.BrushStyle.BDiagPattern)
                    painter.setBrush(pattern)
                    painter.drawRoundedRect(bar, min(radius, width / 2), radius)
        finally:
            painter.end()


def _clear(layout: QLayout) -> None:
    while (item := layout.takeAt(0)) is not None:
        widget = item.widget()
        if widget is not None:
            # Out of the panel now: deleteLater only runs once control returns to the loop.
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif (inner := item.layout()) is not None:
            _clear(inner)


def _press(panel: DropOffPanel, line: DropLine, key: str) -> QWidget:
    """The group's button, or where its rows are kept when nothing holds them."""
    if line.action is DropAction.NONE:
        return components.label(line.kept, f"dropOffKept_{key}", "muted")
    press = components.button(ACTION_TEXT[line.action], f"dropOffAction_{key}", flat=True)
    press.clicked.connect(
        lambda _=False, action=line.action: panel.actionRequested.emit(action.value)
    )
    return press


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
        self._headings: list[QLabel] = []
        self._view: DropOffView | None = None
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
        self._modes = QHBoxLayout()
        self._modes.setSpacing(SPACING["m"])
        self.waterfall_mode = components.named(
            QRadioButton(WATERFALL), "dropOffWaterfallMode", "Show the waterfall of rows lost"
        )
        self.reasons_mode = components.named(
            QRadioButton(REASONS), "dropOffReasonsMode", "Show the reasons, largest first"
        )
        self.waterfall_mode.setChecked(True)
        self._mode_group = QButtonGroup(self)
        for radio in (self.waterfall_mode, self.reasons_mode):
            self._mode_group.addButton(radio)
            self._modes.addWidget(radio)
            radio.toggled.connect(self._mode_changed)
        self._modes.addStretch(1)
        column.addLayout(self._modes)
        # The chart and both lists scroll together, so the tab fits a small window.
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(SPACING["s"])
        self.chart = WaterfallChart()
        self.chart.stageSelected.connect(self._mark_group)
        inner.addWidget(self.chart)
        self.stage_line = components.label("", "dropOffStageLine")
        self.stage_line.setWordWrap(True)
        inner.addWidget(self.stage_line)
        heading = QHBoxLayout()
        self.groups_heading = components.label("", "dropOffGroupsHeading", "panel")
        self.groups_heading.setWordWrap(True)
        heading.addWidget(self.groups_heading, 1)
        self.scale = components.label("", "dropOffScale", "small")
        self.scale.setWordWrap(True)
        self.scale.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        heading.addWidget(self.scale, 1)
        inner.addLayout(heading)
        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(SPACING["s"])
        self._grid.setVerticalSpacing(SPACING["xs"])
        self._grid.setColumnStretch(2, 1)
        inner.addLayout(self._grid)
        self._notes = QVBoxLayout()
        inner.addLayout(self._notes)
        inner.addStretch(1)
        scroll = components.named(QScrollArea(), "dropOffGroups", "Groups of rows that left")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        column.addWidget(scroll, 1)
        self.show_view(None, "")

    def set_colors(self, colors: GridColors) -> None:
        self._colors = colors
        self.chart.set_colors(colors)
        for bar in self._bars:
            bar.set_colors(colors)

    def bars(self) -> tuple[DropBar, ...]:
        return tuple(self._bars)

    def reasons_shown(self) -> bool:
        return self.reasons_mode.isChecked()

    def marked_groups(self) -> tuple[int, ...]:
        return tuple(i for i, label in enumerate(self._headings) if label.property("marked"))

    def show_view(self, view: DropOffView | None, note: str) -> None:
        self._view = view
        for layout in (self._grid, self._notes):
            _clear(layout)
        self._bars = []
        self._headings = []
        shown = view is not None
        for widget in (
            self.headline,
            self.chip,
            self.privacy,
            self.groups_heading,
            self.scale,
            self.waterfall_mode,
            self.reasons_mode,
        ):
            widget.setVisible(shown)
        self.empty.setVisible(not shown)
        self.empty.setText(note)
        if view is None:
            self.chart.setVisible(False)
            self.stage_line.setVisible(False)
            return
        self.headline.setText(view.headline)
        self.chip.setText(view.chip)
        self.chip.setProperty("chip", "success" if view.accounted else "warning")
        self.chip.style().unpolish(self.chip)
        self.chip.style().polish(self.chip)
        self.chart.set_columns(view.waterfall, view.lost, view.waterfall_spoken)
        self.stage_line.setText(view.stage_line)
        self.stage_line.setAccessibleName(f"Stages: {view.stage_line}")
        self._fill_body(view)
        for index, text in enumerate(view.notes):
            line = components.label(f"Note: {text}", f"dropOffNote_{index}", "muted")
            line.setWordWrap(True)
            self._notes.addWidget(line)

    def _mode_changed(self, checked: bool) -> None:
        if not checked or self._view is None:
            return
        _clear(self._grid)
        self._bars = []
        self._headings = []
        self._fill_body(self._view)

    def _fill_body(self, view: DropOffView) -> None:
        reasons = self.reasons_mode.isChecked()
        self._grid.setColumnStretch(2, 0 if reasons else 1)
        self._grid.setColumnStretch(3, 1 if reasons else 0)
        self.chart.setVisible(not reasons)
        self.stage_line.setVisible(reasons)
        if reasons:
            self.groups_heading.setText(view.reasons_heading)
            self.scale.setText(view.reasons_scale)
            self._fill_reasons(view.reasons)
        else:
            self.groups_heading.setText(view.groups_heading)
            self.scale.setText(view.scale_note)
            self._fill_groups(view)
            self.chart.select(None)

    def _mark_group(self, group: int) -> None:
        for index, label in enumerate(self._headings):
            marked = index == group
            label.setProperty("marked", marked)
            label.style().unpolish(label)
            label.style().polish(label)

    def _fill_reasons(self, reasons: tuple[ReasonRow, ...]) -> None:
        for column, header in enumerate(REASON_HEADERS):
            if header:
                cell = components.label(header, f"dropOffReasonHeader_{column}", "overline")
                if column == 1:
                    cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._grid.addWidget(cell, 0, column)
        for row, reason in enumerate(reasons, start=1):
            key = f"r{reason.rank}"
            line = reason.line
            rank = components.label(str(reason.rank), f"dropOffRank_{key}", "muted")
            count = components.label(line.rows_text, f"dropOffCount_{key}")
            count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            count.setAccessibleName(reason.spoken)
            bar = DropBar(
                line.share, danger=line.action is DropAction.ADVISOR, minimum=REASON_MINIMUM
            )
            bar.setObjectName(f"dropOffBar_{key}")
            bar.setAccessibleName(reason.spoken)
            bar.set_colors(self._colors)
            self._bars.append(bar)
            text = components.label(line.text, f"dropOffText_{key}")
            text.setWordWrap(True)
            if line.unexplained:
                text.setProperty("role", "warning")
            cells: tuple[QWidget, ...] = (
                rank,
                count,
                bar,
                text,
                components.label(reason.stage, f"dropOffStage_{key}", "muted"),
                _press(self, line, key),
            )
            for column, widget in enumerate(cells):
                self._grid.addWidget(widget, row, column)

    def _fill_groups(self, view: DropOffView) -> None:
        row = 0
        for g_index, group in enumerate(view.groups):
            heading = components.label(group.heading, f"dropOffGroup_{g_index}", "panel")
            self._headings.append(heading)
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
                self._grid.addWidget(_press(self, line, key), row, 3)
                row += 1
