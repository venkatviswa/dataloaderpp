"""INT-025: the SOQL workbench page from mockup 05, driven through real widgets (GUI-02).

The workbench is the real service over a scripted reader and the fake data folder; the
schema is parsed from fixtures. Nothing reaches a real org.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QToolButton,
    QTreeWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.application.exports import ExportService
from dataloaderpp.application.soql import SoqlWorkbench
from dataloaderpp.connectors.salesforce.schema import (
    parse_global_describe,
    parse_object_describe,
)
from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.core.schema import GlobalDescribe, ObjectDescribe
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore
from dataloaderpp.ui.environment_dock import EnvironmentDock
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_page import QueryPage
from dataloaderpp.ui.query_view import QueryPresenter, QuerySession
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices
from tests.unit._reads_fakes import SOURCE_ORG
from tests.unit.test_soql_workbench import FakeReader

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
SOQL = "SELECT Id, Name, BillingState FROM Account WHERE BillingState IN ('VA', 'MD')"


class FixtureSchema:
    def __init__(self) -> None:
        self.described: list[str] = []

    def objects(self) -> GlobalDescribe:
        return parse_global_describe((SCHEMA / "global.json").read_bytes())

    def describe(self, object_name: str) -> ObjectDescribe:
        self.described.append(object_name)
        return parse_object_describe((SCHEMA / f"{object_name.lower()}.json").read_bytes())


class Opened:
    def __init__(
        self, services: FakeServices, total: int, client_id: str = "client_" + "0" * 32
    ) -> None:
        self.reader = FakeReader(total)
        files = FileWorkspaceStore(services.data_dir)
        self.bench = SoqlWorkbench(
            self.reader,
            services.workspaces,
            services.imports,
            ExportService(services.workspaces, files),
            org_id=SOURCE_ORG,
            api_version="62.0",
            client_id=client_id,
        )
        self.schema = FixtureSchema()
        self.asked: list[str] = []

    def __call__(self, environment_id: str) -> QuerySession:
        self.asked.append(environment_id)
        return QuerySession(workbench=self.bench, schema=self.schema, org_id=SOURCE_ORG)


@pytest.fixture
def workspace(fake_services: FakeServices) -> tuple[str, str]:
    client = fake_services.registry.create_client("Northwind")
    made = fake_services.workspaces.create(client.id, "Account cleanup Q1").workspace
    return made.id, client.id


@pytest.fixture
def opened(fake_services: FakeServices, workspace: tuple[str, str]) -> Opened:
    return Opened(fake_services, 250, workspace[1])


@pytest.fixture
def page(qtbot: QtBot, opened: Opened, workspace: tuple[str, str]) -> Iterator[QueryPage]:
    presenter = QueryPresenter(opened)
    made = QueryPage(presenter)
    qtbot.addWidget(made)
    made.resize(1100, 760)
    made.show()
    qtbot.waitExposed(made)
    made.show_workspace(*workspace)
    made.set_environment("env_prod", "Northwind / Sales / PROD", production=True)
    _settle(qtbot, made)
    yield made
    made.shutdown()


def _settle(qtbot: QtBot, page: QueryPage) -> None:
    """Wait for the page's worker (a first connect or a scope check) to finish."""
    qtbot.waitUntil(lambda: page._worker is None, timeout=10000)


def find[T](widget: QueryPage, kind: type[T], name: str) -> T:
    child = widget.findChild(kind, name)
    assert child is not None, name
    return child


def _run(qtbot: QtBot, page: QueryPage, text: str = SOQL) -> None:
    find(page, QPlainTextEdit, "soqlEditor").setPlainText(text)
    find(page, QPushButton, "runButton").click()
    qtbot.waitUntil(lambda: find(page, QPushButton, "runButton").isEnabled(), timeout=10000)


def test_the_page_has_the_mockup_regions(page: QueryPage) -> None:
    for kind, name in (
        (QTreeWidget, "objectTree"),
        (QLineEdit, "objectFilter"),
        (QLabel, "queryBanner"),
        (QPlainTextEdit, "soqlEditor"),
        (QCheckBox, "includeDeleted"),
        (QPushButton, "runButton"),
        (QPushButton, "cancelButton"),
        (QLabel, "scopeLine"),
        (QLabel, "validLine"),
        (QLabel, "resultsTitle"),
        (QTableView, "resultsGrid"),
        (QPushButton, "openDatasetButton"),
        (QPushButton, "exportButton"),
        (QLabel, "pageLine"),
        (QComboBox, "historyBox"),
    ):
        find(page, kind, name)
    assert find(page, QCheckBox, "includeDeleted").text() == (
        "Include deleted and archived records"
    )


def test_production_is_said_in_words_and_connects_once(page: QueryPage, opened: Opened) -> None:
    banner = find(page, QLabel, "queryBanner").text()
    assert banner.startswith("Production · read-only")
    assert "Northwind / Sales / PROD" in banner
    assert "Only SELECT queries run here." in banner
    assert opened.asked == ["env_prod"]
    assert SOURCE_ORG in banner


def test_the_explorer_lists_objects_and_opens_fields(qtbot: QtBot, page: QueryPage) -> None:
    tree = find(page, QTreeWidget, "objectTree")
    names = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert "Account" in names
    account = tree.topLevelItem(names.index("Account"))
    account.setExpanded(True)
    qtbot.waitUntil(lambda: account.childCount() > 0)
    fields = [account.child(i).text(0) for i in range(account.childCount())]
    assert "Name" in fields
    find(page, QLineEdit, "objectFilter").setText("case")
    shown = [
        tree.topLevelItem(i).text(0)
        for i in range(tree.topLevelItemCount())
        if not tree.topLevelItem(i).isHidden()
    ]
    assert shown == ["Case"]


