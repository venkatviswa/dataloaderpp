"""INT-132: Keep watching picks up a Bulk job the app left at Salesforce when it closed.
It is watched to its end and collected, and nothing is ever sent again: a job Salesforce
still holds Open never had its upload marked complete, so it is aborted with every row
not sent. A load sent in parts is watched part by part, and a part that never started is
never started. A crash is stood in for by an exception no handler catches, then new
services open the journal, as a restarted app would. Fake sinks stand in for Salesforce;
every name and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.jobs import BulkRecovery, JobService, SendService
from dataloaderpp.core.bulk_ingest import (
    IngestInputError,
    IngestJob,
    IngestJobState,
    IngestPolicy,
)
from dataloaderpp.core.journal import (
    JobNotSendableError,
    JobRecord,
    JobRunningError,
    ResultKind,
)
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import RowOutcome
from dataloaderpp.infrastructure.workspace import FileRunLocks
from tests.unit._workbench import ACCOUNT
from tests.unit.test_bulk_not_sent import Crash, CrashingCollections, crashed
from tests.unit.test_bulk_split_run import Split, SplitBulk
from tests.unit.test_send_service import REMOTE, FakeBulk, Sinks, sinks

_FAST = IngestPolicy(first_poll_seconds=1, max_poll_seconds=5, timeout_seconds=10)


class StillOpen(FakeBulk):
    """Salesforce still holds the job Open: its upload was never marked complete."""

    def status(self, job_id: str) -> IngestJob:
        self.calls.append("status")
        return IngestJob(id=job_id, state=IngestJobState.OPEN)


class Reopened:
    """New services over the same workspace, as after a restart."""

    def __init__(self, setup: Split) -> None:
        self.setup = setup
        self.jobs = JobService(setup.workspaces, setup.plans, setup.files, locks=FileRunLocks())
        self.sender = SendService(self.jobs, setup.plans, setup.workspaces, setup.mappings)
        self.recovery = BulkRecovery(self.jobs, self.sender, policy=_FAST)
        self.jobs.recover(setup.ws, active_client=setup.cid)

    def record(self, job_id: str) -> JobRecord:
        return self.jobs.get(self.setup.ws, job_id, active_client=self.setup.cid)

    def watch(self, job_id: str, bulk: FakeBulk) -> JobRecord:
        return self.recovery.keep_watching(
            self.setup.ws,
            job_id,
            self.setup.describe_of,
            bulk,
            active_client=self.setup.cid,
            sleep=lambda _seconds: None,
        )

    def outcomes(self, job_id: str) -> list[RowOutcome]:
        setup = self.setup
        target, upload = setup.sender.rebuild_bulk(
            setup.ws, job_id, setup.describe_of, active_client=setup.cid
        )
        rec = setup.reconciler.reconcile(
            setup.ws, job_id, target=target, upload=upload, active_client=setup.cid
        )
        return [row.outcome for row in rec.rows]


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def test_a_job_left_after_upload_complete_is_watched_to_its_end(setup: Split) -> None:
    job, before = crashed(setup, "after_close")
    again = Reopened(setup)
    assert again.record(job.header.id).last.state is JobState.RUNNING
    bulk = FakeBulk()
    done = again.watch(job.header.id, bulk)
    assert done.last.state is JobState.SUCCEEDED
    assert (done.job.succeeded, done.job.failed, done.job.unprocessed) == (2, 0, 0)
    calls = before.calls + bulk.calls
    assert calls.count("create") == 1
    assert calls.count("upload") == 1
    assert "create" not in bulk.calls
    assert "upload" not in bulk.calls
    assert {result.kind for result in done.results} >= {ResultKind.SUCCESS}


@pytest.mark.parametrize("at", ["before_upload", "mid_upload"])
def test_a_job_salesforce_still_holds_open_is_aborted_with_every_row_not_sent(
    setup: Split, at: str
) -> None:
    job, before = crashed(setup, at)
    again = Reopened(setup)
    bulk = StillOpen()
    done = again.watch(job.header.id, bulk)
    assert bulk.calls[:2] == ["status", "abort"]
    assert "upload" not in bulk.calls
    assert "close" not in bulk.calls
    assert done.last.state is JobState.FAILED
    assert (done.job.succeeded, done.job.failed, done.job.unprocessed) == (0, 0, 2)
    assert done.job.remote_job_id == REMOTE
    assert before.calls.count("create") == 1
    assert again.outcomes(job.header.id) == [RowOutcome.UNPROCESSED] * 2


class CrashingResults(FakeBulk):
    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        raise Crash


def test_a_job_left_collecting_is_collected(setup: Split) -> None:
    job = setup.started(preferred=Adapter.BULK2)
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=CrashingResults()))
    again = Reopened(setup)
    assert again.record(job.header.id).last.state is JobState.COLLECTING
    bulk = FakeBulk()
    done = again.watch(job.header.id, bulk)
    assert done.last.state is JobState.SUCCEEDED
    assert "status" not in bulk.calls
    assert "create" not in bulk.calls


def test_keep_watching_a_job_that_never_uploaded_marks_its_rows_not_sent(
    setup: Split,
) -> None:
    job, before = crashed(setup, "after_create")
    again = Reopened(setup)
    bulk = FakeBulk()
    done = again.watch(job.header.id, bulk)
    assert done.last.state is JobState.FAILED
    assert done.job.unprocessed == 2
    assert bulk.calls == []
    assert before.calls == ["create"]


def test_a_job_another_run_watches_is_refused(setup: Split) -> None:
    job, _ = crashed(setup, "after_close")
    again = Reopened(setup)
    other = Reopened(setup)
    bulk = FakeBulk()
    with (
        other.jobs.running(setup.ws, job.header.id, active_client=setup.cid),
        pytest.raises(JobRunningError),
    ):
        again.watch(job.header.id, bulk)
    assert bulk.calls == []
    assert again.record(job.header.id).last.state is JobState.RUNNING


def test_a_collections_job_is_refused(setup: Split) -> None:
    job = setup.started(preferred=Adapter.COLLECTIONS)
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=CrashingCollections(), bulk=FakeBulk()))  # type: ignore[arg-type]
    again = Reopened(setup)
    with pytest.raises(IngestInputError):
        again.watch(job.header.id, FakeBulk())
    assert again.record(job.header.id).last.state is JobState.UNKNOWN


# A load sent in parts (INT-119)


def test_a_part_left_at_salesforce_is_watched_and_a_part_never_started_stays_unsent(
    setup: Split,
) -> None:
    job = setup.split_job()
    first_run = SplitBulk(on_status=lambda _id: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=first_run))
    assert first_run.calls.count("create") == 1
    again = Reopened(setup)
    first, second = setup.parts(job)
    assert first.last.state is JobState.RUNNING
    assert second.last.state is JobState.APPROVED
    bulk = SplitBulk()
    with pytest.raises(JobNotSendableError):
        again.watch(first.header.id, bulk)
    done = again.watch(job.header.id, bulk)
    assert "create" not in bulk.calls
    assert not any(call.startswith("close") for call in bulk.calls)
    first, second = setup.parts(job)
    assert first.last.state is JobState.SUCCEEDED
    assert second.last.state is JobState.APPROVED
    assert done.last.state is JobState.PARTIAL
    assert (done.job.succeeded, done.job.failed, done.job.unprocessed) == (1, 0, 1)
    assert again.outcomes(job.header.id) == [RowOutcome.COMMITTED, RowOutcome.UNPROCESSED]


def test_watching_stops_at_a_part_still_at_salesforce(setup: Split) -> None:
    job = setup.split_job()
    first_run = SplitBulk(on_status=lambda _id: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=first_run))
    again = Reopened(setup)
    crashing = SplitBulk(on_status=lambda _id: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):
        again.watch(job.header.id, crashing)
    assert again.record(job.header.id).last.state is JobState.RUNNING
    later = Reopened(setup)
    done = later.watch(job.header.id, SplitBulk())
    assert done.last.state is JobState.PARTIAL
