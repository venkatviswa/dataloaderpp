"""The Query page (INT-025), laid out as the approved mockup 05.

Left, the object explorer (filter, objects, their fields on expand). Right, the read-only
banner (production said in words), the SOQL editor with Include deleted, Check, Run and
Cancel, the valid line and the scope line, then the results grid with paging, Open as
dataset and Export, and the export panel. Widgets show only what the ``QueryPresenter``
holds and pass clicks to it (GUI-01). A run reads on a worker thread, so the window stays
responsive and Cancel stops it between pages.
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
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSplitter,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.ui import components
from dataloaderpp.ui.grid.model import GridTableModel
from dataloaderpp.ui.query_view import (
    EXPORT_FORMATS,
    CheckView,
    QueryPresenter,
    QuerySession,
    RunOutcome,
    scope_text,
)
from dataloaderpp.ui.skins import SPACING

#: How long ``shutdown`` waits for a cancelled run to stop between pages.
_JOIN_SECONDS: Final = 5.0
_OBJECT: Final = Qt.ItemDataRole.UserRole
_PLACEHOLDER: Final = "SELECT Id, Name FROM Account WHERE BillingState = 'VA' LIMIT 100"


class _Bridge(QObject):
    """Carries a worker's outcome back to the window's thread (a queued signal)."""

    done = Signal(object, object)
    failed = Signal(object)
    #: A first connect ended: environment ID, session or None, error or None (INT-023).
    opened = Signal(object, object, object)
    #: A scope check ended: the query text and its ``CheckView`` (INT-023).
    checked = Signal(object, object)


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
        self._model = GridTableModel()
        self._build()
        self._refresh_all()

    # -- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = components.named(QSplitter(Qt.Orientation.Horizontal), "querySplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_explorer())
        splitter.addWidget(self._build_work())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 800])
        root.addWidget(splitter)

    def _build_explorer(self) -> QWidget:
        panel = components.card("objectExplorer", "Object explorer")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        layout.addWidget(components.label("Objects", "explorerTitle", "heading"))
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
        panel.setMinimumWidth(240)
        return panel

    def _build_work(self) -> QWidget:
        work = components.named(QWidget(), "queryWork")
        layout = QVBoxLayout(work)
        layout.setContentsMargins(SPACING["m"], 0, 0, 0)
        layout.setSpacing(SPACING["m"])
        self._banner = _label("", "queryBanner")
        self._banner.setAccessibleName("Environment")
        layout.addWidget(self._banner)
        layout.addWidget(self._build_editor())
        layout.addWidget(self._build_results(), 1)
        layout.addWidget(self._build_export())
        return work

    def _build_editor(self) -> QWidget:
        panel = components.card("queryEditor", "Query")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        top = QHBoxLayout()
        top.addWidget(components.label("SOQL", "editorTitle", "heading"))
        top.addStretch(1)
        self._history = components.named(QComboBox(), "historyBox", "Query history")
        self._history.setPlaceholderText("History (this session)")
        self._history.setToolTip("Queries run since the window opened. Never saved to disk.")
        self._history.setMinimumContentsLength(24)
        self._history.activated.connect(self._pick_history)
        top.addWidget(self._history)
        layout.addLayout(top)
        self._editor = components.named(QPlainTextEdit(), "soqlEditor", "SOQL query")
        self._editor.setPlaceholderText(_PLACEHOLDER)
        self._editor.setTabChangesFocus(True)
        self._editor.setMinimumHeight(96)
        self._editor.setMaximumHeight(180)
        self._editor.textChanged.connect(self._validate)
        layout.addWidget(self._editor)
        row = QHBoxLayout()
        self._deleted = components.named(
            QCheckBox("Include deleted and archived records"), "includeDeleted"
        )
        self._deleted.setToolTip("Reads with queryAll, which includes the Recycle Bin.")
        self._deleted.toggled.connect(lambda _on: self._clear_scope())
        row.addWidget(self._deleted)
        row.addStretch(1)
        self._check = components.button("Check scope", "checkButton")
        self._check.setToolTip("Counts the rows first with one SELECT COUNT() call.")
        self._check.clicked.connect(self.check_now)
        self._cancel_button = components.button("Cancel", "cancelButton")
        self._cancel_button.clicked.connect(self._request_cancel)
        self._run_button = components.button("Run", "runButton", primary=True, icon="play")
        self._run_button.clicked.connect(self._start_run)
        for widget in (self._check, self._cancel_button, self._run_button):
            row.addWidget(widget)
        layout.addLayout(row)
        self._valid = _label("", "validLine")
        self._scope = _label("", "scopeLine", "muted")
        layout.addWidget(self._valid)
        layout.addWidget(self._scope)
        return panel

    def _build_results(self) -> QWidget:
        panel = components.card("queryResults", "Results")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        top = QHBoxLayout()
        self._title = components.label("Results", "resultsTitle", "heading")
        top.addWidget(self._title)
        top.addStretch(1)
        self._open = components.button("Open as dataset", "openDatasetButton", icon="table-2")
        self._open.clicked.connect(self._open_dataset)
        self._export_button = components.button("Export", "exportButton", icon="download")
        self._export_button.clicked.connect(self._toggle_export)
        top.addWidget(self._open)
        top.addWidget(self._export_button)
        layout.addLayout(top)
        self._grid = components.named(QTableView(), "resultsGrid", "Query results")
        self._grid.setModel(self._model)
        self._grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        components.style_table(self._grid, row_numbers=True)
        self._grid.horizontalHeader().setStretchLastSection(True)
        components.attach_empty_state(
            self._grid, "No results yet", "Run a SELECT query to see its rows here."
        )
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

    def _build_export(self) -> QWidget:
        self._export_panel = components.card("exportPanel", "Export")
        layout = QHBoxLayout(self._export_panel)
        layout.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        layout.addWidget(components.label("Export as", "exportTitle"))
        self._format = components.named(QComboBox(), "exportFormat", "Export format")
        self._format.addItems(list(EXPORT_FORMATS))
        layout.addWidget(self._format)
        self._export_note = _label("", "exportNote", "small")
        layout.addWidget(self._export_note, 1)
        self._export_confirm = components.button("Export…", "exportConfirm", primary=True)
        self._export_confirm.clicked.connect(self._export)
        layout.addWidget(self._export_confirm)
        self._export_panel.setVisible(False)
        return self._export_panel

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
        self._check.setEnabled(runnable and not self._busy())

    def _start_run(self) -> None:
        text = self._editor.toPlainText()
        if self._busy() or not self._presenter.validate(text).runnable:
            return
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
        self._valid.setText("Cancelling after this page…")

    def _set_running(self, *, running: bool) -> None:
        self._run_button.setEnabled(not running)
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

    # -- results ------------------------------------------------------------------------

    def _fit_columns(self) -> None:
        """Size each column to the page shown, up to a third of the grid's width."""
        self._grid.resizeColumnsToContents()
        widest = max(120, self._grid.viewport().width() // 3)
        header = self._grid.horizontalHeader()
        for column in range(self._model.columnCount()):
            header.resizeSection(column, min(header.sectionSize(column) + 16, widest))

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
        self._banner.setProperty("role", "warning" if presenter.production else "muted")
        self._banner.style().unpolish(self._banner)
        self._banner.style().polish(self._banner)
        self._filter.setEnabled(presenter.connected)
        self._validate()
        self._set_running(running=self._busy())
        if not self._busy():
            view = presenter.validate(self._editor.toPlainText())
            self._run_button.setEnabled(view.runnable)
            self._check.setEnabled(view.runnable)
        self._export_note.setText(presenter.export_note())
        self._refresh_results()

    def _refresh_results(self) -> None:
        presenter = self._presenter
        page = presenter.grid_page()
        self._model.set_page(page, page.columns if page is not None else ())
        self._title.setText(presenter.results_title())
        self._page_line.setText(presenter.page_line())
        back, forward = presenter.can_page()
        self._prev.setEnabled(back)
        self._next.setEnabled(forward)
        reason = presenter.keep_reason()
        for widget in (self._open, self._export_button, self._export_confirm):
            widget.setEnabled(reason is None)
            widget.setToolTip(reason or "")
        if reason is not None and self._export_panel.isVisible():
            self._export_panel.setVisible(False)


__all__ = ["QueryPage"]
