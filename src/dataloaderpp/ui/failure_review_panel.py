"""The Advisor's "Review a finished job" panel (INT-131, board 31), over a
``FailureReviewPresenter``.

Left: the job card, Back to the job, Group by and the two notes. Main: the heading, four
stat cards, the group table (each row opens to its input row numbers, Copy row numbers
and Create retry table of these rows…), Export Markdown and Export JSON, and the notes
and status line under them. Nothing here sends anything to Salesforce.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.failure_review import FailureGrouping
from dataloaderpp.ui import components
from dataloaderpp.ui.failure_review_view import (
    BACK,
    BY_CODE,
    BY_FIELD,
    CODES_ONLY,
    COPY_ROWS,
    EXPORTS_HOLD,
    GROUP_BY,
    HEADERS,
    HIDE_ROWS,
    NO_JOB_HINT,
    NO_JOB_TITLE,
    OPENED_FROM,
    SAME_JOB,
    SHOW_ROWS,
    STATUS,
    SUGGESTIONS_ONLY,
    FailureReviewPresenter,
    GroupRow,
    ReviewView,
)
from dataloaderpp.ui.skins import SPACING

_FILTERS: Final = {"markdown": "Markdown (*.md)", "json": "JSON (*.json)"}
_NAMES: Final = {"markdown": "failure-review.md", "json": "failure-review.json"}
_STATS: Final = (
    ("failed", "Failed rows"),
    ("groups", "Groups"),
    ("biggest", "Biggest group"),
    ("suggested", "With a suggestion"),
)


#: Column widths of the group table, so every row lines up under the headings; How to fix
#: (column 4) takes the rest.
COLUMN_WIDTHS: Final = (290, 150, 64, 64, 0, 120, 96)


def _fixed(width: int) -> QWidget:
    holder = QWidget()
    holder.setFixedWidth(width)
    return holder


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    label = components.label(text, name, role)
    label.setWordWrap(True)
    return label


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


class _GroupRow(QFrame):
    """One group: code, field, rows, share and its fix, opening to its row numbers."""

    retry = Signal(int)
    message = Signal(str)

    def __init__(self, row: GroupRow, index: int) -> None:
        super().__init__()
        components.named(self, f"reviewGroup_{index}", f"{row.code} {row.field_text}")
        self.setProperty("panel", True)
        self._row = row
        self._index = index
        column = QVBoxLayout(self)
        column.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        column.setSpacing(SPACING["xs"])
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING["m"])
        cells = (row.code, row.field_text, row.rows_text, row.share_text)
        for column_index, text in enumerate(cells):
            cell = components.label(text, f"reviewGroupCell_{index}_{column_index}")
            cell.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cell.setWordWrap(True)
            cell.setFixedWidth(COLUMN_WIDTHS[column_index])
            grid.addWidget(cell, 0, column_index, Qt.AlignmentFlag.AlignTop)
        fix = _label(row.fix, f"reviewGroupFix_{index}")
        grid.addWidget(fix, 0, 4, Qt.AlignmentFlag.AlignTop)
        rule = components.label(row.rule or "no rule", f"reviewGroupRule_{index}")
        rule.setProperty("chip", "info" if row.has_rule else "neutral")
        holder = _fixed(COLUMN_WIDTHS[5])
        chip_row = QHBoxLayout(holder)
        chip_row.setContentsMargins(0, 0, 0, 0)
        chip_row.addWidget(rule, 0, Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(holder, 0, 5, Qt.AlignmentFlag.AlignTop)
        self.toggle = components.button(SHOW_ROWS, f"reviewGroupToggle_{index}", flat=True)
        self.toggle.setFixedWidth(COLUMN_WIDTHS[6])
        self.toggle.clicked.connect(self._flip)
        grid.addWidget(self.toggle, 0, 6, Qt.AlignmentFlag.AlignTop)
        grid.setColumnStretch(4, 1)
        column.addLayout(grid)
        self.body = components.named(QWidget(), f"reviewGroupBody_{index}")
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(SPACING["xs"])
        self.rows_line = _label(row.rows_line, f"reviewGroupRows_{index}", "small")
        self.rows_line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.rows_line)
        actions = QHBoxLayout()
        actions.setSpacing(SPACING["s"])
        self.copy = components.button(COPY_ROWS, f"reviewGroupCopy_{index}", icon="clipboard-list")
        self.copy.clicked.connect(self._copy)
        self.make_retry = components.button(
            row.retry_text, f"reviewGroupRetry_{index}", icon="redo-2"
        )
        self.make_retry.clicked.connect(lambda: self.retry.emit(self._index))
        actions.addWidget(self.copy)
        actions.addWidget(self.make_retry)
        actions.addStretch(1)
        body.addLayout(actions)
        column.addWidget(self.body)
        self.body.setVisible(False)

    def _flip(self) -> None:
        opened = not self.body.isVisibleTo(self)
        self.body.setVisible(opened)
        self.toggle.setText(HIDE_ROWS if opened else SHOW_ROWS)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self._row.copy_text)
        self.message.emit(f"Copied {self._row.rows:,} row numbers.")


class FailureReviewPanel(QWidget):
    """Review a finished job's failures, over a ``FailureReviewPresenter``."""

    message = Signal(str)
    #: Back to the job: the Load page should show this job again.
    backRequested = Signal(str)

    def __init__(self, presenter: FailureReviewPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("failureReview")
        self._presenter = presenter
        self._stats: dict[str, QLabel] = {}
        self._groups: list[_GroupRow] = []
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "reviewSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_side())
        splitter.addWidget(self._build_main())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 900])
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(splitter)
        self.refresh()

    @property
    def presenter(self) -> FailureReviewPresenter:
        return self._presenter

    # -- layout -------------------------------------------------------------------------

    def _build_side(self) -> QWidget:
        side = components.card("reviewSide", "The job")
        column = QVBoxLayout(side)
        column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        column.setSpacing(SPACING["s"])
        job = components.card("reviewJobCard", "Job under review")
        job_column = QVBoxLayout(job)
        job_column.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        self._job_line = _label("", "reviewJobLine")
        job_column.addWidget(self._job_line)
        job_column.addWidget(_label(OPENED_FROM, "reviewOpenedFrom", "small"))
        self._back = components.button(BACK, "reviewBack", flat=True, icon="undo-2")
        self._back.clicked.connect(self._back_clicked)
        job_column.addWidget(self._back, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(job)
        column.addWidget(components.label(GROUP_BY, "reviewGroupBy", "panel"))
        self._by_field = components.named(QRadioButton(BY_FIELD), "reviewByField")
        self._by_code = components.named(QRadioButton(BY_CODE), "reviewByCode")
        self._by_field.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self._by_field)
        group.addButton(self._by_code)
        self._by_code.toggled.connect(self._grouping_toggled)
        column.addWidget(self._by_field)
        column.addWidget(self._by_code)
        column.addWidget(_label(SUGGESTIONS_ONLY, "reviewSuggestionsOnly", "small"))
        column.addWidget(_label(CODES_ONLY, "reviewCodesOnly", "small"))
        column.addStretch(1)
        return side

    def _build_main(self) -> QWidget:
        scroll = components.named(QScrollArea(), "reviewScroll", "Failure review")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = components.named(QWidget(), "reviewMain")
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, SPACING["s"], 0)
        column.setSpacing(SPACING["m"])
        self._heading = _label("", "reviewHeading", "panel")
        self._sub = _label("", "reviewSub", "muted")
        column.addWidget(self._heading)
        column.addWidget(self._sub)
        self._empty = components.named(QWidget(), "reviewEmpty")
        empty = QVBoxLayout(self._empty)
        empty.setContentsMargins(0, SPACING["l"], 0, SPACING["l"])
        empty.addWidget(components.label(NO_JOB_TITLE, "reviewEmptyTitle", "panel"))
        self._empty_hint = _label(NO_JOB_HINT, "reviewEmptyHint", "muted")
        empty.addWidget(self._empty_hint)
        column.addWidget(self._empty)
        self._body = components.named(QWidget(), "reviewBody")
        body = QVBoxLayout(self._body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(SPACING["m"])
        stats = QHBoxLayout()
        stats.setSpacing(SPACING["m"])
        for key, title in _STATS:
            card = components.card(f"reviewStat_{key}", title)
            card_column = QVBoxLayout(card)
            card_column.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
            card_column.addWidget(components.label(title, f"reviewStatTitle_{key}", "small"))
            value = components.label("", f"reviewStatValue_{key}", "panel")
            card_column.addWidget(value)
            self._stats[key] = value
            stats.addWidget(card, 1)
        body.addLayout(stats)
        header = QGridLayout()
        header.setContentsMargins(SPACING["m"], 0, SPACING["m"], 0)
        header.setHorizontalSpacing(SPACING["m"])
        for index, text in enumerate(HEADERS):
            heading = components.label(text, f"reviewHeader_{index}", "small")
            if index != 4:
                heading.setFixedWidth(COLUMN_WIDTHS[index])
            header.addWidget(heading, 0, index)
        header.setColumnStretch(4, 1)
        header.addWidget(_fixed(COLUMN_WIDTHS[5]), 0, 5)
        header.addWidget(_fixed(COLUMN_WIDTHS[6]), 0, 6)
        body.addLayout(header)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(SPACING["xs"])
        body.addLayout(self._rows)
        exports = QHBoxLayout()
        exports.setSpacing(SPACING["s"])
        self._export_md = components.button("Export Markdown", "reviewExportMd", icon="download")
        self._export_json = components.button("Export JSON", "reviewExportJson", icon="download")
        self._export_md.clicked.connect(lambda: self._export("markdown"))
        self._export_json.clicked.connect(lambda: self._export("json"))
        exports.addWidget(self._export_md)
        exports.addWidget(self._export_json)
        exports.addStretch(1)
        body.addLayout(exports)
        body.addWidget(_label(SAME_JOB, "reviewSameJob", "small"))
        body.addWidget(_label(EXPORTS_HOLD, "reviewExportsHold", "small"))
        column.addWidget(self._body)
        self._status = components.label(STATUS, "reviewStatus", "small")
        column.addWidget(self._status)
        column.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    # -- showing ------------------------------------------------------------------------

    def open_job(self, job_id: str) -> None:
        self._presenter.open(job_id)
        self.refresh()
        problem = self._presenter.problem
        if problem:
            self.message.emit(problem)

    def refresh(self) -> None:
        p = self._presenter
        view = p.view
        self._show(view)
        self._back.setEnabled(p.job_id is not None)
        if view is None:
            self._job_line.setText(p.job_id or NO_JOB_TITLE)
            self._empty_hint.setText(p.problem or NO_JOB_HINT)

    def _show(self, view: ReviewView | None) -> None:
        self._empty.setHidden(view is not None)
        self._body.setHidden(view is None)
        self._heading.setText(view.heading if view else "Review a finished job")
        self._sub.setText(view.sub_line if view else "")
        self._sub.setHidden(view is None)
        for widget in self._groups:
            widget.setParent(None)
            widget.deleteLater()
        self._groups = []
        _clear(self._rows)
        if view is None:
            return
        self._job_line.setText(view.job_line)
        values = {
            "failed": view.failed_text,
            "groups": view.groups_text,
            "biggest": view.biggest_text,
            "suggested": view.suggested_text,
        }
        for key, value in values.items():
            self._stats[key].setText(value)
        for index, row in enumerate(view.rows):
            widget = _GroupRow(row, index)
            widget.retry.connect(self._retry)
            widget.message.connect(self.message)
            self._rows.addWidget(widget)
            widget.show()
            self._groups.append(widget)

    def group_widgets(self) -> list[_GroupRow]:
        return list(self._groups)

    # -- actions ------------------------------------------------------------------------

    def _grouping_toggled(self, by_code: bool) -> None:
        grouping = FailureGrouping.CODE if by_code else FailureGrouping.CODE_AND_FIELD
        self._presenter.set_grouping(grouping)
        self.refresh()

    def _back_clicked(self) -> None:
        job_id = self._presenter.job_id
        if job_id is not None:
            self.backRequested.emit(job_id)

    def _retry(self, index: int) -> None:
        try:
            words = self._presenter.retry(index)
        except DataLoaderError as error:
            words = str(error)
        self.message.emit(words)

    def pick_export_path(self, kind: str) -> str:
        """Where to save; tests replace this."""
        path, _chosen = QFileDialog.getSaveFileName(
            self, "Export failure review", _NAMES[kind], _FILTERS[kind]
        )
        return path

    def _export(self, kind: str) -> None:
        path = self.pick_export_path(kind)
        if not path:
            return
        try:
            self.message.emit(self._presenter.export(kind, Path(path)))
        except OSError as error:
            self.message.emit(str(error) or "The export failed.")

    @property
    def export_buttons(self) -> tuple[QPushButton, QPushButton]:
        return self._export_md, self._export_json


__all__ = ["FailureReviewPanel"]
