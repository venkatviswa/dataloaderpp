"""INT-037: CollectionsRun sends an approved job's requests once, keeps the journal up to
date and stops at the first refusal or unknown outcome without resending (§11.2, §11.3,
T-09). A fake sink stands in for Salesforce."""

import csv
import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import (
    HANDLE_PREFIX,
    CollectionsRun,
    CollectionsRunResult,
    JobService,
)
from dataloaderpp.core.collections import (
    BatchOutcome,
    CollectionsAccessDeniedError,
    CollectionsInputError,
    CollectionsOutcomeUnknownError,
    CollectionsRefusedError,
    CollectionsRequest,
    CollectionsTarget,
    RecordError,
    RecordOutcome,
    RecordStatus,
)
from dataloaderpp.core.journal import (
    JobAlreadySubmittedError,
    JobApi,
    JobReason,
    RecoveryAction,
    ResultKind,
)
from dataloaderpp.core.models import JobState, Operation
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.plan_setup import PlanSetup

S = JobState
FIVE = b"Name,Phone\nAnn,555-0100\nBob,555-0101\nCy,555-0102\nDi,555-0103\nEd,555-0104\n"
ID = "003000000000{:03d}AAA"
TARGET = CollectionsTarget(object="Contact", operation=Operation.INSERT, all_or_none=False)
REQUESTS = (
    CollectionsRequest(lineage=(1, 2), body=b"{}"),
    CollectionsRequest(lineage=(3, 4), body=b"{}"),
    CollectionsRequest(lineage=(5,), body=b"{}"),
)


def committed(row: int) -> RecordOutcome:
    return RecordOutcome(row=row, status=RecordStatus.COMMITTED, record_id=ID.format(row))


def failed(row: int, code: str = "REQUIRED_FIELD_MISSING") -> RecordOutcome:
    error = RecordError(status_code=code, fields=("LastName",), message="synthetic message")
    return RecordOutcome(row=row, status=RecordStatus.FAILED, errors=(error,))


def rolled_back(row: int) -> RecordOutcome:
    error = RecordError(status_code="ALL_OR_NONE_OPERATION_ROLLED_BACK")
    return RecordOutcome(row=row, status=RecordStatus.ROLLED_BACK, errors=(error,))


class FakeSink:
    """Answers each request with the next scripted outcome, or raises it."""

    def __init__(self, *answers: tuple[RecordOutcome, ...] | Exception) -> None:
        self.answers = list(answers)
        self.sent: list[CollectionsRequest] = []

    def send(self, target: CollectionsTarget, request: CollectionsRequest) -> BatchOutcome:
        self.sent.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return BatchOutcome(outcomes=answer)


