"""INT-127: a Bulk job lost before its upload has its rows marked as not sent on reopen,
with no request to Salesforce. The run saves Salesforce's job ID in the journal before
the upload starts, so a Bulk job with no saved ID never sent a row; anything else is
refused and left as it was. A crash is stood in for by an exception no handler catches,
then the journal is opened again by new services, as a restarted app would. Fake sinks
stand in for Salesforce; every name and value here is made up."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from dataloaderpp.application.jobs import BulkRecovery, JobService, SendService
from dataloaderpp.core.bulk_ingest import (
    IngestJob,
    IngestNoAnswerError,
    IngestRefusedError,
    IngestTarget,
)
from dataloaderpp.core.collections import BatchOutcome, CollectionsRequest, CollectionsTarget
from dataloaderpp.core.journal import (
    JobApi,
    JobReason,
    JobRecord,
    JobRunningError,
    ResultKind,
    RowsMayHaveGoneError,
    never_uploaded,
)
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import RowOutcome
from dataloaderpp.infrastructure.workspace import FileRunLocks
from tests.unit._workbench import ACCOUNT
from tests.unit.test_bulk_split_run import Split, SplitBulk
from tests.unit.test_send_service import REMOTE, FakeBulk, Sinks, sinks


class Crash(BaseException):
    """The app stopping: nothing in the run catches it."""


class CrashingBulk(FakeBulk):
    """Stops the app at one step of a Bulk run."""

    def __init__(self, at: str) -> None:
        super().__init__()
        self.at = at

    def create(self, target: IngestTarget) -> IngestJob:
        if self.at == "before_create":
            raise Crash
        made = super().create(target)
        if self.at == "after_create":
            raise Crash
        return made

    def upload(self, job_id: str, data: bytes) -> None:
        if self.at == "before_upload":
            raise Crash
        if self.at == "mid_upload":
            self.calls.append("upload")
            self.uploaded.append(data[: len(data) // 2])
            raise Crash
        super().upload(job_id, data)

    def status(self, job_id: str) -> IngestJob:
        if self.at == "after_close":
            raise Crash
        return super().status(job_id)


class CrashingCollections:
    def send(self, target: CollectionsTarget, request: CollectionsRequest) -> BatchOutcome:
        raise Crash


class Reopened:
    """New services over the same workspace, as after a restart."""

    def __init__(self, setup: Split) -> None:
        self.setup = setup
        self.jobs = JobService(setup.workspaces, setup.plans, setup.files, locks=FileRunLocks())
        self.sender = SendService(self.jobs, setup.plans, setup.workspaces, setup.mappings)
        self.recovery = BulkRecovery(self.jobs, self.sender)

    def recover(self) -> None:
        self.jobs.recover(self.setup.ws, active_client=self.setup.cid)

    def record(self, job_id: str) -> JobRecord:
        return self.jobs.get(self.setup.ws, job_id, active_client=self.setup.cid)

    def mark(self, job_id: str) -> JobRecord:
        return self.recovery.mark_not_sent(
            self.setup.ws, job_id, self.setup.describe_of, active_client=self.setup.cid
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def crashed(setup: Split, at: str) -> tuple[JobRecord, CrashingBulk]:
    """A Bulk job sent until the app stops at ``at``."""
    job = setup.started(preferred=Adapter.BULK2)
    bulk = CrashingBulk(at)
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    return job, bulk


# Durability: the job ID is in the journal before the upload starts


def test_the_journal_commits_with_full_sync(setup: Split) -> None:
    """SQLite's default rollback journal with full sync: a COMMIT returns once the write
    is on disk, so the saved job ID outlives a crash that comes after it."""
    job, _ = crashed(setup, "before_upload")
    folder = setup.workspaces.get(setup.ws, active_client=setup.cid).folder
    with closing(sqlite3.connect(Path(folder) / "state.sqlite")) as db:
        assert db.execute("PRAGMA synchronous").fetchone()[0] == 2
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert Reopened(setup).record(job.header.id).job.remote_job_id == REMOTE


def test_a_job_id_the_journal_could_not_save_means_no_upload(setup: Split) -> None:
    job = setup.started(preferred=Adapter.BULK2)
    bulk = FakeBulk()

    def refuse(*_args: object, **_kwargs: object) -> JobRecord:
        raise sqlite3.OperationalError("disk I/O error")

    setup.jobs.submitted = refuse  # type: ignore[method-assign]
    with pytest.raises(sqlite3.OperationalError):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert bulk.calls == ["create"]
    again = Reopened(setup)
    again.recover()
    assert never_uploaded(again.record(job.header.id))
    assert again.mark(job.header.id).last.state is JobState.FAILED


# A crash at each step of one Bulk job


@pytest.mark.parametrize("at", ["before_create", "after_create"])
def test_a_crash_before_the_job_id_is_saved_marks_every_row_not_sent(setup: Split, at: str) -> None:
    job, bulk = crashed(setup, at)
    calls = list(bulk.calls)
    again = Reopened(setup)
    again.recover()
    lost = again.record(job.header.id)
    assert lost.last.state is JobState.UNKNOWN
    assert lost.last.reason is JobReason.INTERRUPTED
    assert never_uploaded(lost)
    done = again.mark(job.header.id)
    assert done.last.state is JobState.FAILED
    assert (done.job.succeeded, done.job.failed, done.job.unprocessed) == (0, 0, 2)
    assert [result.kind for result in done.results] == [ResultKind.UNPROCESSED]
    assert bulk.calls == calls
    assert bulk.uploaded == []
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    rec = setup.reconciler.reconcile(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.UNPROCESSED] * 2
    retry = setup.reconciler.create_retry(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert len(retry.selection.rows) == 2


@pytest.mark.parametrize("at", ["before_upload", "mid_upload", "after_close"])
def test_a_crash_after_the_job_id_is_saved_is_never_marked_not_sent(setup: Split, at: str) -> None:
    job, _ = crashed(setup, at)
    again = Reopened(setup)
    again.recover()
    found = again.record(job.header.id)
    assert found.last.state is JobState.RUNNING
    assert found.job.remote_job_id == REMOTE
    assert not never_uploaded(found)
    with pytest.raises(RowsMayHaveGoneError):
        again.mark(job.header.id)
    assert again.record(job.header.id).events == found.events


class LostCreate(FakeBulk):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error

    def create(self, target: IngestTarget) -> IngestJob:
        self.calls.append("create")
        raise self.error


@pytest.mark.parametrize(
    ("error", "why"),
    [
        (IngestNoAnswerError(), JobReason.RESPONSE_LOST),
        (IngestRefusedError(400, "INVALIDJOB"), JobReason.SUBMIT_REFUSED),
    ],
)
def test_a_crash_after_an_unanswered_or_refused_create_marks_rows_not_sent(
    setup: Split, error: Exception, why: JobReason
) -> None:
    job = setup.started(preferred=Adapter.BULK2)

    def stop(*_args: object, **_kwargs: object) -> JobRecord:
        raise Crash

    setup.jobs.collecting = stop  # type: ignore[method-assign]
    bulk = LostCreate(error)
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    again = Reopened(setup)
    again.recover()
    assert again.record(job.header.id).last.reason is why
    assert again.recovery.unsent(setup.ws, active_client=setup.cid) == (job.header.id,)
    assert again.mark(job.header.id).job.unprocessed == 2
    assert bulk.calls == ["create"]


def test_a_crash_while_marking_finishes_the_second_time_without_a_second_file(
    setup: Split,
) -> None:
    job, _ = crashed(setup, "before_create")
    again = Reopened(setup)
    again.recover()
    again.jobs.collecting(setup.ws, job.header.id, active_client=setup.cid)
    assert never_uploaded(again.record(job.header.id))
    done = Reopened(setup).mark(job.header.id)
    assert done.last.state is JobState.FAILED
    assert [result.kind for result in done.results] == [ResultKind.UNPROCESSED]


def test_marking_twice_is_refused_the_second_time(setup: Split) -> None:
    job, _ = crashed(setup, "before_create")
    again = Reopened(setup)
    again.recover()
    again.mark(job.header.id)
    with pytest.raises(RowsMayHaveGoneError):
        again.mark(job.header.id)


def test_a_job_another_run_holds_is_left_alone(setup: Split) -> None:
    job, _ = crashed(setup, "before_create")
    again = Reopened(setup)
    again.recover()
    other = Reopened(setup)
    with (
        other.jobs.running(setup.ws, job.header.id, active_client=setup.cid),
        pytest.raises(JobRunningError),
    ):
        again.mark(job.header.id)
    assert again.record(job.header.id).last.state is JobState.UNKNOWN


def test_the_unsent_list_names_only_bulk_jobs_that_never_uploaded(setup: Split) -> None:
    lost, _ = crashed(setup, "after_create")
    watched, _ = crashed(setup, "before_upload")
    again = Reopened(setup)
    again.recover()
    assert again.recovery.unsent(setup.ws, active_client=setup.cid) == (lost.header.id,)
    assert watched.header.id not in again.recovery.unsent(setup.ws, active_client=setup.cid)


# REST Collections stays Unknown


def test_a_collections_job_left_unknown_stays_unknown(setup: Split) -> None:
    job = setup.started(preferred=Adapter.COLLECTIONS)
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=CrashingCollections(), bulk=FakeBulk()))  # type: ignore[arg-type]
    again = Reopened(setup)
    again.recover()
    found = again.record(job.header.id)
    assert found.header.api is JobApi.REST_COLLECTIONS
    assert found.last.state is JobState.UNKNOWN
    assert not never_uploaded(found)
    assert again.recovery.unsent(setup.ws, active_client=setup.cid) == ()
    with pytest.raises(RowsMayHaveGoneError):
        again.mark(job.header.id)
    assert again.record(job.header.id).last.state is JobState.UNKNOWN


# A load sent in parts (INT-119)


class CrashingSplit(SplitBulk):
    def __init__(self, at_create: int) -> None:
        super().__init__()
        self.at_create = at_create

    def create(self, target: object) -> IngestJob:
        if self.made + 1 == self.at_create:
            raise Crash
        return super().create(target)


def split_crashed(setup: Split, at_create: int) -> tuple[JobRecord, CrashingSplit]:
    job = setup.split_job()
    bulk = CrashingSplit(at_create)
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    return job, bulk


def test_a_plans_job_stopped_before_its_first_part_keeps_every_row(setup: Split) -> None:
    job = setup.split_job()
    bulk = SplitBulk()
    real = setup.jobs.submitted

    def stop(workspace_id: str, job_id: str, remote_job_id: str, **scope: object) -> JobRecord:
        if job_id == job.header.id:
            raise Crash
        return real(workspace_id, job_id, remote_job_id, **scope)  # type: ignore[arg-type]

    setup.jobs.submitted = stop  # type: ignore[method-assign]
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert bulk.calls == []
    again = Reopened(setup)
    again.recover()
    parts = setup.parts(job)
    assert [part.last.state for part in parts] == [JobState.APPROVED] * 2
    assert again.recovery.unsent(setup.ws, active_client=setup.cid) == (job.header.id,)
    done = again.mark(job.header.id)
    assert done.last.state is JobState.FAILED
    assert done.job.unprocessed == 2
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    rec = setup.reconciler.reconcile(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.UNPROCESSED] * 2


def test_a_part_lost_before_its_upload_is_marked_and_finishes_the_plans_job(
    setup: Split,
) -> None:
    job, bulk = split_crashed(setup, at_create=2)
    assert bulk.calls.count("create") == 1
    again = Reopened(setup)
    again.recover()
    first, second = setup.parts(job)
    assert first.last.state is JobState.SUCCEEDED
    assert second.last.state is JobState.UNKNOWN
    assert again.record(job.header.id).last.state is JobState.RUNNING
    assert again.recovery.unsent(setup.ws, active_client=setup.cid) == (second.header.id,)
    done = again.mark(second.header.id)
    assert done.last.state is JobState.FAILED
    assert done.job.unprocessed == 1
    parent = again.record(job.header.id)
    assert parent.last.state is JobState.PARTIAL
    assert (parent.job.succeeded, parent.job.failed, parent.job.unprocessed) == (1, 0, 1)
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    rec = setup.reconciler.reconcile(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.COMMITTED, RowOutcome.UNPROCESSED]


def test_a_part_still_at_salesforce_leaves_the_plans_job_for_keep_watching(
    setup: Split,
) -> None:
    job = setup.split_job()
    bulk = CrashingSplit(at_create=99)
    bulk.on_status = lambda _id: (_ for _ in ()).throw(Crash())
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    again = Reopened(setup)
    again.recover()
    first, second = setup.parts(job)
    assert first.last.state is JobState.RUNNING
    assert second.last.state is JobState.APPROVED
    assert again.recovery.unsent(setup.ws, active_client=setup.cid) == ()
    with pytest.raises(RowsMayHaveGoneError):
        again.mark(job.header.id)
    assert again.record(job.header.id).last.state is JobState.RUNNING
