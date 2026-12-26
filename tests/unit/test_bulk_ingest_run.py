"""INT-038: BulkIngestRun creates, uploads, closes, watches and collects one approved Bulk
2.0 ingest job, keeping the journal up to date and never sending twice (§9.3, §11.2, T-09).
A fake sink stands in for Salesforce; waits run on a fake clock."""

import csv
import io
import json
import logging
import tracemalloc
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import BulkIngestRun, IngestRunResult, JobService
from dataloaderpp.core.bulk_ingest import (
    IngestAccessDeniedError,
    IngestInputError,
    IngestJob,
    IngestJobState,
    IngestNoAnswerError,
    IngestPolicy,
    IngestRefusedError,
    IngestResultTooLargeError,
    IngestStillRunningError,
    IngestTarget,
    IngestUpload,
    JobDiagnostics,
)
from dataloaderpp.core.journal import JobAlreadySubmittedError, JobApi, JobReason, ResultKind
from dataloaderpp.core.models import JobState
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS, TMP
from tests.plan_setup import PlanSetup

S = JobState
R = IngestJobState
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bulk_ingest"
FIVE = b"Name,Phone\nAnn,555-0100\nBob,555-0101\nCy,555-0102\nDi,555-0103\nEd,555-0104\n"
REMOTE = "7505g00000ABCDEAAA"
TARGET = IngestTarget.from_properties(
    {
        "object": "Contact",
        "operation": "insert",
        "contentType": "CSV",
        "columnDelimiter": "COMMA",
        "lineEnding": "LF",
    }
)
DATA = b"LastName,Email\nAnn,a@x.invalid\nBob,b@x.invalid\nCy,c@x.invalid\nDi,d@x.invalid\nEd,e@x.invalid\n"
UPLOAD = IngestUpload(lineage=(1, 2, 3, 4, 5), data=DATA)
POLICY = IngestPolicy(first_poll_seconds=1, max_poll_seconds=5, timeout_seconds=10)
SUCCESS = (FIXTURES / "success.csv").read_bytes()
FAILED = (FIXTURES / "failed.csv").read_bytes()
NONE_LEFT = (FIXTURES / "unprocessed.csv").read_bytes()
ALL_FIVE = b'"sf__Id","sf__Created",LastName,Email\n' + b"".join(
    f'"00300000000000{n}AAA","true",N{n},n{n}@x.invalid\n'.encode() for n in range(1, 6)
)
LEFT_FIVE = b"LastName,Email\n" + b"".join(f"N{n},n{n}@x.invalid\n".encode() for n in range(1, 6))


def job(state: IngestJobState, processed: int = 0, failed: int = 0) -> IngestJob:
    return IngestJob(id=REMOTE, state=state, processed=processed, failed=failed)


Answer = IngestJob | Exception | None


class FakeSink:
    """Answers each call with the next scripted answer for that call, or raises it."""

    def __init__(
        self,
        *,
        create: list[Answer] | None = None,
        upload: list[Answer] | None = None,
        close: list[Answer] | None = None,
        abort: list[Answer] | None = None,
        status: list[Answer] | None = None,
        results: dict[ResultKind, list[bytes | Exception]] | None = None,
    ) -> None:
        self.answers: dict[str, list[Answer]] = {
            "create": create if create is not None else [job(R.OPEN)],
            "upload": upload if upload is not None else [None],
            "close": close if close is not None else [job(R.UPLOAD_COMPLETE)],
            "abort": abort if abort is not None else [job(R.ABORTED)],
            "status": status if status is not None else [job(R.JOB_COMPLETE, 5, 1)],
        }
        self.files = (
            results
            if results is not None
            else {
                ResultKind.SUCCESS: [SUCCESS],
                ResultKind.FAILURE: [FAILED],
                ResultKind.UNPROCESSED: [NONE_LEFT],
            }
        )
        self.calls: list[tuple[str, object]] = []
        self.delete_error: Exception | None = None

    def _next(self, name: str, argument: object) -> Answer:
        self.calls.append((name, argument))
        answer = self.answers[name].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def create(self, target: IngestTarget) -> IngestJob:
        answer = self._next("create", target.object)
        assert isinstance(answer, IngestJob)
        return answer

    def upload(self, job_id: str, data: bytes) -> None:
        self._next("upload", job_id)

    def close(self, job_id: str) -> IngestJob:
        answer = self._next("close", job_id)
        assert isinstance(answer, IngestJob)
        return answer

    def abort(self, job_id: str) -> IngestJob:
        answer = self._next("abort", job_id)
        assert isinstance(answer, IngestJob)
        return answer

    def status(self, job_id: str) -> IngestJob:
        answer = self._next("status", job_id)
        assert isinstance(answer, IngestJob)
        return answer

    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        dest.write_bytes(self._result(job_id, kind))

    def delete(self, job_id: str) -> None:
        self.calls.append(("delete", job_id))
        refusal = self.delete_error
        if refusal is not None:
            raise refusal

    def _result(self, job_id: str, kind: ResultKind) -> bytes:
        self.calls.append(("results", kind))
        answer = self.files[kind].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


