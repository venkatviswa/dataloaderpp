"""The Query page (INT-025), in the Dec 15 visual standard since INT-060.

A title row (the page's mark, its name, the environment it reads, a Production or Not
production chip beside Read-only, and this session's history) sits over a safety card that
says the same in words, on a warning tint in production. Below, three columns: the object
explorer (filter, objects, their fields on expand); the SOQL editor (line numbers,
highlighting, completion) over the results grid, in a splitter the user can drag, with
Include deleted, Check, Run and Cancel, the valid and scope lines, paging, Copy, Open as
dataset and Export; and an inspector with the last run's facts and the export options. Widgets show only what the ``QueryPresenter``
holds and pass clicks to it (GUI-01). A run reads on a worker thread, so the window stays
responsive and Cancel stops it between pages.

INT-123 (boards 26 and 27): Run as Bulk job sits in the Run ▾ menu and on the row-cap
message under a capped result, never automatic. Its review, the job and the fetching of
its files run on the worker thread too; the Bulk panel over the results shows the confirm
panel, the running card or the refusal, and Cancel job aborts the job at Salesforce.
"""

from __future__ import annotations

import threading
from typing import Final

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QSplitter,
    QTableView,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.ui import components
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.grid.model import GridTableModel
from dataloaderpp.ui.query_view import (
    BULK_ACTION,
    BULK_KEPT,
    EXPORT_FORMATS,
    BulkReview,
    CheckView,
    QueryPresenter,
    QuerySession,
    RunOutcome,
    scope_text,
)
from dataloaderpp.ui.query_widgets import BulkPanel, SoqlEditor
from dataloaderpp.ui.skins import SKINS, SPACING, Skin, SkinId

#: How long ``shutdown`` waits for a cancelled run to stop between pages.
_JOIN_SECONDS: Final = 5.0
_OBJECT: Final = Qt.ItemDataRole.UserRole
_PLACEHOLDER: Final = "SELECT Id, Name FROM Account WHERE BillingState = 'VA' LIMIT 100"
#: The inspector's run facts, one row each (INT-060; a Bulk job's run has nine, INT-123).
_FACT_ROWS: Final = 9
#: The side columns' drawn widths (the outside review: 240 and 280).
_EXPLORER_WIDTH: Final = 240
_INSPECTOR_WIDTH: Final = 280
#: Chip tones for the safety chips: production in red, everything else quiet.
_CHIP_TONES: Final = {"Production": "danger", "Read-only": "info"}


class _Bridge(QObject):
    """Carries a worker's outcome back to the window's thread (a queued signal)."""

    done = Signal(object, object)
    failed = Signal(object)
    #: A first connect ended: environment ID, session or None, error or None (INT-023).
    opened = Signal(object, object, object)
    #: A scope check ended: the query text and its ``CheckView`` (INT-023).
    checked = Signal(object, object)
    #: INT-123: a Bulk review ended (``BulkReview`` or an error); a job's progress; its
    #: end (the export and the table read for the grid); its failure.
    reviewed = Signal(object)
    bulk_progress = Signal(object)
    bulk_done = Signal(object, object)
    bulk_failed = Signal(object)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    made = components.label(text, name, role)
    made.setWordWrap(True)
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