def test_check_shows_the_scope_and_validity(qtbot: QtBot, page: QueryPage) -> None:
    find(page, QPlainTextEdit, "soqlEditor").setPlainText(SOQL)
    page.check_now()
    _settle(qtbot, page)
    assert find(page, QLabel, "validLine").text() == "✓ Valid SELECT"
    assert find(page, QLabel, "scopeLine").text() == (
        "Scope check: about 250 rows, 2 query calls, live records only"
    )


def test_a_non_query_is_refused_in_words(qtbot: QtBot, page: QueryPage, opened: Opened) -> None:
    find(page, QPlainTextEdit, "soqlEditor").setPlainText("DELETE FROM Account")
    page.check_now()
    _settle(qtbot, page)
    valid = find(page, QLabel, "validLine").text()
    assert valid.startswith("✗ ")
    assert "Only SELECT queries run here" in valid
    assert opened.reader.calls == []
    assert find(page, QPushButton, "runButton").isEnabled() is False


def test_run_fills_the_grid_and_pages(qtbot: QtBot, page: QueryPage, opened: Opened) -> None:
    find(page, QCheckBox, "includeDeleted").setChecked(True)
    _run(qtbot, page)
    assert opened.reader.calls[-1][2] is QueryOperation.QUERY_ALL
    grid = find(page, QTableView, "resultsGrid")
    model = grid.model()
    assert model.rowCount() == 100
    assert model.columnCount() == 3
    assert find(page, QLabel, "resultsTitle").text().startswith("Results: 250 rows in ")
    assert find(page, QLabel, "pageLine").text() == "Rows 1 to 100 of 250"
    find(page, QPushButton, "nextButton").click()
    assert find(page, QLabel, "pageLine").text() == "Rows 101 to 200 of 250"
    find(page, QPushButton, "nextButton").click()
    assert model.rowCount() == 50
    assert find(page, QPushButton, "nextButton").isEnabled() is False
    find(page, QPushButton, "prevButton").click()
    assert find(page, QLabel, "pageLine").text() == "Rows 101 to 200 of 250"
    assert find(page, QComboBox, "historyBox").count() == 1


def test_open_as_dataset_keeps_a_table(
    qtbot: QtBot, page: QueryPage, fake_services: FakeServices, workspace: tuple[str, str]
) -> None:
    _run(qtbot, page)
    with qtbot.waitSignal(page.datasetOpened, timeout=10000) as opened_signal:
        find(page, QPushButton, "openDatasetButton").click()
    artifact_id = opened_signal.args[0]
    tables = fake_services.workspaces.list_artifacts(workspace[0], active_client=workspace[1])
    assert artifact_id in {table.id for table in tables}


def test_export_writes_a_file_with_a_manifest(
    qtbot: QtBot, page: QueryPage, tmp_path: Path
) -> None:
    _run(qtbot, page)
    find(page, QPushButton, "exportButton").click()
    panel = find(page, QComboBox, "exportFormat")
    assert [panel.itemText(i) for i in range(panel.count())] == ["Parquet", "CSV"]
    note = find(page, QLabel, "exportNote").text()
    assert "Default row cap 50,000" in note
    target = tmp_path / "accounts.parquet"
    page.ask_export_path = lambda _suggested: str(target)  # type: ignore[method-assign]
    find(page, QPushButton, "exportConfirm").click()
    assert target.exists()
    assert Path(f"{target}.manifest.json").exists()


def test_without_a_sign_in_the_page_says_how_to_get_one(
    qtbot: QtBot, workspace: tuple[str, str]
) -> None:
    def refuse(_environment_id: str) -> QuerySession:
        raise DataLoaderError("No saved sign-in for this environment.")

    made = QueryPage(QueryPresenter(refuse))
    qtbot.addWidget(made)
    made.show_workspace(*workspace)
    made.set_environment("env_dev", "Northwind / Sales / DEV", production=False)
    _settle(qtbot, made)
    banner = find(made, QLabel, "queryBanner").text()
    assert "No saved sign-in for this environment." in banner
    assert "dlpp login" in banner
    assert find(made, QPushButton, "runButton").isEnabled() is False
    made.shutdown()


def test_no_environment_means_no_run(qtbot: QtBot, opened: Opened) -> None:
    made = QueryPage(QueryPresenter(opened))
    qtbot.addWidget(made)
    assert "Pick an environment" in find(made, QLabel, "queryBanner").text()
    assert find(made, QPushButton, "runButton").isEnabled() is False
    assert opened.asked == []
    made.shutdown()


def test_the_window_shows_the_query_page_for_the_selected_environment(
    qtbot: QtBot, fake_services: FakeServices, opened: Opened, workspace: tuple[str, str]
) -> None:
    registry = fake_services.registry
    client = registry.get_client(workspace[1])
    sales = registry.create_family(client.id, "Sales")
    prod = registry.create_environment(sales.id, "PROD", ExpectedType.PRODUCTION)
    shell = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(client.id)
    window = MainWindow(shell, query=QueryPresenter(opened))
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    dock.select(prod.id)
    assert opened.asked == []  # choosing in the tree never signs in
    window.go("query")
    page = window.findChild(QueryPage)
    assert page is not None
    assert page.isVisible()
    assert find(page, QLabel, "queryBanner").text() == "Connecting to Northwind / Sales / PROD…"
    _settle(qtbot, page)
    banner = find(page, QLabel, "queryBanner").text()
    assert banner.startswith("Production · read-only · Northwind / Sales / PROD")
    assert opened.asked == [prod.id]
    nav = window.findChild(QToolButton, "nav_query")
    assert nav is not None
    assert nav.toolTip() == "Query: ad hoc SOQL, not a step"
    window.close()
    shell.shutdown()
