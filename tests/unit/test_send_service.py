"""INT-066: the send service turns a started job into requests from what the plan froze
and runs it once, under the job's run lock. Fake sinks stand in for Salesforce; every
name and value here is made up."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.jobs import JobService, SendResult, SendService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState, IngestPolicy, IngestTarget
from dataloaderpp.core.collections import (
    BatchOutcome,
    CollectionsRequest,
    CollectionsTarget,
    RecordError,
    RecordOutcome,
    RecordStatus,
)
from dataloaderpp.core.journal import (
    JobAlreadySubmittedError,
    JobApi,
    JobNotSendableError,
    JobPayload,
    JobRecord,
    JobRunningError,
    PayloadChangedError,
    ResultKind,
    SendRefusal,
)
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.models import JobState, Operation
from dataloaderpp.core.plans import PlanChangedError, PlanRequest
from dataloaderpp.core.quick_load import QuickTarget
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.workspace import ArtifactIntegrityError
from dataloaderpp.infrastructure.workspace import FileRunLocks
from tests.unit._workbench import ACCOUNT
from tests.unit.test_quick_load_service import NOW, QuickSetup

R = IngestJobState
REMOTE = "7505g00000QLOADAAA"
SUCCESS = (
    b'"sf__Id","sf__Created",Name\n'
    b'"001000000000001AAA","true",Alder Works\n'
    b'"001000000000002AAA","true",Birch Supply\n'
)
NO_FAILURES = b'"sf__Id","sf__Error",Name\n'
NONE_LEFT = b"Name\n"


def committed(row: int) -> RecordOutcome:
    return RecordOutcome(
        row=row, status=RecordStatus.COMMITTED, record_id=f"001000000000{row:03d}AAA"
    )


def failed(row: int) -> RecordOutcome:
    error = RecordError(status_code="REQUIRED_FIELD_MISSING", fields=("Name",))
    return RecordOutcome(row=row, status=RecordStatus.FAILED, errors=(error,))


class FakeCollections:
    def __init__(self, *answers: tuple[RecordOutcome, ...]) -> None:
        self.answers = list(answers)
        self.sent: list[tuple[CollectionsTarget, CollectionsRequest]] = []

    def send(self, target: CollectionsTarget, request: CollectionsRequest) -> BatchOutcome:
        self.sent.append((target, request))
        return BatchOutcome(outcomes=self.answers.pop(0))


class FakeBulk:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.uploaded: list[bytes] = []
        self.targets: list[IngestTarget] = []

    def create(self, target: IngestTarget) -> IngestJob:
        self.calls.append("create")
        self.targets.append(target)
        return IngestJob(id=REMOTE, state=R.OPEN)

    def upload(self, job_id: str, data: bytes) -> None:
        self.calls.append("upload")
        self.uploaded.append(data)

    def close(self, job_id: str) -> IngestJob:
        self.calls.append("close")
        return IngestJob(id=REMOTE, state=R.UPLOAD_COMPLETE)

    def abort(self, job_id: str) -> IngestJob:
        self.calls.append("abort")
        return IngestJob(id=REMOTE, state=R.ABORTED)

    def status(self, job_id: str) -> IngestJob:
        self.calls.append("status")
        return IngestJob(id=REMOTE, state=R.JOB_COMPLETE, processed=2, failed=0)

    def results(self, job_id: str, kind: ResultKind) -> bytes:
        self.calls.append(f"results:{kind.value}")
        return {
            ResultKind.SUCCESS: SUCCESS,
            ResultKind.FAILURE: NO_FAILURES,
            ResultKind.UNPROCESSED: NONE_LEFT,
        }[kind]


@dataclass
class Sinks:
    collections: FakeCollections
    bulk: FakeBulk


class SendSetup(QuickSetup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.jobs = JobService(self.workspaces, self.plans, self.files, locks=FileRunLocks())
        self.quick._jobs = self.jobs
        self.sender = SendService(
            self.jobs,
            self.plans,
            self.workspaces,
            self.mappings,
            policy=IngestPolicy(first_poll_seconds=1, max_poll_seconds=5, timeout_seconds=10),
            sleep=lambda _: None,
        )
        self.requests: dict[str, PlanRequest] = {}

    def started(
        self,
        *,
        preferred: Adapter | None = None,
        settings: LoadSettings | None = None,
        target: QuickTarget | None = None,
        mapping_sha256: str | None = None,
    ) -> JobRecord:
        """An approved, started job for the clean two-row file."""
        chosen = self.target() if target is None else target
        self.quick.target(self.ws, chosen, ACCOUNT, active_client=self.cid, bound=self.bound)
        table = self.quick.import_file(self.ws, self.clean, active_client=self.cid)
        mapping = self.quick.suggest(self.ws, table.id, chosen, ACCOUNT, active_client=self.cid)
        saved = self.quick.save_mapping(self.ws, mapping, active_client=self.cid)
        check = self.quick.check(
            self.ws,
            table.id,
            saved.mapping_id,
            ACCOUNT,
            RoutingService(None, clock=lambda: NOW),
            AdvisorService(),
            active_client=self.cid,
            settings=settings,
            preferred=preferred,
        )
        assert check.ready, check.blocking_reasons
        request = self.quick.request(table.id, chosen, mapping, check, self.bound, settings)
        if mapping_sha256 is None:
            view = self.quick.draft_plan(self.ws, request, check, active_client=self.cid)
        else:
            # Quick Load refuses a plan for another mapping hash (INT-068), so this plan is
            # frozen through the plan service directly, as the workbench could.
            request = request.model_copy(update={"mapping_sha256": mapping_sha256})
            plan = self.plans.create(self.ws, request, active_client=self.cid)
            view = self.plans.show(self.ws, plan.id, active_client=self.cid)
        self.quick.approve(
            self.ws, view.plan.id, typed=view.phrase, approved_by="venkat", active_client=self.cid
        )
        job = self.quick.start(self.ws, view.plan.id, request, active_client=self.cid)
        self.requests[job.header.id] = request
        return job

    def send(
        self,
        job: JobRecord,
        describe: ObjectDescribe,
        sinks: Sinks,
        *,
        current: PlanRequest | None = None,
    ) -> SendResult:
        """Send the job with the request it was started with, or ``current``."""
        return self.sender.send(
            self.ws,
            job.header.id,
            describe,
            sinks,
            current=self.requests[job.header.id] if current is None else current,
            active_client=self.cid,
        )

    def state(self, job: JobRecord) -> JobState:
        return self.jobs.get(self.ws, job.header.id, active_client=self.cid).last.state


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[SendSetup]:
    made = SendSetup(tmp_path)
    yield made
    made.close()


def sinks(*answers: tuple[RecordOutcome, ...]) -> Sinks:
    return Sinks(collections=FakeCollections(*answers), bulk=FakeBulk())


# Collections


def test_a_collections_job_sends_every_row_once_and_succeeds(setup: SendSetup) -> None:
    job = setup.started()
    assert job.header.api is JobApi.REST_COLLECTIONS
    fake = sinks((committed(1), committed(2)))
    result = setup.send(job, ACCOUNT, fake)
    assert result.job.state is JobState.SUCCEEDED
    assert (result.rows, result.succeeded, result.failed) == (2, 2, 0)
    assert result.adapter is Adapter.COLLECTIONS
    [(target, request)] = fake.collections.sent
    assert target.object == "Account"
    assert target.operation is Operation.INSERT
    assert request.lineage == (1, 2)
    assert b"Alder Works" in request.body
    assert fake.bulk.calls == []
    assert "2 rows by REST Collections: 2 saved, 0 failed" in result.line()
    assert "Succeeded" in result.line()


def test_a_partial_collections_job_says_how_many_failed(setup: SendSetup) -> None:
    job = setup.started()
    fake = sinks((committed(1), failed(2)))
    result = setup.send(job, ACCOUNT, fake)
    assert result.job.state is JobState.PARTIAL
    assert (result.succeeded, result.failed) == (1, 1)
    assert "1 saved, 1 failed" in result.line()


def test_a_sent_job_is_never_sent_again(setup: SendSetup) -> None:
    job = setup.started()
    setup.send(job, ACCOUNT, sinks((committed(1), committed(2))))
    again = sinks((committed(1), committed(2)))
    with pytest.raises(JobNotSendableError) as raised:
        setup.send(job, ACCOUNT, again)
    assert raised.value.reason is SendRefusal.NOT_APPROVED
    assert again.collections.sent == []


# Bulk


def test_a_bulk_job_creates_uploads_closes_and_collects(setup: SendSetup) -> None:
    job = setup.started(preferred=Adapter.BULK2)
    assert job.header.api is JobApi.BULK_INGEST
    fake = sinks()
    result = setup.send(job, ACCOUNT, fake)
    assert result.job.state is JobState.SUCCEEDED
    assert result.adapter is Adapter.BULK2
    assert (result.rows, result.succeeded, result.failed, result.unknown) == (2, 2, 0, 0)
    assert fake.bulk.calls[:4] == ["create", "upload", "close", "status"]
    assert fake.bulk.targets[0].object == "Account"
    [data] = fake.bulk.uploaded
    assert b"Alder Works" in data
    assert fake.collections.sent == []
    assert "by Bulk API 2.0" in result.line()


def test_a_bulk_load_over_one_job_is_refused_before_anything_goes(setup: SendSetup) -> None:
    job = setup.started(preferred=Adapter.BULK2, settings=LoadSettings(bulk_records_per_job=1))
    fake = sinks()
    with pytest.raises(JobNotSendableError) as raised:
        setup.send(job, ACCOUNT, fake)
    assert raised.value.reason is SendRefusal.BULK_TOO_BIG
    assert fake.bulk.calls == []
    assert setup.state(job) is JobState.APPROVED


# Refused before sending


def test_a_mapping_no_longer_saved_is_refused(setup: SendSetup) -> None:
    job = setup.started(mapping_sha256="c" * 64)
    fake = sinks()
    with pytest.raises(JobNotSendableError) as raised:
        setup.send(job, ACCOUNT, fake)
    assert raised.value.reason is SendRefusal.MAPPING_MISSING
    assert fake.collections.sent == []
    assert setup.state(job) is JobState.APPROVED


def test_a_describe_for_another_object_is_refused(setup: SendSetup) -> None:
    job = setup.started()
    other = ObjectDescribe.model_validate(
        ACCOUNT.model_dump() | {"name": "Contact", "label": "Contact"}
    )
    fake = sinks()
    with pytest.raises(JobNotSendableError) as raised:
        setup.send(job, other, fake)
    assert raised.value.reason is SendRefusal.DESCRIBE
    assert fake.collections.sent == []


def test_a_job_another_run_holds_is_refused_and_left_approved(setup: SendSetup) -> None:
    job = setup.started()
    fake = sinks((committed(1), committed(2)))
    with (
        setup.jobs.running(setup.ws, job.header.id, active_client=setup.cid),
        pytest.raises(JobRunningError),
    ):
        setup.send(job, ACCOUNT, fake)
    assert fake.collections.sent == []
    assert setup.state(job) is JobState.APPROVED


def test_recovery_leaves_a_job_alone_while_it_is_being_sent(setup: SendSetup) -> None:
    job = setup.started()
    inside = threading.Event()
    release = threading.Event()
    seen: list[JobState] = []

    class Slow(FakeCollections):
        def send(self, target: CollectionsTarget, request: CollectionsRequest) -> BatchOutcome:
            inside.set()
            assert release.wait(10)
            return super().send(target, request)

    fake = Sinks(collections=Slow((committed(1), committed(2))), bulk=FakeBulk())
    worker = threading.Thread(target=lambda: setup.send(job, ACCOUNT, fake))
    worker.start()
    try:
        assert inside.wait(10)
        setup.jobs.recover(setup.ws, active_client=setup.cid)
        seen.append(setup.state(job))
    finally:
        release.set()
        worker.join(10)
    assert seen == [JobState.SUBMITTING]
    assert setup.state(job) is JobState.SUCCEEDED


# Final checks just before sending (the Dec 15 review, folded into INT-066)


def test_the_payload_is_bound_to_the_job_before_the_first_request(setup: SendSetup) -> None:
    job = setup.started()
    setup.send(job, ACCOUNT, sinks((committed(1), committed(2))))
    payload = setup.jobs.payload(setup.ws, job.header.id, active_client=setup.cid)
    assert payload is not None
    plan = setup.sender.plan_of(setup.ws, job.header.id, active_client=setup.cid)
    assert payload.artifact_sha256 == plan.artifact_sha256
    assert payload.rows == 2


def test_a_request_rebuilt_differently_now_is_refused(setup: SendSetup) -> None:
    job = setup.started()
    changed = setup.requests[job.header.id].model_copy(update={"api_version": "61.0"})
    fake = sinks((committed(1), committed(2)))
    with pytest.raises(PlanChangedError):
        setup.send(job, ACCOUNT, fake, current=changed)
    assert fake.collections.sent == []
    assert setup.state(job) is JobState.APPROVED
    assert setup.jobs.payload(setup.ws, job.header.id, active_client=setup.cid) is None


def test_artifact_bytes_changed_after_approval_are_refused(setup: SendSetup) -> None:
    job = setup.started()
    plan = setup.sender.plan_of(setup.ws, job.header.id, active_client=setup.cid)
    path = setup.workspaces.artifact_path(setup.ws, plan.artifact_id, active_client=setup.cid)
    path.chmod(0o600)
    path.write_bytes(path.read_bytes() + b"\n")
    fake = sinks((committed(1), committed(2)))
    with pytest.raises(ArtifactIntegrityError):
        setup.send(job, ACCOUNT, fake)
    assert fake.collections.sent == []
    assert setup.state(job) is JobState.APPROVED


def test_a_job_whose_payload_differs_from_the_bound_one_is_refused(setup: SendSetup) -> None:
    job = setup.started()
    earlier = JobPayload(
        job_id=job.header.id,
        artifact_sha256="a" * 64,
        target_sha256="b" * 64,
        rows=1,
        rows_sha256="c" * 64,
        requests_sha256="d" * 64,
        at=NOW,
    )
    setup.jobs.bind_payload(setup.ws, earlier, active_client=setup.cid)
    setup.jobs.bind_payload(
        setup.ws, earlier.model_copy(update={"at": NOW}), active_client=setup.cid
    )
    fake = sinks((committed(1), committed(2)))
    with pytest.raises(PayloadChangedError):
        setup.send(job, ACCOUNT, fake)
    assert fake.collections.sent == []
    assert setup.state(job) is JobState.APPROVED
    assert setup.jobs.payload(setup.ws, job.header.id, active_client=setup.cid) == earlier


def test_a_payload_binds_only_to_an_approved_job(setup: SendSetup) -> None:
    job = setup.started()
    setup.send(job, ACCOUNT, sinks((committed(1), committed(2))))
    bound = setup.jobs.payload(setup.ws, job.header.id, active_client=setup.cid)
    assert bound is not None
    with pytest.raises(JobAlreadySubmittedError):
        setup.jobs.bind_payload(setup.ws, bound, active_client=setup.cid)
