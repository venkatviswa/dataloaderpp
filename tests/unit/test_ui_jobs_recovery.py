"""INT-127 and INT-132 on the Load page's presenter (Qt-free). When a workspace opens, a
lost Bulk job that never uploaded is marked with its rows not sent and says why; a Bulk
job left running at Salesforce reads as not watched, with Keep watching; the banner over
the list counts both. Watching runs through a port the page's worker calls, and what it
says (another run watches it, the sign-in ran out) shows on the job. A fake recovery port
moves the journal as the real one would; every name and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.core.collections import unprocessed_csv
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import JobApi, JobRecord, JobRunningError, ResultKind
from dataloaderpp.core.models import JobState
from dataloaderpp.ui.jobs_view import (
    KEEP_WATCHING_TIP,
    NOT_SENT_NOTE,
    NOT_SENT_STATE,
    NOT_WATCHED_NOTE,
    NOT_WATCHED_STATE,
    WATCH_HELD,
    WATCHING,
    JobsPresenter,
    left_notice,
    not_sent_notice,
)
from tests.unit.test_reconcile_service import FIVE, Setup
from tests.unit.test_ui_jobs_view import Uploads

REMOTE = "7505g00000ABCDEAAA"


class SignInRanOut(DataLoaderError):
    code = "sign_in_ran_out"


class FakeRecovery:
    """Marks and watches by moving the journal, as ``BulkRecovery`` would."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.lost: list[str] = []
        self.marked: list[str] = []
        self.watched: list[str] = []
        self.watch_error: BaseException | None = None

    def unsent(self, workspace_id: str, *, active_client: str | None) -> tuple[str, ...]:
        return tuple(self.lost)

    def mark_not_sent(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        jobs, scope = self.page.jobs, {"active_client": active_client}
        record = jobs.collecting(workspace_id, job_id, **scope)
        rows = record.header.expected
        jobs.store_result(
            workspace_id,
            job_id,
            ResultKind.UNPROCESSED,
            unprocessed_csv(tuple(range(1, rows + 1))),
            rows=rows,
            **scope,
        )
        self.marked.append(job_id)
        return jobs.finish(workspace_id, job_id, succeeded=0, failed=0, unprocessed=rows, **scope)

    def keep_watching(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        self.watched.append(job_id)
        if self.watch_error is not None:
            raise self.watch_error
        jobs, scope = self.page.jobs, {"active_client": active_client}
        record = jobs.collecting(workspace_id, job_id, **scope)
        rows = record.header.expected
        return jobs.finish(workspace_id, job_id, succeeded=rows, failed=0, unprocessed=0, **scope)


class Page(Setup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.recovery = FakeRecovery(self)
        self.auto = False
        self.presenter = JobsPresenter(
            self.jobs,
            self.plans,
            self.reconciler,
            self.registry,
            recovery=self.recovery,
            auto_watch=lambda: self.auto,
        )

    def open(self) -> JobsPresenter:
        self.presenter.show_workspace(self.workspace.id, self.client.id)
        return self.presenter

    def lost_bulk(self) -> str:
        """A Bulk job the app closed on before Salesforce's job ID was saved."""
        job_id = self.start(JobApi.BULK_INGEST)
        self.jobs.begin_submit(self.workspace.id, job_id, active_client=self.client.id)
        self.recovery.lost.append(job_id)
        return job_id

    def left_bulk(self) -> str:
        """A Bulk job the app closed on while it ran at Salesforce."""
        job_id = self.start(JobApi.BULK_INGEST)
        self.jobs.begin_submit(self.workspace.id, job_id, active_client=self.client.id)
        self.jobs.submitted(self.workspace.id, job_id, REMOTE, active_client=self.client.id)
        return job_id

    def record(self, job_id: str) -> JobRecord:
        return self.jobs.get(self.workspace.id, job_id, active_client=self.client.id)


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Page]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Page(tmp_path)
    yield made
    made.close()


def _row(presenter: JobsPresenter, job_id: str) -> str:
    return next(row.state_text for row in presenter.rows if row.job_id == job_id)


# INT-127: a lost Bulk job that never uploaded


def test_reopening_marks_a_lost_bulk_job_as_not_sent_and_says_why(page: Page) -> None:
    job_id = page.lost_bulk()
    presenter = page.open()
    assert page.recovery.marked == [job_id]
    record = page.record(job_id)
    assert record.last.state is JobState.FAILED
    assert record.job.unprocessed == 5
    assert _row(presenter, job_id) == f"✕ {NOT_SENT_STATE}"
    assert presenter.notice == not_sent_notice(1)
    assert "none reached Salesforce" in presenter.notice
    detail = presenter.select(job_id)
    assert detail is not None
    assert detail.recovery_note == NOT_SENT_NOTE
    assert not detail.can_watch
    assert detail.counts.not_sent == 5


def test_a_job_is_marked_once_per_window(page: Page) -> None:
    job_id = page.lost_bulk()
    presenter = page.open()
    presenter.show_workspace(page.workspace.id, page.client.id)
    presenter.refresh()
    assert page.recovery.marked == [job_id]


def test_a_marking_that_is_refused_leaves_the_job_unknown_and_says_why(page: Page) -> None:
    job_id = page.lost_bulk()

    def refuse(*_args: object, **_kwargs: object) -> JobRecord:
        raise SignInRanOut("This job's environment has no saved sign-in.")

    page.recovery.mark_not_sent = refuse  # type: ignore[method-assign]
    presenter = page.open()
    assert page.record(job_id).last.state is JobState.UNKNOWN
    assert presenter.problem == "This job's environment has no saved sign-in."
    assert presenter.notice == ""
    assert "closed" in _row(presenter, job_id)


def test_a_collections_job_left_unknown_is_never_marked(page: Page) -> None:
    job_id = page.start(JobApi.REST_COLLECTIONS)
    page.jobs.begin_submit(page.workspace.id, job_id, active_client=page.client.id)
    presenter = page.open()
    assert page.recovery.marked == []
    assert page.record(job_id).last.state is JobState.UNKNOWN
    detail = presenter.select(job_id)
    assert detail is not None
    assert detail.recovery_note == ""
    assert not detail.can_watch


# INT-132: a Bulk job left running at Salesforce


def test_a_job_left_at_salesforce_reads_as_not_watched_with_keep_watching(page: Page) -> None:
    job_id = page.left_bulk()
    presenter = page.open()
    assert page.recovery.watched == []
    assert _row(presenter, job_id) == f"↻ {NOT_WATCHED_STATE}"
    assert presenter.notice == left_notice(1)
    assert "Nothing was sent again" in presenter.notice
    detail = presenter.select(job_id)
    assert detail is not None
    assert detail.can_watch
    assert detail.recovery_note == NOT_WATCHED_NOTE
    assert detail.watch_note == KEEP_WATCHING_TIP
    assert presenter.auto_watch_ids == ()


def test_keep_watching_runs_the_port_and_ends_the_job(page: Page) -> None:
    job_id = page.left_bulk()
    presenter = page.open()
    presenter.select(job_id)
    call = presenter.start_watching(job_id)
    assert call is not None
    assert presenter.start_watching(job_id) is None
    presenter.refresh()
    assert presenter.detail is not None
    assert presenter.detail.watch_note == WATCHING
    assert not presenter.detail.can_watch
    assert "not watched" not in _row(presenter, job_id)
    call()
    presenter.watch_ended(job_id)
    assert page.recovery.watched == [job_id]
    assert page.record(job_id).last.state is JobState.SUCCEEDED
    assert presenter.notice == ""
    assert presenter.detail is not None
    assert presenter.detail.watch_note == ""
    assert presenter.detail.recovery_note == ""


def test_a_job_another_run_watches_turns_keep_watching_off(page: Page) -> None:
    job_id = page.left_bulk()
    presenter = page.open()
    presenter.select(job_id)
    call = presenter.start_watching(job_id)
    assert call is not None
    page.recovery.watch_error = JobRunningError()
    with pytest.raises(JobRunningError) as raised:
        call()
    presenter.watch_ended(job_id, raised.value)
    assert presenter.detail is not None
    assert not presenter.detail.can_watch
    assert presenter.detail.watch_note == WATCH_HELD
    assert page.record(job_id).last.state is JobState.RUNNING


def test_a_sign_in_that_ran_out_keeps_the_job_listed_with_the_reason(page: Page) -> None:
    job_id = page.left_bulk()
    presenter = page.open()
    presenter.select(job_id)
    call = presenter.start_watching(job_id)
    assert call is not None
    page.recovery.watch_error = SignInRanOut("Your sign-in to UAT has run out.")
    with pytest.raises(SignInRanOut) as raised:
        call()
    presenter.watch_ended(job_id, raised.value)
    assert presenter.detail is not None
    assert presenter.detail.can_watch
    assert presenter.detail.watch_note == "Your sign-in to UAT has run out."
    assert presenter.notice == left_notice(1)


def test_with_the_setting_on_the_left_jobs_are_offered_for_watching(page: Page) -> None:
    first = page.left_bulk()
    second = page.left_bulk()
    page.auto = True
    presenter = page.open()
    assert presenter.auto_watch_ids == tuple(sorted((first, second)))
    assert presenter.notice == left_notice(2)
    page.auto = False
    assert presenter.auto_watch_ids == ()


def test_without_a_recovery_port_nothing_is_marked_or_offered(page: Page) -> None:
    job_id = page.left_bulk()
    plain = JobsPresenter(page.jobs, page.plans, page.reconciler, page.registry)
    plain.show_workspace(page.workspace.id, page.client.id)
    assert plain.notice == ""
    assert "not watched" not in _row(plain, job_id)
    detail = plain.select(job_id)
    assert detail is not None
    assert not detail.can_watch
    assert plain.start_watching(job_id) is None


def test_both_banners_show_together(page: Page) -> None:
    page.lost_bulk()
    page.left_bulk()
    presenter = page.open()
    assert presenter.notice == f"{not_sent_notice(1)}\n{left_notice(1)}"


def test_a_marked_job_reconciles_to_every_row_not_sent_and_offers_retry(page: Page) -> None:
    lost = page.lost_bulk()
    presenter = JobsPresenter(
        page.jobs,
        page.plans,
        page.reconciler,
        page.registry,
        Uploads(),
        recovery=page.recovery,
    )
    presenter.show_workspace(page.workspace.id, page.client.id)
    detail = presenter.select(lost)
    assert detail is not None
    assert (detail.counts.committed, detail.counts.failed, detail.counts.not_sent) == (0, 0, 5)
    assert detail.can_retry
    assert detail.recovery_note == NOT_SENT_NOTE
