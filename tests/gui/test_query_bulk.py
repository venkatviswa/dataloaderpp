"""INT-123: the Query tool's Run as Bulk job flow from boards 26 and 27, driven through
real widgets (GUI-02).

The Bulk service is a scripted fake that keeps a real, made-up table in the fake data
folder; the limits answer is made up too. Nothing reaches a real org.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton, QToolButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.application.bulk_query import QueryExport, QueryProgress
from dataloaderpp.application.preview import TablePreview
from dataloaderpp.core.bulk_query import QueryJob, QueryJobAbortedError, QueryJobState, QueryRequest
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.routing import Allocation, LimitValue, OrgLimits
from dataloaderpp.ui.query_page import QueryPage
from dataloaderpp.ui.query_view import BULK_KEPT, QueryPresenter, QuerySession
from tests.gui.harness.services import FakeServices
from tests.gui.test_query_page import Opened, find

JOB = "750SYNTH0000Q01AAA"
SOQL = "SELECT Id, Name FROM Account"


class Limits:
    def read_limits(self) -> OrgLimits:
        found = LimitValue(maximum=10_000, remaining=9_997)
        return OrgLimits(
            values={Allocation.DAILY_BULK_V2_QUERY_JOBS: found},
            read_at=datetime(2026, 12, 20, 9, 0, tzinfo=UTC),
        )


class Tables:
    def __init__(self, services: FakeServices) -> None:
        self._services = services

    def open(self, workspace_id: str, table_id: str, *, active_client: str | None) -> TablePreview:
        return self._services.previews.open(workspace_id, table_id, active_client=active_client)

    def export(
        self,
        workspace_id: str,
        table_id: str,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
    ) -> object:
        return self._services.exports.export(
            workspace_id, table_id, path, fmt, active_client=active_client, overwrite=True
        )


class ScriptedBulk:
    """One job: progress once, then either keep three made-up rows or wait for Cancel."""

    def __init__(self, services: FakeServices, *, hold: bool = False) -> None:
        self._services = services
        self.hold = hold
        self.requests: list[QueryRequest] = []
        self.reported = threading.Event()

    def run(
        self,
        workspace_id: str,
        request: QueryRequest,
        *,
        active_client: str | None,
        compound_fields: frozenset[str] = frozenset(),
        on_progress: object = None,
        cancelled: object = None,
    ) -> QueryExport:
        self.requests.append(request)
        job = QueryJob(id=JOB, state=QueryJobState.IN_PROGRESS, records_processed=2)
        if callable(on_progress):
            on_progress(QueryProgress(job=job, pages=0, next_check=8.0))
        self.reported.set()
        if self.hold:
            while callable(cancelled) and not cancelled():
                threading.Event().wait(0.02)
            raise QueryJobAbortedError("You cancelled the query job.")
        rows = b"Id,Name\n" + b"".join(
            f"001SYNTH00000{n:03d},Synthetic {n}\n".encode() for n in range(3)
        )
        kept = self._services.imports.import_csv_stream(
            workspace_id, iter([rows]), CsvOptions(), active_client=active_client
        )
        return QueryExport(
            job_id=JOB,
            operation=request.operation,
            pages=1,
            rows=3,
            source=None,
            table=kept.table,
            pk_chunking=True,
        )


def _page(
    qtbot: QtBot,
    services: FakeServices,
    workspace: tuple[str, str],
    bulk: ScriptedBulk,
) -> QueryPage:
    opened = Opened(services, 3, workspace[1])

    def connect(environment_id: str) -> QuerySession:
        return QuerySession(
            workbench=opened.bench,
            schema=opened.schema,
            org_id=opened.bench.org_id,
            bulk=bulk,
            limits=Limits(),
            tables=Tables(services),
        )

    made = QueryPage(QueryPresenter(connect))
    qtbot.addWidget(made)
    made.resize(1100, 760)
    made.show()
    qtbot.waitExposed(made)
    made.show_workspace(*workspace)
    made.set_environment("env_dev", "Northwind / Sales / DEV", production=False)
    qtbot.waitUntil(lambda: made._worker is None, timeout=10000)
    return made


@pytest.fixture
def workspace(fake_services: FakeServices) -> tuple[str, str]:
    client = fake_services.registry.create_client("Northwind")
    made = fake_services.workspaces.create(client.id, "Account cleanup Q1").workspace
    return made.id, client.id


@pytest.fixture
def bulk(fake_services: FakeServices) -> ScriptedBulk:
    return ScriptedBulk(fake_services)


@pytest.fixture
def page(
    qtbot: QtBot, fake_services: FakeServices, workspace: tuple[str, str], bulk: ScriptedBulk
) -> Iterator[QueryPage]:
    made = _page(qtbot, fake_services, workspace, bulk)
    yield made
    made.shutdown()


def _panel(page: QueryPage) -> QWidget:
    return find(page, QWidget, "bulkPanel")


def _review(qtbot: QtBot, page: QueryPage, text: str = SOQL) -> None:
    find(page, QPlainTextEdit, "soqlEditor").setPlainText(text)
    page.review_bulk()
    qtbot.waitUntil(lambda: page._worker is None, timeout=10000)


def test_the_run_menu_offers_a_bulk_job(page: QueryPage) -> None:
    button = find(page, QToolButton, "runMenuButton")
    menu = button.menu()
    assert menu is not None
    words = [action.text() for action in menu.actions()]
    assert words[0].startswith("Run")
    assert words[1].startswith("Run as Bulk job")
    assert not _panel(page).isVisible()


def test_review_shows_the_budget_and_starts_no_job(
    qtbot: QtBot, page: QueryPage, bulk: ScriptedBulk
) -> None:
    _review(qtbot, page)
    panel = _panel(page)
    assert panel.isVisible()
    assert panel.property("bulkState") == "review"
    assert find(page, QLabel, "bulkTitle").text() == "Run as a Bulk query job"
    shown = " ".join(label.text() for label in panel.findChildren(QLabel) if label.isVisible())
    assert "Bulk query jobs today: 3 of 10,000 used" in shown
    assert find(page, QPushButton, "bulkStart").isVisible()
    assert bulk.requests == []


def test_start_runs_the_job_and_keeps_the_table(
    qtbot: QtBot, page: QueryPage, bulk: ScriptedBulk
) -> None:
    _review(qtbot, page)
    find(page, QPushButton, "bulkStart").click()
    qtbot.waitUntil(lambda: page._worker is None, timeout=10000)
    assert [request.soql for request in bulk.requests] == [SOQL]
    assert not _panel(page).isVisible()
    assert find(page, QLabel, "queryStatus").text() == BULK_KEPT


def test_a_refused_query_says_why_and_offers_running_here(
    qtbot: QtBot, page: QueryPage, bulk: ScriptedBulk
) -> None:
    _review(qtbot, page, "SELECT Name, COUNT(Id) FROM Account GROUP BY Name")
    panel = _panel(page)
    assert panel.property("bulkState") == "refused"
    assert find(page, QLabel, "bulkChip").text() == "No job created"
    assert "GROUP BY" in find(page, QLabel, "bulkMessage").text()
    assert find(page, QPushButton, "bulkRunHere").isVisible()
    assert bulk.requests == []


def test_cancel_job_stops_the_running_job(
    qtbot: QtBot, page: QueryPage, bulk: ScriptedBulk
) -> None:
    bulk.hold = True
    _review(qtbot, page)
    find(page, QPushButton, "bulkStart").click()
    qtbot.waitUntil(bulk.reported.is_set, timeout=10000)
    job = find(page, QLabel, "bulkJob")
    qtbot.waitUntil(lambda: job.text() == f"Job {JOB}", timeout=10000)
    assert find(page, QPushButton, "bulkCancel").isVisible()
    find(page, QPushButton, "bulkCancel").click()
    qtbot.waitUntil(lambda: page._worker is None, timeout=10000)
    assert _panel(page).property("bulkState") == "failed"
    assert "cancelled" in find(page, QLabel, "bulkMessage").text()


class GatedBulk(ScriptedBulk):
    """Waits for ``release`` before keeping its rows, so a test can switch workspace."""

    def __init__(self, services: FakeServices) -> None:
        super().__init__(services)
        self.entered = threading.Event()
        self.release = threading.Event()

    def run(self, workspace_id: str, request: QueryRequest, **kwargs: object) -> QueryExport:
        self.entered.set()
        self.release.wait(10)
        return super().run(workspace_id, request, **kwargs)  # type: ignore[arg-type]


def test_a_workspace_switch_during_a_job_keeps_its_result_in_its_own_workspace(
    qtbot: QtBot, fake_services: FakeServices, workspace: tuple[str, str]
) -> None:
    """Review fix: the job's table is read from the workspace it was kept in, and Open as
    dataset or Export never use it in another workspace."""
    gated = GatedBulk(fake_services)
    page = _page(qtbot, fake_services, workspace, gated)
    try:
        other = fake_services.workspaces.create(workspace[1], "Contact cleanup Q1").workspace
        _review(qtbot, page)
        find(page, QPushButton, "bulkStart").click()
        qtbot.waitUntil(gated.entered.is_set, timeout=10000)
        page.show_workspace(other.id, workspace[1])
        gated.release.set()
        qtbot.waitUntil(lambda: page._worker is None, timeout=10000)
        assert _panel(page).property("bulkState") != "failed"
        assert find(page, QLabel, "queryStatus").text() == BULK_KEPT
        opened = find(page, QPushButton, "openDatasetButton")
        assert not opened.isEnabled()
        assert opened.toolTip() == "This Bulk result was kept in another workspace."
        page.show_workspace(*workspace)
        assert opened.isEnabled()
        shown: list[str] = []
        page.datasetOpened.connect(shown.append)
        opened.click()
        kept = page._presenter.bulk_table()
        assert kept is not None
        assert shown == [kept]
    finally:
        page.shutdown()
