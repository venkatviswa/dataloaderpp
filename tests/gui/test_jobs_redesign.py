"""INT-064: the Jobs page as an operations console in the Dec 15 visual standard (mockup 08
and the review's Jobs and Errors notes)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTabBar,
    QTableView,
    QTableWidget,
    QWidget,
)
from pytestqt.modeltest import ModelTester
from pytestqt.qtbot import QtBot

import tests.plan_setup as plan_setup
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.preferences import Theme
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.grid.bars import DistributionBar
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.jobs_page import (
    CHIP_ROLE,
    DETAIL_ROLE,
    ICON_ROLE,
    STATE_ROLE,
    JobRowDelegate,
    JobsPage,
    RecordsModel,
    TimelineDelegate,
)
from dataloaderpp.ui.jobs_view import JobsPresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import FIVE, Setup


class Bench(Setup):
    def presenter(self) -> JobsPresenter:
        return JobsPresenter(self.jobs, self.plans, self.reconciler, self.registry)

    def mixed(self) -> str:
        return self.collections_job(
            (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
        )

    def running_bulk(self) -> str:
        job_id = self.start(JobApi.BULK_INGEST)
        self.jobs.begin_submit(self.workspace.id, job_id, active_client=self.client.id)
        self.jobs.submitted(
            self.workspace.id, job_id, "7505g00000ABCDEAAA", active_client=self.client.id
        )
        return job_id


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bench]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Bench(tmp_path)
    yield made
    made.close()


@pytest.fixture
def page(qtbot: QtBot, bench: Bench) -> JobsPage:
    made = JobsPage(bench.presenter())
    qtbot.addWidget(made)
    made.resize(1440, 860)
    made.show()
    qtbot.waitExposed(made)
    return made


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _open(page: JobsPage, bench: Bench) -> None:
    page.show_workspace(bench.workspace.id, bench.client.id)


def _pick(page: JobsPage, job_id: str) -> None:
    table = find(page, QTableWidget, "jobsList")
    for row in range(table.rowCount()):
        item = table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == job_id:
            table.setCurrentCell(row, 0)
            return
    raise AssertionError("job not listed")


def _visible_rows(table: QTableWidget) -> int:
    return sum(1 for row in range(table.rowCount()) if not table.isRowHidden(row))


def test_the_title_row_has_the_mark_and_retry_is_the_one_primary(
    page: JobsPage, bench: Bench
) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    assert find(page, QLabel, "jobsMark").property("pageMark") is True
    assert find(page, QLabel, "jobsPageTitle").property("role") == "pageTitle"
    primaries = [b.objectName() for b in page.findChildren(QPushButton) if b.property("primary")]
    assert primaries == ["jobRetry"]


def test_the_history_is_painted_and_searchable(page: JobsPage, bench: Bench) -> None:
    ended = bench.mixed()
    bench.running_bulk()
    _open(page, bench)
    table = find(page, QTableWidget, "jobsList")
    assert isinstance(table.itemDelegate(), JobRowDelegate)
    assert table.columnCount() == 1
    rows = {table.item(r, 0).data(Qt.ItemDataRole.UserRole): r for r in range(table.rowCount())}
    item = table.item(rows[ended], 0)
    assert item.text() == "Insert to Acme UAT"
    assert item.data(CHIP_ROLE) == "warning"
    assert item.data(ICON_ROLE) == "triangle-alert"
    assert item.data(STATE_ROLE) == "Partial 3 of 5"
    assert "Acme UAT" in item.data(DETAIL_ROLE)
    assert "REST" in item.data(DETAIL_ROLE)
    search = find(page, QLineEdit, "jobsSearch")
    assert _visible_rows(table) == 2
    search.setText("bulk")
    assert _visible_rows(table) == 1
    assert table.isRowHidden(rows[ended])
    search.setText("no such job")
    assert _visible_rows(table) == 0
    search.clear()
    assert _visible_rows(table) == 2


def test_the_outcome_card_leads_with_the_result_and_next_actions(
    page: JobsPage, bench: Bench
) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    assert find(page, QLabel, "jobOutcome").text() == "Insert to Acme UAT completed with errors"
    assert find(page, QLabel, "jobOutcomeLine").text() == "3 committed · 2 failed · 0 not sent"
    assert find(page, QLabel, "jobState").property("chip") == "warning"
    review = find(page, QPushButton, "jobReviewErrors")
    assert review.text() == "Review 2 errors"
    assert review.isEnabled()
    tabs = find(page, QTabBar, "jobTabs")
    assert tabs.currentIndex() == 0
    review.click()
    assert tabs.currentIndex() == 1


def test_six_tabs_with_their_counts(page: JobsPage, bench: Bench) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    tabs = find(page, QTabBar, "jobTabs")
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Overview",
        "Errors (2)",
        "Where rows went",
        "Records (5)",
        "Timeline (5)",
        "Artifacts (2)",
    ]


def test_the_overview_has_the_bar_and_the_stages(page: JobsPage, bench: Bench) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    bar = find(page, DistributionBar, "jobDistribution")
    assert bar.isHidden()
    _pick(page, job_id)
    assert not bar.isHidden()
    assert [tone for tone, _ in bar.segments()] == ["success", "danger", "warning", "neutral"]
    assert bar.segments()[0][1] == pytest.approx(0.6)
    names = [find(page, QLabel, f"jobStage_{i}").text() for i in range(5)]
    assert names == ["Approved", "Sending", "Running", "Collecting results", "Partial"]
    assert find(page, QLabel, "jobStage_4").property("chip") == "warning"
    assert find(page, QLabel, "jobStage_0").property("chip") == "success"


def test_a_running_job_shows_the_stages_it_reached(page: JobsPage, bench: Bench) -> None:
    job_id = bench.running_bulk()
    _open(page, bench)
    _pick(page, job_id)
    assert find(page, QLabel, "jobOutcome").text() == "Insert to Acme UAT is running"
    assert find(page, QLabel, "jobStage_2").property("chip") == "info"
    assert find(page, QLabel, "jobStage_3").property("chip") is None
    assert find(page, QLabel, "jobStage_4").text() == "Outcome"
    assert not find(page, QPushButton, "jobReviewErrors").isEnabled()


def test_records_list_every_row_and_filter_by_outcome(page: JobsPage, bench: Bench) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    view = find(page, QTableView, "jobRecords")
    model = view.model()
    headers = [model.headerData(c, Qt.Orientation.Horizontal) for c in range(model.columnCount())]
    assert headers == ["Row", "Outcome", "Salesforce ID", "Error"]
    assert model.rowCount() == 5
    assert model.index(0, 2).data() == "003000000000001AAA"
    choice = find(page, QComboBox, "jobRecordsFilter")
    choice.setCurrentIndex(choice.findText("Failed"))
    assert model.rowCount() == 2
    assert {model.index(r, 1).data() for r in range(2)} == {"Failed", "Rolled back"}
    choice.setCurrentIndex(choice.findText("Committed"))
    assert model.rowCount() == 3


def test_the_timeline_is_painted_as_a_rail(page: JobsPage, bench: Bench) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    timeline = find(page, QListWidget, "jobTimeline")
    assert isinstance(timeline.itemDelegate(), TimelineDelegate)
    assert timeline.count() == 5
    assert timeline.item(0).text() == "Approved, not sent"
    assert timeline.item(4).data(CHIP_ROLE) == "warning"


def test_artifacts_list_the_result_files(page: JobsPage, bench: Bench) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    table = find(page, QTableWidget, "jobArtifacts")
    assert table.rowCount() == 2
    assert table.item(0, 0).text() == "Success results"
    assert table.item(1, 1).text() == "2"


def test_the_page_repaints_in_a_new_skin(page: JobsPage, bench: Bench) -> None:
    job_id = bench.mixed()
    _open(page, bench)
    _pick(page, job_id)
    dark = SKINS[SkinId.DARK]
    page.set_skin(dark)
    assert page.skin().id is SkinId.DARK
    delegate = find(page, QTableWidget, "jobsList").itemDelegate()
    assert isinstance(delegate, JobRowDelegate)
    assert delegate.skin().id is SkinId.DARK
    rail = find(page, QListWidget, "jobTimeline").itemDelegate()
    assert isinstance(rail, TimelineDelegate)
    assert rail.skin().id is SkinId.DARK
    assert find(page, DistributionBar, "jobDistribution").colors() == GridColors.for_skin(dark)


def test_the_window_gives_the_page_its_skin_and_the_context_steps_aside(
    qtbot: QtBot, bench: Bench, tmp_path: Path
) -> None:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        bench.registry, bench.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(bench.client.id)
    shell.open_workspace(bench.workspace.id)
    shell.set_theme(Theme.DARK)
    window = MainWindow(shell, jobs=bench.presenter())
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)
    context = window.findChild(QDockWidget, "contextPane")
    assert context is not None
    window.go("jobs")
    assert not context.isVisible()
    page = window.findChild(JobsPage)
    assert page is not None
    assert page.skin().id is SkinId.DARK
    window.close()


def test_the_records_model_passes_the_model_tester(
    qtmodeltester: ModelTester, bench: Bench
) -> None:
    presenter = bench.presenter()
    presenter.show_workspace(bench.workspace.id, bench.client.id)
    presenter.select(bench.mixed())
    assert presenter.detail is not None
    model = RecordsModel()
    model.set_lines(presenter.detail.records)
    qtmodeltester.check(model)
    model.set_filter(frozenset({"Failed", "Rolled back"}))
    assert model.rowCount() == 2
    assert model.total == 5
    qtmodeltester.check(model)
