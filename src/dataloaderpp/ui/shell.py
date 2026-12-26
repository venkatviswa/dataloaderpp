"""The desktop shell (INT-012), laid out as mockup 01 (docs/diagrams/mockups/).

Header, Environment Manager dock (INT-013, mockup 02), navigation rail, the main pages (the
Data page, INT-014, serves both Data and Profile), the context pane and the
status bar. Widgets only show what the `ShellPresenter` returns and pass clicks to it; no
rule lives here (GUI-01). Status is always words, never color alone (GUI-05).
"""

from __future__ import annotations

import dataclasses
import platform
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Final, cast, override

import PySide6
from PySide6.QtCore import QByteArray, QSize, Qt, QUrl, qVersion
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPalette,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.imports import CsvEncodingError
from dataloaderpp.core.preferences import Encoding, Theme
from dataloaderpp.ui import components, icons
from dataloaderpp.ui import theme as qt_theme
from dataloaderpp.ui.advisor_page import AdvisorPage
from dataloaderpp.ui.advisor_view import AdvisorPresenter
from dataloaderpp.ui.branding import HEADER_PX, brand_pixmap
from dataloaderpp.ui.connect_dialog import ConnectionController, RebindDialog
from dataloaderpp.ui.data_page import DataPage
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.design import typography
from dataloaderpp.ui.design.tokens import SPACE
from dataloaderpp.ui.encoding_dialog import EncodingDialog
from dataloaderpp.ui.environment_dock import UNASSIGNED_KEY, EnvironmentDetails, EnvironmentDock
from dataloaderpp.ui.environments import (
    ConnectionState,
    EnvironmentPresenter,
    EnvironmentRegistryPort,
    NodeKind,
)
from dataloaderpp.ui.environments_page import EnvironmentsPage
from dataloaderpp.ui.failure_review_view import FailureReviewPresenter
from dataloaderpp.ui.fake_rows_dialog import FakeRowsDialog
from dataloaderpp.ui.fake_rows_view import FakeRowsPresenter
from dataloaderpp.ui.help_dialogs import AboutDialog, ShortcutSheet, UserGuide
from dataloaderpp.ui.help_view import ISSUES_URL, about_facts
from dataloaderpp.ui.home_view import (
    QUICK_IMPORT_SUFFIXES,
    STEP_ICONS,
    STEP_PAGES,
    STEPS,
    Progress,
    Step,
    import_busy_line,
    open_label,
    open_tip,
    opened_message,
    step_line,
    step_name,
    step_tip,
)
from dataloaderpp.ui.home_widgets import StepTracker
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.jobs_view import JobsPresenter
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter
from dataloaderpp.ui.mask_page import MaskPage
from dataloaderpp.ui.mask_view import MaskPresenter
from dataloaderpp.ui.plan_load_panel import PlanLoadPanel
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import (
    ImportRead,
    ImportTarget,
    ShellPresenter,
    WorkspaceRow,
    disk_text,
)
from dataloaderpp.ui.query_page import QueryPage
from dataloaderpp.ui.query_view import QueryPresenter
from dataloaderpp.ui.quick_load_page import QuickLoadPage
from dataloaderpp.ui.quick_load_view import QuickLoadPresenter
from dataloaderpp.ui.settings_page import PrivacyPort, SettingsPage, SummariesPort
from dataloaderpp.ui.settings_view import InstallInfo
from dataloaderpp.ui.skins import PICKER, SPACING, Skin, picker_theme, resolve_skin
from dataloaderpp.ui.step_flow import PageFacts, gap, lead, reopen
from dataloaderpp.ui.step_strip import StepStrip
from dataloaderpp.ui.validation_page import ValidationPage
from dataloaderpp.ui.validation_view import ValidationPresenter
from dataloaderpp.ui.workers import Worker

#: The navigation rail, top to bottom. Settings sits at the bottom.
#: The rail from top to bottom (INT-080): Home, the seven steps in the order the step strip
#: and Home's Continue card show them (Mask is step 4 since INT-144), then the tools, which
#: aren't steps, then Settings.
NAV_PAGES: Final[tuple[tuple[str, str], ...]] = (
    ("home", "Home"),
    *((STEP_PAGES[step], step.value) for step in STEPS),
    ("quick_load", "Quick Load"),
    ("query", "Query"),
    ("advisor", "Advisor"),
    ("settings", "Settings"),
)
#: What each tool is for, in its tooltip: none of them is a step (INT-080).
_TOOL_NOTES: Final = {
    "quick_load": "Quick Load: the steps on one page, without Mask",
    "query": "Query: ad hoc SOQL, not a step",
    "advisor": "Advisor: advice before a load, not a step",
}
#: The pages the step strip heads, each with its step.
_STEP_OF: Final = {page: step for step, page in STEP_PAGES.items()}
_DIVIDER_BEFORE: Final = "quick_load"
#: The rail's width in pixels: icons only since INT-025 (Venkat, Dec 14: "Yes show the
#: icons. And make them very elegant"), each page named in its tooltip.
RAIL_WIDTH: Final = 64
#: The rail icons' size, and each rail button's square (the stylesheet draws 40 px
#: inside a 2 px border).
RAIL_ICON_SIZE: Final = icons.SIZE
RAIL_BUTTON: Final = 44
#: A step's number on its rail button: its size and its distance from the corner (INT-080).
_STEP_NUMBER_PX: Final = 10
_STEP_NUMBER_INSET: Final = 6
#: The Context dock's narrowest width (the Environment Manager is a page since INT-058).
CONTEXT_MIN_WIDTH: Final = 240
#: Rail keys that show the Data page (INT-014).
_DATA_KEYS: Final = ("data", "profile")
#: Each step page's mark (INT-087); the Data page's follows Import or Profile.
_PAGE_MARKS: Final = {
    Step.PREPARE: "prepareMark",
    Step.MASK: "maskMark",
    Step.MAP: "mapMark",
    Step.VALIDATE: "valMark",
    Step.LOAD: "jobsMark",
}
#: Pages that give their columns the window: the Context dock steps aside while they show
#: (INT-056 Data Explorer, INT-058 Environment Manager, INT-060 Query and Prepare, INT-062
#: Map, INT-063 Validate).
_FOCUSED_KEYS: Final = (
    *_DATA_KEYS,
    "environments",
    "query",
    "prepare",
    "mask",
    "map",
    "validate",
    "jobs",
    "quick_load",
    "advisor",
)
_COMING: Final = {
    "query": "0.3.0",
    "prepare": "0.2.0",
    "mask": "0.6.0",
    "map": "0.3.0",
    "validate": "0.3.0",
    "jobs": "0.4.0",
    "quick_load": "0.4.0",
    "advisor": "0.4.0",
}
_COLUMNS: Final = ("Workspace", "Last opened", "Datasets", "State")
#: The recent list shows about four rows before it scrolls (INT-057).
_RECENT_MIN: Final = 168
#: Home's lists say how to open without the Open button (INT-082).
#: The picker's last entry (INT-115); choosing it asks for a new client's name.
_ADD_CLIENT_ITEM: Final = "Add client…"
_OPEN_HINT: Final = "Double-click a workspace or press Enter to open it at its next step."
#: Rows the recent list shows before it scrolls.
_RECENT_ROWS: Final = 8
#: The unassigned list: room for its empty-state words or about four workspaces.
_UNASSIGNED_HEIGHT: Final = 150
_FILE_FILTER: Final = "Data files ({});;All files (*)".format(
    " ".join(f"*{suffix}" for suffix in QUICK_IMPORT_SUFFIXES)
)


def _named[W: QWidget](widget: W, name: str, accessible: str | None = None) -> W:
    return components.named(widget, name, accessible)


def _label(text: str, name: str, role: str | None = None) -> QLabel:
    return components.label(text, name, role)


def _button(text: str, name: str, *, primary: bool = False, icon: str | None = None) -> QPushButton:
    return components.button(text, name, primary=primary, icon=icon)


def _panel() -> QFrame:
    return components.card()


def _page_layout(page: QWidget) -> QVBoxLayout:
    """A main page's column: the spacing scale's margins and gaps (INT-054)."""
    column = QVBoxLayout(page)
    margin = SPACING["l"]
    column.setContentsMargins(margin, margin, margin, SPACING["s"])
    column.setSpacing(SPACING["m"])
    return column


def _card_layout(card: QFrame) -> QVBoxLayout:
    column = QVBoxLayout(card)
    column.setContentsMargins(SPACING["l"], SPACING["m"], SPACING["l"], SPACING["l"])
    column.setSpacing(SPACING["s"])
    return column


class _PageStack(QStackedWidget):
    """The rail's pages, sized by the page shown (INT-073, GUI-02).

    A plain stack asks for room for its widest page, even one that isn't open, so Home
    with its context pane would need the width of Prepare. Each page has to fit on its
    own, and tests/gui/test_layout_sizes.py checks every one.
    """

    def __init__(self) -> None:
        super().__init__()
        self.currentChanged.connect(lambda _index: self.updateGeometry())

    def sizeHint(self) -> QSize:
        shown = self.currentWidget()
        return super().sizeHint() if shown is None else shown.sizeHint()

    def minimumSizeHint(self) -> QSize:
        shown = self.currentWidget()
        return super().minimumSizeHint() if shown is None else shown.minimumSizeHint()


class _RailButton(QToolButton):
    """A rail button that asks for exactly its square, so the style's button margin never
    makes it look clipped (INT-025). A step's button also carries its number, small, at the
    bottom right of the icon (INT-080, as the approved Dec 16 mockups draw it)."""

    def set_step_number(self, number: int) -> None:
        self.setProperty("stepNumber", number)
        self.update()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        number = self.property("stepNumber")
        if not isinstance(number, int):
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            font = QFont(self.font())
            font.setPixelSize(_STEP_NUMBER_PX)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            color = QColor(self.palette().color(QPalette.ColorRole.ButtonText))
            if not self.isChecked():
                color.setAlpha(170)
            painter.setPen(color)
            box = self.rect().adjusted(0, 0, -_STEP_NUMBER_INSET, -_STEP_NUMBER_INSET + 1)
            painter.drawText(
                box, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, str(number)
            )
        finally:
            painter.end()

    @override
    def sizeHint(self) -> QSize:
        return QSize(RAIL_BUTTON, RAIL_BUTTON)

    @override
    def minimumSizeHint(self) -> QSize:
        return QSize(RAIL_BUTTON, RAIL_BUTTON)


@dataclass(frozen=True, slots=True)
class _ImportJob:
    """One import read on the worker (INT-121): the file, the encoding tried, and where it
    goes (None for a quick import into a new workspace)."""

    path: Path
    encoding: Encoding | None = None
    target: ImportTarget | None = None
    replace: bool = False


