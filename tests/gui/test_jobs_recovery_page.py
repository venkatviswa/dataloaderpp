"""INT-127 and INT-132 on the Load page (board 33 to 35 as redrawn Dec 22): reopening a
workspace shows the banner, a lost Bulk job reads as Failed with its rows not sent, a
job left at Salesforce offers Keep watching, and the press watches it on the page's worker
until it ends. With the setting on, the left jobs are watched one after another without a
press. A refused watch says why on the job. Every name and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QPushButton
from pytestqt.qtbot import QtBot

import tests.plan_setup as plan_setup
from dataloaderpp.core.journal import JobRunningError
from dataloaderpp.core.models import JobState
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.jobs_view import (
    KEEP_WATCHING_TIP,
    NOT_SENT_NOTE,
    NOT_SENT_STATE,
    WATCH_HELD,
    left_notice,
    not_sent_notice,
)
from tests.unit.test_reconcile_service import FIVE
from tests.unit.test_ui_jobs_recovery import Page


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Page]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Page(tmp_path)
    yield made
    made.close()


def _page(qtbot: QtBot, bench: Page) -> JobsPage:
    page = JobsPage(bench.presenter)
    qtbot.addWidget(page)
    page.resize(1200, 800)
    page.show()
    page.show_workspace(bench.workspace.id, bench.client.id)
    return page


def _pick(page: JobsPage, job_id: str) -> None:
    page.show_job(job_id)


def test_reopening_shows_the_banner_and_a_lost_job_with_its_rows_not_sent(
    qtbot: QtBot, bench: Page
) -> None:
    lost = bench.lost_bulk()
    page = _page(qtbot, bench)
    notice = page.findChild(QLabel, "jobsNotice")
    assert notice is not None
    assert notice.isVisible()
    assert notice.text() == not_sent_notice(1)
    _pick(page, lost)
    state = page.findChild(QLabel, "jobState")
    assert state is not None
    assert state.text() == f"✕ {NOT_SENT_STATE}"
    why = page.findChild(QLabel, "jobRecoveryNote")
    assert why is not None
    assert why.isVisible()
    assert why.text() == NOT_SENT_NOTE
    watch = page.findChild(QPushButton, "jobKeepWatching")
    assert watch is not None
    assert not watch.isVisible()


def test_keep_watching_watches_the_job_on_the_worker_until_it_ends(
    qtbot: QtBot, bench: Page
) -> None:
    left = bench.left_bulk()
    page = _page(qtbot, bench)
    notice = page.findChild(QLabel, "jobsNotice")
    assert notice is not None
    assert notice.text() == left_notice(1)
    _pick(page, left)
    watch = page.findChild(QPushButton, "jobKeepWatching")
    assert watch is not None
    assert watch.isVisible()
    assert watch.isEnabled()
    assert watch.toolTip() == KEEP_WATCHING_TIP
    watch.click()
    qtbot.waitUntil(lambda: bench.record(left).last.state is JobState.SUCCEEDED, timeout=3000)
    qtbot.waitUntil(lambda: bench.presenter.watching is None, timeout=3000)
    qtbot.waitUntil(lambda: not notice.isVisible(), timeout=3000)
    assert bench.recovery.watched == [left]
    assert not watch.isVisible()


def test_a_refused_watch_says_why_on_the_job(qtbot: QtBot, bench: Page) -> None:
    left = bench.left_bulk()
    bench.recovery.watch_error = JobRunningError()
    page = _page(qtbot, bench)
    _pick(page, left)
    messages: list[str] = []
    page.message.connect(messages.append)
    watch = page.findChild(QPushButton, "jobKeepWatching")
    assert watch is not None
    watch.click()
    qtbot.waitUntil(lambda: bench.presenter.watching is None, timeout=3000)
    note = page.findChild(QLabel, "jobWatchNote")
    assert note is not None
    qtbot.waitUntil(lambda: note.text() == WATCH_HELD, timeout=3000)
    assert messages == [WATCH_HELD]
    assert bench.record(left).last.state is JobState.RUNNING
    assert not watch.isVisible()


def test_with_the_setting_on_each_left_job_is_watched_without_a_press(
    qtbot: QtBot, bench: Page
) -> None:
    first = bench.left_bulk()
    second = bench.left_bulk()
    bench.auto = True
    page = _page(qtbot, bench)
    qtbot.waitUntil(lambda: len(bench.recovery.watched) == 2, timeout=5000)
    qtbot.waitUntil(lambda: bench.presenter.watching is None, timeout=3000)
    assert sorted(bench.recovery.watched) == sorted((first, second))
    assert bench.record(first).last.state is JobState.SUCCEEDED
    assert bench.record(second).last.state is JobState.SUCCEEDED
    page.shutdown()


def test_with_the_setting_off_nothing_is_watched_without_a_press(qtbot: QtBot, bench: Page) -> None:
    left = bench.left_bulk()
    _page(qtbot, bench)
    # A watch starts from show_workspace itself, so none started if none is running now.
    assert bench.presenter.watching is None
    assert bench.recovery.watched == []
    assert bench.record(left).last.state is JobState.RUNNING
