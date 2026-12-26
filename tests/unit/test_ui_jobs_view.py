"""INT-042: the Jobs page presenter (Qt-free) lists a workspace's jobs, shows one job's own
plan target, counts that add up, error groups with what each code usually means, makes a
retry table without starting a job, asks Salesforce to cancel only through the journal, and
turns a job left Submitting into Unknown once when the workspace opens (§11.3, GUI-04,
ENV-08)."""

from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import JobApi, JobReason
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import ReconcileUploadChangedError
from dataloaderpp.core.registry import AccessPolicy, ExpectedType
from dataloaderpp.ui.jobs_view import (
    BULK_ERRORS,
    CLOSING_NOTE,
    JobsPresenter,
    code_meaning,
)
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import BULK_TARGET, BULK_UPLOAD, FIVE, Setup


class Page(Setup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.presenter = JobsPresenter(self.jobs, self.plans, self.reconciler, self.registry)

    def open(self) -> JobsPresenter:
        self.presenter.show_workspace(self.workspace.id, self.client.id)
        return self.presenter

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

    def record(self, job_id: str):  # type: ignore[no-untyped-def]
        return self.jobs.get(self.workspace.id, job_id, active_client=self.client.id)


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Page]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Page(tmp_path)
    yield made
    made.close()


def test_no_workspace_shows_nothing(page: Page) -> None:
    presenter = page.presenter
    assert presenter.rows == ()
    assert presenter.detail is None
    assert presenter.empty_text
    assert "doesn't stop jobs" in CLOSING_NOTE


def test_jobs_are_listed_newest_first_with_state_in_words_and_a_symbol(page: Page) -> None:
    first = page.mixed()
    second = page.running_bulk()
    rows = page.open().rows
    assert [row.job_id for row in rows] == [second, first]
    assert rows[0].title == "Insert to Acme UAT"
    assert rows[0].state_text.startswith("↻ ")
    assert "Running" in rows[0].state_text
    assert rows[1].state_text.startswith("⚠ ")
    assert "Partial 3 of 5" in rows[1].state_text
    assert rows[0].live
    assert not rows[1].live


def test_detail_shows_the_jobs_own_plan_target_and_approval(page: Page) -> None:
    job_id = page.mixed()
    presenter = page.open()
    detail = presenter.select(job_id)
    assert detail is not None
    assert detail.target == "Acme \u203a Acme Corp \u203a Acme UAT"
    assert not detail.production
    assert detail.org_id == "00D5g00000ABCDE"
    assert len(detail.plan_hash) == 12
    assert page.plan.plan_hash.startswith(detail.plan_hash)
    assert "venkat" in detail.approved
    assert "typed" in detail.approved
    assert detail.api_text == "REST Collections · not all-or-nothing"


def test_a_production_target_is_marked_in_words(page: Page) -> None:
    prod = page.environment(ExpectedType.PRODUCTION, "Acme Prod", AccessPolicy.READ_WRITE)
    plan = page.create(page.request(prod))
    page.approve(plan, production_acknowledged=True)  # INT-148
    record = page.jobs.start(
        page.workspace.id,
        plan.id,
        page.request(prod),
        JobApi.BULK_INGEST,
        active_client=page.client.id,
    )
    detail = page.open().select(record.header.id)
    assert detail is not None
    assert detail.production
    assert "Production" in detail.target_badge


def test_counts_add_up_to_the_planned_rows(page: Page) -> None:
    job_id = page.mixed()
    detail = page.open().select(job_id)
    assert detail is not None
    counts = detail.counts
    assert (counts.planned, counts.committed, counts.failed) == (5, 3, 2)
    assert (counts.not_sent, counts.unknown) == (0, 0)
    assert detail.accounting == "3 + 2 + 0 = 5. Every row is accounted for."


def test_error_groups_carry_rows_and_what_the_code_usually_means(page: Page) -> None:
    job_id = page.mixed()
    detail = page.open().select(job_id)
    assert detail is not None
    codes = {group.code: group for group in detail.groups}
    assert codes["REQUIRED_FIELD_MISSING"].rows == (3,)
    assert codes["REQUIRED_FIELD_MISSING"].field == "LastName"
    assert "required" in codes["REQUIRED_FIELD_MISSING"].meaning.lower()
    assert codes["ALL_OR_NONE_OPERATION_ROLLED_BACK"].rows == (4,)
    assert detail.values_hidden


def test_unlisted_codes_point_at_the_failure_file() -> None:
    assert "failure file" in code_meaning("SOMETHING_NEW")
    assert "safe to retry" in code_meaning("UNABLE_TO_LOCK_ROW")


def test_with_no_way_to_rebuild_its_upload_a_bulk_job_says_so(page: Page) -> None:
    job_id = page.bulk_job()
    detail = page.open().select(job_id)
    assert detail is not None
    assert detail.groups == ()
    assert detail.errors_note == BULK_ERRORS
    assert not detail.can_retry
    assert detail.api_text == "Bulk API 2.0 · not all-or-nothing"


# INT-071: Bulk errors and retry


class Uploads:
    """Stands in for the port that rebuilds a Bulk job's target and upload."""

    def __init__(self, error: DataLoaderError | None = None) -> None:
        self.error = error
        self.calls: list[str] = []

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[IngestTarget, IngestUpload]:
        self.calls.append(job_id)
        if self.error is not None:
            raise self.error
        return BULK_TARGET, BULK_UPLOAD