#: Said when a file is dropped or picked while another import reads.
IMPORT_BUSY_MESSAGE: Final = "An import is already running. Wait for it or cancel it first."
#: Said when an import ends without a table, by Cancel or a refused encoding pick.
IMPORT_CANCELLED_MESSAGE: Final = "Import cancelled. Nothing was imported."


class MainWindow(QMainWindow):
    """The workbench window. Pass presenters; the window never builds services."""

    def __init__(
        self,
        presenter: ShellPresenter,
        environments: EnvironmentPresenter | None = None,
        *,
        data: DataPresenter | None = None,
        prepare: PreparePresenter | None = None,
        query: QueryPresenter | None = None,
        mapping: MappingPresenter | None = None,
        validation: ValidationPresenter | None = None,
        jobs: JobsPresenter | None = None,
        advisor: AdvisorPresenter | None = None,
        quick_load: QuickLoadPresenter | None = None,
        plan_load: QuickLoadPresenter | None = None,
        connections: ConnectionController | None = None,
        install: InstallInfo | None = None,
        review: FailureReviewPresenter | None = None,
        summaries: SummariesPort | None = None,
        fake_rows: FakeRowsPresenter | None = None,
        mask: MaskPresenter | None = None,
        privacy: PrivacyPort | None = None,
    ) -> None:
        super().__init__()
        self._presenter = presenter
        #: INT-144: the Mask step (boards 41 to 43).
        self._mask = mask
        self._mask_page: MaskPage | None = None
        #: INT-135: Make up rows on the Import page (boards 39 and 40).
        self._fake_rows = fake_rows
        #: INT-131: the Advisor's failure review and the kept failure summaries.
        self._review = review
        self._summaries = summaries
        #: Board 44: the Settings page's Privacy and storage card.
        self._privacy = privacy
        self._connections = connections
        self._install = install
        self.last_dialog: QDialog | None = None
        self._data = data
        self._data_page: DataPage | None = None
        self._prepare = prepare
        self._prepare_page: PreparePage | None = None
        self._query = query
        self._query_page: QueryPage | None = None
        self._mapping = mapping
        self._mapping_page: MappingPage | None = None
        self._validation = validation
        self._validation_page: ValidationPage | None = None
        self._jobs = jobs
        self._jobs_page: JobsPage | None = None
        self._advisor = advisor
        self._advisor_page: AdvisorPage | None = None
        self._quick_load = quick_load
        self._quick_load_page: QuickLoadPage | None = None
        #: INT-088: the Load step's own Quick Load presenter, for Validate's hand-off.
        self._plan_load = plan_load
        self._plan_panel: PlanLoadPanel | None = None
        #: The footer runs the planned load on Load (INT-088), where it leads on elsewhere.
        self._footer_runs = False
        #: The environment the Query page reads: (id, breadcrumb, production). The page
        #: connects only when it is shown, so a click in the tree never signs in.
        self._query_target: tuple[str | None, str, bool] = (None, "", False)
        #: INT-108: Connect on Map's card opened the Environment Manager; a passed sign-in
        #: to the picked environment goes back to Map. Going anywhere else forgets it.
        self._back_to_map = False
        self._current = "home"
        self._environments = environments or EnvironmentPresenter(
            cast(EnvironmentRegistryPort, presenter.registry)
        )
        self._selected: str | None = None
        self._node: tuple[NodeKind, str | None] | None = None
        self._syncing = False
        #: INT-121: imports read on this worker; Cancel sets the event, which the import
        #: asks between its steps.
        self._import_worker = Worker("import", self)
        self._import_worker.done.connect(self._import_done)
        self._import_worker.failed.connect(self._import_failed)
        self._import_cancel = threading.Event()
        self._import_job: _ImportJob | None = None
        self.skin: Skin
        self.setWindowTitle("DataLoader++")
        self.setObjectName("mainWindow")
        self._build_header()
        self._build_environments()
        self._build_center()
        self._build_context_pane()
        self._build_status_bar()
        self._env_dock.select(self._presenter.active_client or UNASSIGNED_KEY, quiet=True)
        if connections is not None:
            connections.changed.connect(self._connection_changed)
            connections.finished.connect(self._signed_in)
            self._show_connection_status()
        self.apply_skin()
        self._restore_window()
        self._add_shortcuts()
        self.setAcceptDrops(True)
        self.refresh()

    # Building

    def _build_header(self) -> None:
        bar = _named(QToolBar("Header"), "headerBar")
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.toggleViewAction().setEnabled(False)
        header = _named(QWidget(), "header")
        row = QHBoxLayout(header)
        row.setContentsMargins(SPACING["xs"], 0, SPACING["xs"], 0)
        row.setSpacing(SPACING["s"])
        # The product mark leads the header, as in the Dec 15 concept (INT-057).
        mark = _label("DataLoader++", "productMark", "productMark")
        mark.setAccessibleName("DataLoader++")
        self._workspace_button = _named(QToolButton(), "workspaceButton")
        self._workspace_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._workspace_button.clicked.connect(lambda: self.go("home"))
        self._breadcrumb = _label("", "breadcrumb", "supporting")
        activity = _named(QToolButton(), "activityButton")
        activity.setText("Activity (0 running)")
        components.set_icon(activity, "activity")
        activity.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        activity.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        activity.clicked.connect(self._activity_clicked)
        self._activity = activity
        help_button = _named(QToolButton(), "helpButton")
        help_button.setText("Help")
        components.set_icon(help_button, "circle-help")
        help_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        help_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._environment_toggle = _named(QToolButton(), "environmentToggle")
        components.set_icon(self._environment_toggle, "layers")
        self._environment_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._environment_toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # The header's buttons are quiet, as the concept draws them; focus still shows.
        for button in (
            self._environment_toggle,
            self._workspace_button,
            activity,
            help_button,
        ):
            button.setProperty("headerAction", True)
        # INT-089: the app's icon leads the wordmark, at 24 px and sharp on any screen.
        logo = _named(QLabel(), "productIcon", "DataLoader++ icon")
        logo.setPixmap(brand_pixmap(HEADER_PX, self.devicePixelRatioF()))
        logo.setFixedSize(HEADER_PX, HEADER_PX)
        row.addWidget(logo)
        row.addWidget(mark)
        row.addSpacing(SPACING["s"])
        row.addWidget(self._environment_toggle)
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

    def _build_environments(self) -> None:
        """INT-058: the Environment Manager is a page of its own, as the Dec 15 concept
        draws it; the header's Environments button opens it and, pressed again, goes back."""
        self._env_dock = EnvironmentDock(self._environments, controller=self._connections)
        self._env_dock.nodeSelected.connect(self._node_selected)
        self._env_dock.pageRequested.connect(self.go)
        self._env_dock.detailsRequested.connect(lambda _env: self._show_context())
        self._env_dock.changed.connect(self._registry_changed)
        self._env_dock.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self._node_details = EnvironmentDetails()
        self._before_environments = "home"
        toggle = self._environment_toggle
        toggle.setText("Environments")
        toggle.setToolTip("Open the Environment Manager; press again to go back")
        toggle.setCheckable(True)
        toggle.clicked.connect(self._toggle_environments)

    def _toggle_environments(self) -> None:
        if self._current == "environments":
            self.go(self._before_environments)
        else:
            self.go("environments")

    def _build_rail(self) -> QWidget:
        rail = _named(QWidget(), "rail")
        column = QVBoxLayout(rail)
        column.setContentsMargins(SPACING["xs"], SPACING["s"], SPACING["xs"], SPACING["s"])
        column.setSpacing(SPACING["xs"])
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
            column.addWidget(self._rail_button(key, text), 0, Qt.AlignmentFlag.AlignHCenter)
        return rail

    @staticmethod
    def _rail_scroll(rail: QWidget) -> QScrollArea:
        """The rail scrolls when the window is shorter than its buttons, so icons never
        raise the window's minimum height."""
        scroll = _named(QScrollArea(), "railScroll")
        scroll.setWidget(rail)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(RAIL_WIDTH)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return scroll

    def _rail_button(self, key: str, text: str) -> QToolButton:
        button = _named(_RailButton(), f"nav_{key}")
        button.setProperty("rail", True)
        button.setCheckable(True)
        # Icons only (INT-025): the page's name is the tooltip and what a screen reader says.
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setFixedSize(RAIL_BUTTON, RAIL_BUTTON)
        components.set_icon(button, icons.RAIL[key])
        button.setIconSize(QSize(RAIL_ICON_SIZE, RAIL_ICON_SIZE))
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setText(text)
        step = _STEP_OF.get(key)
        # INT-087: a step's rail button says what the strip and the page mark say.
        name = step_name(step) if step is not None else text
        if step is not None:
            button.set_step_number(STEPS.index(step) + 1)
        button.setAccessibleName(name)
        coming = None if self._has_page(key) else _COMING.get(key)
        tip = step_tip(step) if step is not None else _TOOL_NOTES.get(key, name)
        button.setToolTip(f"{tip} (arrives in {coming})" if coming else tip)
        button.clicked.connect(lambda _checked=False, k=key: self.go(k))
        self._nav.addButton(button)
        return button

    def _build_rebind_banner(self) -> QFrame:
        """ENV-12: a leaf whose org changed this session (mockup 04's banner)."""
        banner = _named(QFrame(), "rebindBanner")
        banner.setProperty("banner", "warning")
        row = QHBoxLayout(banner)
        row.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        self._rebind_text = _label("", "rebindBannerText", "warning")
        self._rebind_text.setWordWrap(True)
        review = _button("Review and rebind", "rebindReviewButton", primary=True)
        review.clicked.connect(self.review_rebind)
        row.addWidget(self._rebind_text, 1)
        row.addWidget(review)
        banner.setHidden(True)
        return banner

    def _build_import_bar(self) -> QFrame:
        """INT-121: while a file is read on the worker, a bar over the pages names it and
        offers Cancel; the rest of the window stays usable."""
        bar = _named(QFrame(), "importBar")
        bar.setProperty("panel", True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(SPACING["m"], SPACING["s"], SPACING["m"], SPACING["s"])
        row.setSpacing(SPACING["s"])
        self._import_line = _label("", "importBusyLine")
        self._import_line.setWordWrap(True)
        progress = _named(QProgressBar(), "importProgress")
        # The parse can't tell how far it got, so the bar only shows that it is busy.
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        progress.setMaximumWidth(160)
        progress.setAccessibleName("Import in progress")
        self._import_cancel_button = _button("Cancel", "importCancelButton")
        self._import_cancel_button.clicked.connect(self._cancel_import)
        row.addWidget(self._import_line, 1)
        row.addWidget(progress)
        row.addWidget(self._import_cancel_button)
        bar.setHidden(True)
        self._import_bar = bar
        return bar

    def _show_rebind_banner(self) -> None:
        controller = self._connections
        waiting = controller.presenter.book.needs_rebind() if controller is not None else []
        self._rebind_banner.setHidden(not waiting)
        if not waiting or controller is None:
            return
        environment_id = waiting[0]
        crumb = self._environments.breadcrumb(NodeKind.ENVIRONMENT, environment_id)
        try:
            blocked = len(controller.presenter.blocked_plans(environment_id))
        except DataLoaderError, OSError:
            blocked = 0
        plans = (
            f" {blocked} saved plan(s) that target it are blocked until you rebind."
            if blocked
            else ""
        )
        more = f" ({len(waiting) - 1} more after it.)" if len(waiting) > 1 else ""
        self._rebind_text.setText(
            f"⚠ Rebind needed: {crumb} now reports a different org ID (a sandbox refresh "
            f"does this).{plans}{more}"
        )

    def review_rebind(self) -> None:
        """Open the Rebind dialog for the first leaf that needs it."""
        controller = self._connections
        if controller is None:
            return
        waiting = controller.presenter.book.needs_rebind()
        if not waiting:
            return
        environment_id = waiting[0]
        crumb = self._environments.breadcrumb(NodeKind.ENVIRONMENT, environment_id)
        dialog = RebindDialog(controller, environment_id, crumb, self)
        self.last_dialog = dialog
        dialog.open()

    def _connection_changed(self, _environment_id: str) -> None:
        self._show_rebind_banner()
        self._show_connection_status()
        self._show_breadcrumb()

    def _show_breadcrumb(self) -> None:
        """The header's place and whether its environment is signed in (INT-058: the
        concept's "Connected"); only an environment verified this session counts."""
        connected = False
        if self._connections is not None and self._node is not None:
            kind, node_id = self._node
            if kind is NodeKind.ENVIRONMENT and node_id is not None:
                book = self._connections.presenter.book
                connected = book.state(node_id) is ConnectionState.VERIFIED
        word = "Connected" if connected else "Not connected"
        self._breadcrumb.setText(f"{self._presenter.breadcrumb()} · {word}")

    def _show_connection_status(self) -> None:
        controller = self._connections
        if controller is None:
            return
        book = controller.presenter.book
        verified = [
            self._environments.breadcrumb(NodeKind.ENVIRONMENT, env) for env in book.verified()
        ]
        self._salesforce_status.setText(
            "Salesforce: " + ", ".join(verified) + " verified"
            if verified
            else "Salesforce not connected"
        )

    def _show_context(self) -> None:
        """View org details opens the Environment Manager page on the node (INT-058)."""
        self.go("environments")
        self._show_node()

    def _build_center(self) -> None:
        center = _named(QWidget(), "center")
        outer = QVBoxLayout(center)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._rebind_banner = self._build_rebind_banner()
        outer.addWidget(self._rebind_banner)
        outer.addWidget(self._build_import_bar())
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(row, 1)
        row.addWidget(self._rail_scroll(self._build_rail()))
        self._pages = _named(_PageStack(), "pages")
        self._page_index: dict[str, int] = {}
        for key, text in NAV_PAGES:
            if key == "profile":
                self._page_index[key] = self._page_index["data"]
                continue
            if key == "home":
                page = self._build_home()
            elif key == "settings":
                page = self._build_settings()
            elif key == "data":
                page = self._build_data_page()
            elif key == "prepare" and self._prepare is not None:
                page = self._build_prepare_page(self._prepare)
            else:
                page = self._release_page(key) or self._placeholder(key, text)
            page.setObjectName(f"page_{key}")
            self._page_index[key] = self._pages.addWidget(page)
        self._environments_page = EnvironmentsPage(self._env_dock, self._node_details)
        self._page_index["environments"] = self._pages.addWidget(self._environments_page)
        row.addLayout(self._with_step_strip(self._pages), 1)
        self.setCentralWidget(center)
        self._name_page_marks()
        self.go("home")

    def _with_step_strip(self, pages: QWidget) -> QVBoxLayout:
        """INT-080: the step strip heads every step page, as Home's Continue card shows it."""
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._strip_bar = _named(QFrame(), "stepStripBar")
        bar = QVBoxLayout(self._strip_bar)
        bar.setContentsMargins(SPACING["l"], SPACING["s"], SPACING["l"], SPACING["s"])
        bar.setSpacing(SPACING["xs"])
        self._strip = _named(StepStrip(), "stepStrip", "Steps")
        self._strip.chosen.connect(self._step_chosen)
        bar.addWidget(self._strip)
        # INT-113: what the step on screen is for, in one line under the strip.
        self._step_line = _label("", "stepPurpose", "supporting")
        self._step_line.setWordWrap(True)
        bar.addWidget(self._step_line)
        self._strip_bar.setHidden(True)
        column.addWidget(self._strip_bar)
        column.addWidget(self._build_step_gap())
        column.addWidget(pages, 1)
        column.addWidget(self._build_step_footer())
        return column

    def _build_step_gap(self) -> QFrame:
        """INT-086: a step opened before the work it needs says what is missing, in one
        line, with a button to that step. The step itself stays open."""
        self._gap_bar = _named(QFrame(), "stepGap")
        row = QHBoxLayout(self._gap_bar)
        row.setContentsMargins(SPACING["l"], SPACING["s"], SPACING["l"], SPACING["s"])
        self._gap_note = _label("", "stepGapNote", "warning")
        self._gap_button = components.button("", "stepGapButton", icon="arrow-right")
        self._gap_button.clicked.connect(self._gap_clicked)
        row.addWidget(self._gap_note, 1)
        row.addWidget(self._gap_button)
        self._gap_bar.setHidden(True)
        self._gap_target: Step | None = None
        return self._gap_bar

    def _build_step_footer(self) -> QFrame:
        """INT-086: one Continue in the same place under every step page, naming the next
        step, with the one-line reason beside it while it is off."""
        self._footer = _named(QFrame(), "stepFooter")
        row = QHBoxLayout(self._footer)
        row.setContentsMargins(SPACING["l"], SPACING["s"], SPACING["l"], SPACING["s"])
        self._footer_note = _label("", "stepFooterNote", "muted")
        self._footer_note.setWordWrap(True)
        self._continue_step = components.button(
            "Continue", "stepContinue", primary=True, icon="arrow-right"
        )
        self._continue_step.clicked.connect(self._continue_clicked)
        row.addWidget(self._footer_note, 1)
        row.addWidget(self._continue_step)
        self._footer.setHidden(True)
        self._lead_target: Step | None = None
        return self._footer

    def _name_page_marks(self) -> None:
        """INT-087: each step page's mark wears the step's icon and its one tooltip."""
        for step, name in _PAGE_MARKS.items():
            mark = self.findChild(QLabel, name)
            if mark is not None:
                mark.setProperty(components.ICON_PROPERTY, STEP_ICONS[step])
                mark.setToolTip(step_tip(step))
                mark.setAccessibleName(step.value)

    def _data_key(self, key: str) -> str:
        """Import and Profile share the Data page: on it, the step is what the page shows,
        the import screen or an open table's profile, not the rail button used (INT-101)."""
        if key not in _DATA_KEYS or self._data_page is None:
            return key
        return "profile" if self._data_page.showing_table else "data"

    def _mark_data_page(self, key: str) -> None:
        """The Data page's mark: Import on the import screen, Profile with a table open."""
        mark = self.findChild(QLabel, "tableIcon")
        if mark is None:
            return
        step = Step.PROFILE if self._data_key(key) == "profile" else Step.IMPORT
        mark.setProperty(components.ICON_PROPERTY, STEP_ICONS[step])
        mark.setToolTip(step_tip(step))
        mark.setAccessibleName(step.value)
        if hasattr(self, "skin"):
            qt_theme.recolor(mark, self.skin)

    def _step_chosen(self, step: Step) -> None:
        self.go(STEP_PAGES[step])

    def _show_step_strip(self, key: str) -> None:
        """Show the strip on a step page of an open workspace, marking that step."""
        step = _STEP_OF.get(self._data_key(key))
        card = None
        if step is not None and self._presenter.open_workspace_id is not None:
            try:
                card = self._presenter.continue_card()
            except DataLoaderError:
                card = None
        self._strip_bar.setHidden(card is None)
        if card is None or step is None:
            self._show_step_footer(None, None)
            return
        shown = card.progress
        if self._validation_stale():
            # INT-097: checks made with an older mapping don't count as Validate done.
            shown = reopen(shown, Step.VALIDATE)
        self._strip.show_progress(shown)
        self._strip.set_here(step)
        self._step_line.setText(step_line(step))
        self._show_step_footer(step, shown)

    def _validation_stale(self) -> bool:
        page = self._validation_page
        return page is not None and page.presenter.stale() is not None

    def _page_facts(self, step: Step) -> PageFacts:
        """What Prepare, Map and Validate hold on screen now that the stored progress
        doesn't."""
        if step is Step.PREPARE and self._prepare_page is not None:
            prepare = self._prepare_page.presenter
            return PageFacts(recipe_steps=len(prepare.steps()), prepared=prepare.prepared)
        if step is Step.MAP and self._mapping_page is not None:
            mapping = self._mapping_page.presenter
            return PageFacts(
                unsaved=mapping.unsaved,
                to_review=mapping.to_review(),
                parents_to_pick=mapping.parents_to_pick(),
            )
        if step is Step.VALIDATE and self._validation_page is not None:
            validation = self._validation_page.presenter
            run = validation.run_result
            return PageFacts(
                blocked=None if run is None else run.summary.rows_blocked,
                stale=validation.stale() is not None,
            )
        return PageFacts()

    def _show_step_footer(self, step: Step | None, progress: Progress | None) -> None:
        """INT-086: the footer's Continue and the gap note for the step page shown."""
        found = (
            None
            if step is None or progress is None
            else lead(step, progress, self._page_facts(step))
        )
        missing = None if step is None or progress is None else gap(step, progress)
        panel = self._plan_panel
        self._footer_runs = step is Step.LOAD and panel is not None and panel.is_open
        self._footer.setHidden(found is None and not self._footer_runs)
        self._lead_target = None if found is None else found.target
        if self._footer_runs and panel is not None:
            # INT-088: Run sits where Continue sits on the other steps.
            label = panel.run_label()
            self._continue_step.setText(label)
            self._continue_step.setAccessibleName(label)
            self._continue_step.setEnabled(panel.can_run())
            note = panel.footer_note()
            self._continue_step.setToolTip(note)
            self._footer_note.setText(note)
        if found is not None:
            self._continue_step.setText(found.label)
            self._continue_step.setAccessibleName(found.label)
            self._continue_step.setEnabled(found.enabled)
            self._continue_step.setToolTip(found.reason)
            self._footer_note.setText("" if found.enabled else found.reason)
        self._gap_bar.setHidden(missing is None)
        self._gap_target = None if missing is None else missing.needs
        if missing is not None:
            self._gap_note.setText(missing.text)
            self._gap_button.setText(missing.button)
            self._gap_button.setAccessibleName(missing.button)

    def _step_changed(self) -> None:
        """A step page showed new state: follow it in the strip and the footer."""
        current = getattr(self, "_current", None)
        if current in _STEP_OF and hasattr(self, "_footer"):
            self._show_step_strip(current)
        if current in _DATA_KEYS:
            self._mark_data_page(current)
            self._check_rail(current)

    def _check_rail(self, key: str) -> None:
        """The rail marks the step on screen: on the Data page, Import or Profile by what
        the page shows, not the button used (INT-112, as the strip since INT-101)."""
        open_workspace = self._presenter.open_workspace_id is not None
        shown = self._data_key(key) if open_workspace else key
        for button in self._nav.buttons():
            button.setChecked(button.objectName() == f"nav_{shown}")

    def _continue_clicked(self) -> None:
        if self._footer_runs and self._plan_panel is not None:
            self._plan_panel.run()
            return
        target = self._lead_target
        if target is None or not self._continue_step.isEnabled():
            return
        if target is Step.LOAD and self._hand_off_to_load():
            return
        if target is Step.MAP and self._prepare_page is not None:
            table_id = self._prepare_page.presenter.map_table_id()
            if table_id is not None:
                self._continue_to_map(table_id)
                return
        self.go(STEP_PAGES[target])

    def _hand_off_to_load(self) -> bool:
        """INT-088: Validate's clean rows and mapping version open in Plan this load. False
        leaves the Load page to open as it stands (no plan panel or no Validate page)."""
        panel, validation = self._plan_panel, self._validation_page
        if panel is None or validation is None:
            return False
        try:
            handed = validation.presenter.hand_off()
        except DataLoaderError as error:
            self.statusBar().showMessage(str(error), 8000)
            return True
        panel.open_hand_off(handed)
        self.go("jobs")
        return True

    def _gap_clicked(self) -> None:
        if self._gap_target is not None:
            self.go(STEP_PAGES[self._gap_target])

    def _build_data_page(self) -> QWidget:
        if self._data is None:
            page = QWidget()
            column = _page_layout(page)
            column.addWidget(_label("Data", "title_data", "title"))
            column.addWidget(
                _label("This window was opened without the data services.", "note_data", "muted")
            )
            column.addStretch(1)
            return page
        self._data_page = DataPage(self._data)
        self._data_page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self._data_page.changed.connect(self._step_changed)
        self._data_page.prepareRequested.connect(self._prepare_requested)
        self._data_page.importRequested.connect(lambda: self._import_file())
        self._data_page.replaceRequested.connect(lambda: self._import_file(replace=True))
        self._data_page.fakeRowsRequested.connect(self._make_up_rows)
        return self._data_page

    def _build_prepare_page(self, presenter: PreparePresenter) -> QWidget:
        page = PreparePage(presenter)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        page.changed.connect(self._step_changed)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._prepare_page = page
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(page)
        return holder

    def _build_query_page(self, presenter: QueryPresenter) -> QWidget:
        page = QueryPage(presenter)
        page.datasetOpened.connect(self._query_dataset_opened)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._query_page = page
        holder = QWidget()
        column = _page_layout(holder)
        column.addWidget(page)
        return holder

    def _has_page(self, key: str) -> bool:
        """True when this window was given the services for a 0.3.0 screen."""
        built = {
            "data": self._data,
            "profile": self._data,
            "prepare": self._prepare,
            "query": self._query,
            "map": self._mapping,
            "validate": self._validation,
            "jobs": self._jobs,
            "advisor": self._advisor,
            "quick_load": self._quick_load,
            "mask": self._mask,
        }
        return built.get(key) is not None

    def _release_page(self, key: str) -> QWidget | None:
        """The 0.3.0 screens this window has the services for; None means a placeholder."""
        if key == "query" and self._query is not None:
            return self._build_query_page(self._query)
        if key == "map" and self._mapping is not None:
            return self._build_mapping_page(self._mapping)
        if key == "validate" and self._validation is not None:
            return self._build_validation_page(self._validation)
        if key == "jobs" and self._jobs is not None:
            return self._build_jobs_page(self._jobs)
        if key == "advisor" and self._advisor is not None:
            return self._build_advisor_page(self._advisor)
        if key == "quick_load" and self._quick_load is not None:
            return self._build_quick_load_page(self._quick_load)
        if key == "mask" and self._mask is not None:
            return self._build_mask_page(self._mask)
        return None

    def _build_mask_page(self, presenter: MaskPresenter) -> QWidget:
        page = MaskPage(presenter)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        page.changed.connect(self._step_changed)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._mask_page = page
        p = self._presenter
        page.show_workspace(p.open_workspace_id, p.open_workspace_scope)
        holder = QWidget()
        column = _page_layout(holder)
        column.addWidget(page)
        return holder

    def _build_quick_load_page(self, presenter: QuickLoadPresenter) -> QWidget:
        page = QuickLoadPage(presenter)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._quick_load_page = page
        p = self._presenter
        environment_id, label, _production = self._query_target
        page.set_environment(environment_id, label)
        page.show_workspace(p.open_workspace_id, p.open_workspace_scope)
        holder = QWidget()
        column = _page_layout(holder)
        column.addWidget(page)
        return holder

    def _build_advisor_page(self, presenter: AdvisorPresenter) -> QWidget:
        page = AdvisorPage(presenter, review=self._review)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        page.jobRequested.connect(self._back_to_job)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._advisor_page = page
        p = self._presenter
        page.show_workspace(p.open_workspace_id, p.open_workspace_scope)
        environment_id, label, _production = self._query_target
        page.set_environment(environment_id, label)
        holder = QWidget()
        column = _page_layout(holder)
        column.addWidget(page)
        return holder

    def _review_in_advisor(self, job_id: str) -> None:
        """INT-131: Review in Advisor on the Load page opens the job's failure review."""
        if self._advisor_page is None:
            return
        self.go("advisor")
        self._advisor_page.open_review(job_id)

    def _open_step(self, key: str) -> None:
        """INT-133: a "Where rows went" group opens the step that holds its rows."""
        if key in self._page_index:
            self.go(key)

    def _back_to_job(self, job_id: str) -> None:
        """INT-131: Back to the job, from the failure review to the Load page."""
        if self._jobs_page is None:
            return
        self.go("jobs")
        self._jobs_page.show_job(job_id)

    def _build_jobs_page(self, presenter: JobsPresenter) -> QWidget:
        page = JobsPage(presenter)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        page.liveChanged.connect(self._show_activity)
        page.reviewRequested.connect(self._review_in_advisor)
        page.stepRequested.connect(self._open_step)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._jobs_page = page
        if self._plan_load is not None:
            panel = PlanLoadPanel(self._plan_load)
            panel.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
            panel.changed.connect(self._step_changed)
            panel.ran.connect(page.show_job)
            p = self._presenter
            environment_id, label, _production = self._query_target
            panel.set_environment(environment_id, label)
            panel.show_workspace(p.open_workspace_id, p.open_workspace_scope)
            page.set_plan_panel(panel)
            self._plan_panel = panel
        holder = QWidget()
        column = _page_layout(holder)
        if self._plan_panel is None:
            column.addWidget(page)
            return holder
        # INT-088: with Plan this load open, the page scrolls rather than growing the
        # window past 900 px; Run stays in the step footer, outside the scroll.
        scroll = QScrollArea()
        scroll.setObjectName("loadScroll")
        scroll.setWidget(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column.addWidget(scroll)
        return holder

    def _show_activity(self, live: int) -> None:
        """The header's Activity button counts the workspace's live jobs (INT-042)."""
        self._activity.setText(f"Activity ({live} running)")

    def _activity_clicked(self) -> None:
        if self._jobs_page is not None:
            self.go("jobs")
            return
        self.statusBar().showMessage("No jobs are running.", 5000)

    def _build_mapping_page(self, presenter: MappingPresenter) -> QWidget:
        page = MappingPage(presenter)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        page.saved.connect(self._mapping_saved)
        page.changed.connect(self._step_changed)
        page.connectRequested.connect(self._connect_from_map)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._mapping_page = page
        holder = QWidget()
        column = _page_layout(holder)
        column.addWidget(page)
        return holder

    def _build_validation_page(self, presenter: ValidationPresenter) -> QWidget:
        page = ValidationPage(presenter)
        page.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        page.fixRequested.connect(
            lambda table, column: self._prepare_requested("fix", table, column)
        )
        page.tableKept.connect(self._validation_table_kept)
        page.mapRequested.connect(lambda: self.go("map"))
        page.changed.connect(self._step_changed)
        if hasattr(self, "skin"):
            page.set_skin(self.skin)
        self._validation_page = page
        holder = QWidget()
        column = _page_layout(holder)
        column.addWidget(page)
        return holder

    def _continue_to_map(self, table_id: str) -> None:
        """Continue to Map from Prepare (INT-079, INT-086): open Map with the prepared table
        picked; the environment stays the one in the header."""
        if self._mapping_page is None:
            return
        self.go("map")
        self._mapping_page.show_table(table_id)

    def _connect_from_map(self) -> None:
        """Map's Connect card (INT-108): open the Environment Manager on the picked
        environment, and come back once a sign-in to it passes."""
        self.go("environments")
        self._back_to_map = True

    def _signed_in(self, environment_id: str, ok: bool) -> None:
        """A sign-in or Reconnect finished. Back to Map when Map asked for it, the sign-in
        was to the picked environment and this session verified its org (INT-108)."""
        if not self._back_to_map or not ok or self._connections is None:
            return
        if environment_id != self._query_target[0]:
            return
        book = self._connections.presenter.book
        if book.state(environment_id) is not ConnectionState.VERIFIED:
            return
        self.go("map")

    def _mapping_saved(self, _mapping_id: str) -> None:
        if self._validation_page is not None:
            self._validation_page.refresh()

    def _validation_table_kept(self) -> None:
        p = self._presenter
        if self._data_page is not None:
            self._data_page.reload(p.open_workspace_id, p.open_workspace_scope)

    def _sync_targets(self) -> None:
        """Mapping and Validate read the environment picked in the tree (cached fields only;
        neither signs in until the person asks)."""
        environment_id, label, _production = self._query_target
        if self._mapping_page is not None:
            self._mapping_page.set_environment(environment_id, label)
        if self._validation_page is not None:
            self._validation_page.set_environment(environment_id, label)
        if self._advisor_page is not None:
            self._advisor_page.set_environment(environment_id, label)
        if self._quick_load_page is not None:
            self._quick_load_page.set_environment(environment_id, label)
        if self._plan_panel is not None:
            self._plan_panel.set_environment(environment_id, label)

    def _query_dataset_opened(self, _artifact_id: str) -> None:
        p = self._presenter
        if self._data_page is not None:
            self._data_page.reload(p.open_workspace_id, p.open_workspace_scope)
        self.statusBar().showMessage("Query result kept as a table. It's on the Data page.", 8000)

    def _sync_query(self) -> None:
        page = self._query_page
        if page is None:
            return
        environment_id, label, production = self._query_target
        page.set_environment(environment_id, label, production=production)

    def _prepare_requested(self, action: str, artifact_id: str, column: str) -> None:
        """Open in Prepare, Add fix step and Exclude column from the Data page."""
        page = self._prepare_page
        if page is None:
            self.statusBar().showMessage("This window was opened without the recipe services.")
            return
        self.go("prepare")
        if action == "fix" and column:
            page.add_fix_step(artifact_id, column)
        elif action == "exclude" and column:
            page.exclude_column(artifact_id, column)
        else:
            page.open_table(artifact_id)

    def _placeholder(self, key: str, text: str) -> QWidget:
        page = QWidget()
        column = _page_layout(page)
        column.addWidget(_label(text, f"title_{key}", "title"))
        column.addWidget(
            _label(f"The {text} screen arrives in release {_COMING[key]}.", f"note_{key}", "muted")
        )
        column.addStretch(1)
        return page

    def _build_home(self) -> QWidget:
        """Home in the Dec 15 look (INT-057): the title and the two workspace actions, the
        workspace to carry on with its seven steps, the recent list with each workspace's
        progress, then Quick offline import and the unassigned workspaces."""
        page = QWidget()
        # The new look's font, as on the Data Explorer (INT-056).
        typography.apply(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = _named(QScrollArea(), "homeScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = _named(QWidget(), "homeBody")
        column = QVBoxLayout(body)
        column.setContentsMargins(SPACE.page, SPACE.page - 4, SPACE.page, SPACE.section)
        column.setSpacing(SPACE.section)
        column.addLayout(self._build_home_title())
        self._continue = self._build_continue_card()
        column.addWidget(self._continue)
        self._recent_panel = self._build_recent_panel()
        column.addWidget(self._recent_panel)
        # Quick offline import runs the width of the page, as in the concept; the
        # unassigned workspaces follow it.
        column.addWidget(self._build_quick_import_card())
        column.addWidget(self._build_unassigned_panel())
        # Every card is as tall as what it holds; the space left stays at the foot.
        column.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        return page

    def _build_home_title(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACE.section)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(_label("Workspaces", "homeTitle", "pageTitle"))
        self._home_subtitle = _label("", "homeSubtitle", "supporting")
        names.addWidget(self._home_subtitle)
        names.addWidget(self._build_client_picker())
        row.addLayout(names, 1)
        actions = _named(QWidget(), "homeActions")
        line = QHBoxLayout(actions)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(SPACE.component)
        # With no client yet, Home offers one first (INT-055: "I am unable to add a client").
        self._home_add_client = _button("Add client…", "homeAddClient", primary=True, icon="plus")
        self._home_add_client.clicked.connect(self._add_client_from_home)
        self._open_button = _button("Open workspace…", "openButton", icon="folder-open")
        self._open_button.clicked.connect(self._open_selected)
        self._new_button = _button("New workspace", "newButton", primary=True, icon="plus")
        self._new_button.clicked.connect(self._new_workspace)
        for button in (self._home_add_client, self._open_button, self._new_button):
            line.addWidget(button)
        row.addWidget(actions, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _build_client_picker(self) -> QWidget:
        """INT-115: which client's workspaces Home lists, in step with the Environment
        Manager tree; Add client… sits at the end of the list."""
        holder = self._client_row = _named(QWidget(), "homeClientRow")
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(SPACE.component)
        line.addWidget(_label("Client", "homeClientLabel", "supporting"))
        self._client_picker = _named(QComboBox(), "homeClientPicker", "Client")
        self._client_picker.setToolTip(
            "Show this client's workspaces; the Environment Manager follows the pick"
        )
        self._client_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._client_picker.currentIndexChanged.connect(self._client_picked)
        line.addWidget(self._client_picker)
        line.addStretch(1)
        return holder

    def _fill_client_picker(self) -> None:
        picker = self._client_picker
        p = self._presenter
        picker.blockSignals(True)
        try:
            picker.clear()
            for choice in p.clients():
                picker.addItem(choice.label, choice.client_id)
            picker.insertSeparator(picker.count())
            picker.addItem(_ADD_CLIENT_ITEM, _ADD_CLIENT_ITEM)
            picker.setCurrentIndex(max(picker.findData(p.active_client), 0))
        finally:
            picker.blockSignals(False)

    def _client_picked(self, index: int) -> None:
        picker = self._client_picker
        if picker.signalsBlocked() or index < 0:
            return
        data = picker.itemData(index)
        if data == _ADD_CLIENT_ITEM:
            self._add_client_from_home()
            # A cancelled add leaves the pick as it was.
            self._fill_client_picker()
            return
        client_id = data if isinstance(data, str) else None
        if client_id == self._presenter.active_client:
            return
        # The tree's selection is what sets the client (ENV-08), so pick there and both follow.
        self._env_dock.select(client_id or UNASSIGNED_KEY)
        if self._presenter.active_client != client_id:
            # The tree did not move (the node is hidden): set the client here.
            self._selected = None
            if self._guard(lambda: self._presenter.select_client(client_id)):
                self.refresh()
            else:
                self._fill_client_picker()

    def _build_continue_card(self) -> QFrame:
        card = components.card("continueCard", "Continue working")
        column = QVBoxLayout(card)
        column.setContentsMargins(SPACE.page, SPACE.section, SPACE.page, SPACE.section + 4)
        column.setSpacing(SPACE.section)
        top = QHBoxLayout()
        top.setSpacing(SPACE.section - 4)
        mark = _named(QLabel(), "continueIcon", "Workspace")
        mark.setProperty("pageMark", True)
        mark.setProperty(components.ICON_PROPERTY, "folder-open")
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(_label("CONTINUE WORKING", "continueOverline", "overline"))
        self._continue_name = _label("", "continueName", "section")
        names.addWidget(self._continue_name)
        self._continue_meta = _label("", "continueMeta", "supporting")
        names.addWidget(self._continue_meta)
        top.addLayout(names, 1)
        self._resume = _button("Resume", "resumeButton", primary=True, icon="arrow-right")
        # The arrow follows the words, as in the concept.
        self._resume.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._resume.clicked.connect(self._resume_clicked)
        top.addWidget(self._resume, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(top)
        self._tracker = _named(StepTracker(), "stepTracker", "Steps")
        column.addWidget(self._tracker)
        self._continue_target: tuple[str, str] | None = None
        card.setHidden(True)
        return card

    def _build_recent_panel(self) -> QFrame:
        panel = _panel()
        panel.setObjectName("recentPanel")
        # As tall as its rows, so Quick offline import sits right under it.
        panel.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        column = _card_layout(panel)
        top = QHBoxLayout()
        self._recent_title = _label("", "recentTitle", "panel")
        top.addWidget(self._recent_title, 1)
        clear = components.button("Clear recents", "clearRecentsButton", flat=True)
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
        self._recent.setFixedHeight(_RECENT_MIN)
        components.style_table(self._recent)
        header = self._recent.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column_index in range(1, len(_COLUMNS)):
            header.setSectionResizeMode(column_index, QHeaderView.ResizeMode.ResizeToContents)
        self._recent.itemSelectionChanged.connect(self._recent_selected)
        # Double-click or Enter opens the row; Open stays as the backup (INT-082). Qt's
        # "activated" covers both, so a double-click never opens twice.
        self._recent.setToolTip(_OPEN_HINT)
        self._recent.itemActivated.connect(lambda item: self._open_item(item))
        components.open_on_enter(self._recent)
        column.addWidget(self._recent)
        # An empty list is one line, not a tall empty card (INT-055).
        self._recent_hint = _label(
            "No recent workspaces yet. Open or create one and it shows here.",
            "recentHint",
            "muted",
        )
        column.addWidget(self._recent_hint)
        return panel

    def _build_quick_import_card(self) -> QFrame:
        card = components.card("quickImportCard", "Quick offline import")
        row = QHBoxLayout(card)
        row.setContentsMargins(SPACE.page, SPACE.section, SPACE.page, SPACE.section)
        row.setSpacing(SPACE.section - 4)
        mark = _named(QLabel(), "quickImportIcon", "Import")
        mark.setProperty("pageMark", True)
        # INT-087: Import's one icon; upload is Load's.
        mark.setProperty(components.ICON_PROPERTY, STEP_ICONS[Step.IMPORT])
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(_label("Quick offline import", "quickImportTitle", "panel"))
        note = _label(
            "Start a new workspace from a CSV, Excel or Parquet file on this computer.",
            "quickImportNote",
            "supporting",
        )
        note.setWordWrap(True)
        words.addWidget(note)
        row.addLayout(words, 1)
        quick = _button("Choose file…", "quickImportButton", icon="folder-open")
        quick.clicked.connect(lambda: self._quick_import())
        if not self._presenter.can_quick_import:
            quick.setEnabled(False)
            quick.setToolTip("This window was opened without the import service.")
        row.addWidget(quick, 0, Qt.AlignmentFlag.AlignVCenter)
        return card

    def _build_unassigned_panel(self) -> QFrame:
        panel = _panel()
        column = _card_layout(panel)
        column.addWidget(_label("Unassigned workspaces", "unassignedTitle", "panel"))
        column.addWidget(
            _label("Offline imports not yet given to a client.", "unassignedNote", "supporting")
        )
        self._unassigned = _named(QListWidget(), "unassignedList")
        self._unassigned.setAccessibleName("Unassigned workspaces")
        self._unassigned.currentItemChanged.connect(self._unassigned_selected)
        self._unassigned.setToolTip(_OPEN_HINT)
        self._unassigned.itemActivated.connect(lambda item: self._open_item(item))
        components.open_on_enter(self._unassigned)
        self._unassigned.setFixedHeight(_UNASSIGNED_HEIGHT)
        components.attach_empty_state(
            self._unassigned,
            "Nothing unassigned",
            "Offline imports wait here until you give them a client.",
        )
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
        """INT-077: the Settings page as cards across the page."""
        self._settings_skin = self._skin_combo("settingsSkin", "Skin")
        page = SettingsPage(
            self._presenter,
            self._settings_skin,
            self._install,
            lambda folder: self.open_folder(folder),
            self._summaries,
            self._privacy,
        )
        self._settings_page = page
        self._skin_note = page.skin_note
        self._remember = page.remember
        self._remember.toggled.connect(self._remember_toggled)
        page.clear_here.clicked.connect(self._clear_recents)
        page.clear_all.clicked.connect(self._clear_all_recents)
        page.reset.clicked.connect(self._reset_preferences)
        return page

    def _build_context_pane(self) -> None:
        self._context = _named(QStackedWidget(), "contextStack")
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(SPACING["m"], SPACING["m"], SPACING["m"], SPACING["m"])
        column.setSpacing(SPACING["s"])
        column.addWidget(_label("Workspace details", "detailsTitle", "panel"))
        self._details_name = _label("No workspace selected", "detailsName", "value")
        self._details_name.setWordWrap(True)
        column.addWidget(self._details_name)
        form = QFormLayout()
        self._details: dict[str, QLabel] = {}
        for key, text in (
            ("Client", "Client"),
            ("Datasets", "Datasets"),
            ("Retention", "Retention"),
            ("Opened", "Last opened"),
            ("Progress", "Progress"),
            ("Table", "Newest table"),
        ):
            value = _label("—", f"details{key}")
            value.setWordWrap(True)
            self._details[key] = value
            form.addRow(text, value)
        column.addLayout(form)
        self._details_open = _button("Open", "detailsOpenButton")
        self._details_open.clicked.connect(self._open_selected)
        column.addWidget(self._details_open, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        self._context.addWidget(body)
        dock = self._dock(
            "Context", "contextPane", Qt.DockWidgetArea.RightDockWidgetArea, self._context
        )
        dock.setMinimumWidth(CONTEXT_MIN_WIDTH)

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setObjectName("statusBar")
        bar.setSizeGripEnabled(False)
        bar.setContentsMargins(SPACING["s"], 0, SPACING["s"], 0)
        self._disk = _label("", "statusDisk")
        self._salesforce_status = _label("Salesforce not connected", "statusSalesforce")
        # INT-057: the open workspace and its client, as the concept's status bar shows.
        self._status_workspace = _label("No workspace open", "statusWorkspace")
        for widget in (
            self._salesforce_status,
            self._status_workspace,
            _label("Workers idle", "statusWorkers"),
            self._disk,
        ):
            bar.addPermanentWidget(widget)
        self._status_skin = self._skin_combo("skinPicker", "Skin")
        self._status_skin.setProperty("compact", True)
        bar.addPermanentWidget(self._status_skin)

    # Showing

    def current_page(self) -> str:
        return self._current

    def _key_action(
        self, name: str, text: str, keys: tuple[str, ...], run: Callable[[], object]
    ) -> QAction:
        """A window-wide action (INT-083, INT-084). It lives on the window so its keys work
        on every page; a Mac's menu bar shows the same action, so a key has one owner."""
        action = QAction(text, self)
        action.setObjectName(name)
        action.setShortcuts([QKeySequence(key) for key in keys])
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.triggered.connect(lambda _checked=False: run())
        self.addAction(action)
        self._actions[name] = action
        return action

    def _add_shortcuts(self) -> None:
        """Keys that work on every page (INT-083), as window actions (INT-084). Ctrl is Cmd
        on a Mac; Qt does that. help_view.KEY_SHEET lists each one."""
        self._actions: dict[str, QAction] = {}
        self._key_action("keyHome", "Home", ("Ctrl+0",), lambda: self.go("home"))
        for number, step in enumerate(STEPS, start=1):
            self._key_action(
                f"keyStep{number}",
                str(step.value),
                (f"Ctrl+{number}",),
                partial(self.go, STEP_PAGES[step]),
            )
        self._key_action("keyNextStep", "Next step", ("Ctrl+]",), lambda: self._step_by(1))
        self._key_action("keyPreviousStep", "Previous step", ("Ctrl+[",), lambda: self._step_by(-1))
        settings = self._key_action(
            "keySettings", "Settings", ("Ctrl+,",), lambda: self.go("settings")
        )
        settings.setMenuRole(QAction.MenuRole.PreferencesRole)
        self._key_action("keyNewWorkspace", "New workspace", ("Ctrl+N",), self._new_workspace)
        self._key_action("keyQuickImport", "Import a file", ("Ctrl+I",), self._quick_import_by_key)
        quit_app = self._key_action("keyQuit", "Quit DataLoader++", ("Ctrl+Q",), self.close)
        quit_app.setMenuRole(QAction.MenuRole.QuitRole)
        self._add_help()
        named = {"home": "Ctrl+0", "settings": "Ctrl+,"}
        named |= {STEP_PAGES[step]: f"Ctrl+{n}" for n, step in enumerate(STEPS, start=1)}
        for page, key in named.items():
            button = self.findChild(QToolButton, f"nav_{page}")
            if button is not None:
                components.name_key(button, key)

    def _add_help(self) -> None:
        """The Help menu (INT-084): the header's Help button opens it on every platform; a
        Mac also shows it in the menu bar. Nothing in it makes a network call."""
        self._sheet: ShortcutSheet | None = None
        self._guide: UserGuide | None = None
        self._about: AboutDialog | None = None
        sheet = self._key_action(
            "keyShortcuts", "Keyboard shortcuts", ("F1", "Ctrl+/"), self.show_shortcuts
        )
        guide = self._key_action("keyGuide", "User guide", (), self.show_help)
        report = self._key_action("keyReport", "Report a problem", (), self._report_problem)
        about = self._key_action("keyAbout", "About DataLoader++", (), self.show_about)
        about.setMenuRole(QAction.MenuRole.AboutRole)
        menu = QMenu("Help", self)
        menu.setObjectName("helpMenu")
        menu.addActions([sheet, guide])
        menu.addSeparator()
        menu.addAction(report)
        menu.addSeparator()
        menu.addAction(about)
        self._help_menu = menu
        button = self.findChild(QToolButton, "helpButton")
        if button is not None:
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setToolTip("Help: keyboard shortcuts, the user guide and About")
        if sys.platform == "darwin":
            self.setMenuBar(self.build_menu_bar())

    def build_menu_bar(self) -> QMenuBar:
        """A Mac's menu bar: File, Go and Help, made of the window's own actions. Windows and
        Linux get none, so the window keeps its height; Help opens from the header there."""
        bar = QMenuBar()
        bar.setObjectName("menuBar")
        actions = self._actions
        file_menu = bar.addMenu("File")
        file_menu.addActions([actions["keyNewWorkspace"], actions["keyQuickImport"]])
        file_menu.addSeparator()
        file_menu.addActions([actions["keySettings"], actions["keyQuit"]])
        go = bar.addMenu("Go")
        go.addAction(actions["keyHome"])
        go.addActions([actions[f"keyStep{n}"] for n in range(1, len(STEPS) + 1)])
        go.addSeparator()
        go.addActions([actions["keyNextStep"], actions["keyPreviousStep"]])
        bar.addMenu(self._help_menu)
        return bar

    def show_shortcuts(self) -> None:
        if self._sheet is None:
            self._sheet = ShortcutSheet(self)
        self._raise(self._sheet)

    def show_help(self) -> None:
        """The user guide, offline (INT-084). It took the place of a one-paragraph note."""
        if self._guide is None:
            self._guide = UserGuide(self)
        self._raise(self._guide)

    def show_about(self) -> None:
        if self._about is None:
            version = self._install.version if self._install is not None else _package_version()
            facts = about_facts(
                version,
                platform.python_version(),
                f"{qVersion()} (PySide6 {PySide6.__version__})",
                f"{platform.system()} {platform.release()}",
            )
            self._about = AboutDialog(facts, self)
        self._raise(self._about)

    @staticmethod
    def _raise(dialog: QDialog) -> None:
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    @staticmethod
    def _report_problem() -> None:
        """Opens the issues page in the browser. Only a click on Report a problem does."""
        QDesktopServices.openUrl(QUrl(ISSUES_URL))

    def _step_by(self, offset: int) -> None:
        """Ctrl+] and Ctrl+[: the next or previous step; from Home, the first step, and back
        to Home before the first. It stops at the last step."""
        order = ["home", *(STEP_PAGES[step] for step in STEPS)]
        here = self._current if self._current in order else "home"
        target = order[max(0, min(len(order) - 1, order.index(here) + offset))]
        if target != here:
            self.go(target)

    def _quick_import_by_key(self) -> None:
        if self._presenter.can_quick_import:
            self._import_file()
        else:
            self.statusBar().showMessage("Pick a client before importing a file.", 5000)

    @staticmethod
    def _dropped_file(event: QDragEnterEvent | QDropEvent) -> Path | None:
        """One local data file (.csv, .xlsx or .parquet), or nothing."""
        urls = event.mimeData().urls() if event.mimeData() is not None else []
        if len(urls) != 1 or not urls[0].isLocalFile():
            return None
        path = Path(urls[0].toLocalFile())
        return path if path.suffix.lower() in QUICK_IMPORT_SUFFIXES else None

    @override
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """A data file dragged onto the window can be dropped to import it (INT-083)."""
        if self._presenter.can_quick_import and self._dropped_file(event) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    @override
    def dropEvent(self, event: QDropEvent) -> None:
        path = self._dropped_file(event)
        if path is None or not self._presenter.can_quick_import:
            event.ignore()
            return
        event.acceptProposedAction()
        self._import_file(path)

    def go(self, key: str) -> None:
        if key != "environments":
            self._back_to_map = False
        if key == "environments" and self._current != "environments":
            self._before_environments = self._current
        self._pages.setCurrentIndex(self._page_index[key])
        self._current = key
        if key in _DATA_KEYS and self._data_page is not None:
            # INT-112: Import shows the current file once a table is in; Profile shows it.
            self._data_page.set_import_view(key == "data")
        self._environment_toggle.setChecked(key == "environments")
        self._focus_docks(key in _FOCUSED_KEYS)
        self._check_rail(key)
        self._show_step_strip(key)
        if key in _DATA_KEYS:
            self._mark_data_page(key)
        if key == "profile" and self._data_page is not None:
            self._data_page.focus_profile()
        self._refresh_shown(key)

    def _refresh_shown(self, key: str) -> None:
        """Bring the page just shown up to date with what changed while it was hidden."""
        if key == "query":
            self._sync_query()
        if key in ("map", "validate"):
            self._sync_targets()
        if key == "jobs" and self._jobs_page is not None:
            self._jobs_page.refresh()
        if key == "settings" and getattr(self, "_settings_page", None) is not None:
            # INT-131: jobs read since Settings was last shown may have kept summaries.
            self._settings_page.show_kept()
            # Board 44: workspaces sealed or made strict since then.
            self._settings_page.show_privacy()
        if key == "prepare" and self._prepare_page is not None:
            # INT-110: a table imported since Prepare was last shown shows up in its list.
            p = self._presenter
            self._prepare_page.show_workspace(p.open_workspace_id, p.open_workspace_scope)

    def _focus_docks(self, focused: bool) -> None:
        """INT-056: the Data Explorer gives the grid the window, as the concept shows, and so
        do the Environment Manager page (INT-058) and the Query and Prepare pages, which
        have their own side columns (INT-060); the Context dock they hid comes back when
        another page opens."""
        hidden: list[QDockWidget] = getattr(self, "_docks_hidden", [])
        if focused and not hidden:
            for name in ("contextPane",):
                dock = self.findChild(QDockWidget, name)
                if dock is not None and dock.isVisible():
                    dock.hide()
                    hidden.append(dock)
            self._docks_hidden = hidden
        elif not focused and hidden:
            for dock in hidden:
                dock.show()
            self._docks_hidden = []

    def refresh(self) -> None:
        """Show what the presenter holds now."""
        p = self._presenter
        self._show_breadcrumb()
        self._recent_title.setText(f"Recent in {p.active_label()}")
        self._home_subtitle.setText(p.active_label())
        self._fill_client_picker()
        self._disk.setText(disk_text(p.disk_state))
        self._disk.setProperty("role", "warning" if "Warning" in self._disk.text() else None)
        self._disk.style().polish(self._disk)
        self._fill_recent(p.recents())
        self._show_home_parts()
        self._fill_unassigned(p.unassigned())
        self._show_workspace_button()
        self._show_continue()
        self._show_step_strip(self._current)
        self._show_details()
        self._show_workspace_on_pages()
        self._syncing = True
        try:
            self._remember.setChecked(p.remember_recents())
        finally:
            self._syncing = False

    def _show_workspace_on_pages(self) -> None:
        """Every built page follows the open workspace."""
        p = self._presenter
        for page in (
            self._data_page,
            self._prepare_page,
            self._query_page,
            self._mapping_page,
            self._validation_page,
            self._jobs_page,
            self._advisor_page,
            self._quick_load_page,
            self._mask_page,
            self._plan_panel,
        ):
            if page is not None:
                page.show_workspace(p.open_workspace_id, p.open_workspace_scope)

    def _show_home_parts(self) -> None:
        """Home's add-client button and the short recent hint, as the estate stands."""
        has_clients = self._environments.has_clients()
        self._home_add_client.setHidden(has_clients)
        # INT-115: with clients, the picker names the client, so the subtitle steps aside.
        self._client_row.setHidden(not has_clients)
        self._home_subtitle.setHidden(has_clients)
        # One primary action in the header: Add client while there is none, else New.
        if bool(self._new_button.property("primary")) != has_clients:
            self._new_button.setProperty("primary", has_clients)
            self._new_button.style().polish(self._new_button)
            if hasattr(self, "skin"):
                qt_theme.recolor(self._new_button, self.skin)
        empty = self._recent.rowCount() == 0
        self._recent.setHidden(empty)
        self._recent_hint.setHidden(not empty)

    def _add_client_from_home(self) -> None:
        self._env_dock.add_client()

    def _show_workspace_button(self) -> None:
        p = self._presenter
        name = p.open_workspace_name or "none open"
        self._workspace_button.setText(f"Workspace: {name}")
        if p.open_workspace_name is None:
            self._status_workspace.setText("No workspace open")
        else:
            client = self._client_label(p.open_workspace_scope)
            self._status_workspace.setText(f"{client} · {p.open_workspace_name}")

    def _client_label(self, client_id: str | None) -> str:
        return next(
            (c.label for c in self._presenter.clients() if c.client_id == client_id), "Unassigned"
        )

    def _show_continue(self) -> None:
        """Home's Continue working card: the open or newest workspace and its steps."""
        try:
            card = self._presenter.continue_card()
        except DataLoaderError:
            card = None
        self._continue.setHidden(card is None)
        if card is None:
            self._continue_target = None
            return
        self._continue_name.setText(card.name)
        self._continue_meta.setText(card.table_line)
        self._continue_meta.setToolTip(card.client)
        self._tracker.show_progress(card.progress)
        self._resume.setText(card.progress.resume_label)
        self._continue_target = (card.workspace_id, card.progress.resume_page)

    def _resume_clicked(self) -> None:
        if self._continue_target is None:
            return
        workspace_id, page = self._continue_target
        self._open(workspace_id)
        if self._presenter.open_workspace_id == workspace_id:
            self.go(page)

    def _fill_recent(self, rows: list[WorkspaceRow]) -> None:
        self._recent.blockSignals(True)
        try:
            self._recent.setRowCount(len(rows))
            for r, row in enumerate(rows):
                opened = "Open now" if row.state == "Open" else (row.opened or "Not yet")
                word = row.progress.word if row.progress is not None else row.state
                cells = (row.name, opened, str(row.datasets), word)
                for c, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setData(Qt.ItemDataRole.UserRole, row.workspace_id)
                    self._recent.setItem(r, c, item)
                if row.workspace_id == self._selected:
                    self._recent.selectRow(r)
        finally:
            self._recent.blockSignals(False)
        self._paint_states()
        self._fit_recent()

    def _fit_recent(self) -> None:
        """Size the recent list to its rows, up to eight, so Quick offline import stays in
        view under a short list instead of below an empty table."""
        table = self._recent
        rows = min(table.rowCount(), _RECENT_ROWS)
        height = table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
        height += sum(table.rowHeight(r) for r in range(rows)) if rows else 0
        table.setFixedHeight(max(_RECENT_MIN, height + 2))

    def _paint_states(self) -> None:
        """Color each workspace's State word in the skin, as in the concept: in progress
        in the accent, validated or completed in the success color, empty in muted."""
        tokens = self.skin.tokens
        colors = {
            "In progress": tokens.accent,
            "Validated": tokens.success,
            "Completed": tokens.success,
            "Empty": tokens.muted,
        }
        for r in range(self._recent.rowCount()):
            item = self._recent.item(r, len(_COLUMNS) - 1)
            if item is None:
                continue
            color = colors.get(item.text())
            if color is not None:
                item.setForeground(QColor(color))
            font = item.font()
            font.setWeight(QFont.Weight.DemiBold)
            item.setFont(font)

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
            self._details_open.setText("Open")
            self._details_open.setToolTip("")
            return
        # INT-109: the open workspace's button names the step it goes on to.
        label = open_label(details.steps, is_open=details.is_open)
        self._details_open.setText(label)
        self._details_open.setAccessibleName(label)
        self._details_open.setToolTip(
            open_tip(details.name, details.steps, is_open=details.is_open)
        )
        self._details_name.setText(details.name)
        self._details["Client"].setText(details.client)
        self._details["Datasets"].setText(str(details.datasets))
        self._details["Retention"].setText(details.retention)
        self._details["Opened"].setText(details.opened)
        self._details["Progress"].setText(details.progress or "—")
        self._details["Table"].setText(details.table or "—")

    # Skins

    def apply_skin(self) -> None:
        dark, high_contrast = qt_theme.desktop_preferences()
        theme = self._presenter.theme
        self.skin = resolve_skin(theme, dark=dark, high_contrast=high_contrast)
        qt_theme.apply_to(self, self.skin)
        qt_theme.apply_app_palette(self.skin)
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
        if hasattr(self, "_recent"):
            self._paint_states()
        self._env_dock.set_icon_color(self.skin.tokens.muted)
        for page in (
            self._prepare_page,
            self._query_page,
            self._mapping_page,
            self._validation_page,
            self._jobs_page,
            self._advisor_page,
            self._quick_load_page,
            self._mask_page,
        ):
            if page is not None:
                page.set_skin(self.skin)
        if self._node is not None:
            qt_theme.recolor(self._node_details, self.skin)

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

    def _node_selected(self, kind: str, node_id: str | None) -> None:
        """The tree's selection sets the active client and the breadcrumb (ENV-08); it never
        changes a job, mapping or workspace."""
        node_kind = NodeKind(kind)
        envs = self._environments
        client_id = envs.client_of(node_kind, node_id)
        if client_id != self._presenter.active_client:
            self._selected = None
        if not self._guard(lambda: self._presenter.select_client(client_id)):
            return
        self._presenter.set_location(*envs.location(node_kind, node_id))
        self._node = (node_kind, node_id)
        if node_kind is NodeKind.ENVIRONMENT and node_id is not None:
            self._query_target = (
                node_id,
                envs.breadcrumb(node_kind, node_id),
                envs.is_production(node_id),
            )
        else:
            self._query_target = (None, "", False)
        if self._current == "query":
            self._sync_query()
        self._sync_targets()
        self._show_node()
        self.refresh()

    def _show_node(self) -> None:
        if self._node is None:
            return
        kind, node_id = self._node
        try:
            details = self._environments.details(kind, node_id)
        except DataLoaderError:
            self._node = None
            return
        self._node_details.show_details(
            details, lambda key: self._env_dock.run_action(key, kind, node_id)
        )
        qt_theme.recolor(self._node_details, self.skin)

    def _registry_changed(self) -> None:
        self._show_node()
        self.refresh()

    def _recent_selected(self) -> None:
        items = self._recent.selectedItems()
        if items:
            self._selected = items[0].data(Qt.ItemDataRole.UserRole)
            self._show_details()
            self._context.setCurrentIndex(0)

    def _unassigned_selected(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            self._selected = item.data(Qt.ItemDataRole.UserRole)
            self._show_details()
            self._context.setCurrentIndex(0)

    def _open(self, workspace_id: str) -> None:
        """Open a workspace and go to its next step (INT-109). The open workspace is not
        opened again; the window just goes on to its next step, so opening always shows
        something."""
        self._selected = workspace_id
        was_open = self._presenter.open_workspace_id == workspace_id
        opened = was_open or self._guard(lambda: self._presenter.open_workspace(workspace_id))
        self._context.setCurrentIndex(0)
        self.refresh()
        if not opened:
            return
        try:
            details = self._presenter.details(workspace_id)
        except DataLoaderError as error:
            self.statusBar().showMessage(str(error), 8000)
            return
        if details.steps is not None:
            self.go(details.steps.resume_page)
        self.statusBar().showMessage(
            opened_message(details.name, details.steps, was_open=was_open), 8000
        )

    def _open_item(self, item: QTableWidgetItem | QListWidgetItem) -> None:
        """A double-clicked or Entered row opens its workspace (INT-082)."""
        row_item = item if isinstance(item, QListWidgetItem) else self._recent.item(item.row(), 0)
        if row_item is None:
            return
        workspace_id = row_item.data(Qt.ItemDataRole.UserRole)
        if workspace_id:
            self._open(str(workspace_id))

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

    def _quick_import(self, dropped: Path | None = None) -> None:
        """Quick offline import (INT-057): a new workspace from one file, opened on the
        Data page. A file dropped on the window comes in here too (INT-083). The file is
        read on the worker (INT-121)."""
        if self.importing:
            self.statusBar().showMessage(IMPORT_BUSY_MESSAGE, 8000)
            return
        path = dropped or self.ask_file()
        if path is None:
            return
        self._start_import(_ImportJob(path))

    def _import_file(self, dropped: Path | None = None, *, replace: bool = False) -> None:
        """Ctrl+I, a dropped file and the Import page's button (INT-093): into the open
        workspace when one is open, otherwise a quick import into a new workspace. With
        ``replace`` (INT-112) the new table takes the old one's place in the steps."""
        if self._presenter.open_workspace_id is None:
            self._quick_import(dropped)
            return
        if self.importing:
            self.statusBar().showMessage(IMPORT_BUSY_MESSAGE, 8000)
            return
        path = dropped or self.ask_file()
        if path is None:
            return
        try:
            target = self._presenter.import_target()
        except DataLoaderError as error:
            self.statusBar().showMessage(str(error), 8000)
            return
        self._start_import(_ImportJob(path, target=target, replace=replace))

    def _make_up_rows(self) -> None:
        """Make up rows (INT-135, board 39): for the open workspace, from the fields saved
        for the environment picked in the tree. Nothing is sent to Salesforce."""
        presenter = self._fake_rows
        if presenter is None:
            self.statusBar().showMessage("Making up rows isn't set up in this window.", 8000)
            return
        try:
            target = self._presenter.import_target()
        except DataLoaderError as error:
            self.statusBar().showMessage(str(error), 8000)
            return
        environment_id, label, _production = self._query_target
        dialog = FakeRowsDialog(
            presenter,
            workspace_id=target.workspace_id,
            workspace_client=target.scope,
            active_client=self._presenter.active_client,
            environment_id=environment_id,
            label=label,
            parent=self,
        )
        dialog.connectRequested.connect(
            lambda env: self._env_dock.run_action("connect", NodeKind.ENVIRONMENT, env)
        )
        self.last_dialog = dialog
        self.show_fake_rows(dialog)

    def show_fake_rows(self, dialog: FakeRowsDialog) -> None:
        """Show the Make up rows dialog and take in what it made; tests replace the wait."""
        dialog.exec()
        self.fake_rows_closed(dialog)

    def fake_rows_closed(self, dialog: FakeRowsDialog) -> None:
        """After the dialog: a made table shows on Import, and Continue to Profile opens
        it there (board 40 A)."""
        made = dialog.made
        if made is None:
            return
        self.refresh()
        presenter = self._presenter
        if self._data_page is not None:
            self._data_page.reload(presenter.open_workspace_id, presenter.open_workspace_scope)
        if dialog.to_profile:
            self.go("profile")
        self.statusBar().showMessage(
            f"{made.summary} The table is in {presenter.open_workspace_name or 'the workspace'}.",
            8000,
        )

    @property
    def importing(self) -> bool:
        """Whether a file is being read on the worker (INT-121)."""
        return self._import_job is not None

    def _start_import(self, job: _ImportJob) -> None:
        cancel = self._import_cancel
        cancel.clear()
        presenter = self._presenter
        target = job.target
        work: Callable[[], object]
        if target is None:
            work = partial(
                presenter.read_quick_import, job.path, encoding=job.encoding, cancel=cancel.is_set
            )
        else:
            work = partial(
                presenter.read_into, target, job.path, encoding=job.encoding, cancel=cancel.is_set
            )
        if not self._import_worker.start(work):
            self._import_bar.setHidden(True)
            return
        self._import_job = job
        try:
            size = job.path.stat().st_size
        except OSError:
            size = 0
        self._import_line.setText(import_busy_line(job.path.name, size))
        self._import_cancel_button.setEnabled(True)
        self._import_bar.setHidden(False)

    def _cancel_import(self) -> None:
        """Cancel stops the import at its next step; nothing is stored (INT-121)."""
        job = self._import_job
        if job is None:
            return
        self._import_cancel.set()
        self._import_cancel_button.setEnabled(False)
        self._import_line.setText(import_busy_line(job.path.name, 0, cancelling=True))

    def _end_import(self) -> _ImportJob | None:
        self._import_worker.finish()
        job, self._import_job = self._import_job, None
        self._import_bar.setHidden(True)
        return job

    def _import_failed(self, error: object) -> None:
        self._import_worker.finish()
        job = self._import_job
        if job is None:
            return
        if isinstance(error, CsvEncodingError) and not self._import_cancel.is_set():
            # INT-085: a CSV that isn't in the encoding tried asks for one, then tries
            # again; the reason stays in the status bar while the picker is open.
            self.statusBar().showMessage(str(error), 8000)
            encoding = self.ask_encoding(job.path)
            if encoding is not None:
                self._import_job = None
                self._start_import(dataclasses.replace(job, encoding=encoding))
                return
            message = IMPORT_CANCELLED_MESSAGE
        elif isinstance(error, DataLoaderError):
            message = str(error)
        else:
            message = "The import stopped unexpectedly. Nothing was imported."
        self._end_import()
        self.statusBar().showMessage(message, 8000)
        if job.target is None:
            self.refresh()

    def _import_done(self, outcome: object) -> None:
        job = self._end_import()
        if job is None:
            return
        if isinstance(outcome, ImportRead):
            self._quick_import_done(outcome)
        elif isinstance(outcome, int) and job.target is not None:
            self._imported_into(job.target, outcome, replace=job.replace)

    def _quick_import_done(self, read: ImportRead) -> None:
        try:
            result = self._presenter.finish_quick_import(read)
        except DataLoaderError as error:
            self.statusBar().showMessage(str(error), 8000)
            self.refresh()
            return
        self._selected = result.row.workspace_id
        self._context.setCurrentIndex(0)
        self.refresh()
        self.go("data")
        rows = f"{result.rows:,} row" if result.rows == 1 else f"{result.rows:,} rows"
        self.statusBar().showMessage(
            f"Imported {rows} into the new workspace {result.row.name}.", 8000
        )

    def _imported_into(self, target: ImportTarget, rows: int, *, replace: bool) -> None:
        noun = f"{rows:,} row" if rows == 1 else f"{rows:,} rows"
        self.refresh()
        if self._presenter.open_workspace_id != target.workspace_id:
            # Another workspace was opened while the file was read: the table is in the
            # workspace it was imported into, and the open one stays as it is.
            self.statusBar().showMessage(f"Imported {noun} into {target.name}.", 8000)
            return
        if self._data_page is not None:
            self._data_page.reload(
                self._presenter.open_workspace_id, self._presenter.open_workspace_scope
            )
        # INT-112: the new table shows as its profile, the Profile step.
        self.go("profile")
        name = self._presenter.open_workspace_name
        if replace:
            self._use_newest_table()
            verb = "is" if rows == 1 else "are"
            self.statusBar().showMessage(
                f"Replaced the file: {noun} {verb} in {name}. Prepare and Map now use the new "
                "table; check your recipe and mapping against its columns.",
                10000,
            )
            return
        self.statusBar().showMessage(f"Imported {noun} into {name}.", 8000)

    def _use_newest_table(self) -> None:
        """After Replace this file, Prepare and Map open the new table (INT-112)."""
        table_id = self._data_page.presenter.table_id if self._data_page is not None else None
        if table_id is None:
            return
        if self._prepare_page is not None:
            self._prepare_page.open_table(table_id)
        if self._mapping_page is not None:
            self._mapping_page.show_table(table_id)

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
        self._settings_page.sync()
        self.statusBar().showMessage("Preferences reset.", 5000)

    # Questions to the user and the desktop; tests replace these.

    def open_folder(self, folder: Path) -> None:
        """Open ``folder`` in the system's file manager (Finder, Explorer)."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def ask_name(self) -> str | None:
        text, ok = QInputDialog.getText(self, "New workspace", "Workspace name")
        return text.strip() if ok and text.strip() else None

    def ask_file(self) -> Path | None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self, "Quick offline import", "", _FILE_FILTER
        )
        return Path(chosen) if chosen else None

    def ask_encoding(self, path: Path) -> Encoding | None:
        """Ask which encoding a CSV that isn't UTF-8 was saved in (INT-085)."""
        dialog = EncodingDialog(path, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.encoding()

    def ask_client(self) -> str | None:
        choices = [c for c in self._presenter.clients() if c.client_id is not None]
        if not choices:
            return self._add_client_for_assign()
        labels = [c.label for c in choices]
        label, ok = QInputDialog.getItem(
            self, "Assign to client", "Client", labels, 0, editable=False
        )
        return choices[labels.index(label)].client_id if ok else None

    def _add_client_for_assign(self) -> str | None:
        """Offer to add a client when a workspace is assigned and none exists (INT-055)."""
        if not self.confirm("There's no client yet. Add one now and assign the workspace to it?"):
            return None
        before = {c.id for c in self._environments.registry.list_clients()}
        self._env_dock.add_client()
        made = [c.id for c in self._environments.registry.list_clients() if c.id not in before]
        return made[0] if made else None

    def confirm(self, text: str) -> bool:
        answer = QMessageBox.question(self, "DataLoader++", text)
        return answer == QMessageBox.StandardButton.Yes

    # Window state

    def _restore_window(self) -> None:
        geometry, state = self._presenter.window_state()
        context = self.findChild(QDockWidget, "contextPane")
        if context is not None:
            self.resizeDocks([context], [260], Qt.Orientation.Horizontal)
        if geometry:
            self.restoreGeometry(QByteArray(geometry))
        if state:
            self.restoreState(QByteArray(state))

    def closeEvent(self, event: QCloseEvent) -> None:
        # The docks the Data Explorer hid are part of the layout the user chose.
        self._focus_docks(False)
        self._presenter.save_window(
            bytes(self.saveGeometry().data()), bytes(self.saveState().data())
        )
        if self._query_page is not None:
            self._query_page.shutdown()
        if self._validation_page is not None:
            self._validation_page.shutdown()
        if self._mapping_page is not None:
            self._mapping_page.shutdown()
        if self._jobs_page is not None:
            self._jobs_page.shutdown()
        if self._advisor_page is not None:
            self._advisor_page.shutdown()
        if self._quick_load_page is not None:
            self._quick_load_page.shutdown()
        if self._mask_page is not None:
            self._mask_page.shutdown()
        if self._plan_panel is not None:
            self._plan_panel.shutdown()
        if self._connections is not None:
            self._connections.shutdown()
        # INT-121: an import still reading is cancelled, so nothing lands after the close.
        self._import_cancel.set()
        self._import_worker.shutdown()
        self._presenter.shutdown()
        super().closeEvent(event)


def _package_version() -> str:
    try:
        return version("dataloaderpp")
    except PackageNotFoundError:
        return "not known"
