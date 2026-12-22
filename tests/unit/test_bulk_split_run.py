"""INT-119: a Bulk load too big for one Bulk job runs as parts, one Bulk job each, in
order, under the plan's one approval. Each part has its own journal; a cancel starts no
more parts and the result says which parts ran. Fake sinks stand in for Salesforce;
every name and value here is made up."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.jobs import ReconcileService
from dataloaderpp.core.bulk_ingest import (
    IngestJob,
    IngestJobState,
    IngestNoAnswerError,
    IngestRefusedError,
)
from dataloaderpp.core.journal import (
    JobAlreadySubmittedError,
    JobNotSendableError,
    JobReason,
    JobRecord,
    ResultKind,
    SendRefusal,
)
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import ReconcileNotEndedError, RowOutcome
from dataloaderpp.core.schema import ObjectDescribe
from tests.unit._workbench import ACCOUNT
from tests.unit.test_send_service import FakeBulk, SendSetup, Sinks, sinks

R = IngestJobState
COLUMNS = b"Legacy_Key__c,Name,Rating_Score__c"
ROWS = {1: b"QL-001,Alder Works,10", 2: b"QL-002,Birch Supply,20"}
NONE_LEFT = COLUMNS + b"\n"


def remote(number: int) -> str:
    return f"7505g00000QP{number:03d}"


def saved(row: int) -> bytes:
    return (
        b'"sf__Id","sf__Created",' + COLUMNS + b"\n"
        b'"001000000000' + f"{row:03d}".encode() + b'AAA","true",' + ROWS[row] + b"\n"
    )


def failed(row: int) -> bytes:
    return (
        b'"sf__Id","sf__Error",' + COLUMNS + b"\n"
        b'"","REQUIRED_FIELD_MISSING:Required fields are missing: [Phone]:Phone --",'
        + ROWS[row]
        + b"\n"
    )


def left(row: int) -> bytes:
    return COLUMNS + b"\n" + ROWS[row] + b"\n"


class SplitBulk(FakeBulk):
    """Each create is a new Salesforce job; job N answers for row N. ``outcomes`` says
    whether each part's row is saved or failed; ``on_status`` runs at every status read."""

    def __init__(
        self,
        outcomes: tuple[str, ...] = ("saved", "saved"),
        on_status: Callable[[str], None] | None = None,
        refuse_create: bool = False,
    ) -> None:
        super().__init__()
        self.made = 0
        self.outcomes = outcomes
        self.on_status = on_status
        self.refuse_create = refuse_create
        self.aborted: set[str] = set()

    def create(self, target: object) -> IngestJob:
        self.calls.append("create")
        if self.refuse_create:
            raise IngestRefusedError(400, "INVALIDJOB")
        self.targets.append(target)  # type: ignore[arg-type]
        self.made += 1
        return IngestJob(id=remote(self.made), state=R.OPEN)

    def close(self, job_id: str) -> IngestJob:
        self.calls.append(f"close:{job_id[-3:]}")
        return IngestJob(id=job_id, state=R.UPLOAD_COMPLETE)

    def abort(self, job_id: str) -> IngestJob:
        self.calls.append(f"abort:{job_id[-3:]}")
        self.aborted.add(job_id)
        return IngestJob(id=job_id, state=R.ABORTED)

    def status(self, job_id: str) -> IngestJob:
        self.calls.append(f"status:{job_id[-3:]}")
        if self.on_status is not None:
            self.on_status(job_id)
            return IngestJob(id=job_id, state=R.IN_PROGRESS)
        number = int(job_id[-3:])
        failures = 1 if self.outcomes[number - 1] == "failed" else 0
        return IngestJob(id=job_id, state=R.JOB_COMPLETE, processed=1, failed=failures)

    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        dest.write_bytes(self._result(job_id, kind))

    def _result(self, job_id: str, kind: ResultKind) -> bytes:
        self.calls.append(f"results:{job_id[-3:]}:{kind.value}")
        number = int(job_id[-3:])
        if job_id in self.aborted:
            return {
                ResultKind.SUCCESS: b'"sf__Id","sf__Created",' + COLUMNS + b"\n",
                ResultKind.FAILURE: b'"sf__Id","sf__Error",' + COLUMNS + b"\n",
                ResultKind.UNPROCESSED: left(number),
            }[kind]
        outcome = self.outcomes[number - 1]
        return {
            ResultKind.SUCCESS: saved(number)
            if outcome == "saved"
            else b'"sf__Id","sf__Created",' + COLUMNS + b"\n",
            ResultKind.FAILURE: failed(number)
            if outcome == "failed"
            else b'"sf__Id","sf__Error",' + COLUMNS + b"\n",
            ResultKind.UNPROCESSED: NONE_LEFT,
        }[kind]