class RunSetup(PlanSetup):
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        super().__init__(tmp_path, logger)
        self.jobs = JobService(
            self.workspaces, self.plans, self.files, now=self.clock, logger=self.logger
        )
        self.plan = self.create()
        self.approve(self.plan)

    def start(self, api: JobApi = JobApi.REST_COLLECTIONS) -> str:
        record = self.jobs.start(
            self.workspace.id, self.plan.id, self.request(), api, active_client=self.client.id
        )
        return record.header.id

    def run(
        self,
        sink: FakeSink,
        job_id: str,
        target: CollectionsTarget = TARGET,
        requests: tuple[CollectionsRequest, ...] = REQUESTS,
    ) -> CollectionsRunResult:
        runner = CollectionsRun(self.jobs, self.plans, sink, logger=self.logger)
        return runner.run(self.workspace.id, job_id, target, requests, active_client=self.client.id)

    def record(self, job_id: str):  # type: ignore[no-untyped-def]
        return self.jobs.get(self.workspace.id, job_id, active_client=self.client.id)

    def result_rows(self, job_id: str, kind: ResultKind) -> list[dict[str, str]]:
        found = [r for r in self.record(job_id).results if r.kind is kind]
        if not found:
            return []
        path = Path(self.workspace.folder) / ARTIFACTS / found[0].artifact_id
        return list(csv.DictReader(io.StringIO(path.read_text("utf-8"))))


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[RunSetup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = RunSetup(tmp_path)
    yield made
    made.close()


def _states(setup: RunSetup, job_id: str) -> list[JobState]:
    return [event.state for event in setup.record(job_id).events]


# Checks before anything is sent


def test_a_bulk_job_is_refused(setup: RunSetup) -> None:
    sink = FakeSink()
    job_id = setup.start(JobApi.BULK_INGEST)
    with pytest.raises(CollectionsInputError, match="not a REST Collections job"):
        setup.run(sink, job_id)
    assert sink.sent == []
    assert _states(setup, job_id) == [S.APPROVED]


def test_an_operation_other_than_the_plans_is_refused(setup: RunSetup) -> None:
    sink = FakeSink()
    job_id = setup.start()
    target = TARGET.model_copy(update={"operation": Operation.UPDATE})
    with pytest.raises(CollectionsInputError, match="plan approved"):
        setup.run(sink, job_id, target)
    assert sink.sent == []
    assert _states(setup, job_id) == [S.APPROVED]


@pytest.mark.parametrize(
    "requests",
    [
        (),
        REQUESTS[:2],
        (*REQUESTS, CollectionsRequest(lineage=(6,), body=b"{}")),
        (*REQUESTS[:2], CollectionsRequest(lineage=(4,), body=b"{}")),
    ],
    ids=["none", "a row missing", "an extra row", "a row twice"],
)
def test_requests_must_cover_every_row_once(
    setup: RunSetup, requests: tuple[CollectionsRequest, ...]
) -> None:
    sink = FakeSink()
    job_id = setup.start()
    with pytest.raises(CollectionsInputError, match="exactly once"):
        setup.run(sink, job_id, requests=requests)
    assert sink.sent == []
    assert _states(setup, job_id) == [S.APPROVED]


def test_a_job_is_sent_only_once(setup: RunSetup) -> None:
    job_id = setup.start()
    setup.run(
        FakeSink((committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)),
        job_id,
    )
    again = FakeSink()
    with pytest.raises(JobAlreadySubmittedError):
        setup.run(again, job_id)
    assert again.sent == []


# All answered


def test_all_committed_succeeds(setup: RunSetup) -> None:
    sink = FakeSink((committed(1), committed(2)), (committed(3), committed(4)), (committed(5),))
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert len(sink.sent) == 3
    assert (result.committed, result.failed, result.unprocessed, result.unknown) == (5, 0, 0, 0)
    assert result.stopped_by is None
    assert result.job.state is S.SUCCEEDED
    assert result.job.remote_job_id == HANDLE_PREFIX + job_id
    assert _states(setup, job_id) == [
        S.APPROVED,
        S.SUBMITTING,
        S.RUNNING,
        S.COLLECTING,
        S.SUCCEEDED,
    ]
    rows = setup.result_rows(job_id, ResultKind.SUCCESS)
    assert [(r["row"], r["record_id"]) for r in rows] == [
        (str(n), ID.format(n)) for n in range(1, 6)
    ]
    assert setup.result_rows(job_id, ResultKind.FAILURE) == []


def test_partial_failure_and_rollback(setup: RunSetup) -> None:
    sink = FakeSink(
        (committed(1), failed(2)),
        (rolled_back(3), failed(4, "INVALID_EMAIL_ADDRESS")),
        (committed(5),),
    )
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert (result.committed, result.failed, result.rolled_back) == (2, 2, 1)
    assert result.job.state is S.PARTIAL
    assert (result.job.succeeded, result.job.failed, result.job.unprocessed) == (2, 3, 0)
    failures = setup.result_rows(job_id, ResultKind.FAILURE)
    assert [(r["row"], r["status"], r["error_codes"]) for r in failures] == [
        ("2", "failed", "REQUIRED_FIELD_MISSING"),
        ("3", "rolled_back", "ALL_OR_NONE_OPERATION_ROLLED_BACK"),
        ("4", "failed", "INVALID_EMAIL_ADDRESS"),
    ]
    assert failures[0]["error_messages"] == "synthetic message"


def test_nothing_saved_fails(setup: RunSetup) -> None:
    sink = FakeSink((failed(1), failed(2)), (failed(3), failed(4)), (failed(5),))
    job_id = setup.start()
    assert setup.run(sink, job_id).job.state is S.FAILED


# Stops


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (CollectionsRefusedError(400, "INVALID_FIELD"), "INVALID_FIELD"),
        (CollectionsRefusedError(404, None), "HTTP_404"),
        (CollectionsAccessDeniedError(401), "HTTP_401"),
    ],
)
def test_a_refusal_stops_the_run(setup: RunSetup, error: Exception, code: str) -> None:
    sink = FakeSink((committed(1), committed(2)), error)
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert len(sink.sent) == 2
    assert result.stopped_by == getattr(error, "code", None)
    assert (result.committed, result.failed, result.unprocessed, result.unknown) == (2, 2, 1, 0)
    assert result.job.state is S.PARTIAL
    failures = setup.result_rows(job_id, ResultKind.FAILURE)
    assert [(r["row"], r["error_codes"]) for r in failures] == [("3", code), ("4", code)]
    unprocessed = setup.result_rows(job_id, ResultKind.UNPROCESSED)
    assert [(r["row"], r["status"]) for r in unprocessed] == [("5", "unprocessed")]