class Waits:
    """A monotonic clock that only moves when the run sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class RunSetup(PlanSetup):
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        super().__init__(tmp_path, logger)
        self.jobs = JobService(
            self.workspaces, self.plans, self.files, now=self.clock, logger=self.logger
        )
        self.plan = self.create()
        self.approve(self.plan)
        self.waits = Waits()

    def start(self, api: JobApi = JobApi.BULK_INGEST) -> str:
        record = self.jobs.start(
            self.workspace.id, self.plan.id, self.request(), api, active_client=self.client.id
        )
        return record.header.id

    def runner(self, sink: FakeSink) -> BulkIngestRun:
        return BulkIngestRun(
            self.jobs,
            self.plans,
            sink,
            policy=POLICY,
            sleep=self.waits.sleep,
            clock=self.waits.clock,
            logger=self.logger,
            delete_after=self.delete_after,
        )

    #: INT-128: whether the run deletes the ended job at Salesforce; off unless a test sets it.
    delete_after: Callable[[str, str | None], bool] | None = None

    def run(
        self,
        sink: FakeSink,
        job_id: str,
        target: IngestTarget = TARGET,
        upload: IngestUpload = UPLOAD,
    ) -> IngestRunResult:
        return self.runner(sink).run(
            self.workspace.id, job_id, target, upload, active_client=self.client.id
        )

    def resume(self, sink: FakeSink, job_id: str) -> IngestRunResult:
        return self.runner(sink).resume(
            self.workspace.id, job_id, TARGET, active_client=self.client.id
        )

    def record(self, job_id: str):  # type: ignore[no-untyped-def]
        return self.jobs.get(self.workspace.id, job_id, active_client=self.client.id)

    def stored(self, job_id: str) -> dict[ResultKind, bytes]:
        folder = Path(self.workspace.folder) / ARTIFACTS
        return {r.kind: (folder / r.artifact_id).read_bytes() for r in self.record(job_id).results}


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[RunSetup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = RunSetup(tmp_path)
    yield made
    made.close()


def _states(setup: RunSetup, job_id: str) -> list[JobState]:
    return [event.state for event in setup.record(job_id).events]


def _reasons(setup: RunSetup, job_id: str) -> list[JobReason]:
    return [event.reason for event in setup.record(job_id).events]


NOT_STARTED = [S.APPROVED, S.SUBMITTING, S.RUNNING, S.COLLECTING, S.FAILED]
FINISHED = [S.APPROVED, S.SUBMITTING, S.RUNNING, S.COLLECTING, S.PARTIAL]


# Checks before anything is sent


def test_a_collections_job_is_refused(setup: RunSetup) -> None:
    sink = FakeSink()
    job_id = setup.start(JobApi.REST_COLLECTIONS)
    with pytest.raises(IngestInputError, match="not a Bulk ingest job"):
        setup.run(sink, job_id)
    assert sink.calls == []
    assert _states(setup, job_id) == [S.APPROVED]


def test_an_operation_other_than_the_plans_is_refused(setup: RunSetup) -> None:
    sink = FakeSink()
    job_id = setup.start()
    target = IngestTarget.from_properties(TARGET.properties() | {"operation": "update"})
    with pytest.raises(IngestInputError, match="plan approved"):
        setup.run(sink, job_id, target)
    assert sink.calls == []
    assert _states(setup, job_id) == [S.APPROVED]


@pytest.mark.parametrize(
    "lineage",
    [(1, 2, 3, 4), (1, 2, 3, 4, 5, 6), (1, 2, 3, 4, 4)],
    ids=["a row missing", "an extra row", "a row twice"],
)
def test_upload_must_cover_every_row_once(setup: RunSetup, lineage: tuple[int, ...]) -> None:
    sink = FakeSink()
    job_id = setup.start()
    with pytest.raises((IngestInputError, ValueError)):
        setup.run(sink, job_id, upload=IngestUpload(lineage=lineage, data=DATA))
    assert sink.calls == []
    assert _states(setup, job_id) == [S.APPROVED]


def test_upload_must_fit_the_target(setup: RunSetup) -> None:
    sink = FakeSink()
    job_id = setup.start()
    data = b"Id,LastName\n" + b"".join(f"0030000000000{n}0AAA,N{n}\n".encode() for n in range(1, 6))
    with pytest.raises(IngestInputError, match="carries a record ID"):
        setup.run(sink, job_id, upload=IngestUpload(lineage=UPLOAD.lineage, data=data))
    assert sink.calls == []
    assert _states(setup, job_id) == [S.APPROVED]


def test_a_plan_needing_more_than_one_job_is_refused(
    setup: RunSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dataloaderpp.core.bulk_ingest.MAX_UPLOAD_BYTES", 20)
    sink = FakeSink()
    job_id = setup.start()
    with pytest.raises(IngestInputError, match="larger"):
        setup.run(sink, job_id)
    assert sink.calls == []


def test_a_job_is_sent_only_once(setup: RunSetup) -> None:
    job_id = setup.start()
    setup.run(FakeSink(), job_id)
    again = FakeSink()
    with pytest.raises(JobAlreadySubmittedError):
        setup.run(again, job_id)
    assert again.calls == []


# The whole way through


def test_partial_job_keeps_salesforce_files(setup: RunSetup) -> None:
    sink = FakeSink(status=[job(R.IN_PROGRESS, 2), job(R.JOB_COMPLETE, 5, 1)])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names() == [
        "create",
        "upload",
        "close",
        "status",
        "status",
        "results",
        "results",
        "results",
    ]
    assert setup.waits.slept == [1, 2]
    assert (result.succeeded, result.failed, result.unprocessed) == (4, 1, 0)
    assert (result.remote_job_id, result.remote_state, result.stopped_by) == (
        REMOTE,
        R.JOB_COMPLETE,
        None,
    )
    assert result.job.state is S.PARTIAL
    assert result.job.remote_job_id == REMOTE
    assert _states(setup, job_id) == FINISHED
    assert setup.stored(job_id) == {ResultKind.SUCCESS: SUCCESS, ResultKind.FAILURE: FAILED}
    rows = {r.kind: r.rows for r in setup.record(job_id).results}
    assert rows == {ResultKind.SUCCESS: 4, ResultKind.FAILURE: 1}


def test_all_saved_succeeds(setup: RunSetup) -> None:
    sink = FakeSink(
        status=[job(R.JOB_COMPLETE, 5)],
        results={
            ResultKind.SUCCESS: [ALL_FIVE],
            ResultKind.FAILURE: [b'"sf__Id","sf__Error",LastName,Email\n'],
            ResultKind.UNPROCESSED: [NONE_LEFT],
        },
    )
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert result.job.state is S.SUCCEEDED
    assert (result.job.succeeded, result.job.failed, result.job.unprocessed) == (5, 0, 0)


@pytest.mark.parametrize("remote", [R.FAILED, R.ABORTED])
def test_a_job_salesforce_ended_is_collected(setup: RunSetup, remote: IngestJobState) -> None:
    sink = FakeSink(
        status=[job(remote)],
        results={
            ResultKind.SUCCESS: [b""],
            ResultKind.FAILURE: [b""],
            ResultKind.UNPROCESSED: [LEFT_FIVE],
        },
    )
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert result.remote_state is remote
    assert result.job.state is S.FAILED
    assert (result.succeeded, result.failed, result.unprocessed) == (0, 0, 5)
    assert setup.stored(job_id) == {ResultKind.UNPROCESSED: LEFT_FIVE}
    assert "abort" not in sink.names()


def test_counts_that_do_not_add_up_end_unknown(setup: RunSetup) -> None:
    sink = FakeSink(
        results={
            ResultKind.SUCCESS: [SUCCESS],
            ResultKind.FAILURE: [b""],
            ResultKind.UNPROCESSED: [NONE_LEFT],
        }
    )
    job_id = setup.start()
    assert setup.run(sink, job_id).job.state is S.UNKNOWN


# Before the upload is complete nothing is saved


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (IngestRefusedError(400, "INVALIDJOB"), JobReason.SUBMIT_REFUSED),
        (IngestAccessDeniedError(403), JobReason.SUBMIT_REFUSED),
        (IngestNoAnswerError(), JobReason.RESPONSE_LOST),
    ],
)
def test_create_that_fails_ends_failed_with_every_row_unprocessed(
    setup: RunSetup, error: Exception, reason: JobReason
) -> None:
    sink = FakeSink(create=[error])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names() == ["create"]
    assert result.job.state is S.FAILED
    assert (result.succeeded, result.failed, result.unprocessed) == (0, 0, 5)
    assert result.remote_job_id is None
    assert result.stopped_by == getattr(error, "code", None)
    assert _states(setup, job_id) == [S.APPROVED, S.SUBMITTING, S.UNKNOWN, S.COLLECTING, S.FAILED]
    assert _reasons(setup, job_id)[2] is reason
    left = csv.DictReader(io.StringIO(setup.stored(job_id)[ResultKind.UNPROCESSED].decode()))
    assert [(r["row"], r["status"]) for r in left] == [(str(n), "unprocessed") for n in range(1, 6)]


@pytest.mark.parametrize(
    "error",
    [IngestRefusedError(400, None), IngestAccessDeniedError(401), IngestNoAnswerError()],
)
def test_upload_that_fails_aborts_and_ends_failed(setup: RunSetup, error: Exception) -> None:
    sink = FakeSink(upload=[error])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names() == ["create", "upload", "abort"]
    assert result.job.state is S.FAILED
    assert result.unprocessed == 5
    assert result.remote_state is R.ABORTED
    assert _states(setup, job_id) == NOT_STARTED
    assert list(setup.stored(job_id)) == [ResultKind.UNPROCESSED]


def test_abort_that_fails_still_ends_failed(setup: RunSetup) -> None:
    sink = FakeSink(upload=[IngestNoAnswerError()], abort=[IngestNoAnswerError()])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert result.job.state is S.FAILED
    assert result.remote_state is None


@pytest.mark.parametrize(
    "error", [IngestRefusedError(400, "INVALIDJOB"), IngestAccessDeniedError(403)]
)
def test_close_that_is_refused_aborts(setup: RunSetup, error: Exception) -> None:
    sink = FakeSink(close=[error])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names() == ["create", "upload", "close", "abort"]
    assert result.job.state is S.FAILED
    assert _states(setup, job_id) == NOT_STARTED


def test_unanswered_close_with_the_job_still_open_aborts(setup: RunSetup) -> None:
    sink = FakeSink(close=[IngestNoAnswerError()], status=[job(R.OPEN)])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names() == ["create", "upload", "close", "status", "abort"]
    assert result.job.state is S.FAILED
    assert result.unprocessed == 5


def test_unanswered_close_with_the_job_started_is_watched(setup: RunSetup) -> None:
    sink = FakeSink(
        close=[IngestNoAnswerError()],
        status=[job(R.IN_PROGRESS), job(R.JOB_COMPLETE, 5, 1)],
    )
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names()[:6] == ["create", "upload", "close", "status", "status", "results"]
    assert "abort" not in sink.names()
    assert result.job.state is S.PARTIAL
    assert setup.waits.slept == [1]


# Waiting


def test_wait_that_runs_out_leaves_the_job_running(setup: RunSetup) -> None:
    sink = FakeSink(status=[job(R.IN_PROGRESS)] * 5)
    job_id = setup.start()
    with pytest.raises(IngestStillRunningError):
        setup.run(sink, job_id)
    assert setup.waits.slept == [1, 2, 4]
    assert "abort" not in sink.names()
    assert setup.record(job_id).job.state is S.RUNNING
    assert setup.record(job_id).job.remote_job_id == REMOTE


def test_status_without_an_answer_leaves_the_job_running(setup: RunSetup) -> None:
    sink = FakeSink(status=[job(R.IN_PROGRESS), IngestNoAnswerError()])
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(sink, job_id)
    assert "abort" not in sink.names()
    assert setup.record(job_id).job.state is S.RUNNING


def test_resume_a_running_job(setup: RunSetup) -> None:
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(FakeSink(status=[IngestNoAnswerError()]), job_id)
    later = FakeSink(status=[job(R.IN_PROGRESS), job(R.JOB_COMPLETE, 5, 1)])
    result = setup.resume(later, job_id)
    assert later.names()[:2] == ["status", "status"]
    assert "create" not in later.names()
    assert "upload" not in later.names()
    assert result.job.state is S.PARTIAL
    assert _states(setup, job_id) == FINISHED


def test_resume_a_job_that_finished_while_away(setup: RunSetup) -> None:
    job_id = setup.start()
    with pytest.raises(IngestStillRunningError):
        setup.run(FakeSink(status=[job(R.IN_PROGRESS)] * 5), job_id)
    later = FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)])
    assert setup.resume(later, job_id).job.state is S.PARTIAL
    assert later.names()[0] == "status"


# Collecting


def test_collection_that_stops_halfway_resumes_without_duplicates(setup: RunSetup) -> None:
    sink = FakeSink(
        results={
            ResultKind.SUCCESS: [SUCCESS],
            ResultKind.FAILURE: [IngestNoAnswerError()],
            ResultKind.UNPROCESSED: [NONE_LEFT],
        }
    )
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(sink, job_id)
    assert setup.record(job_id).job.state is S.COLLECTING
    assert list(setup.stored(job_id)) == [ResultKind.SUCCESS]
    later = FakeSink(
        results={
            ResultKind.SUCCESS: [],
            ResultKind.FAILURE: [FAILED],
            ResultKind.UNPROCESSED: [NONE_LEFT],
        }
    )
    result = setup.resume(later, job_id)
    assert later.calls == [("results", ResultKind.FAILURE), ("results", ResultKind.UNPROCESSED)]
    assert result.job.state is S.PARTIAL
    assert (result.succeeded, result.failed) == (4, 1)
    assert len(setup.record(job_id).results) == 2


def test_result_too_large_leaves_the_job_collecting(setup: RunSetup) -> None:
    sink = FakeSink(
        results={
            ResultKind.SUCCESS: [IngestResultTooLargeError()],
            ResultKind.FAILURE: [],
            ResultKind.UNPROCESSED: [],
        }
    )
    job_id = setup.start()
    with pytest.raises(IngestResultTooLargeError):
        setup.run(sink, job_id)
    assert setup.record(job_id).job.state is S.COLLECTING


def test_unreadable_result_file_leaves_the_job_collecting(setup: RunSetup) -> None:
    sink = FakeSink(
        results={
            ResultKind.SUCCESS: [b'a,b\nx,"open\n'],
            ResultKind.FAILURE: [],
            ResultKind.UNPROCESSED: [],
        }
    )
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(sink, job_id)
    assert setup.record(job_id).job.state is S.COLLECTING
    assert setup.record(job_id).results == ()


# Resume refuses what it cannot continue


def test_resume_refuses_a_job_never_sent(setup: RunSetup) -> None:
    sink = FakeSink()
    job_id = setup.start()
    with pytest.raises(IngestInputError, match="Running or Collecting"):
        setup.resume(sink, job_id)
    assert sink.calls == []


def test_resume_refuses_a_finished_job(setup: RunSetup) -> None:
    job_id = setup.start()
    setup.run(FakeSink(), job_id)
    with pytest.raises(IngestInputError, match="Running or Collecting"):
        setup.resume(FakeSink(), job_id)


def test_resume_refuses_a_collections_job(setup: RunSetup) -> None:
    job_id = setup.start(JobApi.REST_COLLECTIONS)
    with pytest.raises(IngestInputError, match="not a Bulk ingest job"):
        setup.resume(FakeSink(), job_id)


def test_resume_refuses_collecting_without_a_salesforce_job(setup: RunSetup) -> None:
    job_id = setup.start()
    setup.jobs.begin_submit(setup.workspace.id, job_id, active_client=setup.client.id)
    setup.jobs.response_lost(setup.workspace.id, job_id, active_client=setup.client.id)
    setup.jobs.collecting(setup.workspace.id, job_id, active_client=setup.client.id)
    with pytest.raises(IngestInputError, match="no Salesforce job"):
        setup.resume(FakeSink(), job_id)


# Logs


def test_log_events_carry_ids_states_and_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("tests.bulk_ingest_run")
    configure_logging(stream, Redactor(), logger=logger)
    made = RunSetup(tmp_path, logger)
    try:
        job_id = made.start()
        made.run(FakeSink(status=[job(R.IN_PROGRESS), job(R.JOB_COMPLETE, 5, 1)]), job_id)
    finally:
        made.close()
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    events = [line["event"] for line in lines if line["event"].startswith("bulk_ingest.")]
    assert events == [
        "bulk_ingest.created",
        "bulk_ingest.uploaded",
        "bulk_ingest.closed",
        "bulk_ingest.ended",
        "bulk_ingest.finished",
    ]
    finished = next(line for line in lines if line["event"] == "bulk_ingest.finished")
    assert finished["fields"]["state"] == S.PARTIAL.value
    assert finished["fields"]["succeeded"] == 4
    assert finished["fields"]["remote_job_id"] == REMOTE


# Result files stream to the workspace and are stored from disk (INT-122)


def _tmp_files(setup: RunSetup) -> list[Path]:
    return sorted((Path(setup.workspace.folder) / TMP).glob("*"))


def test_result_files_are_stored_from_disk_and_leave_no_scratch(
    setup: RunSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("A Bulk result file was stored from memory.")

    monkeypatch.setattr(JobService, "store_result", refuse)
    sink = FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)])
    job_id = setup.start()
    setup.run(sink, job_id)
    assert setup.stored(job_id) == {ResultKind.SUCCESS: SUCCESS, ResultKind.FAILURE: FAILED}
    assert _tmp_files(setup) == []


def test_an_unreadable_result_file_leaves_no_scratch(setup: RunSetup) -> None:
    sink = FakeSink(
        results={
            ResultKind.SUCCESS: [b'a,b\nx,"open\n'],
            ResultKind.FAILURE: [],
            ResultKind.UNPROCESSED: [],
        }
    )
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(sink, job_id)
    assert _tmp_files(setup) == []


class StreamingSink(FakeSink):
    """Writes a large success file in pieces, so the test itself holds little in memory."""

    def __init__(self, rows: int) -> None:
        super().__init__(status=[job(R.JOB_COMPLETE, 5)])
        self.rows = rows

    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        self.calls.append(("results", kind))
        with dest.open("wb") as out:
            if kind is ResultKind.SUCCESS:
                out.write(b'"sf__Id","sf__Created",LastName,Email\r\n')
                row = b'"003000000000001AAA","true",Synthetic,synthetic@example.invalid\r\n'
                for _ in range(self.rows // 10_000):
                    out.write(row * 10_000)
            elif kind is ResultKind.FAILURE:
                out.write(b'"sf__Id","sf__Error",LastName,Email\r\n')
            else:
                out.write(b"LastName,Email\r\n")


def test_an_80_mb_result_file_is_kept_with_flat_memory(setup: RunSetup) -> None:
    rows = 1_200_000  # about 80 MB, past the 64 MiB reply cap
    sink = StreamingSink(rows)
    job_id = setup.start()
    tracemalloc.start()
    try:
        setup.run(sink, job_id)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    kept = {r.kind: r.rows for r in setup.record(job_id).results}
    assert kept == {ResultKind.SUCCESS: rows}
    size = (
        (Path(setup.workspace.folder) / ARTIFACTS / setup.record(job_id).results[0].artifact_id)
        .stat()
        .st_size
    )
    assert size > 64 * 1024 * 1024
    assert peak < 50 * 1024 * 1024
    assert _tmp_files(setup) == []


# INT-124: what Salesforce said about how the job ran is kept with the job


def test_a_finished_job_keeps_its_diagnosis(setup: RunSetup) -> None:
    ended = IngestJob(
        id=REMOTE,
        state=R.FAILED,
        processed=5,
        failed=1,
        diagnostics=JobDiagnostics(
            error_message="InvalidBatch : Field name not found : Synthetic_Field__c",
            retries=12,
            total_processing_ms=5000,
            api_active_processing_ms=3000,
            apex_processing_ms=2000,
            job_type="V2Ingest",
            concurrency_mode="Parallel",
        ),
    )
    job_id = setup.start()
    setup.run(FakeSink(status=[ended]), job_id)
    scope = {"active_client": setup.client.id}
    diagnosis = setup.jobs.diagnosis(setup.workspace.id, job_id, **scope)
    assert diagnosis is not None
    assert (diagnosis.retries, diagnosis.total_processing_ms) == (12, 5000)
    assert (diagnosis.apex_processing_ms, diagnosis.job_type) == (2000, "V2Ingest")
    assert diagnosis.message_artifact_id is not None
    message = setup.jobs.diagnosis_message(setup.workspace.id, job_id, **scope)
    assert message == "InvalidBatch : Field name not found : Synthetic_Field__c"


def test_a_job_salesforce_says_nothing_about_keeps_a_blank_diagnosis(setup: RunSetup) -> None:
    job_id = setup.start()
    setup.run(FakeSink(), job_id)
    scope = {"active_client": setup.client.id}
    diagnosis = setup.jobs.diagnosis(setup.workspace.id, job_id, **scope)
    assert diagnosis is not None
    assert diagnosis.retries is None
    assert diagnosis.message_artifact_id is None
    assert setup.jobs.diagnosis_message(setup.workspace.id, job_id, **scope) is None


def test_a_resumed_job_keeps_the_first_diagnosis(setup: RunSetup) -> None:
    job_id = setup.start()
    setup.run(FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)]), job_id)
    scope = {"active_client": setup.client.id}
    setup.jobs.record_diagnosis(setup.workspace.id, job_id, JobDiagnostics(retries=99), **scope)
    diagnosis = setup.jobs.diagnosis(setup.workspace.id, job_id, **scope)
    assert diagnosis is not None
    assert diagnosis.retries is None


# INT-128: delete the job's data at Salesforce once the results are kept


def _deleting(setup: RunSetup, asked: list[tuple[str, str | None]]) -> None:
    def on(workspace_id: str, client: str | None) -> bool:
        asked.append((workspace_id, client))
        return True

    setup.delete_after = on


def test_with_the_setting_on_the_job_is_deleted_after_the_results_are_kept(
    setup: RunSetup,
) -> None:
    asked: list[tuple[str, str | None]] = []
    _deleting(setup, asked)
    sink = FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)])
    job_id = setup.start()
    result = setup.run(sink, job_id)
    assert sink.names() == ["create", "upload", "close", "status", *["results"] * 3, "delete"]
    assert sink.calls[-1] == ("delete", REMOTE)
    assert result.remote_deleted is True
    assert result.job.state is S.PARTIAL
    assert _states(setup, job_id) == FINISHED
    assert asked == [(setup.workspace.id, setup.client.id)]


def test_with_the_setting_off_nothing_is_deleted(setup: RunSetup) -> None:
    setup.delete_after = lambda _workspace, _client: False
    sink = FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)])
    result = setup.run(sink, setup.start())
    assert "delete" not in sink.names()
    assert result.remote_deleted is None


def test_no_setting_at_all_deletes_nothing(setup: RunSetup) -> None:
    sink = FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)])
    result = setup.run(sink, setup.start())
    assert "delete" not in sink.names()
    assert result.remote_deleted is None


@pytest.mark.parametrize(
    "error",
    [IngestRefusedError(404, "NOT_FOUND"), IngestNoAnswerError(), IngestAccessDeniedError(403)],
)
def test_a_failed_delete_is_a_warning_and_the_run_stands(
    setup: RunSetup, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    _deleting(setup, [])
    sink = FakeSink(status=[job(R.JOB_COMPLETE, 5, 1)])
    sink.delete_error = error
    job_id = setup.start()
    with caplog.at_level(logging.WARNING):
        result = setup.run(sink, job_id)
    assert result.remote_deleted is False
    assert result.job.state is S.PARTIAL
    assert _states(setup, job_id) == FINISHED
    assert any("bulk_ingest.delete_failed" in r.getMessage() for r in caplog.records)


def test_a_collection_that_stops_halfway_deletes_nothing_until_every_file_is_kept(
    setup: RunSetup,
) -> None:
    _deleting(setup, [])
    sink = FakeSink(
        status=[job(R.JOB_COMPLETE, 5, 1)],
        results={
            ResultKind.SUCCESS: [SUCCESS],
            ResultKind.FAILURE: [IngestNoAnswerError()],
            ResultKind.UNPROCESSED: [NONE_LEFT],
        },
    )
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(sink, job_id)
    assert "delete" not in sink.names()
    again = FakeSink(results={ResultKind.FAILURE: [FAILED], ResultKind.UNPROCESSED: [NONE_LEFT]})
    result = setup.resume(again, job_id)
    assert again.names() == ["results", "results", "delete"]
    assert result.remote_deleted is True


def test_a_job_aborted_before_it_ran_is_deleted(setup: RunSetup) -> None:
    _deleting(setup, [])
    sink = FakeSink(upload=[IngestNoAnswerError()])
    result = setup.run(sink, setup.start())
    assert sink.names() == ["create", "upload", "abort", "delete"]
    assert result.remote_deleted is True


def test_a_job_whose_abort_failed_is_not_deleted(setup: RunSetup) -> None:
    _deleting(setup, [])
    sink = FakeSink(upload=[IngestNoAnswerError()], abort=[IngestNoAnswerError()])
    result = setup.run(sink, setup.start())
    assert "delete" not in sink.names()
    assert result.remote_deleted is None


def test_a_job_that_was_never_created_asks_nothing(setup: RunSetup) -> None:
    asked: list[tuple[str, str | None]] = []
    _deleting(setup, asked)
    sink = FakeSink(create=[IngestRefusedError(400, "INVALIDJOB")])
    result = setup.run(sink, setup.start())
    assert "delete" not in sink.names()
    assert asked == []
    assert result.remote_deleted is None
