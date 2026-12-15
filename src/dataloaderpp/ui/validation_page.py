"""The Validate page (INT-031), laid out as the approved mockup 07.

Top, what is checked against what, when it was checked and Re-run checks. Four tiles count
the rows ready locally, with a warning, blocked and unknown. Left, the issues by check;
right, the selected issue's rows with Fix in Prepare, Exclude these rows and Export issue
rows. The footer says plainly that these are local checks and not a Salesforce dry run,
with Export clean rows and a Go to load button that waits for release 0.4.0. Widgets show
only what the ``ValidationPresenter`` holds (GUI-01); a run reads the table on a worker
thread, so the window stays responsive.
"""

from __future__ import annotations

import threading
from typing import Final

from PySide6.QtCore import QObject, Qt, Signal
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.ui import components
from dataloaderpp.ui.connect_view import failure_text
from dataloaderpp.ui.skins import SPACING
from dataloaderpp.ui.validation_view import FOOTER, LOAD_LATER, IssueDetail, ValidationPresenter

_JOIN_SECONDS: Final = 5.0
_TILE_NAMES: Final = ("ready", "warning", "blocked", "unknown")
_TILE_WORDS: Final = ("Ready locally", "Warning", "Blocked", "Unknown")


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


class ValidationPage(QWidget):
    """Local checks of a table against a saved mapping, over a ``ValidationPresenter``."""

    message = Signal(str)
    #: Fix in Prepare: (table ID, source column), for the Prepare page's fix step.
    fixRequested = Signal(str, str)
    #: A clean or issue table was kept; the Data page lists it.
    tableKept = Signal()

    def __init__(self, presenter: ValidationPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("validationPage")
        self._presenter = presenter
        self._worker: threading.Thread | None = None
        self._filling = False
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._run_done)
        self._bridge.failed.connect(self._run_failed)
        self._build()
        self.refresh()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["m"])
        column.addWidget(self._build_header())
        self._banner = _label("", "valBanner", "muted")
        column.addWidget(self._banner)
        column.addLayout(self._build_tiles())
        self._excluded = _label("", "valExcluded", "small")
        column.addWidget(self._excluded)
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "valSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_issues())
        splitter.addWidget(self._build_detail())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([260, 900])
        column.addWidget(splitter, 1)
        column.addWidget(self._build_footer())

    def _build_header(self) -> QWidget:
        panel = components.card("valHeader", "What is checked")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        self._title = components.label("Validate", "valTitle", "title")
        self._what = _label("", "valWhat", "muted")
        layout.addWidget(self._title)
        layout.addWidget(self._what)
        row = QHBoxLayout()
        self._table = _combo("valTable", "Table to check", "Pick a table")
        self._table.setMinimumContentsLength(20)
        self._table.activated.connect(lambda _i: self._chosen())
        self._mapping = _combo("valMapping", "Saved mapping", "Pick a saved mapping")
        self._mapping.activated.connect(lambda _i: self._chosen())
        self._sign_in = components.named(QCheckBox("Look up parent keys in the org"), "valSignIn")
        self._sign_in.setToolTip(
            "Signs in to the environment and reads parent records; nothing is written."
        )
        self._run = components.button("Run checks", "valRun", primary=True, icon="play")
        self._run.clicked.connect(self.run_checks)
        row.addWidget(self._table, 2)
        row.addWidget(self._mapping, 2)
        row.addWidget(self._sign_in)
        row.addWidget(self._run)
        layout.addLayout(row)
        self._checked = _label("", "valChecked", "muted")
        layout.addWidget(self._checked)
        return panel

    def _build_tiles(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING["m"])
        self._tiles: list[tuple[QLabel, QLabel]] = []
        for name in _TILE_NAMES:
            tile = components.card(f"valTile_{name}", name)
            layout = QVBoxLayout(tile)
            layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
            count = components.label("-", f"valTileCount_{name}", "title")
            caption = components.label("", f"valTileLabel_{name}", "muted")
            layout.addWidget(count)
            layout.addWidget(caption)
            self._tiles.append((count, caption))
            row.addWidget(tile, 1)
        return row

    def _build_issues(self) -> QWidget:
        panel = components.card("valIssuesCard", "Issues by check")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.addWidget(components.label("Issues by check", "valIssuesTitle", "heading"))
        self._issues = components.named(QListWidget(), "valIssues", "Issues by check")
        self._issues.currentRowChanged.connect(self._issue_selected)
        components.attach_empty_state(self._issues, "No issues yet", "Run the checks first.")
        layout.addWidget(self._issues, 1)
        panel.setMinimumWidth(236)
        return panel

    def _build_detail(self) -> QWidget:
        panel = components.card("valDetail", "Rows with the issue")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        self._heading = components.label("Pick an issue", "valIssueHeading", "heading")
        self._why = _label("", "valIssueWhy", "muted")
        layout.addWidget(self._heading)
        layout.addWidget(self._why)
        self._rows = components.named(QTableWidget(0, 0), "valRows", "Rows with the issue")
        self._rows.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._rows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        components.style_table(self._rows)
        self._rows.verticalHeader().setVisible(False)
        self._rows.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._rows.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._rows, 1)
        self._shown = components.label("", "valShown", "small")
        layout.addWidget(self._shown)
        bar = QHBoxLayout()
        self._fix = components.button("Fix in Prepare", "valFix", icon="wand-sparkles")
        self._fix.setToolTip("Opens Prepare with a fix step for this column.")
        self._fix.clicked.connect(self._fix_clicked)
        self._exclude = components.button("Exclude these rows", "valExclude")
        self._exclude.setToolTip("Sets these rows aside; they stay out of the clean rows.")
        self._exclude.clicked.connect(self._exclude_clicked)
        self._include = components.button("Put rows back", "valInclude", flat=True)
        self._include.clicked.connect(self._include_clicked)
        self._export_issues = components.button(
            "Export issue rows", "valExportIssues", icon="download"
        )
        self._export_issues.clicked.connect(lambda: self._export("issues"))
        for widget in (self._fix, self._exclude, self._include, self._export_issues):
            bar.addWidget(widget)
        bar.addStretch(1)
        layout.addLayout(bar)
        return panel

    def _build_footer(self) -> QWidget:
        footer = components.named(QFrame(), "valFooter")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_label(FOOTER, "valFooterNote", "small"), 1)
        self._export_clean = components.button(
            "Export clean rows", "valExportClean", icon="download"
        )
        self._export_clean.clicked.connect(lambda: self._export("clean"))
        self._load = components.button("Go to load", "valLoad", primary=True)
        self._load.setEnabled(False)
        self._load.setToolTip(LOAD_LATER)
        layout.addWidget(self._export_clean)
        layout.addWidget(self._load)
        return footer

    # -- public -------------------------------------------------------------------------

    @property
    def presenter(self) -> ValidationPresenter:
        return self._presenter

    @property
    def busy(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        if self.busy:
            return
        self._presenter.set_workspace(workspace_id, client_id)
        self.refresh()

    def set_environment(self, environment_id: str | None, label: str) -> None:
        if self.busy:
            return
        self._presenter.set_environment(environment_id, label)
        self.refresh()

    def refresh(self) -> None:
        p = self._presenter
        self._filling = True
        try:
            self._fill(self._table, p.tables(), p.table_id or self._table.currentData())
            self._fill(self._mapping, p.mappings(), p.mapping_id or self._mapping.currentData())
            if not self.busy:
                table, mapping = self._table.currentData(), self._mapping.currentData()
                p.choose(
                    table if isinstance(table, str) else None,
                    mapping if isinstance(mapping, str) else None,
                )
            self._issues.clear()
            for line in p.issues():
                item = QListWidgetItem(f"{line.label}  ({line.rows:,})")
                item.setData(Qt.ItemDataRole.ToolTipRole, line.code)
                self._issues.addItem(item)
        finally:
            self._filling = False
        _validate, _sep, what = p.title().partition(" · ")
        self._what.setText(what)
        self._what.setHidden(not what)
        self._checked.setText(p.checked())
        self._banner.setText(p.banner())
        self._banner.setHidden(not p.banner())
        tiles = p.tiles()
        for i, (count, caption) in enumerate(self._tiles):
            tile = tiles[i] if i < len(tiles) else None
            count.setText(f"{tile.count:,}" if tile else "-")
            caption.setText(tile.label if tile else _TILE_WORDS[i])
            count.setProperty("tone", tile.tone if tile else None)
            count.style().unpolish(count)
            count.style().polish(count)
        self._excluded.setText(p.excluded_note())
        self._excluded.setHidden(not p.excluded_note())
        reason = p.can_run()
        self._run.setEnabled(reason is None and not self.busy)
        self._run.setText("Re-run checks" if p.run_result is not None else "Run checks")
        self._run.setToolTip(reason or "Checks every row on this computer.")
        exported = p.can_export()
        for button in (self._export_clean, self._export_issues):
            button.setEnabled(exported is None and not self.busy)
            button.setToolTip(exported or "Keeps the rows as a new table, then exports it.")
        self._load.setText(p.load_button())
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
        self.refresh()
        if self._issues.count():
            self._issues.setCurrentRow(0)

    def _run_failed(self, error: object) -> None:
        self._join()
        self.message.emit(
            failure_text(error) if isinstance(error, BaseException) else "The checks failed."
        )
        self.refresh()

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
        shown = detail is not None
        for button in (self._fix, self._exclude):
            button.setEnabled(shown)
        run = self._presenter.run_result
        self._include.setEnabled(run is not None and bool(run.excluded))
        if detail is None:
            self._heading.setText("Pick an issue" if run else "No checks run yet")
            self._why.setText("")
            self._shown.setText("")
            self._rows.setRowCount(0)
            self._rows.setColumnCount(0)
            return
        self._fix.setEnabled(self._presenter.issue_source() is not None)
        self._heading.setText(detail.heading)
        self._why.setText(detail.explanation)
        self._shown.setText(detail.shown)
        self._rows.setColumnCount(len(detail.headers))
        self._rows.setHorizontalHeaderLabels(list(detail.headers))
        self._rows.setRowCount(len(detail.rows))
        for r, cells in enumerate(detail.rows):
            for c, text in enumerate(cells):
                self._rows.setItem(r, c, QTableWidgetItem(text))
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