class QueryPage(QWidget):
    """The SOQL workbench over a ``QueryPresenter``."""

    datasetOpened = Signal(str)

    def __init__(self, presenter: QueryPresenter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("queryPage")
        self._presenter = presenter
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._running_text = ""
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._run_done)
        self._bridge.failed.connect(self._run_failed)
        self._bridge.opened.connect(self._opened)
        self._bridge.checked.connect(self._checked)
        self._bridge.reviewed.connect(self._reviewed)
        self._bridge.bulk_progress.connect(self._bulk_progress)
        self._bridge.bulk_done.connect(self._bulk_done)
        self._bridge.bulk_failed.connect(self._bulk_failed)
        self._review: BulkReview | None = None
        self._bulk_running = False
        self._model = GridTableModel()
        self._skin: Skin = SKINS[SkinId.STANDARD]
        self._build()
        self._refresh_all()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(SPACING["m"])
        root.addWidget(self._build_title())
        root.addWidget(self._build_safety())
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "querySplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_explorer())
        splitter.addWidget(self._build_work())
        splitter.addWidget(self._build_inspector())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([_EXPLORER_WIDTH, 760, _INSPECTOR_WIDTH])
        root.addWidget(splitter, 1)

    def _build_title(self) -> QWidget:
        """The title row (INT-060): the mark, the page's name and the environment it reads,
        the safety chips and this session's history."""
        row_widget = components.named(QWidget(), "queryTitleRow")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["m"])
        # A picture, not a control: the theme paints the icon in the skin's accent.
        mark = components.named(QLabel(), "queryMark", "SOQL workbench")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "database")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(components.label("SOQL workbench", "queryTitle", "pageTitle"))
        self._environment = components.label("", "queryEnvironment", "muted")
        names.addWidget(self._environment)
        row.addLayout(names)
        self._chips: list[QLabel] = []
        for index in range(2):
            chip = components.label("", f"safetyChip{index}")
            chip.setVisible(False)
            self._chips.append(chip)
            row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        self._history = components.named(QComboBox(), "historyBox", "Query history")
        self._history.setPlaceholderText("History (this session)")
        self._history.setToolTip("Queries run since the window opened. Never saved to disk.")
        self._history.setMinimumContentsLength(24)
        self._history.activated.connect(self._pick_history)
        row.addWidget(self._history, 0, Qt.AlignmentFlag.AlignVCenter)
        return row_widget

    def _build_safety(self) -> QWidget:
        """The read-only card under the title: production in words, on a warning tint."""
        self._safety = components.card("safetyBanner", "Read-only")
        layout = QHBoxLayout(self._safety)
        layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        layout.setSpacing(SPACING["s"])
        icon = components.named(QLabel(), "safetyIcon")
        icon.setProperty("inlineIcon", True)
        icon.setProperty(components.ICON_PROPERTY, "shield")
        icon.setFixedSize(20, 20)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        self._banner = _label("", "queryBanner")
        self._banner.setAccessibleName("Environment")
        layout.addWidget(self._banner, 1)
        return self._safety

    def _build_explorer(self) -> QWidget:
        panel = components.named(QFrame(), "objectExplorer", "Object explorer")
        panel.setProperty("pane", "left")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, SPACING["m"], 0)
        layout.setSpacing(SPACING["s"])
        layout.addWidget(components.label("Objects", "explorerTitle", "panel"))
        self._filter = components.named(QLineEdit(), "objectFilter", "Filter objects")
        self._filter.setPlaceholderText("Filter objects")
        self._filter.setClearButtonEnabled(True)
        self._filter.textChanged.connect(self._filter_objects)
        layout.addWidget(self._filter)
        self._tree = components.named(QTreeWidget(), "objectTree", "Objects and their fields")
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels(["Name", "Type"])
        self._tree.setUniformRowHeights(True)
        heading = self._tree.header()
        heading.setStretchLastSection(False)
        heading.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        heading.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._tree.itemExpanded.connect(self._load_fields)
        self._tree.itemDoubleClicked.connect(self._insert_item)
        self._tree.setToolTip("Double-click an object to start a query, or a field to add it.")
        layout.addWidget(self._tree, 1)
        layout.addWidget(_label("Double-click to add to the query.", "explorerHint", "small"))
        panel.setMinimumWidth(_EXPLORER_WIDTH - 40)
        return panel

    def _build_work(self) -> QWidget:
        work = components.named(QWidget(), "queryWork")
        layout = QVBoxLayout(work)
        layout.setContentsMargins(SPACING["m"], 0, SPACING["m"], 0)
        split = components.named(QSplitter(Qt.Orientation.Vertical), "queryWorkSplitter")
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_editor())
        split.addWidget(self._build_results())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([240, 480])
        layout.addWidget(split, 1)
        return work

    def _build_editor(self) -> QWidget:
        panel = components.card("queryEditor", "Query")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        top = QHBoxLayout()
        top.addWidget(components.label("SOQL", "editorTitle", "panel"))
        top.addStretch(1)
        self._deleted = components.named(
            QCheckBox("Include deleted and archived records"), "includeDeleted"
        )
        self._deleted.setToolTip("Reads with queryAll, which includes the Recycle Bin.")
        self._deleted.toggled.connect(lambda _on: self._clear_scope())
        top.addWidget(self._deleted)
        layout.addLayout(top)
        self._editor = components.named(SoqlEditor(), "soqlEditor", "SOQL query")
        self._editor.setPlaceholderText(_PLACEHOLDER)
        self._editor.setTabChangesFocus(True)
        self._editor.setMinimumHeight(96)
        self._editor.set_word_source(
            lambda: (self._presenter.objects(), self._presenter.known_fields())
        )
        self._editor.setToolTip("Ctrl+Space lists SOQL words, objects and the fields read.")
        self._editor.textChanged.connect(self._validate)
        layout.addWidget(self._editor, 1)
        row = QHBoxLayout()
        lines = QVBoxLayout()
        lines.setSpacing(2)
        self._valid = _label("", "validLine")
        self._scope = _label("", "scopeLine", "muted")
        lines.addWidget(self._valid)
        lines.addWidget(self._scope)
        row.addLayout(lines, 1)
        self._check = components.button("Check scope", "checkButton")
        self._check.setToolTip("Counts the rows first with one SELECT COUNT() call.")
        self._check.clicked.connect(self.check_now)
        self._cancel_button = components.button("Cancel", "cancelButton")
        self._cancel_button.clicked.connect(self._request_cancel)
        components.add_shortcut(self._cancel_button, "Esc")
        self._run_button = components.button("Run", "runButton", primary=True, icon="play")
        self._run_button.clicked.connect(self._start_run)
        components.add_shortcut(self._run_button, "Ctrl+Return", "Ctrl+Enter")
        self._run_menu_button = components.named(QToolButton(), "runMenuButton", "More ways to run")
        self._run_menu_button.setText("▾")
        self._run_menu_button.setProperty("arrowInText", True)
        self._run_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self._run_menu_button)
        menu.setObjectName("runMenu")
        self._run_action = menu.addAction("Run  (reads up to 50,000 rows)")
        self._run_action.triggered.connect(self._start_run)
        self._bulk_action = menu.addAction(f"{BULK_ACTION}…  (no row cap)")
        self._bulk_action.triggered.connect(self.review_bulk)
        self._run_menu_button.setMenu(menu)
        for widget in (self._check, self._cancel_button, self._run_button, self._run_menu_button):
            row.addWidget(widget, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)
        return panel

    def _build_results(self) -> QWidget:
        panel = components.card("queryResults", "Results")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        self._bulk = BulkPanel()
        self._bulk.start.connect(self._start_bulk)
        self._bulk.dismiss.connect(self._close_bulk)
        self._bulk.removeOrder.connect(self._remove_order)
        self._bulk.runHere.connect(self._run_here)
        self._bulk.editQuery.connect(self._edit_query)
        self._bulk.cancelJob.connect(self._request_cancel)
        layout.addWidget(self._bulk)
        top = QHBoxLayout()
        self._title = components.label("Results", "resultsTitle", "panel")
        top.addWidget(self._title)
        top.addStretch(1)
        self._copy = components.button("Copy", "copyButton", icon="clipboard-list")
        self._copy.setToolTip("Copies the selected rows, or the page shown, with a header row.")
        self._copy.clicked.connect(self._copy_rows)
        self._open = components.button("Open as dataset", "openDatasetButton", icon="table-2")
        self._open.clicked.connect(self._open_dataset)
        self._export_button = components.button("Export", "exportButton", icon="download")
        self._export_button.clicked.connect(self._toggle_export)
        for action in (self._copy, self._open, self._export_button):
            top.addWidget(action)
        layout.addLayout(top)
        self._offer = components.named(QFrame(), "bulkOffer", "Row cap")
        offer = QHBoxLayout(self._offer)
        offer.setContentsMargins(0, 0, 0, 0)
        self._offer_text = _label("", "bulkOfferText", "warning")
        offer.addWidget(self._offer_text, 1)
        self._offer_button = components.button(f"{BULK_ACTION}…", "bulkOfferButton")
        self._offer_button.clicked.connect(self.review_bulk)
        offer.addWidget(self._offer_button, 0, Qt.AlignmentFlag.AlignTop)
        self._offer.setVisible(False)
        layout.addWidget(self._offer)
        self._grid = components.named(QTableView(), "resultsGrid", "Query results")
        self._grid.setModel(self._model)
        self._grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        components.style_table(self._grid, row_numbers=True)
        self._grid.horizontalHeader().setStretchLastSection(True)
        components.attach_empty_state(
            self._grid, "No results yet", "Run a SELECT query to see its rows here."
        )
        # Ctrl+C (Cmd+C on a Mac) copies the selected cells; listed in the key sheet.
        components.add_key(self._grid, "Ctrl+C", self._copy_rows, focused=True)
        layout.addWidget(self._grid, 1)
        paging = QHBoxLayout()
        self._status = _label("", "queryStatus", "muted")
        paging.addWidget(self._status, 1)
        self._prev = components.button("Previous", "prevButton", flat=True)
        self._prev.setAccessibleName("Previous 100 rows")
        self._prev.clicked.connect(self._previous)
        self._page_line = components.label("", "pageLine", "muted")
        self._next = components.button("Next", "nextButton", flat=True)
        self._next.setAccessibleName("Next 100 rows")
        self._next.clicked.connect(self._following)
        for widget in (self._prev, self._page_line, self._next):
            paging.addWidget(widget)
        layout.addLayout(paging)
        return panel

    def _build_inspector(self) -> QWidget:
        """The right column (INT-060): the last run's facts, then the export options."""
        panel = components.named(QFrame(), "queryInspector", "Run details")
        panel.setProperty("pane", "right")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], 0, 0, 0)
        layout.setSpacing(SPACING["s"])
        layout.addWidget(components.label("Last run", "factsTitle", "panel"))
        self._facts_empty = _label("Run a query to see what it read.", "factsEmpty", "muted")
        layout.addWidget(self._facts_empty)
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING["m"])
        grid.setVerticalSpacing(SPACING["xs"])
        self._fact_labels: list[QLabel] = []
        self._fact_values: list[QLabel] = []
        for index in range(_FACT_ROWS):
            name = components.label("", f"factLabel{index}", "muted")
            value = _label("", f"factValue{index}")
            grid.addWidget(name, index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value, index, 1)
            self._fact_labels.append(name)
            self._fact_values.append(value)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addWidget(self._build_export())
        layout.addWidget(components.label("From the command line", "cliTitle", "panel"))
        self._cli = _label(
            'dlpp query "SELECT Id, Name FROM Account" --bulk \\\n'
            "  --env CLIENT/FAMILY/ENV \\\n"
            "  --workspace W --client C \\\n  --out accounts.csv",
            "cliExample",
            "small",
        )
        layout.addWidget(self._cli)
        layout.addWidget(
            _label(
                "Without --out the result is kept as a workspace table. --all includes "
                "deleted and archived records.",
                "cliNote",
                "small",
            )
        )
        layout.addStretch(1)
        panel.setMinimumWidth(_INSPECTOR_WIDTH - 60)
        return panel

    def _build_export(self) -> QWidget:
        self._export_panel = components.named(QFrame(), "exportPanel", "Export")
        layout = QVBoxLayout(self._export_panel)
        layout.setContentsMargins(0, SPACING["m"], 0, 0)
        layout.setSpacing(SPACING["s"])
        layout.addWidget(components.label("Export", "exportTitle", "panel"))
        self._format = components.named(QComboBox(), "exportFormat", "Export format")
        self._format.addItems(list(EXPORT_FORMATS))
        layout.addWidget(self._format)
        self._export_note = _label("", "exportNote", "small")
        layout.addWidget(self._export_note)
        self._export_confirm = components.button("Export…", "exportConfirm", primary=True)
        self._export_confirm.clicked.connect(self._export)
        layout.addWidget(self._export_confirm, 0, Qt.AlignmentFlag.AlignLeft)
        self._export_panel.setVisible(False)
        return self._export_panel

    def set_skin(self, skin: Skin) -> None:
        """Follow the window's skin: the editor's token colors and the icons (INT-060)."""
        self._skin = skin
        self._editor.set_skin(skin)
        qt_theme.recolor(self, skin)

    # -- public -------------------------------------------------------------------------

    def show_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        self._presenter.set_workspace(workspace_id, client_id)
        self._refresh_results()

    def set_environment(self, environment_id: str | None, label: str, *, production: bool) -> None:
        """Show ``environment_id``; its first connect runs on the worker thread (INT-023)."""
        if self._busy():
            return
        if not self._presenter.choose(environment_id, label, production=production):
            self._refresh_all()
            return
        self._tree.clear()
        self._refresh_all()
        if environment_id is None:
            return
        presenter, bridge = self._presenter, self._bridge

        def work() -> None:
            try:
                session = presenter.open_session(environment_id)
            except BaseException as error:  # noqa: BLE001 - worded by the presenter
                bridge.opened.emit(environment_id, None, error)
                return
            bridge.opened.emit(environment_id, session, None)

        self._worker = threading.Thread(target=work, name="soql-connect", daemon=True)
        self._worker.start()
        self._set_running(running=True)
        self._cancel_button.setEnabled(False)

    def _opened(self, environment_id: object, session: object, error: object) -> None:
        self._finish()
        if not isinstance(environment_id, str):
            return
        self._presenter.opened(
            environment_id,
            session if isinstance(session, QuerySession) else None,
            error if isinstance(error, BaseException) else None,
        )
        self._fill_objects()
        self._refresh_all()

    def check_now(self) -> None:
        """Check the query and count its rows (one short call, on the worker thread),
        without reading records."""
        text = self._editor.toPlainText()
        if self._busy():
            return
        if not self._presenter.validate(text).runnable:
            self._validate()
            return
        include_deleted = self._deleted.isChecked()
        presenter, bridge = self._presenter, self._bridge
        self._set_running(running=True)
        self._cancel_button.setEnabled(False)
        self._valid.setText("Checking…")

        def work() -> None:
            try:
                view = presenter.check(text, include_deleted=include_deleted)
            except BaseException as error:  # noqa: BLE001 - worded below
                bridge.checked.emit(text, error)
                return
            bridge.checked.emit(text, view)

        self._worker = threading.Thread(target=work, name="soql-check", daemon=True)
        self._worker.start()

    def _checked(self, _text: object, view: object) -> None:
        self._finish()
        if isinstance(view, CheckView):
            self._show_check(view.valid, view.scope, runnable=view.runnable)
            return
        words = self._presenter.failed(view if isinstance(view, BaseException) else RuntimeError())
        self._show_check(words, "", runnable=False)

    def ask_export_path(self, suggested: str) -> str:
        """Where to export; an empty answer cancels. Tests replace this."""
        chosen, _filter = QFileDialog.getSaveFileName(self, "Export query results", suggested)
        return chosen

    def shutdown(self) -> None:
        """Stop a run between pages and wait for its thread."""
        self._cancel.set()
        worker = self._worker
        if worker is not None:
            worker.join(_JOIN_SECONDS)
        self._worker = None

    # -- explorer -----------------------------------------------------------------------

    def _fill_objects(self) -> None:
        self._tree.clear()
        for name in self._presenter.objects():
            item = QTreeWidgetItem([name, ""])
            item.setData(0, _OBJECT, name)
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            self._tree.addTopLevelItem(item)
        self._filter_objects(self._filter.text())

    def _filter_objects(self, text: str) -> None:
        for index in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(index)
            if item is not None:
                item.setHidden(not self._presenter.matches(item.text(0), text))

    def _load_fields(self, item: QTreeWidgetItem) -> None:
        if item.parent() is not None or item.childCount() > 0:
            return
        for name, kind in self._presenter.fields(item.text(0)):
            item.addChild(QTreeWidgetItem([name, kind]))
        if item.childCount() == 0:
            item.setChildIndicatorPolicy(
                QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless
            )

    def _insert_item(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._busy():
            return
        if item.parent() is None:
            if not self._editor.toPlainText().strip():
                self._editor.setPlainText(self._presenter.starter(item.text(0)))
            return
        if not item.text(1):
            return
        cursor = self._editor.textCursor()
        cursor.insertText(item.text(0))
        self._editor.setTextCursor(cursor)
        self._editor.setFocus()

    # -- check and run ------------------------------------------------------------------

    def _busy(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def _validate(self) -> None:
        if self._busy():
            return
        view = self._presenter.validate(self._editor.toPlainText())
        self._show_check(view.valid, "", runnable=view.runnable)

    def _clear_scope(self) -> None:
        self._scope.setText("")

    def _show_check(self, valid: str, scope: str, *, runnable: bool) -> None:
        self._valid.setText(valid)
        self._scope.setText(scope)
        self._run_button.setEnabled(runnable and not self._busy())
        self._run_menu_button.setEnabled(runnable and not self._busy())
        self._check.setEnabled(runnable and not self._busy())

    def _start_run(self) -> None:
        text = self._editor.toPlainText()
        if self._busy() or not self._presenter.validate(text).runnable:
            return
        self._bulk.close_panel()
        include_deleted = self._deleted.isChecked()
        self._cancel.clear()
        self._running_text = text
        self._set_running(running=True)
        self._valid.setText("Running… Cancel stops between pages.")
        self._scope.setText("")
        presenter, bridge, cancel = self._presenter, self._bridge, self._cancel

        def work() -> None:
            try:
                outcome = presenter.run(
                    text, include_deleted=include_deleted, cancelled=cancel.is_set
                )
            except BaseException as error:  # noqa: BLE001 - worded in the window
                bridge.failed.emit(error)
                return
            bridge.done.emit(text, outcome)

        self._worker = threading.Thread(target=work, name="soql-run", daemon=True)
        self._worker.start()

    def _request_cancel(self) -> None:
        self._cancel.set()
        self._cancel_button.setEnabled(False)
        if self._bulk_running:
            self._bulk.cancelling()
            self._valid.setText("Cancelling the Bulk query job…")
            return
        self._valid.setText("Cancelling after this page…")

    def _set_running(self, *, running: bool) -> None:
        self._run_button.setEnabled(not running)
        self._run_menu_button.setEnabled(not running)
        self._offer_button.setEnabled(not running)
        self._check.setEnabled(not running)
        self._cancel_button.setEnabled(running)
        self._editor.setReadOnly(running)
        self._deleted.setEnabled(not running)
        self._history.setEnabled(not running and self._history.count() > 0)

    def _finish(self) -> None:
        worker = self._worker
        if worker is not None:
            worker.join(_JOIN_SECONDS)
        self._worker = None
        self._set_running(running=False)

    def _run_done(self, text: object, outcome: object) -> None:
        self._finish()
        if not isinstance(text, str) or not isinstance(outcome, RunOutcome):
            return
        self._presenter.finished(text, outcome)
        self._fill_history()
        view = self._presenter.validate(self._editor.toPlainText())
        self._show_check(view.valid, scope_text(outcome.scope), runnable=view.runnable)
        self._status.setText("")
        self._refresh_results()
        self._fit_columns()

    def _run_failed(self, error: object) -> None:
        self._finish()
        words = self._presenter.failed(
            error if isinstance(error, BaseException) else RuntimeError()
        )
        view = self._presenter.validate(self._editor.toPlainText())
        self._show_check(words, "", runnable=view.runnable)

    def _fill_history(self) -> None:
        self._history.clear()
        for text in self._presenter.history():
            self._history.addItem(" ".join(text.split())[:80], text)
        self._history.setCurrentIndex(-1)
        self._history.setEnabled(self._history.count() > 0)

    def _pick_history(self, index: int) -> None:
        text = self._history.itemData(index)
        if isinstance(text, str) and not self._busy():
            self._editor.setPlainText(text)
        self._history.setCurrentIndex(-1)

    # -- Run as Bulk job (INT-123) ----------------------------------------------------------

    def review_bulk(self) -> None:
        """Open board 26's confirm panel: the Bulk gate, the scope and today's budget are
        read on the worker thread; no job exists yet."""
        text = self._editor.toPlainText()
        if self._busy() or not self._presenter.validate(text).runnable:
            return
        include_deleted = self._deleted.isChecked()
        presenter, bridge = self._presenter, self._bridge
        self._set_running(running=True)
        self._cancel_button.setEnabled(False)
        self._valid.setText("Checking the query for a Bulk job…")

        def work() -> None:
            try:
                review = presenter.review_bulk(text, include_deleted=include_deleted)
            except BaseException as error:  # noqa: BLE001 - worded below
                bridge.reviewed.emit(error)
                return
            bridge.reviewed.emit(review)

        self._worker = threading.Thread(target=work, name="soql-bulk-review", daemon=True)
        self._worker.start()

    def _reviewed(self, review: object) -> None:
        self._finish()
        view = self._presenter.validate(self._editor.toPlainText())
        if not isinstance(review, BulkReview):
            error = review if isinstance(review, BaseException) else RuntimeError()
            self._show_check(self._presenter.failed(error), "", runnable=view.runnable)
            return
        self._show_check(view.valid, "", runnable=view.runnable)
        self._review = review
        if review.refusal is not None:
            self._bulk.show_refused(review)
        else:
            self._bulk.show_review(review)

    def _start_bulk(self) -> None:
        review = self._review
        if review is None or self._busy():
            return
        self._cancel.clear()
        self._bulk_running = True
        self._set_running(running=True)
        self._valid.setText("Bulk query job running. Cancel job stops it at Salesforce.")
        self._bulk.show_starting(review)
        presenter, bridge, cancel = self._presenter, self._bridge, self._cancel

        def work() -> None:
            try:
                export = presenter.start_bulk(
                    review, on_progress=bridge.bulk_progress.emit, cancelled=cancel.is_set
                )
                preview = presenter.open_bulk_table(export)
            except BaseException as error:  # noqa: BLE001 - worded in the window
                bridge.bulk_failed.emit(error)
                return
            bridge.bulk_done.emit(export, preview)

        self._worker = threading.Thread(target=work, name="soql-bulk", daemon=True)
        self._worker.start()

    def _bulk_progress(self, progress: object) -> None:
        if self._bulk_running and progress is not None:
            self._bulk.show_card(self._presenter.bulk_card(progress))  # type: ignore[arg-type]

    def _bulk_done(self, export: object, preview: object) -> None:
        self._finish()
        self._bulk_running = False
        self._bulk.close_panel()
        self._presenter.bulk_finished(export, preview)  # type: ignore[arg-type]
        self._fill_history()
        view = self._presenter.validate(self._editor.toPlainText())
        self._show_check(view.valid, "", runnable=view.runnable)
        self._status.setText(BULK_KEPT)
        self._refresh_results()
        self._fit_columns()

    def _bulk_failed(self, error: object) -> None:
        self._finish()
        self._bulk_running = False
        words = self._presenter.bulk_failed(
            error if isinstance(error, BaseException) else RuntimeError(),
            cancelled=self._cancel.is_set(),
        )
        self._bulk.show_failed(words)
        view = self._presenter.validate(self._editor.toPlainText())
        self._show_check(view.valid, "", runnable=view.runnable)

    def _close_bulk(self) -> None:
        self._bulk.close_panel()
        self._review = None

    def _remove_order(self) -> None:
        if self._busy():
            return
        try:
            trimmed = self._presenter.remove_order_by(self._editor.toPlainText())
        except DataLoaderError as error:
            self._valid.setText(f"✗ {error}")
            return
        self._editor.setPlainText(trimmed)
        self.review_bulk()

    def _run_here(self) -> None:
        self._close_bulk()
        self._start_run()

    def _edit_query(self) -> None:
        self._close_bulk()
        self._editor.setFocus()

    # -- results ------------------------------------------------------------------------

    def _fit_columns(self) -> None:
        """Size each column to the page shown, up to a third of the grid's width."""
        self._grid.resizeColumnsToContents()
        widest = max(120, self._grid.viewport().width() // 3)
        header = self._grid.horizontalHeader()
        for column in range(self._model.columnCount()):
            header.resizeSection(column, min(header.sectionSize(column) + 16, widest))

    def _copy_rows(self) -> None:
        picked = tuple(index.row() for index in self._grid.selectionModel().selectedRows())
        text = self._presenter.copy(picked)
        if text:
            QGuiApplication.clipboard().setText(text)
            count = text.count("\n") - 1
            self._status.setText(f"Copied {count:,} row{'s' if count != 1 else ''}.")

    def _previous(self) -> None:
        self._presenter.previous_page()
        self._refresh_results()

    def _following(self) -> None:
        self._presenter.next_page()
        self._refresh_results()

    def _open_dataset(self) -> None:
        try:
            table = self._presenter.open_dataset()
        except DataLoaderError as error:
            self._status.setText(f"✗ {error}")
            return
        self._status.setText("Kept as a raw restricted table in this workspace.")
        self.datasetOpened.emit(table.id)

    def _toggle_export(self) -> None:
        self._export_panel.setVisible(not self._export_panel.isVisible())
        self._export_note.setText(self._presenter.export_note())

    def _export(self) -> None:
        fmt = self._format.currentText()
        path = self.ask_export_path(self._presenter.suggested_name(fmt))
        if not path:
            return
        try:
            words = self._presenter.export(path, fmt)
        except DataLoaderError as error:
            self._status.setText(f"✗ {error}")
            return
        self._status.setText(words)

    # -- refresh ------------------------------------------------------------------------

    def _refresh_all(self) -> None:
        presenter = self._presenter
        self._banner.setText(presenter.banner())
        self._environment.setText(presenter.environment_label() or "No environment picked")
        self._safety.setProperty("tone", "warning" if presenter.production else "info")
        self._repolish(self._safety)
        words = presenter.safety()
        for index, chip in enumerate(self._chips):
            shown = words[index] if index < len(words) else ""
            chip.setText(shown)
            chip.setProperty("chip", _CHIP_TONES.get(shown, "neutral"))
            chip.setVisible(bool(shown))
            self._repolish(chip)
        self._filter.setEnabled(presenter.connected)
        self._validate()
        self._set_running(running=self._busy())
        if not self._busy():
            view = presenter.validate(self._editor.toPlainText())
            self._run_button.setEnabled(view.runnable)
            self._check.setEnabled(view.runnable)
        self._export_note.setText(presenter.export_note())
        self._refresh_results()

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _refresh_facts(self) -> None:
        facts = self._presenter.facts()
        self._facts_empty.setVisible(not facts)
        for index, (name, value) in enumerate(
            zip(self._fact_labels, self._fact_values, strict=True)
        ):
            shown = facts[index] if index < len(facts) else ("", "")
            name.setText(shown[0])
            value.setText(shown[1])
            name.setVisible(bool(shown[0]))
            value.setVisible(bool(shown[0]))

    def _refresh_results(self) -> None:
        presenter = self._presenter
        self._refresh_facts()
        page = presenter.grid_page()
        self._model.set_page(page, page.columns if page is not None else ())
        self._title.setText(presenter.results_title())
        self._page_line.setText(presenter.page_line())
        back, forward = presenter.can_page()
        self._prev.setEnabled(back)
        self._next.setEnabled(forward)
        reason = presenter.keep_reason()
        offer = presenter.bulk_offer()
        self._offer.setVisible(offer is not None)
        self._offer_text.setText(offer or "")
        self._copy.setEnabled(page is not None and bool(page.rows))
        for widget in (self._open, self._export_button, self._export_confirm):
            widget.setEnabled(reason is None)
            widget.setToolTip(reason or "")
        if reason is not None and self._export_panel.isVisible():
            self._export_panel.setVisible(False)


__all__ = ["QueryPage"]
