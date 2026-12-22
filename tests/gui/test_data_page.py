"""INT-014: the Data page from the grid and profile mockup, driven through real widgets.

Every rule is in the presenter (tests/unit/test_ui_data_view.py); these tests check the
wiring over the real services and a synthetic import: the parts are there, a click calls
the right thing and the screen shows the result.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableView,
    QToolButton,
)
from pytestqt.modeltest import ModelTester
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.preferences import Theme
from dataloaderpp.core.preview import (
    ColumnFilter,
    FilterOp,
    GridPage,
)
from dataloaderpp.ui.data_page import BLANK_TEXT, NULL_TEXT, DataPage, GridTableModel
from dataloaderpp.ui.data_view import REIMPORT_REASON, ColumnKind, DataPresenter
from dataloaderpp.ui.grid.model import META_ROLE
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.accessibility import unnamed_widgets, unreachable_by_tab
from tests.gui.harness.services import FakeServices

CSV = (
    b"Legacy_Id,Name,Phone,Fax\n"
    + b"".join(
        f"NW-{n:02d},Synthetic {chr(65 + n % 4)},(555) 201-{4400 + n % 3},\n".encode()
        for n in range(1, 11)
    )
    + b'NW-11,"",555.201.7781,\n'
)


@pytest.fixture
def opened(fake_services: FakeServices, tmp_path: Path) -> tuple[str, str]:
    client = fake_services.registry.create_client("Acme Synthetic")
    workspace = fake_services.workspaces.create(client.id, "Q4").workspace
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
    return workspace.id, client.id


@pytest.fixture
def page(qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str]) -> DataPage:
    presenter = DataPresenter(fake_services.previews, fake_services.profiles)
    widget = DataPage(presenter)
    qtbot.addWidget(widget)
    widget.resize(1100, 700)
    widget.show()
    qtbot.waitExposed(widget)
    widget.show_workspace(*opened)
    return widget


def find[T](widget: DataPage, kind: type[T], name: str) -> T:
    child = widget.findChild(kind, name)
    assert child is not None, name
    return child


def test_grid_table_model_passes_the_model_tester(qtmodeltester: ModelTester) -> None:
    model = GridTableModel()
    qtmodeltester.check(model)
    model.set_page(
        GridPage(
            columns=("Name", "Fax"),
            row_numbers=(4, 9),
            rows=(("Synthetic A", None), ("", "x")),
            total_rows=12,
            matched_rows=2,
            offset=0,
        ),
        ("Name", "Fax\nempty"),
    )
    assert model.rowCount() == 2
    assert model.columnCount() == 2
    assert model.data(model.index(0, 1)) == NULL_TEXT
    assert model.data(model.index(1, 0)) == BLANK_TEXT
    assert model.headerData(1, Qt.Orientation.Vertical) == "9"
    assert model.headerData(1, Qt.Orientation.Horizontal) == "Fax\nempty"
    model.set_page(None, ())
    assert model.rowCount() == 0


def test_the_imported_table_fills_the_grid(page: DataPage) -> None:
    grid = find(page, QTableView, "dataGrid")
    model = grid.model()
    assert model.rowCount() == 11
    assert [model.headerData(c, Qt.Orientation.Horizontal) for c in range(4)] == [
        "Legacy_Id",
        "Name",
        "Phone",
        "Fax",
    ]
    assert model.data(model.index(0, 3)) == NULL_TEXT
    assert model.data(model.index(10, 1)) == BLANK_TEXT
    assert find(page, QComboBox, "tableCombo").currentText().startswith("Imported table · 11 rows")
    assert find(page, QLabel, "countLabel").text() == "11 rows, no filter"
    assert find(page, QLabel, "rangeLabel").text() == "Rows 1 to 11 of 11"
    assert find(page, QLabel, "timingLabel").text().startswith("Counts exact · page in")
    assert find(page, QPushButton, "nextButton").isEnabled() is False


def test_search_narrows_the_rows(qtbot: QtBot, page: DataPage) -> None:
    box = find(page, QLineEdit, "searchBox")
    qtbot.keyClicks(box, "555.201")
    grid = find(page, QTableView, "dataGrid")
    qtbot.waitUntil(lambda: grid.model().rowCount() == 1)
    assert find(page, QLabel, "countLabel").text() == "1 of 11 rows match"


def test_a_header_click_sorts(page: DataPage) -> None:
    grid = find(page, QTableView, "dataGrid")
    grid.horizontalHeader().sectionClicked.emit(0)
    assert find(page, QLabel, "sortLabel").text() == "Sort: Legacy_Id ↑"
    grid.horizontalHeader().sectionClicked.emit(0)
    assert find(page, QLabel, "sortLabel").text() == "Sort: Legacy_Id ↓"
    assert grid.model().headerData(0, Qt.Orientation.Vertical) == "11"


def test_filters_come_from_the_filter_button(qtbot: QtBot, page: DataPage) -> None:
    page.ask_filter = lambda: ColumnFilter(column="Phone", op=FilterOp.CONTAINS, value="4401")  # type: ignore[method-assign]
    qtbot.mouseClick(find(page, QPushButton, "addFilterButton"), Qt.MouseButton.LeftButton)
    assert find(page, QLabel, "countLabel").text() == "4 of 11 rows match"
    assert "Phone contains 4401" in find(page, QLabel, "filterLabel").text()
    qtbot.mouseClick(find(page, QPushButton, "clearFiltersButton"), Qt.MouseButton.LeftButton)
    assert find(page, QLabel, "countLabel").text() == "11 rows, no filter"


def test_columns_menu_hides_a_column(page: DataPage) -> None:
    button = find(page, QToolButton, "columnsButton")
    # INT-056: the button keeps the short label "Columns"; the count moved to its tooltip
    # and hidden columns are named next to the row count.
    assert button.text() == "Columns"
    assert button.toolTip() == "Columns (4 of 4)"
    menu = button.menu()
    assert menu is not None
    fax = next(a for a in menu.actions() if a.text() == "Fax")
    fax.trigger()
    assert button.text() == "Columns"
    assert button.toolTip() == "Columns (3 of 4)"
    assert find(page, QLabel, "countLabel").text() == "11 rows, no filter · 1 hidden column"
    assert find(page, QTableView, "dataGrid").model().columnCount() == 3


def test_profile_now_fills_the_panel_and_issues_open_rows(qtbot: QtBot, page: DataPage) -> None:
    assert find(page, QLabel, "profileNote").isVisible()
    qtbot.mouseClick(find(page, QPushButton, "profileNowButton"), Qt.MouseButton.LeftButton)
    assert find(page, QLabel, "profileNote").isVisible() is False
    issues = find(page, QListWidget, "issuesList")
    texts = [issues.item(i).text() for i in range(issues.count())]
    assert "All null Fax, 11 rows" in texts
    assert any(t.startswith("⚠ Mixed format Phone") for t in texts)
    grid = find(page, QTableView, "dataGrid")
    # INT-056: the header shows the column's name; its kind moved from a second line of
    # text into the painted type icon and the tooltip (the redesigned grid header).
    assert grid.model().headerData(3, Qt.Orientation.Horizontal) == "Fax"
    fax = grid.model().headerData(3, Qt.Orientation.Horizontal, META_ROLE)
    assert fax.kind is ColumnKind.EMPTY
    assert grid.model().headerData(3, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) == (
        "Fax: Empty, 0% filled, 100% missing"
    )
    issues.setCurrentRow(texts.index("All null Fax, 11 rows"))
    qtbot.mouseClick(find(page, QPushButton, "showRowsButton"), Qt.MouseButton.LeftButton)
    bar = find(page, QFrame, "drillBar")
    assert bar.isVisible()
    assert find(page, QLabel, "drillLabel").text() == "Showing 11 Fax rows that are null or blank"
    qtbot.mouseClick(find(page, QPushButton, "clearDrillButton"), Qt.MouseButton.LeftButton)
    assert bar.isVisible() is False


def test_selecting_a_cell_shows_its_column_and_formats_drill(qtbot: QtBot, page: DataPage) -> None:
    qtbot.mouseClick(find(page, QPushButton, "profileNowButton"), Qt.MouseButton.LeftButton)
    grid = find(page, QTableView, "dataGrid")
    grid.setCurrentIndex(grid.model().index(0, 2))
    # INT-056: the inspector titles the column by name and states its kind on the line
    # under it, where the first page said "Phone inferred: text" in one line.
    assert find(page, QLabel, "columnTitle").text() == "Phone"
    assert find(page, QLabel, "kindLabel").text() == "Text · Exact"
    assert find(page, QLabel, "profile_Length").text() == "12 to 14"
    formats = find(page, QListWidget, "formatsList")
    assert formats.item(0).text() == "(999) 999-9999 · 10 (91%)"
    formats.itemActivated.emit(formats.item(1))
    assert grid.model().rowCount() == 1
    assert find(page, QLabel, "drillLabel").text() == "Showing 1 Phone rows shaped 999.999.9999"


def test_reimport_is_disabled_with_its_reason(page: DataPage) -> None:
    # INT-056: Re-import moved from a toolbar button into the More menu, as the concept's
    # toolbar shows; it stays off with the same reason.
    action = find(page, QAction, "reimportAction")
    assert action.isEnabled() is False
    assert action.toolTip() == REIMPORT_REASON
    assert action in find(page, QToolButton, "moreButton").menu().actions()


def test_prepare_actions_ask_for_the_table_and_column(qtbot: QtBot, page: DataPage) -> None:
    """INT-018: the three Prepare actions are on and name the table and selected column."""
    asked: list[tuple[str, str, str]] = []
    page.prepareRequested.connect(lambda *args: asked.append(args))
    for name in ("openPrepareButton", "addFixButton", "excludeButton"):
        button = find(page, QPushButton, name)
        assert button.isEnabled()
        button.click()
    assert [a[0] for a in asked] == ["open", "fix", "exclude"]
    assert {a[2] for a in asked} == {"Legacy_Id"}


def test_no_workspace_shows_the_note(page: DataPage) -> None:
    page.show_workspace(None, None)
    note = find(page, QLabel, "emptyNote")
    assert note.isVisible()
    assert note.text() == "Open a workspace to see its tables."
    assert find(page, QTableView, "dataGrid").model().rowCount() == 0


def test_every_control_has_a_name_for_screen_readers(page: DataPage) -> None:
    kinds: tuple[type, ...] = (
        QPushButton,
        QToolButton,
        QLineEdit,
        QComboBox,
        QListWidget,
        QTableView,
    )
    unnamed = [
        w.objectName()
        for kind in kinds
        for w in page.findChildren(kind)
        if w.objectName() and not w.accessibleName()
    ]
    assert unnamed == []


SKINS = [Theme.STANDARD, Theme.DARK, Theme.HIGH_CONTRAST, Theme.GLASS]


@pytest.mark.parametrize("theme", SKINS, ids=lambda t: t.value)
def test_the_data_page_is_named_and_reachable_by_tab_under_each_skin(
    qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str], theme: Theme
) -> None:
    workspace_id, client_id = opened
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    try:
        shell.select_client(client_id)
        shell.open_workspace(workspace_id)
        shell.set_theme(theme)
        window = MainWindow(
            shell, data=DataPresenter(fake_services.previews, fake_services.profiles)
        )
        qtbot.addWidget(window)
        window.resize(1440, 900)
        window.show()
        qtbot.waitExposed(window)
        window.activateWindow()
        qtbot.waitUntil(window.isActiveWindow)
        window.findChild(QToolButton, "nav_data").click()
        qtbot.waitUntil(lambda: window.current_page() == "data")
        window.findChild(QPushButton, "profileNowButton").click()
        qtbot.waitUntil(lambda: window.findChild(QListWidget, "issuesList").count() > 0)
        assert unnamed_widgets(window) == []
        assert unreachable_by_tab(window) == []
    finally:
        shell.shutdown()


def test_another_table_clears_the_search_box(
    qtbot: QtBot, page: DataPage, fake_services: FakeServices, tmp_path: Path
) -> None:
    """Review fix: the search resets with the table, so the box doesn't keep old words."""
    workspace, client = page.presenter.workspace_id, page.presenter._scope
    assert workspace is not None
    second = tmp_path / "contacts.csv"
    second.write_bytes(b"Name\nSynthetic Z\n")
    fake_services.imports.import_csv(workspace, second, CsvOptions(), active_client=client)
    page.reload(workspace, client)
    box = find(page, QLineEdit, "searchBox")
    qtbot.keyClicks(box, "555.201")
    qtbot.waitUntil(lambda: page.presenter.search_text == "555.201")
    tables = find(page, QComboBox, "tableCombo")
    assert tables.count() == 2
    tables.setCurrentIndex(1 - tables.currentIndex())
    assert page.presenter.search_text == ""
    assert box.text() == ""
