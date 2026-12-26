"""The Validate page (INT-031), laid out as the approved mockup 07 and, since INT-063, in the
Dec 15 visual standard with the outside review's notes.

A title row with the page mark, what is checked against what and Run checks as the one
primary. A setup card: the table, the saved mapping, Look up parent keys in the org, when
it was checked and the run's verdict as a chip. Four tiles count the rows ready locally,
with a warning, blocked and unknown, each with its icon and share of the rows, and a
quality bar splits the rows by state under them. Left, the issue navigator: each check on a
field with its tone, the field and the row count. Right, the selected issue's rows with the
offending cells washed in the issue's tone, and Fix in Prepare, Exclude affected rows, Put
rows back and Export issue rows. The footer says plainly that these are local checks and
not a Salesforce dry run, with Export clean rows and a Go to load button that waits for
release 0.4.0. Widgets show only what the ``ValidationPresenter`` holds (GUI-01); a run
reads the table on a worker thread, so the window stays responsive.
"""

from __future__ import annotations

import threading
from typing import Final, override

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.exports import DATA_LOADER_NOTE
from dataloaderpp.ui import components, icons
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.grid.bars import DistributionBar
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId, chip_colors
from dataloaderpp.ui.validation_view import FOOTER, IssueDetail, ValidationPresenter

_JOIN_SECONDS: Final = 5.0
_TILE_NAMES: Final = ("ready", "warning", "blocked", "unknown")
_TILE_WORDS: Final = ("Ready locally", "Warning", "Blocked", "Unknown")
#: Each tile's icon and chip tone (INT-063); Lucide shapes already in the app.
_TILE_ICONS: Final = ("circle-check", "triangle-alert", "x", "circle-help")
_TILE_TONES: Final = ("success", "warning", "danger", "neutral")
_TILE_ICON_SIZE: Final = 18
#: An issue row's chip tone, its field and its row count in words (INT-063).
TONE_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 61
FIELD_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 62
COUNT_ROLE: Final = int(Qt.ItemDataRole.UserRole) + 63
_ISSUE_ROW: Final = 52
_DOT: Final = 8
#: Before any run (INT-106, board 23).
NOT_CHECKED: Final = "Not checked yet"
NO_SAVED_MAPPING: Final = "No saved mapping yet"
NO_MAPPING_DETAIL: Final = "None saved yet. Map links your columns to Salesforce fields."
_STEP_ICON_SIZE: Final = 18

type _Index = QModelIndex | QPersistentModelIndex


class _Bridge(QObject):
    done = Signal(object)
    failed = Signal(object)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def _combo(name: str, accessible: str, placeholder: str) -> QComboBox:
    box = components.named(QComboBox(), name, accessible)
    box.setPlaceholderText(placeholder)
    box.setMinimumContentsLength(16)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    return box


def _field(text: str, box: QComboBox) -> QVBoxLayout:
    """A setup box with its label over it, tied to it for screen readers (INT-106)."""
    column = QVBoxLayout()
    column.setSpacing(SPACING["xs"])
    made = components.label(text, f"{box.objectName()}Label", "small")
    made.setBuddy(box)
    column.addWidget(made)
    column.addWidget(box)
    return column


def _icon_label(name: str, icon: str, *, mark: bool = False) -> QLabel:
    """A picture, not a control: the theme paints it in the accent (a page mark) or muted."""
    made = components.named(QLabel(), name)
    made.setProperty("pageMark" if mark else "inlineIcon", True)
    made.setProperty(components.ICON_PROPERTY, icon)
    side = 40 if mark else 18
    made.setFixedSize(side, side)
    made.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return made


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


