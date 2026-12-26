"""INT-133: the Load page's "Where rows went" tab (boards 37 and 38)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QTabBar, QTableWidget, QWidget
from pytestqt.qtbot import QtBot

import tests.plan_setup as plan_setup
from dataloaderpp.application.drop_off import DropOffService
from dataloaderpp.core.journal import JobApi
from dataloaderpp.ui.drop_off_chart import WaterfallChart
from dataloaderpp.ui.drop_off_panel import PRIVACY, DropBar, DropOffPanel
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.jobs_view import TRACE_OFF, JobsPresenter
from tests.unit.test_collections_run import committed, failed
from tests.unit.test_reconcile_service import FIVE, Setup

TAB = 2


class Bench(Setup):
    def presenter(self, *, traced: bool = True) -> JobsPresenter:
        drop_off = DropOffService(
            self.workspaces,
            self.files,
            jobs=self.jobs,
            plans=self.plans,
            reconciler=self.reconciler,
        )
        return JobsPresenter(
            self.jobs,
            self.plans,
            self.reconciler,
            self.registry,
            drop_off=drop_off if traced else None,
        )

    def mixed(self) -> str:
        return self.collections_job(
            (committed(1), committed(2)), (failed(3), committed(4)), (committed(5),)
        )


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bench]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Bench(tmp_path)
    yield made
    made.close()


def _page(qtbot: QtBot, presenter: JobsPresenter) -> JobsPage:
    made = JobsPage(presenter)
    qtbot.addWidget(made)
    made.resize(1440, 860)
    made.show()
    qtbot.waitExposed(made)
    return made


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _pick(page: JobsPage, bench: Bench, job_id: str) -> None:
    page.show_workspace(bench.workspace.id, bench.client.id)
    table = find(page, QTableWidget, "jobsList")
    for row in range(table.rowCount()):
        item = table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == job_id:
            table.setCurrentCell(row, 0)
            return
    raise AssertionError(job_id)


def test_the_tab_shows_where_every_row_went(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.mixed()
    page = _page(qtbot, bench.presenter())
    _pick(page, bench, job_id)
    tabs = find(page, QTabBar, "jobTabs")
    assert tabs.tabText(TAB) == "Where rows went"
    tabs.setCurrentIndex(TAB)
    panel = find(page, DropOffPanel, "jobDropOff")
    assert panel.isVisible()
    assert find(panel, QLabel, "dropOffHeadline").text() == "5 rows at the start, 4 committed"
    chip = find(panel, QLabel, "dropOffChip")
    assert chip.text() == "Every row accounted for"
    assert chip.property("chip") == "success"
    assert find(panel, QLabel, "dropOffPrivacy").text() == PRIVACY
    chart = find(panel, WaterfallChart, "dropOffWaterfall")
    assert chart.isVisible()
    assert [(c.label, c.total) for c in chart.columns()][::4] == [("Read", 5)]
    assert chart.columns()[-1].total == 4
    assert "Load lost 1" in chart.accessibleDescription()
    assert find(panel, QLabel, "dropOffGroup_0").text() == "Load \u00b7 1 row"
    assert find(panel, QLabel, "dropOffText_0_0").text().startswith("Failed at Salesforce: ")
    bar = find(panel, DropBar, "dropOffBar_0_0")
    assert bar.share() == 1.0
    assert bar.danger()
    assert "1 rows: Failed at Salesforce" in bar.accessibleName()
    assert find(panel, QPushButton, "dropOffAction_0_0").text() == "Review in Advisor"


def test_review_in_advisor_from_a_group_goes_where_the_button_does(
    qtbot: QtBot, bench: Bench
) -> None:
    job_id = bench.mixed()
    page = _page(qtbot, bench.presenter())
    _pick(page, bench, job_id)
    find(page, QTabBar, "jobTabs").setCurrentIndex(TAB)
    detail = page.presenter.detail
    assert detail is not None
    press = find(page, QPushButton, "dropOffAction_0_0")
    if detail.review_off:
        # Off for the same reason as the header's Review in Advisor; the page says why.
        with qtbot.waitSignal(page.message) as said:
            press.click()
        assert said.args == [detail.review_off]
    else:
        with qtbot.waitSignal(page.reviewRequested) as asked:
            press.click()
        assert asked.args == [job_id]


def test_a_running_job_has_no_load_stage_yet(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.start(JobApi.REST_COLLECTIONS)
    page = _page(qtbot, bench.presenter())
    _pick(page, bench, job_id)
    panel = find(page, DropOffPanel, "jobDropOff")
    assert find(panel, QLabel, "dropOffHeadline").text() == "5 rows at the start, 5 so far"
    assert find(panel, QLabel, "dropOffNote_0").text().startswith("Note: The load hasn't ended")
    chart = find(panel, WaterfallChart, "dropOffWaterfall")
    assert chart.columns()[-1].label == "So far"


def test_without_the_service_the_tab_says_so(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.mixed()
    page = _page(qtbot, bench.presenter(traced=False))
    _pick(page, bench, job_id)
    panel = find(page, DropOffPanel, "jobDropOff")
    empty = find(panel, QLabel, "dropOffEmpty")
    assert empty.text() == TRACE_OFF
    assert not empty.isHidden()
    assert find(panel, QLabel, "dropOffHeadline").isHidden()


def test_blocked_rows_open_validate(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.mixed()
    page = _page(qtbot, bench.presenter())
    _pick(page, bench, job_id)
    panel = find(page, DropOffPanel, "jobDropOff")
    with qtbot.waitSignal(page.stepRequested) as asked:
        panel.actionRequested.emit("validate")
    assert asked.args == ["validate"]
