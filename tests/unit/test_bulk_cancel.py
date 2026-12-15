"""INT-042: a Bulk job whose journal says Cancel requested is aborted at Salesforce on the
next status check, once, then watched until it ends and collected as usual; nothing is
sent again (§11.2, §11.3, GUI-04)."""

from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.core.bulk_ingest import IngestJobState, IngestNoAnswerError, IngestRefusedError
from dataloaderpp.core.journal import JobReason
from dataloaderpp.core.models import JobState
from tests.unit.test_bulk_ingest_run import FIVE, TARGET, UPLOAD, FakeSink, RunSetup, job

S = JobState
R = IngestJobState


class CancelWhileWaiting:
    """Asks for the cancel during the run's first wait, as the Jobs page would."""

    def __init__(self, setup: RunSetup, job_id: str) -> None:
        self.setup = setup
        self.job_id = job_id
        self.asked = False

    def __call__(self, seconds: float) -> None:
        self.setup.waits.sleep(seconds)
        if not self.asked:
            self.asked = True
            self.setup.jobs.request_cancel(
                self.setup.workspace.id, self.job_id, active_client=self.setup.client.id
            )


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[RunSetup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = RunSetup(tmp_path)
    yield made
    made.close()


def _run_with_cancel(setup: RunSetup, sink: FakeSink) -> tuple[str, object]:
    job_id = setup.start()
    runner = setup.runner(sink)
    runner._sleep = CancelWhileWaiting(setup, job_id)
    result = runner.run(setup.workspace.id, job_id, TARGET, UPLOAD, active_client=setup.client.id)
    return job_id, result


def test_cancel_requested_while_watching_aborts_once_then_collects(setup: RunSetup) -> None:
    sink = FakeSink(status=[job(R.IN_PROGRESS)], abort=[job(R.ABORTED, 3, 1)])
    job_id, result = _run_with_cancel(setup, sink)
    assert sink.names().count("abort") == 1
    assert sink.names().count("create") == 1
    assert sink.names().index("abort") < sink.names().index("results")
    states = [event.state for event in setup.record(job_id).events]
    assert states[-4:-1] == [S.RUNNING, S.CANCEL_REQUESTED, S.COLLECTING]
    assert result.remote_state is R.ABORTED  # type: ignore[attr-defined]
    assert setup.record(job_id).last.state in (S.PARTIAL, S.FAILED, S.SUCCEEDED)


def test_a_failed_abort_keeps_watching_until_the_job_ends(setup: RunSetup) -> None:
    sink = FakeSink(
        status=[job(R.IN_PROGRESS), job(R.JOB_COMPLETE, 5, 1)],
        abort=[IngestRefusedError(400, "INVALIDJOBSTATE")],
    )
    job_id, result = _run_with_cancel(setup, sink)
    assert sink.names().count("abort") == 1
    assert sink.names().count("status") == 2
    assert result.remote_state is R.JOB_COMPLETE  # type: ignore[attr-defined]
    assert setup.record(job_id).last.state is S.PARTIAL


def test_no_cancel_means_no_abort(setup: RunSetup) -> None:
    sink = FakeSink(status=[job(R.IN_PROGRESS), job(R.JOB_COMPLETE, 5, 1)])
    job_id = setup.start()
    setup.run(sink, job_id)
    assert "abort" not in sink.names()


def test_resume_a_job_whose_cancel_was_asked_while_away(setup: RunSetup) -> None:
    job_id = setup.start()
    with pytest.raises(IngestNoAnswerError):
        setup.run(FakeSink(status=[IngestNoAnswerError()]), job_id)
    setup.jobs.request_cancel(setup.workspace.id, job_id, active_client=setup.client.id)
    later = FakeSink(status=[job(R.IN_PROGRESS)], abort=[job(R.ABORTED, 3, 1)])
    setup.resume(later, job_id)
    assert later.names()[:2] == ["status", "abort"]
    assert "create" not in later.names()
    reasons = [event.reason for event in setup.record(job_id).events]
    assert JobReason.CANCEL_REQUESTED in reasons
    assert setup.record(job_id).last.state in (S.PARTIAL, S.FAILED, S.SUCCEEDED)