def test_an_unknown_outcome_stops_at_once_and_keeps_what_is_known(setup: RunSetup) -> None:
    lost = CollectionsOutcomeUnknownError("No answer came back.")
    sink = FakeSink((committed(1), failed(2)), lost)
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert len(sink.sent) == 2
    assert result.stopped_by == "collections_outcome_unknown"
    assert (result.committed, result.failed, result.unprocessed, result.unknown) == (1, 1, 1, 2)
    assert result.job.state is S.UNKNOWN
    events = setup.record(job_id).events
    assert [e.state for e in events] == [
        S.APPROVED,
        S.SUBMITTING,
        S.UNKNOWN,
        S.COLLECTING,
        S.UNKNOWN,
    ]
    assert events[2].reason is JobReason.RESPONSE_LOST
    assert events[3].reason is JobReason.RECONCILE_STARTED
    assert [r["row"] for r in setup.result_rows(job_id, ResultKind.SUCCESS)] == ["1"]
    assert [r["row"] for r in setup.result_rows(job_id, ResultKind.FAILURE)] == ["2"]
    assert [r["row"] for r in setup.result_rows(job_id, ResultKind.UNPROCESSED)] == ["5"]


def test_an_unknown_outcome_on_the_first_request(setup: RunSetup) -> None:
    sink = FakeSink(CollectionsOutcomeUnknownError("lost"))
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert len(sink.sent) == 1
    assert (result.committed, result.unprocessed, result.unknown) == (0, 3, 2)
    assert result.job.state is S.UNKNOWN


def test_an_answer_for_other_rows_is_unknown(setup: RunSetup) -> None:
    sink = FakeSink((committed(2), committed(1)))
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert result.unknown == 2
    assert result.job.state is S.UNKNOWN


def test_a_body_refused_before_sending_leaves_its_rows_unprocessed(setup: RunSetup) -> None:
    sink = FakeSink(
        (committed(1), committed(2)), CollectionsInputError("The request body is not a body.")
    )
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert (result.committed, result.unprocessed, result.unknown) == (2, 3, 0)
    assert result.stopped_by == "collections_input_invalid"
    assert result.job.state is S.PARTIAL


def test_a_crash_while_sending_recovers_as_unknown(setup: RunSetup) -> None:
    class Crash(Exception):
        pass

    sink = FakeSink((committed(1), committed(2)), Crash())
    job_id = setup.start()
    with pytest.raises(Crash):
        setup.run(sink, job_id)
    assert _states(setup, job_id)[-1] is S.SUBMITTING
    items = setup.jobs.recover(setup.workspace.id, active_client=setup.client.id)
    assert [(i.job.id, i.job.state, i.action) for i in items] == [
        (job_id, S.UNKNOWN, RecoveryAction.RECONCILE)
    ]
    with pytest.raises(JobAlreadySubmittedError):
        setup.run(FakeSink(), job_id)


def test_log_has_ids_counts_and_codes_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("test.collections")
    configure_logging(stream, Redactor(), logger=logger)
    made = RunSetup(tmp_path, logger)
    try:
        job_id = made.start()
        made.run(
            FakeSink((committed(1), failed(2)), CollectionsRefusedError(400, "INVALID_FIELD")),
            job_id,
        )
    finally:
        made.close()
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    mine = [line for line in lines if line["event"].startswith("collections.")]
    assert [line["event"] for line in mine] == [
        "collections.answered",
        "collections.stopped",
        "collections.finished",
    ]
    assert mine[0]["fields"] == {
        "job_id": job_id,
        "request": 1,
        "records": 2,
        "committed": 1,
        "failed": 1,
        "rolled_back": 0,
    }
    assert mine[1]["fields"]["reason"] == "collections_refused"
    assert mine[2]["fields"]["state"] == "Partial"
    assert "synthetic message" not in stream.getvalue()