class IssueDelegate(components.RowDelegate):
    """An issue navigator row (INT-063): a dot in the issue's tone, the check's name over
    the field in the secondary color, and the row count as a chip at the right."""

    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self._skin: Skin = SKINS[SkinId.STANDARD]

    def set_skin(self, skin: Skin) -> None:
        self._skin = skin
        self.set_accent(skin.tokens.accent)

    def skin(self) -> Skin:
        return self._skin

    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(super().sizeHint(option, index).width(), _ISSUE_ROW)

    @override
    def initStyleOption(self, option: QStyleOptionViewItem, index: _Index) -> None:
        super().initStyleOption(option, index)
        option.text = ""  # the words are painted below, in two lines

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        tone = str(index.data(TONE_ROLE) or "neutral")
        fg, bg = chip_colors(self._skin, tone)
        rect = option.rect.adjusted(SPACING["m"], 0, -SPACING["s"], 0)
        metrics = option.fontMetrics
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            count = str(index.data(COUNT_ROLE) or "")
            chip_w = metrics.horizontalAdvance(count) + SPACING["s"] * 2
            chip_h = metrics.height() + 4
            chip = QRect(rect.right() - chip_w, rect.center().y() - chip_h // 2, chip_w, chip_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(bg))
            painter.drawRoundedRect(chip, 6, 6)
            painter.setBrush(QColor(fg))
            painter.drawEllipse(rect.x(), rect.center().y() - _DOT // 2, _DOT, _DOT)
            painter.setPen(QColor(fg))
            painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), count)
            text_x = rect.x() + _DOT + SPACING["s"]
            room = max(0, chip.x() - SPACING["s"] - text_x)
            half = rect.height() // 2
            title_font = QFont(option.font)
            title_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(title_font)
            painter.setPen(QColor(self._skin.tokens.text))
            title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            painter.drawText(
                QRect(text_x, rect.y() + 4, room, half - 4),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, room),
            )
            painter.setFont(option.font)
            painter.setPen(QColor(self._skin.tokens.muted))
            field = str(index.data(FIELD_ROLE) or "")
            painter.drawText(
                QRect(text_x, rect.y() + half + 2, room, half - 4),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop),
                metrics.elidedText(field, Qt.TextElideMode.ElideRight, room),
            )
        finally:
            painter.restore()


class FlaggedCellDelegate(components.RowDelegate):
    """The affected rows' cells (INT-063): the shared row look, and a cell holding the
    offending value washed in its brush with its text in the item's foreground. Painted
    here because the table's stylesheet would draw over an item's own background."""

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        brush = index.data(Qt.ItemDataRole.BackgroundRole)
        if not isinstance(brush, QBrush) or brush.style() == Qt.BrushStyle.NoBrush:
            return
        pen = index.data(Qt.ItemDataRole.ForegroundRole)
        rect = option.rect.adjusted(0, 1, 0, -1)
        painter.save()
        try:
            painter.fillRect(rect, brush)
            if isinstance(pen, QBrush):
                painter.setPen(pen.color())
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            inner = rect.adjusted(SPACING["s"], 0, -SPACING["s"], 0)
            painter.drawText(
                inner,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                option.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, inner.width()),
            )
        finally:
            painter.restore()


