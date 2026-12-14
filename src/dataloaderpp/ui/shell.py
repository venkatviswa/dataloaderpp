"""The desktop shell (INT-012), laid out as mockup 01 (docs/diagrams/mockups/).

Header, Environment Manager dock, navigation rail, the main pages, the context pane and the
status bar. Widgets only show what the `ShellPresenter` returns and pass clicks to it; no
rule lives here (GUI-01). Status is always words, never color alone (GUI-05).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.presenter import ShellPresenter, WorkspaceRow, disk_text
from dataloaderpp.ui.skins import PICKER, Skin, picker_theme, resolve_skin

#: The navigation rail, top to bottom. Settings sits at the bottom.
NAV_PAGES: Final[tuple[tuple[str, str], ...]] = (
    ("home", "Home"),
    ("data", "Data"),
    ("profile", "Profile"),
    ("query", "Query"),
    ("prepare", "Prepare"),
    ("privacy", "Privacy"),
    ("map", "Map"),
    ("validate", "Validate"),
    ("jobs", "Jobs"),
    ("quick_load", "Quick Load"),
    ("advisor", "Advisor"),
    ("settings", "Settings"),
)
_DIVIDER_BEFORE: Final = "quick_load"
_COMING: Final = {
    "data": "0.2.0",
    "profile": "0.2.0",
    "query": "0.3.0",
    "prepare": "0.2.0",
    "map": "0.3.0",
    "validate": "0.3.0",
    "jobs": "0.4.0",
    "quick_load": "0.4.0",
    "advisor": "0.4.0",
}
_GUIDED: Final = (
    "Guided start:  Import  →  Profile  →  Prepare  →  Map  →  Validate  →  Export or load"
)
_COLUMNS: Final = ("Workspace", "Last opened", "Datasets", "State")


def _named[W: QWidget](widget: W, name: str) -> W:
    widget.setObjectName(name)
    return widget


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    label = _named(QLabel(text), name)
    if role:
        label.setProperty("role", role)
    return label


def _button(text: str, name: str, *, primary: bool = False) -> QPushButton:
    button = _named(QPushButton(text), name)
    if primary:
        button.setProperty("primary", True)
    return button


def _panel() -> QFrame:
    frame = QFrame()
    frame.setProperty("panel", True)
    return frame


class MainWindow(QMainWindow):
    """The workbench window. Pass a presenter; the window never builds services."""

    def __init__(self, presenter: ShellPresenter) -> None:
        super().__init__()
        self._presenter = presenter
        self._selected: str | None = None
        self._syncing = False
        self.skin: Skin
        self.setWindowTitle("DataLoader++")
        self.setObjectName("mainWindow")
        self._build_header()
        self._build_environment_dock()
        self._build_center()
        self._build_context_pane()
        self._build_status_bar()
        self._fill_clients()
        self.apply_skin()
        self._restore_window()
        self.refresh()

    # Building

    def _build_header(self) -> None:
        bar = _named(QToolBar("Header"), "headerBar")
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.toggleViewAction().setEnabled(False)
        header = _named(QWidget(), "header")
        row = QHBoxLayout(header)
        row.setContentsMargins(8, 4, 8, 4)
        self._workspace_button = _named(QToolButton(), "workspaceButton")
        self._workspace_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._workspace_button.clicked.connect(lambda: self.go("home"))
        self._breadcrumb = _label("", "breadcrumb")
        activity = _named(QToolButton(), "activityButton")
        activity.setText("Activity (0 running)")
        activity.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        activity.clicked.connect(lambda: self.statusBar().showMessage("No jobs are running.", 5000))
        help_button = _named(QToolButton(), "helpButton")
        help_button.setText("Help")
        help_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        help_button.clicked.connect(self.show_help)
        row.addWidget(self._workspace_button)
        row.addWidget(self._breadcrumb, 1)
        row.addWidget(activity)
        row.addWidget(help_button)
        bar.addWidget(header)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)

    def _dock(self, title: str, name: str, area: Qt.DockWidgetArea, body: QWidget) -> QDockWidget:
        dock = _named(QDockWidget(title, self), name)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        dock.setWidget(body)
        self.addDockWidget(area, dock)
        return dock

    def _build_environment_dock(self) -> None:
        body = QWidget()
        column = QVBoxLayout(body)
        column.addWidget(_label("Clients", "clientsHeading", "heading"))
        self._clients = _named(QListWidget(), "clientList")
        self._clients.setAccessibleName("Clients")
        self._clients.currentRowChanged.connect(self._client_changed)
        column.addWidget(self._clients, 1)
        note = _label(
            "Org families and environments arrive with the Environment Manager.",
            "treeNote",
            "muted",
        )
        note.setWordWrap(True)
        column.addWidget(note)
        self._active_footer = _label("", "activeFooter", "muted")
        column.addWidget(self._active_footer)
        dock = self._dock(
            "Environment Manager", "environmentDock", Qt.DockWidgetArea.LeftDockWidgetArea, body
        )
        dock.setMinimumWidth(220)

    def _build_rail(self) -> QWidget:
        rail = _named(QWidget(), "rail")
        column = QVBoxLayout(rail)
        column.setContentsMargins(4, 8, 4, 8)
        # Not exclusive: in an exclusive group Tab reaches only the checked button.
        self._nav = QButtonGroup(self)
        self._nav.setExclusive(False)
        for key, text in NAV_PAGES:
            if key == "settings":
                column.addStretch(1)
            if key == _DIVIDER_BEFORE:
                line = _named(QFrame(), "railDivider")
                line.setFrameShape(QFrame.Shape.HLine)
                column.addWidget(line)
            column.addWidget(self._rail_button(key, text))
        return rail

    def _rail_button(self, key: str, text: str) -> QToolButton:
        button = _named(QToolButton(), f"nav_{key}")
        button.setProperty("rail", True)
        button.setCheckable(True)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setMinimumWidth(84)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if key == "privacy":
            button.setText(f"{text}\nV1")
            button.setAccessibleName("Privacy, coming in V1")
            button.setToolTip("The privacy studio arrives in V1.")
            button.setEnabled(False)
        else:
            button.setText(text)
            button.clicked.connect(lambda _checked=False, k=key: self.go(k))
        self._nav.addButton(button)
        return button

    def _build_center(self) -> None:
        center = _named(QWidget(), "center")
        row = QHBoxLayout(center)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self._build_rail())
        self._pages = _named(QStackedWidget(), "pages")
        self._page_index: dict[str, int] = {}
        for key, text in NAV_PAGES:
            if key == "privacy":
                continue
            if key == "home":
                page = self._build_home()
            elif key == "settings":
                page = self._build_settings()
            else:
                page = self._placeholder(key, text)
            page.setObjectName(f"page_{key}")
            self._page_index[key] = self._pages.addWidget(page)
        row.addWidget(self._pages, 1)
        self.setCentralWidget(center)
        self.go("home")

    def _placeholder(self, key: str, text: str) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_label(text, f"title_{key}", "heading"))
        column.addWidget(
            _label(f"The {text} screen arrives in release {_COMING[key]}.", f"note_{key}", "muted")
        )
        column.addStretch(1)
        return page

    def _build_home(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_label("Workspaces", "homeTitle", "heading"))
        actions = QHBoxLayout()
        self._open_button = _button("Open workspace…", "openButton")
        self._open_button.clicked.connect(self._open_selected)
        new = _button("New workspace", "newButton")
        new.clicked.connect(self._new_workspace)
        quick = _button("Quick offline import", "quickImportButton", primary=True)
        quick.setEnabled(False)
        quick.setToolTip("Quick offline import arrives with the data grid in release 0.2.0.")
        for button in (self._open_button, new, quick):
            actions.addWidget(button)
        actions.addStretch(1)
        column.addLayout(actions)
        column.addWidget(_label(_GUIDED, "guidedStart", "muted"))
        column.addWidget(self._build_recent_panel(), 2)
        column.addWidget(self._build_unassigned_panel(), 1)
        return page

    def _build_recent_panel(self) -> QFrame:
        panel = _panel()
        column = QVBoxLayout(panel)
        top = QHBoxLayout()
        self._recent_title = _label("", "recentTitle", "heading")
        top.addWidget(self._recent_title, 1)
        clear = _button("Clear recents", "clearRecentsButton")
        clear.clicked.connect(self._clear_recents)
        top.addWidget(clear)
        column.addLayout(top)
        self._recent = _named(QTableWidget(0, len(_COLUMNS)), "recentTable")
        self._recent.setAccessibleName("Recent workspaces")
        self._recent.setHorizontalHeaderLabels(list(_COLUMNS))
        self._recent.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._recent.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._recent.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._recent.setTabKeyNavigation(False)
        self._recent.verticalHeader().setVisible(False)
        header = self._recent.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column_index in range(1, len(_COLUMNS)):
            header.setSectionResizeMode(column_index, QHeaderView.ResizeMode.ResizeToContents)
        self._recent.itemSelectionChanged.connect(self._recent_selected)
        self._recent.itemDoubleClicked.connect(lambda _item: self._open_selected())
        column.addWidget(self._recent)
        return panel

    def _build_unassigned_panel(self) -> QFrame:
        panel = _panel()
        column = QVBoxLayout(panel)
        column.addWidget(_label("Unassigned workspaces", "unassignedTitle", "heading"))
        column.addWidget(
            _label("Offline imports not yet given to a client.", "unassignedNote", "muted")
        )
        self._unassigned = _named(QListWidget(), "unassignedList")
        self._unassigned.setAccessibleName("Unassigned workspaces")
        self._unassigned.currentItemChanged.connect(self._unassigned_selected)
        column.addWidget(self._unassigned)
        assign = _button("Assign to client…", "assignButton")
        assign.clicked.connect(self._assign_selected)
        column.addWidget(assign, 0, Qt.AlignmentFlag.AlignLeft)
        return panel

    def _skin_combo(self, name: str, accessible: str) -> QComboBox:
        combo = _named(QComboBox(), name)
        combo.setAccessibleName(accessible)
        for theme, label in PICKER:
            combo.addItem(label, theme.value)
        combo.currentIndexChanged.connect(lambda index, c=combo: self._skin_picked(c, index))
        return combo

    def _build_settings(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_label("Settings", "settingsTitle", "heading"))
        form = QFormLayout()
        self._settings_skin = self._skin_combo("settingsSkin", "Skin")
        form.addRow("Skin", self._settings_skin)
        self._skin_note = _label("", "skinNote", "muted")
        form.addRow(self._skin_note)
        self._remember = _named(QCheckBox("Remember recent workspaces"), "rememberRecents")
        self._remember.toggled.connect(self._remember_toggled)
        form.addRow(self._remember)
        here = _button("Clear recents for this client", "clearRecentsHere")
        here.clicked.connect(self._clear_recents)
        every = _button("Clear recents for all clients", "clearRecentsAll")
        every.clicked.connect(self._clear_all_recents)
        reset = _button("Reset preferences…", "resetPreferences")
        reset.clicked.connect(self._reset_preferences)
        for button in (here, every, reset):
            form.addRow(button)
        column.addLayout(form)
        column.addStretch(1)
        return page

    def _build_context_pane(self) -> None:
        body = QWidget()
        column = QVBoxLayout(body)
        column.addWidget(_label("Workspace details", "detailsTitle", "heading"))
        self._details_name = _label("No workspace selected", "detailsName")
        column.addWidget(self._details_name)
        form = QFormLayout()
        self._details: dict[str, QLabel] = {}
        for key, text in (
            ("Client", "Client"),
            ("Datasets", "Datasets"),
            ("Retention", "Retention"),
            ("Opened", "Last opened"),
        ):
            value = _label("—", f"details{key}")
            self._details[key] = value
            form.addRow(text, value)
        column.addLayout(form)
        self._details_open = _button("Open", "detailsOpenButton")
        self._details_open.clicked.connect(self._open_selected)
        column.addWidget(self._details_open, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        dock = self._dock("Context", "contextPane", Qt.DockWidgetArea.RightDockWidgetArea, body)
        dock.setMinimumWidth(240)

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setObjectName("statusBar")
        bar.setSizeGripEnabled(False)
        self._disk = _label("", "statusDisk")
        for widget in (
            _label("Workers idle", "statusWorkers"),
            _label("Salesforce not connected", "statusSalesforce"),
            self._disk,
        ):
            bar.addPermanentWidget(widget)
        self._status_skin = self._skin_combo("skinPicker", "Skin")
        bar.addPermanentWidget(self._status_skin)

    # Showing

    def current_page(self) -> str:
        index = self._pages.currentIndex()
        return next(key for key, i in self._page_index.items() if i == index)

    def go(self, key: str) -> None:
        self._pages.setCurrentIndex(self._page_index[key])
        for button in self._nav.buttons():
            button.setChecked(button.objectName() == f"nav_{key}")

    def _fill_clients(self) -> None:
        self._syncing = True
        try:
            self._clients.clear()
            for choice in self._presenter.clients():
                item = QListWidgetItem(choice.label)
                item.setData(Qt.ItemDataRole.UserRole, choice.client_id)
                self._clients.addItem(item)
                if choice.client_id == self._presenter.active_client:
                    self._clients.setCurrentItem(item)
        finally:
            self._syncing = False

    def refresh(self) -> None:
        """Show what the presenter holds now."""
        p = self._presenter
        self._breadcrumb.setText(f"{p.breadcrumb()} · Not connected")
        self._active_footer.setText(f"Active: {p.active_label()}")
        self._recent_title.setText(f"Recent in {p.active_label()}")
        self._disk.setText(disk_text(p.disk_state))
        self._disk.setProperty("role", "warning" if "Warning" in self._disk.text() else None)
        self._disk.style().polish(self._disk)
        self._fill_recent(p.recents())
        self._fill_unassigned(p.unassigned())
        self._show_workspace_button()
        self._show_details()
        self._syncing = True
        try:
            self._remember.setChecked(p.remember_recents())
        finally:
            self._syncing = False

    def _show_workspace_button(self) -> None:
        name = self._presenter.open_workspace_name or "none open"
        self._workspace_button.setText(f"Workspace: {name}")

    def _fill_recent(self, rows: list[WorkspaceRow]) -> None:
        self._recent.blockSignals(True)
        try:
            self._recent.setRowCount(len(rows))
            for r, row in enumerate(rows):
                cells = (row.name, row.opened, str(row.datasets), row.state)
                for c, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setData(Qt.ItemDataRole.UserRole, row.workspace_id)
                    self._recent.setItem(r, c, item)
                if row.workspace_id == self._selected:
                    self._recent.selectRow(r)
        finally:
            self._recent.blockSignals(False)

    def _fill_unassigned(self, rows: list[WorkspaceRow]) -> None:
        self._unassigned.blockSignals(True)
        try:
            self._unassigned.clear()
            for row in rows:
                item = QListWidgetItem(row.name)
                item.setData(Qt.ItemDataRole.UserRole, row.workspace_id)
                self._unassigned.addItem(item)
        finally:
            self._unassigned.blockSignals(False)

    def _show_details(self) -> None:
        details = None
        if self._selected is not None:
            try:
                details = self._presenter.details(self._selected)
            except DataLoaderError:
                self._selected = None
        if details is None:
            self._details_name.setText("No workspace selected")
            for value in self._details.values():
                value.setText("—")
            return
        self._details_name.setText(details.name)
        self._details["Client"].setText(details.client)
        self._details["Datasets"].setText(str(details.datasets))
        self._details["Retention"].setText(details.retention)
        self._details["Opened"].setText(details.opened)

    # Skins

    def apply_skin(self) -> None:
        dark, high_contrast = qt_theme.desktop_preferences()
        theme = self._presenter.theme
        self.skin = resolve_skin(theme, dark=dark, high_contrast=high_contrast)
        qt_theme.apply_to(self, self.skin)
        self._syncing = True
        try:
            for combo in (self._settings_skin, self._status_skin):
                combo.setCurrentIndex(combo.findData(picker_theme(theme).value))
        finally:
            self._syncing = False
        note = (
            "Set by DLPP_APPEARANCE_THEME, which wins over this setting."
            if self._presenter.theme_from_environment
            else ""
        )
        self._skin_note.setText(note)
        self._skin_note.setVisible(bool(note))

    def _skin_picked(self, combo: QComboBox, index: int) -> None:
        if self._syncing or index < 0:
            return
        self._guard(lambda: self._presenter.set_theme(Theme(combo.itemData(index))))
        self.apply_skin()

    # Actions

    def _guard(self, action: Callable[[], object]) -> bool:
        """Run an action; a refused one shows its message (which names no data)."""
        try:
            action()
        except DataLoaderError as error:
            self.statusBar().showMessage(str(error), 8000)
            return False
        return True

    def _client_changed(self, row: int) -> None:
        if self._syncing or row < 0:
            return
        client_id = self._clients.item(row).data(Qt.ItemDataRole.UserRole)
        self._presenter.select_client(client_id)
        self._selected = None
        self.refresh()

    def _recent_selected(self) -> None:
        items = self._recent.selectedItems()
        if items:
            self._selected = items[0].data(Qt.ItemDataRole.UserRole)
            self._show_details()

    def _unassigned_selected(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            self._selected = item.data(Qt.ItemDataRole.UserRole)
            self._show_details()

    def _open(self, workspace_id: str) -> None:
        self._selected = workspace_id
        self._guard(lambda: self._presenter.open_workspace(workspace_id))
        self.refresh()

    def _open_selected(self) -> None:
        if self._selected is None:
            self.statusBar().showMessage("Select a workspace first.", 5000)
            return
        self._open(self._selected)

    def _new_workspace(self) -> None:
        name = self.ask_name()
        if not name:
            return
        created: list[WorkspaceRow] = []
        if self._guard(lambda: created.append(self._presenter.create_workspace(name))):
            self._open(created[0].workspace_id)

    def _assign_selected(self) -> None:
        item = self._unassigned.currentItem()
        if item is None:
            return
        client_id = self.ask_client()
        if client_id is None:
            return
        workspace_id = item.data(Qt.ItemDataRole.UserRole)
        self._guard(lambda: self._presenter.assign(workspace_id, client_id))
        self.refresh()

    def _clear_recents(self) -> None:
        cleared = self._presenter.clear_recents()
        self.statusBar().showMessage(f"Cleared {cleared} recent entries.", 5000)
        self.refresh()

    def _clear_all_recents(self) -> None:
        cleared = self._presenter.clear_all_recents()
        self.statusBar().showMessage(f"Cleared {cleared} recent entries for all clients.", 5000)
        self.refresh()

    def _remember_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self._presenter.set_remember_recents(enabled=checked)
        self.refresh()

    def _reset_preferences(self) -> None:
        if not self.confirm(
            "Reset preferences? This resets the skin, window layout and display settings. "
            "Workspaces, recents and connections are not touched."
        ):
            return
        self._presenter.reset_preferences()
        self.apply_skin()
        self.statusBar().showMessage("Preferences reset.", 5000)

    # Questions to the user; tests replace these.

    def ask_name(self) -> str | None:
        text, ok = QInputDialog.getText(self, "New workspace", "Workspace name")
        return text.strip() if ok and text.strip() else None

    def ask_client(self) -> str | None:
        choices = [c for c in self._presenter.clients() if c.client_id is not None]
        if not choices:
            self.statusBar().showMessage("Add a client first.", 5000)
            return None
        labels = [c.label for c in choices]
        label, ok = QInputDialog.getItem(
            self, "Assign to client", "Client", labels, 0, editable=False
        )
        return choices[labels.index(label)].client_id if ok else None

    def confirm(self, text: str) -> bool:
        answer = QMessageBox.question(self, "DataLoader++", text)
        return answer == QMessageBox.StandardButton.Yes

    def show_help(self) -> None:
        QMessageBox.information(
            self,
            "DataLoader++ help",
            "Pick a client on the left, then open or create a workspace. "
            "Settings holds the skin, recents and Reset preferences.",
        )

    # Window state

    def _restore_window(self) -> None:
        geometry, state = self._presenter.window_state()
        docks = [self.findChild(QDockWidget, n) for n in ("environmentDock", "contextPane")]
        self.resizeDocks([d for d in docks if d is not None], [240, 260], Qt.Orientation.Horizontal)
        if geometry:
            self.restoreGeometry(QByteArray(geometry))
        if state:
            self.restoreState(QByteArray(state))

    def closeEvent(self, event: QCloseEvent) -> None:
        self._presenter.save_window(
            bytes(self.saveGeometry().data()), bytes(self.saveState().data())
        )
        self._presenter.shutdown()
        super().closeEvent(event)