class Split(SendSetup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.reconciler = ReconcileService(self.jobs, self.plans, self.workspaces, self.files)

    def describe_of(self, name: str) -> ObjectDescribe:
        assert name == "Account"
        return ACCOUNT

    def split_job(self) -> JobRecord:
        """A started Bulk job whose two rows go out one per Bulk job."""
        return self.started(preferred=Adapter.BULK2, settings=LoadSettings(bulk_records_per_job=1))

    def sent(self, bulk: FakeBulk) -> JobRecord:
        job = self.split_job()
        self.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
        return job

    def record(self, job_id: str) -> JobRecord:
        return self.jobs.get(self.ws, job_id, active_client=self.cid)

    def parts(self, job: JobRecord) -> tuple[JobRecord, ...]:
        return self.jobs.parts(self.ws, job.header.id, active_client=self.cid)


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def test_each_part_runs_as_its_own_journaled_job_in_order(setup: Split) -> None:
    bulk = SplitBulk()
    job = setup.split_job()
    result = setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    parts = setup.parts(job)
    assert [part.header.part for part in parts] == [1, 2]
    assert all(part.header.parts == 2 for part in parts)
    assert all(part.header.parent_id == job.header.id for part in parts)
    assert [part.header.expected for part in parts] == [1, 1]
    assert [part.last.state for part in parts] == [JobState.SUCCEEDED] * 2
    assert [part.job.remote_job_id for part in parts] == [remote(1), remote(2)]
    first_done = bulk.calls.index("results:001:unprocessed")
    assert bulk.calls.index("create", 1) > first_done
    assert bulk.calls.count("create") == 2
    parent = setup.record(job.header.id)
    assert [event.state for event in parent.events] == [
        JobState.APPROVED,
        JobState.SUBMITTING,
        JobState.RUNNING,
        JobState.COLLECTING,
        JobState.SUCCEEDED,
    ]
    assert parent.job.remote_job_id == "parts-2"
    assert (parent.job.succeeded, parent.job.failed, parent.job.unprocessed) == (2, 0, 0)
    assert result.job.state is JobState.SUCCEEDED
    assert [part.state for part in result.parts] == [JobState.SUCCEEDED] * 2
    assert "In 2 Bulk jobs: part 1 Succeeded, part 2 Succeeded." in result.line()


def test_the_one_approval_covers_every_part_and_each_part_binds_its_own_upload(
    setup: Split,
) -> None:
    job = setup.sent(SplitBulk())
    parts = setup.parts(job)
    assert {part.header.approval_id for part in parts} == {job.header.approval_id}
    assert {part.header.plan_hash for part in parts} == {job.header.plan_hash}
    whole = setup.jobs.payload(setup.ws, job.header.id, active_client=setup.cid)
    assert whole is not None
    assert whole.rows == 2
    for part in parts:
        bound = setup.jobs.payload(setup.ws, part.header.id, active_client=setup.cid)
        assert bound is not None
        assert bound.rows == 1


def test_the_job_list_shows_the_plans_job_and_not_its_parts(setup: Split) -> None:
    job = setup.sent(SplitBulk())
    listed = [r.header.id for r in setup.jobs.list(setup.ws, active_client=setup.cid)]
    assert job.header.id in listed
    assert not {part.header.id for part in setup.parts(job)} & set(listed)


def test_cancel_during_part_1_starts_no_more_parts_and_says_which_ran(setup: Split) -> None:
    job = setup.split_job()
    asked: list[str] = []

    def cancel_once(_job_id: str) -> None:
        if not asked:
            asked.append("yes")
            setup.jobs.request_cancel(setup.ws, job.header.id, active_client=setup.cid)

    bulk = SplitBulk(on_status=cancel_once)
    result = setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert bulk.calls.count("create") == 1
    assert "abort:001" in bulk.calls
    first, second = setup.parts(job)
    assert JobReason.CANCEL_REQUESTED in {event.reason for event in first.events}
    assert first.last.state is JobState.FAILED
    assert second.last.state is JobState.APPROVED
    parent = setup.record(job.header.id)
    assert JobState.CANCEL_REQUESTED in {event.state for event in parent.events}
    assert parent.last.state is JobState.FAILED
    assert (parent.job.succeeded, parent.job.unprocessed) == (0, 2)
    assert "part 1 Failed, part 2 not started" in result.line()
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    rec = setup.reconciler.reconcile(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.UNPROCESSED] * 2


def test_a_part_that_never_reaches_salesforce_stops_the_rest(setup: Split) -> None:
    bulk = SplitBulk(refuse_create=True)
    job = setup.split_job()
    result = setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert bulk.calls.count("create") == 1
    assert result.stopped_by is not None
    first, second = setup.parts(job)
    assert first.last.state is JobState.FAILED
    assert second.last.state is JobState.APPROVED
    assert result.job.state is JobState.FAILED
    assert result.unprocessed == 2
    assert "part 2 not started" in result.line()


def test_a_part_is_never_sent_on_its_own(setup: Split) -> None:
    job = setup.sent(SplitBulk())
    part = setup.parts(job)[0]
    with pytest.raises(JobNotSendableError) as raised:
        setup.sender.prepare(setup.ws, part.header.id, ACCOUNT, active_client=setup.cid)
    assert raised.value.reason is SendRefusal.PART
    with pytest.raises(JobNotSendableError):
        setup.jobs.open_parts(setup.ws, part.header.id, [1], active_client=setup.cid)


def test_parts_open_only_while_the_plans_job_is_approved(setup: Split) -> None:
    job = setup.sent(SplitBulk())
    with pytest.raises(JobAlreadySubmittedError):
        setup.jobs.open_parts(setup.ws, job.header.id, [1, 1], active_client=setup.cid)


def test_a_one_part_load_is_sent_as_one_bulk_job_with_no_parts(setup: Split) -> None:
    job = setup.started(preferred=Adapter.BULK2)
    result = setup.send(job, ACCOUNT, sinks())
    assert setup.parts(job) == ()
    assert result.parts == ()
    assert "Bulk jobs" not in result.line()


class _LostSecondPart(SplitBulk):
    """Part 1 ends at Salesforce; every status read of part 2 gets no answer."""

    def status(self, job_id: str) -> IngestJob:
        if int(job_id[-3:]) == 2:
            self.calls.append(f"status:{job_id[-3:]}")
            raise IngestNoAnswerError
        return super().status(job_id)


def test_a_load_left_running_by_a_lost_part_cannot_be_sent_or_retried_again(
    setup: Split,
) -> None:
    """0.4.0 known issue: a part that gets no answer leaves the plan's job Running. Nothing
    in the app can then send its rows a second time: the job can't be sent again, and a
    retry table, which needs a finished job, is refused."""
    bulk = _LostSecondPart()
    job = setup.split_job()
    with pytest.raises(IngestNoAnswerError):
        setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert setup.record(job.header.id).last.state is JobState.RUNNING
    assert bulk.calls.count("create") == 2
    with pytest.raises(JobNotSendableError) as refused:
        setup.sender.prepare(setup.ws, job.header.id, ACCOUNT, active_client=setup.cid)
    assert refused.value.reason is SendRefusal.NOT_APPROVED
    with pytest.raises(ReconcileNotEndedError):
        setup.reconciler.create_retry(setup.ws, job.header.id, active_client=setup.cid)
    assert bulk.calls.count("create") == 2