class ValidationPage(QWidget):
    """Local checks of a table against a saved mapping, over a ``ValidationPresenter``."""

    message = Signal(str)
    #: The page showed new state; the window recomputes the step footer (INT-086).
    changed = Signal()
    #: Fix in Prepare: (table ID, source column), for the Prepare page's fix step.
    fixRequested = Signal(str, str)
    #: A clean or issue table was kept; the Data page lists it.
    tableKept = Signal()
    #: Go to Map, from the checklist before a run (INT-106).
    mapRequested = Signal()

    def __init__(self, presenter: ValidationPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("validationPage")
        self._presenter = presenter
        self._worker: threading.Thread | None = None
        #: A workspace or environment change that came while the checks ran: it applies
        #: when they end, so the run's result stays with what it checked.
        self._queued_workspace: tuple[str | None, str | None] | None = None
        self._queued_environment: tuple[str | None, str] | None = None
        self._filling = False
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self._detail: IssueDetail | None = None
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._run_done)
        self._bridge.failed.connect(self._run_failed)
        self._build()
        self._paint_tile_icons()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_title())
        column.addWidget(self._build_header())
        column.addLayout(self._build_tiles())
        self._distribution = components.named(DistributionBar(), "valDistribution", "Rows by state")
        column.addWidget(self._distribution)
        self._excluded = _label("", "valExcluded", "small")
        column.addWidget(self._excluded)
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "valSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_issues())
        splitter.addWidget(self._build_detail())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 900])
        self._splitter = splitter
        column.addWidget(splitter, 1)
        column.addWidget(self._build_checklist(), 1)
        column.addWidget(self._build_footer())

    def _build_title(self) -> QWidget:
        """The title row (INT-063): the mark, Validate and what is checked, then Run checks
        as the page's one primary action."""
        row_widget = components.named(QWidget(), "valTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        mark = _icon_label("valMark", "circle-check", mark=True)
        mark.setAccessibleName("Validate")
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        self._title = components.label("Validate", "valTitle", "pageTitle")
        names.addWidget(self._title)
        self._what = _label("", "valWhat", "muted")
        names.addWidget(self._what)
        self._banner = _label("", "valBanner", "muted")
        names.addWidget(self._banner)
        row.addLayout(names, 1)
        self._run = components.button("Run checks", "valRun", primary=True, icon="play")
        self._run.clicked.connect(self.run_checks)
        components.add_shortcut(self._run, "F5")
        row.addWidget(self._run, 0, Qt.AlignmentFlag.AlignVCenter)
        return row_widget

    def _build_header(self) -> QWidget:
        """The setup card: what is checked against what, how, and the run's verdict."""
        panel = components.card("valHeader", "What is checked")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        layout.setSpacing(SPACING["xs"])
        row = QHBoxLayout()
        row.setSpacing(SPACING["s"])
        self._table = _combo("valTable", "Table to check", "Pick a table")
        self._table.setMinimumContentsLength(20)
        self._table.activated.connect(lambda _i: self._chosen())
        self._mapping = _combo("valMapping", "Saved mapping", "Pick a saved mapping")
        self._mapping.activated.connect(lambda _i: self._chosen())
        self._sign_in = components.named(QCheckBox("Look up parent keys in the org"), "valSignIn")
        self._sign_in.setToolTip(
            "Signs in to the environment and reads parent records; nothing is written."
        )
        # INT-106: a label over each box says what it is (board 23).
        row.addLayout(_field("Table", self._table), 3)
        row.addWidget(_icon_label("valArrow", "arrow-right"), 0, Qt.AlignmentFlag.AlignBottom)
        row.addLayout(_field("Saved mapping", self._mapping), 2)
        row.addSpacing(SPACING["s"])
        row.addWidget(self._sign_in, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(row)
        line = QHBoxLayout()
        self._checked = _label("", "valChecked", "small")
        line.addWidget(self._checked, 1)
        self._verdict = components.label("", "valVerdict")
        line.addWidget(self._verdict, 0, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(line)
        return panel

    def _build_tiles(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["m"])
        self._tiles: list[tuple[QLabel, QLabel]] = []
        self._shares: list[QLabel] = []
        self._tile_icons: list[QLabel] = []
        for name, words in zip(_TILE_NAMES, _TILE_WORDS, strict=True):
            tile = components.card(f"valTile_{name}", words)
            layout = QVBoxLayout(tile)
            layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
            layout.setSpacing(2)
            top = QHBoxLayout()
            top.setSpacing(SPACING["s"])
            icon = components.named(QLabel(), f"valTileIcon_{name}")
            icon.setFixedSize(_TILE_ICON_SIZE, _TILE_ICON_SIZE)
            caption = components.label(words, f"valTileLabel_{name}", "muted")
            top.addWidget(icon)
            top.addWidget(caption, 1)
            layout.addLayout(top)
            count = components.label("-", f"valTileCount_{name}", "metric")
            share = components.label("", f"valTileShare_{name}", "small")
            layout.addWidget(count)
            layout.addWidget(share)
            self._tiles.append((count, caption))
            self._shares.append(share)
            self._tile_icons.append(icon)
            row.addWidget(tile, 1)
        return row

    def _build_issues(self) -> QWidget:
        panel = components.card("valIssuesCard", "Issues by check")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["xs"])
        layout.addWidget(components.label("Issues", "valIssuesTitle", "panel"))
        self._issue_count = components.label("", "valIssuesCount", "small")
        layout.addWidget(self._issue_count)
        self._issues = components.named(QListWidget(), "valIssues", "Issues by check")
        self._issue_delegate = IssueDelegate(self._issues)
        self._issues.setItemDelegate(self._issue_delegate)
        self._issues.setFrameShape(QFrame.Shape.NoFrame)
        self._issues.currentRowChanged.connect(self._issue_selected)
        self._issues_empty = components.attach_empty_state(
            self._issues, "No issues yet", "Run the checks first."
        )
        layout.addWidget(self._issues, 1)
        panel.setMinimumWidth(260)
        return panel

    def _build_detail(self) -> QWidget:
        panel = components.card("valDetail", "Affected rows")
        self._detail_card = panel
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.setSpacing(SPACING["xs"])
        top = QHBoxLayout()
        self._heading = components.label("Pick an issue", "valIssueHeading", "panel")
        self._state_chip = components.label("", "valIssueChip")
        top.addWidget(self._heading, 1)
        top.addWidget(self._state_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)
        self._why = _label("", "valIssueWhy", "muted")
        layout.addWidget(self._why)
        self._rows = components.named(QTableWidget(0, 0), "valRows", "Affected rows")
        self._rows.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._rows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        components.style_table(self._rows)
        self._rows.setItemDelegate(FlaggedCellDelegate(self._rows))
        self._rows.verticalHeader().setVisible(False)
        self._rows.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._rows.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._rows, 1)
        self._shown = components.label("", "valShown", "small")
        layout.addWidget(self._shown)
        bar = QHBoxLayout()
        bar.setSpacing(SPACING["s"])
        self._fix = components.button("Fix in Prepare", "valFix", icon="wand-sparkles")
        self._fix.setToolTip("Opens Prepare with a fix step for this column.")
        self._fix.clicked.connect(self._fix_clicked)
        self._exclude = components.button("Exclude affected rows", "valExclude", icon="x")
        self._exclude.setToolTip("Sets these rows aside; they stay out of the clean rows.")
        self._exclude.clicked.connect(self._exclude_clicked)
        self._include = components.button("Put rows back", "valInclude", flat=True)
        self._include.clicked.connect(self._include_clicked)
        self._export_issues = components.button(
            "Export issue rows", "valExportIssues", icon="download"
        )
        self._export_issues.clicked.connect(lambda: self._export("issues"))
        for widget in (self._fix, self._exclude, self._include):
            bar.addWidget(widget)
        bar.addStretch(1)
        bar.addWidget(self._export_issues)
        layout.addLayout(bar)
        return panel

    def _build_checklist(self) -> QWidget:
        """Before any run (INT-106, board 23): what comes first, in order, in place of the
        issue list and the rows."""
        panel = components.card("valChecklist", "Before the checks")
        self._checklist = panel
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["l"], SPACING["l"], SPACING["l"], SPACING["l"])
        layout.setSpacing(SPACING["m"])
        layout.addWidget(components.label("Nothing checked yet", "valChecklistTitle", "heading"))
        self._steps: list[tuple[QWidget, QLabel, QLabel]] = []
        self._go_to_map = components.button("Go to Map", "valGoToMap", icon="arrow-left-right")
        self._go_to_map.clicked.connect(self.mapRequested.emit)
        for name, words, button in (
            ("valStepImport", "Import a table", None),
            ("valStepMapping", "Save a mapping for it on Map", self._go_to_map),
            ("valStepRun", "Run checks", None),
        ):
            step = components.named(QWidget(), name, words)
            row = QHBoxLayout(step)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(SPACING["s"])
            icon = components.named(QLabel(), f"{name}Icon")
            icon.setFixedSize(_STEP_ICON_SIZE, _STEP_ICON_SIZE)
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(components.label(words, f"{name}Title"))
            detail = _label("", f"{name}Detail", "small")
            texts.addWidget(detail)
            row.addLayout(texts, 1)
            if button is not None:
                row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(step)
            self._steps.append((step, icon, detail))
        layout.addWidget(_label(FOOTER, "valChecklistNote", "small"))
        layout.addStretch(1)
        return panel

    def _paint_steps(self) -> None:
        for step, icon, _detail in self._steps:
            done = step.property("done") is True
            color = chip_colors(self._skin, "success")[0] if done else self._skin.tokens.muted
            name = "circle-check" if done else "circle-dashed"
            icon.setPixmap(icons.pixmap(name, color, _STEP_ICON_SIZE))
            icon.setAccessibleName("Done" if done else "Not done yet")

    def _show_checklist(self, before: bool, reason: str | None) -> None:
        """The checklist stands in for the issue list, the rows and the footer before a
        run; the actions show once a run is in (INT-106)."""
        p = self._presenter
        self._checklist.setVisible(before)
        self._splitter.setVisible(not before)
        self._footer.setVisible(not before)
        mapped = bool(self._mapping.count())
        table = self._table.currentText() if p.table_id else ""
        dones = (p.table_id is not None, mapped, False)
        details = (
            table or "Import a file on the Import step.",
            self._mapping.currentText() if mapped else NO_MAPPING_DETAIL,
            reason or "Ready: Run checks at the top checks every row on this computer.",
        )
        for (step, _icon, detail), done, words in zip(self._steps, dones, details, strict=True):
            step.setProperty("done", done)
            detail.setText(words)
        self._go_to_map.setVisible(not mapped)
        self._paint_steps()

    def _build_footer(self) -> QWidget:
        footer = components.named(QFrame(), "valFooter")
        self._footer = footer
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_label(FOOTER, "valFooterNote", "small"), 1)
        self._export_clean = components.button(
            "Export clean rows", "valExportClean", icon="download"
        )
        self._export_clean.clicked.connect(lambda: self._export("clean"))
        layout.addWidget(self._export_clean)
        # Board 46 (INT-149): the ready rows as the CSV a load would send, for another tool.
        self._download = components.button(
            "Download load-ready CSV", "valLoadReady", icon="download"
        )
        self._download.clicked.connect(self._download_clicked)
        layout.addWidget(self._download)
        return footer

    def set_skin(self, skin: Skin) -> None:
        """Take the window's skin for what the page paints itself (INT-063): the tile
        icons, the issue rows, the quality bar and the offending cells."""
        self._skin = skin
        self._issue_delegate.set_skin(skin)
        self._distribution.set_colors(GridColors.for_skin(skin))
        qt_theme.recolor(self, skin)
        self._paint_tile_icons()
        self._paint_steps()
        self._show_detail(self._detail)
        self._issues.viewport().update()

    def skin(self) -> Skin:
        return self._skin

    def _paint_tile_icons(self) -> None:
        for label, name, tone in zip(self._tile_icons, _TILE_ICONS, _TILE_TONES, strict=True):
            label.setPixmap(icons.pixmap(name, chip_colors(self._skin, tone)[0], _TILE_ICON_SIZE))

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> ValidationPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if self.busy:
            self._queued_workspace = (workspace_id, client_id)
            return
        self._presenter.set_workspace(workspace_id, client_id)
        self.refresh()

    def set_environment(self, environment_id: str | None, label: str) -> None:
        if self.busy:
            self._queued_environment = (environment_id, label)
            return
        self._presenter.set_environment(environment_id, label)
        self.refresh()

    def refresh(self) -> None:
        """Show what the presenter holds now, then tell the window so the step footer can
        follow (INT-086)."""
        self._show_now()
        self.changed.emit()

    def _show_now(self) -> None:
        p = self._presenter
        self._filling = True
        try:
            self._fill(self._table, p.tables(), p.table_id or self._table.currentData())
            self._fill(self._mapping, p.mappings(), p.mapping_id or self._mapping.currentData())
            self._mapping.setEnabled(self._mapping.count() > 0)
            self._mapping.setPlaceholderText(
                "Pick a saved mapping" if self._mapping.count() else NO_SAVED_MAPPING
            )
            if not self.busy:
                table, mapping = self._table.currentData(), self._mapping.currentData()
                p.choose(
                    table if isinstance(table, str) else None,
                    mapping if isinstance(mapping, str) else None,
                )
            self._issues.clear()
            lines = p.issues()
            for line in lines:
                item = QListWidgetItem(line.title)
                item.setData(TONE_ROLE, line.tone)
                item.setData(FIELD_ROLE, f"{line.field} · {line.state}")
                item.setData(COUNT_ROLE, line.count)
                item.setData(Qt.ItemDataRole.ToolTipRole, f"{line.label}: {line.count}")
                item.setData(
                    Qt.ItemDataRole.AccessibleTextRole,
                    f"{line.label}, {line.state}, {line.count}",
                )
                self._issues.addItem(item)
        finally:
            self._filling = False
        title, hint = p.issues_empty()
        self._issues_empty.set_text(title, hint)
        # INT-097: after a clean run there is no issue to pick, so the detail folds away.
        self._detail_card.setHidden(p.run_result is not None and not lines)
        fields = {line.field for line in lines}
        self._issue_count.setText(
            f"{len(lines):,} check{'s' if len(lines) != 1 else ''} on "
            f"{len(fields):,} field{'s' if len(fields) != 1 else ''}"
            if lines
            else ""
        )
        _validate, _sep, what = p.title().partition(" · ")
        self._what.setText(what)
        self._what.setHidden(not what)
        self._checked.setText(p.checked())
        self._checked.setHidden(not p.checked())
        before = p.run_result is None
        # INT-106: before a run the checklist says what comes first, so the banner goes.
        self._banner.setText(p.banner())
        self._banner.setHidden(before or not p.banner())
        words, tone = p.verdict()
        self._verdict.setText(words)
        self._verdict.setProperty("chip", tone if words else None)
        self._verdict.setHidden(not words)
        _repolish(self._verdict)
        tiles = p.tiles()
        for i, (count, caption) in enumerate(self._tiles):
            tile = tiles[i] if i < len(tiles) else None
            count.setText(f"{tile.count:,}" if tile else "")
            count.setHidden(tile is None)
            caption.setText(tile.label if tile else _TILE_WORDS[i])
            count.setProperty("tone", tile.tone if tile else None)
            count.setProperty("tileTone", tile.chip if tile and tile.count else None)
            _repolish(count)
            self._shares[i].setText(tile.share if tile else NOT_CHECKED)
        segments = p.distribution()
        self._distribution.set_segments(segments)
        self._distribution.setHidden(not segments)
        self._distribution.setAccessibleDescription(
            ", ".join(f"{tile.count:,} {tile.label.split()[0].lower()}" for tile in tiles)
        )
        self._excluded.setText(p.excluded_note())
        self._excluded.setHidden(not p.excluded_note())
        reason = p.can_run()
        self._run.setEnabled(reason is None and not self.busy)
        self._run.setText("Re-run checks" if p.run_result is not None else "Run checks")
        self._run.setToolTip(reason or "Checks every row on this computer.")
        self._show_checklist(before, reason)
        exported = p.can_export()
        for button in (self._export_clean, self._export_issues):
            button.setEnabled(exported is None and not self.busy)
            button.setToolTip(exported or "Keeps the rows as a new table, then exports it.")
        download = p.can_download()
        self._download.setEnabled(download is None and not self.busy)
        self._download.setToolTip(f"{p.load_ready_note()}\n\n{DATA_LOADER_NOTE}")
        self._download.setAccessibleDescription(p.load_ready_note())
        index = p.selected_index()
        self._filling = True
        try:
            self._issues.setCurrentRow(index)
        finally:
            self._filling = False
        self._show_detail(p.detail() if index >= 0 else None)

    @staticmethod
    def _fill(box: QComboBox, items: list[tuple[str, str]], current: object) -> None:
        box.clear()
        for value, text in items:
            box.addItem(text, value)
        index = box.findData(current) if current is not None else -1
        if index < 0 and box.count() == 1:
            index = 0
        box.setCurrentIndex(index)

    # -- running --------------------------------------------------------------------------

    def run_checks(self) -> None:
        """Run the checks on a worker thread."""
        if self.busy:
            return
        self._chosen()
        presenter, bridge = self._presenter, self._bridge
        sign_in = self._sign_in.isChecked()

        def work() -> None:
            try:
                words = presenter.run(sign_in=sign_in)
            except BaseException as error:  # noqa: BLE001 - worded below
                bridge.failed.emit(error)
                return
            bridge.done.emit(words)

        self._worker = threading.Thread(target=work, name="validation", daemon=True)
        self._worker.start()
        self._run.setEnabled(False)
        self._run.setText("Checking…")
        self.message.emit("Checking every row on this computer…")

    def _run_done(self, words: object) -> None:
        self._join()
        self.message.emit(str(words))
        self._apply_queued()
        self.refresh()
        if self._issues.count():
            self._issues.setCurrentRow(0)

    def _run_failed(self, error: object) -> None:
        self._join()
        self.message.emit(
            failure_text(error) if isinstance(error, BaseException) else "The checks failed."
        )
        self._apply_queued()
        self.refresh()

    def _apply_queued(self) -> None:
        """Apply a workspace or environment change that came while the checks ran."""
        workspace, self._queued_workspace = self._queued_workspace, None
        environment, self._queued_environment = self._queued_environment, None
        if workspace is not None:
            self._presenter.set_workspace(*workspace)
        if environment is not None:
            self._presenter.set_environment(*environment)

    def _join(self) -> None:
        worker = self._worker
        if worker is not None:
            worker.join(_JOIN_SECONDS)
        self._worker = None

    def wait(self) -> None:
        """Wait for a running check (tests and shutdown)."""
        self._join()

    def shutdown(self) -> None:
        self._join()

    # -- the selected issue -------------------------------------------------------------

    def _chosen(self) -> None:
        if self._filling:
            return
        if self.busy:
            # The running checks keep their table and mapping, so the result is never
            # shown, exported or handed on under another table's name.
            self._filling = True
            try:
                for box, chosen in (
                    (self._table, self._presenter.table_id),
                    (self._mapping, self._presenter.mapping_id),
                ):
                    box.setCurrentIndex(box.findData(chosen) if chosen is not None else -1)
            finally:
                self._filling = False
            self.message.emit("The checks are running. Pick another table when they end.")
            return
        table, mapping = self._table.currentData(), self._mapping.currentData()
        self._presenter.choose(
            table if isinstance(table, str) else None,
            mapping if isinstance(mapping, str) else None,
        )
        self._run.setEnabled(self._presenter.can_run() is None and not self.busy)

    def _issue_selected(self, index: int) -> None:
        if self._filling:
            return
        try:
            detail = self._presenter.select_issue(index)
        except DataLoaderError as error:
            self.message.emit(str(error))
            detail = None
        self._show_detail(detail)

    def _show_detail(self, detail: IssueDetail | None) -> None:
        self._detail = detail
        shown = detail is not None
        for button in (self._fix, self._exclude):
            button.setEnabled(shown)
        run = self._presenter.run_result
        self._include.setEnabled(run is not None and bool(run.excluded))
        self._state_chip.setHidden(not shown)
        if detail is None:
            self._heading.setText("Pick an issue" if run else "No checks run yet")
            self._why.setText("")
            self._shown.setText("")
            self._rows.setRowCount(0)
            self._rows.setColumnCount(0)
            return
        self._fix.setEnabled(self._presenter.issue_source() is not None)
        self._heading.setText(detail.heading)
        line = next(
            (found for found in self._presenter.issues()[self._presenter.selected_index() :][:1]),
            None,
        )
        self._state_chip.setText(line.state if line else "")
        self._state_chip.setProperty("chip", detail.tone)
        _repolish(self._state_chip)
        self._why.setText(detail.explanation)
        self._shown.setText(detail.shown)
        self._rows.setColumnCount(len(detail.headers))
        self._rows.setHorizontalHeaderLabels(list(detail.headers))
        self._rows.setRowCount(len(detail.rows))
        fg, bg = chip_colors(self._skin, detail.tone)
        for r, cells in enumerate(detail.rows):
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c in detail.flagged:
                    item.setBackground(QBrush(QColor(bg)))
                    item.setForeground(QBrush(QColor(fg)))
                self._rows.setItem(r, c, item)
        self._rows.resizeColumnsToContents()

    def _fix_clicked(self) -> None:
        found = self._presenter.issue_source()
        if found is not None:
            self.fixRequested.emit(*found)

    def _exclude_clicked(self) -> None:
        index = self._issues.currentRow()
        try:
            self.message.emit(self._presenter.exclude_issue())
        except DataLoaderError as error:
            self.message.emit(str(error))
        self.refresh()
        if 0 <= index < self._issues.count():
            self._issues.setCurrentRow(index)

    def _include_clicked(self) -> None:
        self.message.emit(self._presenter.include_all())
        self.refresh()

    def pick_export_path(self, which: str) -> tuple[str, str]:
        """Where to export and the format; tests replace this."""
        name = "clean-rows" if which == "clean" else "issue-rows"
        path, chosen = QFileDialog.getSaveFileName(
            self, "Export rows", f"{name}.csv", "CSV (*.csv);;Parquet (*.parquet)"
        )
        return path, "parquet" if chosen.startswith("Parquet") else "csv"

    def pick_load_ready_path(self) -> str:
        """Where to write the load-ready CSV; tests replace this."""
        path, _chosen = QFileDialog.getSaveFileName(
            self, "Download load-ready CSV", self._presenter.load_ready_name(), "CSV (*.csv)"
        )
        return path

    def _download_clicked(self) -> None:
        path = self.pick_load_ready_path()
        if not path:
            return
        try:
            self.message.emit(self._presenter.download(path))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "The download failed.")
            return
        self.tableKept.emit()

    def _export(self, which: str) -> None:
        path, fmt = self.pick_export_path(which)
        if not path:
            return
        try:
            self.message.emit(self._presenter.export(which, path, fmt))
        except (DataLoaderError, OSError) as error:
            self.message.emit(str(error) or "The export failed.")
            return
        self.tableKept.emit()


__all__ = ["ValidationPage"]