def _with(page: Page, uploads: Uploads) -> JobsPresenter:
    presenter = JobsPresenter(page.jobs, page.plans, page.reconciler, page.registry, uploads)
    presenter.show_workspace(page.workspace.id, page.client.id)
    return presenter


def test_an_ended_bulk_job_shows_its_error_groups_records_and_counts(page: Page) -> None:
    job_id = page.bulk_job()
    uploads = Uploads()
    detail = _with(page, uploads).select(job_id)
    assert detail is not None
    assert uploads.calls == [job_id]
    assert [(group.code, group.rows) for group in detail.groups] == [
        ("REQUIRED_FIELD_MISSING", (4,))
    ]
    assert detail.groups[0].field == "Phone"
    counts = detail.counts
    assert (counts.planned, counts.committed, counts.failed, counts.not_sent) == (5, 3, 1, 1)
    assert counts.unknown == 0
    assert len(detail.records) == 5
    assert detail.records_note == ""
    assert detail.errors_note != BULK_ERRORS
    assert detail.can_retry


def test_a_bulk_retry_makes_a_table_of_the_failed_and_unsent_rows(page: Page) -> None:
    job_id = page.bulk_job()
    uploads = Uploads()
    presenter = _with(page, uploads)
    presenter.select(job_id)
    before = len(page.jobs.list(page.workspace.id, active_client=page.client.id))
    message = presenter.create_retry()
    assert "2 rows" in message
    assert "nothing was sent" in message
    assert presenter.retry_table is not None
    assert presenter.retry_table.selection.rows == (3, 4)
    assert len(page.jobs.list(page.workspace.id, active_client=page.client.id)) == before
    assert uploads.calls == [job_id]


def test_a_refused_rebuild_shows_its_reason_and_offers_no_retry(page: Page) -> None:
    job_id = page.bulk_job()
    error = ReconcileUploadChangedError()
    detail = _with(page, Uploads(error)).select(job_id)
    assert detail is not None
    assert detail.groups == ()
    assert detail.errors_note == str(error)
    assert not detail.can_retry


def test_a_running_bulk_job_is_not_rebuilt(page: Page) -> None:
    job_id = page.running_bulk()
    uploads = Uploads()
    detail = _with(page, uploads).select(job_id)
    assert detail is not None
    assert uploads.calls == []
    assert detail.groups == ()
    assert not detail.can_retry


def test_retry_makes_a_table_and_never_a_job(page: Page) -> None:
    job_id = page.mixed()
    presenter = page.open()
    presenter.select(job_id)
    assert presenter.detail is not None
    assert presenter.detail.can_retry
    before = len(page.jobs.list(page.workspace.id, active_client=page.client.id))
    message = presenter.create_retry()
    after = len(page.jobs.list(page.workspace.id, active_client=page.client.id))
    assert after == before
    assert "2 rows" in message
    assert "new plan" in message
    assert presenter.retry_table is not None
    assert presenter.retry_table.table.row_count == 2


def test_cancel_is_offered_only_for_a_running_bulk_job(page: Page) -> None:
    done = page.mixed()
    running = page.running_bulk()
    presenter = page.open()
    detail = presenter.select(done)
    assert detail is not None
    assert not detail.can_cancel
    detail = presenter.select(running)
    assert detail is not None
    assert detail.can_cancel
    message = presenter.cancel()
    assert "aborts" in message
    assert page.record(running).last.state is JobState.CANCEL_REQUESTED
    assert presenter.detail is not None
    assert not presenter.detail.can_cancel
    assert presenter.detail.state_text.startswith("■ ")


def test_reopening_turns_a_submitting_job_into_unknown_once(page: Page) -> None:
    job_id = page.start(JobApi.REST_COLLECTIONS)
    page.jobs.begin_submit(page.workspace.id, job_id, active_client=page.client.id)
    presenter = page.open()
    record = page.record(job_id)
    assert record.last.state is JobState.UNKNOWN
    assert record.last.reason is JobReason.INTERRUPTED
    submits = [e for e in record.events if e.reason is JobReason.SUBMIT_STARTED]
    assert len(submits) == 1
    detail = presenter.select(job_id)
    assert detail is not None
    assert "closed" in detail.state_text
    presenter.show_workspace(page.workspace.id, page.client.id)
    presenter.refresh()
    assert len(page.record(job_id).events) == len(record.events)


def test_reveal_needs_a_confirm_once_per_job(page: Page) -> None:
    job_id = page.mixed()
    presenter = page.open()
    presenter.select(job_id)
    assert presenter.needs_reveal_confirm()
    shown = presenter.reveal(0, confirmed=True)
    assert shown.rows
    assert not presenter.needs_reveal_confirm()
    other = JobsPresenter(page.jobs, page.plans, page.reconciler, page.registry)
    other.show_workspace(page.workspace.id, page.client.id)
    other.select(job_id)
    with pytest.raises(PermissionError):
        other.reveal(0)


def test_selecting_another_job_keeps_each_jobs_own_target(page: Page) -> None:
    uat = page.mixed()
    dev = page.environment(ExpectedType.DEVELOPER, "Acme Dev")
    plan = page.create(page.request(dev))
    page.approve(plan)
    record = page.jobs.start(
        page.workspace.id,
        plan.id,
        page.request(dev),
        JobApi.BULK_INGEST,
        active_client=page.client.id,
    )
    presenter = page.open()
    first = presenter.select(uat)
    second = presenter.select(record.header.id)
    assert first is not None
    assert second is not None
    assert first.target.endswith("Acme UAT")
    assert second.target.endswith("Acme Dev")
