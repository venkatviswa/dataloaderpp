"""INT-036: JobService keeps the journal for one job through the §11.2 diagram, stores
result files under the interim storage rule (§18.2) and recovers after a forced stop
without ever resubmitting (T-09)."""

import io
import json
import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.jobs import JobService, RecoveryItem
from dataloaderpp.core.errors import ApprovalMismatchError, InvalidTransitionError
from dataloaderpp.core.journal import (
    ApprovalUsedError,
    JobAlreadySubmittedError,
    JobApi,
    JobNotFoundError,
    JobReason,
    RecoveryAction,
    ResultKind,
    ResultNotCollectingError,
)
from dataloaderpp.core.models import Classification, JobState, new_id
from dataloaderpp.core.plans import PlanChangedError
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.workspace import WorkspaceScopeError
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.plan_setup import PlanSetup

S = JobState
REMOTE = "7505g00000ABCDEFAAA"
RESULT = b"sf__Id,sf__Created,Name\n001000000000001AAA,true,Ann\n"


class JobSetup(PlanSetup):
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        super().__init__(tmp_path, logger)
        self.jobs = self.job_service()
        self.plan = self.create()
        self.approval = self.approve(self.plan)

    def job_service(self) -> JobService:
        return JobService(
            self.workspaces, self.plans, self.files, now=self.clock, logger=self.logger
        )

    def start(self, api: JobApi = JobApi.BULK_INGEST) -> str:
        # One approval starts one job (INT-066), so each later job is approved again.
        if self.jobs.approval_used(
            self.workspace.id, self.approval.id, active_client=self.client.id
        ):
            self.approval = self.approve(self.plan)
        record = self.jobs.start(
            self.workspace.id, self.plan.id, self.request(), api, active_client=self.client.id
        )
        return record.header.id

    def step(self, name: str, job_id: str, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        return getattr(self.jobs, name)(
            self.workspace.id, job_id, *args, active_client=self.client.id, **kwargs
        )

    def running(self) -> str:
        job_id = self.start()
        self.step("begin_submit", job_id)
        self.step("submitted", job_id, REMOTE)
        return job_id

    def collecting(self) -> str:
        job_id = self.running()
        self.step("collecting", job_id)
        return job_id


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[JobSetup]:
    made = JobSetup(tmp_path)
    yield made
    made.close()


def test_start_opens_an_approved_job_for_a_cleared_plan(setup: JobSetup) -> None:
    job_id = setup.start()
    record = setup.step("get", job_id)
    assert record.job.state is S.APPROVED
    assert record.header.plan_id == setup.plan.id
    assert record.header.plan_hash == setup.plan.plan_hash
    assert record.header.approval_id == setup.approval.id
    assert record.header.expected == setup.table.row_count == 2
    assert record.header.api is JobApi.BULK_INGEST
    assert record.events[0].reason is JobReason.APPROVED


def test_one_approval_starts_one_job(setup: JobSetup) -> None:
    """INT-066: an approval sends its plan once. A second start on it is refused and writes
    no job; approving the plan again lets a second job start."""
    first = setup.jobs.start(
        setup.workspace.id,
        setup.plan.id,
        setup.request(),
        JobApi.BULK_INGEST,
        active_client=setup.client.id,
    )
    assert setup.jobs.approval_used(
        setup.workspace.id, setup.approval.id, active_client=setup.client.id
    )
    with pytest.raises(ApprovalUsedError):
        setup.jobs.start(
            setup.workspace.id,
            setup.plan.id,
            setup.request(),
            JobApi.BULK_INGEST,
            active_client=setup.client.id,
        )
    assert len(setup.jobs.list(setup.workspace.id, active_client=setup.client.id)) == 1
    again = setup.approve(setup.plan)
    second = setup.jobs.start(
        setup.workspace.id,
        setup.plan.id,
        setup.request(),
        JobApi.BULK_INGEST,
        active_client=setup.client.id,
    )
    assert second.header.approval_id == again.id != first.header.approval_id


def test_start_without_an_approval_is_refused(setup: JobSetup) -> None:
    plan = setup.create(setup.request(operation="upsert"))
    with pytest.raises(ApprovalMismatchError):
        setup.jobs.start(
            setup.workspace.id,
            plan.id,
            setup.request(operation="upsert"),
            JobApi.REST_COLLECTIONS,
            active_client=setup.client.id,
        )
    assert setup.jobs.list(setup.workspace.id, active_client=setup.client.id) == []


def test_start_when_the_plan_changed_is_refused(setup: JobSetup) -> None:
    with pytest.raises(PlanChangedError):
        setup.jobs.start(
            setup.workspace.id,
            setup.plan.id,
            setup.request(mapping_sha256="c" * 64),
            JobApi.BULK_INGEST,
            active_client=setup.client.id,
        )


def test_happy_path_to_succeeded(setup: JobSetup) -> None:
    job_id = setup.collecting()
    record = setup.step("finish", job_id, succeeded=2, failed=0, unprocessed=0)
    assert record.job.state is S.SUCCEEDED
    assert [e.state for e in record.events] == [
        S.APPROVED, S.SUBMITTING, S.RUNNING, S.COLLECTING, S.SUCCEEDED,
    ]  # fmt: skip
    assert [e.reason for e in record.events] == [
        JobReason.APPROVED,
        JobReason.SUBMIT_STARTED,
        JobReason.REMOTE_HANDLE_SAVED,
        JobReason.REMOTE_FINISHED,
        JobReason.COUNTS_RECORDED,
    ]
    assert record.job.remote_job_id == REMOTE
    assert record.job.submitted == 2
    assert record.job.succeeded == 2


@pytest.mark.parametrize(
    ("counts", "state"),
    [((1, 1, 0), S.PARTIAL), ((0, 2, 0), S.FAILED), ((1, 0, 0), S.UNKNOWN)],
)
def test_finish_outcomes(setup: JobSetup, counts: tuple[int, int, int], state: JobState) -> None:
    job_id = setup.collecting()
    succeeded, failed, unprocessed = counts
    record = setup.step(
        "finish", job_id, succeeded=succeeded, failed=failed, unprocessed=unprocessed
    )
    assert record.job.state is state


def test_unknown_after_missing_evidence_can_be_reconciled(setup: JobSetup) -> None:
    job_id = setup.collecting()
    setup.step("finish", job_id, succeeded=1, failed=0, unprocessed=0)
    record = setup.step("collecting", job_id)
    assert record.job.state is S.COLLECTING
    assert record.last.reason is JobReason.RECONCILE_STARTED
    assert setup.step("finish", job_id, succeeded=1, failed=1, unprocessed=0).job.state is S.PARTIAL


def test_begin_submit_writes_submitting_with_the_expected_count(setup: JobSetup) -> None:
    job_id = setup.start()
    record = setup.step("begin_submit", job_id)
    assert record.job.state is S.SUBMITTING
    assert record.job.submitted == 2


@pytest.mark.parametrize("stage", ["submitting", "running", "unknown", "collecting", "succeeded"])
def test_begin_submit_only_once(setup: JobSetup, stage: str) -> None:
    job_id = setup.start()
    setup.step("begin_submit", job_id)
    if stage == "unknown":
        setup.step("response_lost", job_id)
    if stage in {"running", "collecting", "succeeded"}:
        setup.step("submitted", job_id, REMOTE)
    if stage in {"collecting", "succeeded"}:
        setup.step("collecting", job_id)
    if stage == "succeeded":
        setup.step("finish", job_id, succeeded=2, failed=0, unprocessed=0)
    before = setup.step("get", job_id)
    with pytest.raises(JobAlreadySubmittedError):
        setup.step("begin_submit", job_id)
    assert setup.step("get", job_id) == before


def test_response_lost_goes_to_unknown(setup: JobSetup) -> None:
    job_id = setup.start()
    setup.step("begin_submit", job_id)
    record = setup.step("response_lost", job_id)
    assert record.job.state is S.UNKNOWN
    assert record.last.reason is JobReason.RESPONSE_LOST
    assert record.job.remote_job_id is None


def test_submit_refused_goes_to_unknown_from_submitting_only(setup: JobSetup) -> None:
    approved = setup.start()
    with pytest.raises(InvalidTransitionError):
        setup.step("submit_refused", approved)
    job_id = setup.start()
    setup.step("begin_submit", job_id)
    record = setup.step("submit_refused", job_id)
    assert record.job.state is S.UNKNOWN
    assert record.last.reason is JobReason.SUBMIT_REFUSED
    assert record.job.remote_job_id is None
    assert setup.step("collecting", job_id).last.reason is JobReason.RECONCILE_STARTED
    finished = setup.step("finish", job_id, succeeded=0, failed=0, unprocessed=2)
    assert finished.job.state is S.FAILED
    running = setup.running()
    with pytest.raises(InvalidTransitionError):
        setup.step("submit_refused", running)


def test_cancel_paths(setup: JobSetup) -> None:
    known = setup.running()
    assert setup.step("request_cancel", known).job.state is S.CANCEL_REQUESTED
    assert setup.step("collecting", known).job.state is S.COLLECTING
    uncertain = setup.running()
    setup.step("request_cancel", uncertain)
    record = setup.step("cancel_uncertain", uncertain)
    assert record.job.state is S.UNKNOWN
    assert record.last.reason is JobReason.CANCEL_UNCERTAIN


def test_illegal_step_is_refused_and_writes_nothing(setup: JobSetup) -> None:
    job_id = setup.start()
    with pytest.raises(InvalidTransitionError):
        setup.step("submitted", job_id, REMOTE)
    with pytest.raises(InvalidTransitionError):
        setup.step("finish", job_id, succeeded=2, failed=0, unprocessed=0)
    assert len(setup.step("get", job_id).events) == 1


def test_unknown_job(setup: JobSetup) -> None:
    with pytest.raises(JobNotFoundError):
        setup.step("get", new_id("job"))
    with pytest.raises(JobNotFoundError):
        setup.step("begin_submit", new_id("job"))


def test_store_result_keeps_a_restricted_artifact(setup: JobSetup) -> None:
    job_id = setup.collecting()
    artifact = setup.step("store_result", job_id, ResultKind.SUCCESS, RESULT, rows=1)
    assert artifact.classification is Classification.RAW_RESTRICTED
    assert artifact.parent_id == setup.plan.artifact_id
    assert artifact.row_count == 1
    assert artifact.step_version == "job-result/1"
    assert (
        setup.workspaces.read_artifact(
            setup.workspace.id, artifact.id, active_client=setup.client.id
        )
        == RESULT
    )
    record = setup.step("get", job_id)
    assert [(r.kind, r.artifact_id, r.rows) for r in record.results] == [
        (ResultKind.SUCCESS, artifact.id, 1)
    ]
    path = Path(setup.workspace.folder) / ARTIFACTS / artifact.id
    assert path.parent.parent == Path(setup.workspace.folder)
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o777 == 0o400
        assert path.parent.stat().st_mode & 0o777 == 0o700


def test_store_result_keeps_file_and_row_in_one_commit(
    setup: JobSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INT-052: the result file and its job result row go in together, in line with the
    journal; a failure before the commit keeps neither."""
    job_id = setup.collecting()
    folder = Path(setup.workspace.folder)
    files = {p.name for p in (folder / ARTIFACTS).iterdir()}

    def broken(self: object, db: object, record: object) -> None:
        raise RuntimeError("injected before the commit")

    monkeypatch.setattr(FileWorkspaceStore, "_insert_record", broken)
    with pytest.raises(RuntimeError, match="injected"):
        setup.step("store_result", job_id, ResultKind.SUCCESS, RESULT, rows=1)
    monkeypatch.undo()
    assert {p.name for p in (folder / ARTIFACTS).iterdir()} == files
    assert setup.step("get", job_id).results == ()
    assert [p for p in (folder / "tmp").rglob("*") if p.is_file()] == []


def test_results_only_while_collecting(setup: JobSetup) -> None:
    job_id = setup.running()
    with pytest.raises(ResultNotCollectingError):
        setup.step("store_result", job_id, ResultKind.FAILURE, RESULT, rows=1)


def test_results_go_with_delete_on_close(setup: JobSetup) -> None:
    job_id = setup.collecting()
    artifact = setup.step("store_result", job_id, ResultKind.FAILURE, RESULT, rows=1)
    path = Path(setup.workspace.folder) / ARTIFACTS / artifact.id
    assert path.exists()
    setup.files.purge(setup.workspace.folder)
    assert not path.exists()
    assert setup.step("get", job_id).results[0].artifact_id == artifact.id


def test_recover_after_a_stop(setup: JobSetup) -> None:
    approved = setup.start()
    submitting = setup.start()
    setup.step("begin_submit", submitting)
    running = setup.running()
    cancelling = setup.running()
    setup.step("request_cancel", cancelling)
    collecting = setup.collecting()
    lost = setup.start()
    setup.step("begin_submit", lost)
    setup.step("response_lost", lost)
    done = setup.collecting()
    setup.step("finish", done, succeeded=2, failed=0, unprocessed=0)

    fresh = setup.job_service()
    items = fresh.recover(setup.workspace.id, active_client=setup.client.id)
    by_id = {item.job.id: item for item in items}
    assert set(by_id) == {submitting, running, cancelling, collecting, lost}
    assert by_id[submitting].action is RecoveryAction.RECONCILE
    assert by_id[submitting].job.state is S.UNKNOWN
    assert by_id[lost].action is RecoveryAction.RECONCILE
    assert by_id[running].action is RecoveryAction.RESUME_MONITORING
    assert by_id[running].job.remote_job_id == REMOTE
    assert by_id[cancelling].action is RecoveryAction.RESUME_MONITORING
    assert by_id[collecting].action is RecoveryAction.RESUME_MONITORING
    record = setup.step("get", submitting)
    assert record.last.reason is JobReason.INTERRUPTED
    assert setup.step("get", approved).job.state is S.APPROVED
    assert isinstance(items[0], RecoveryItem)

    again = fresh.recover(setup.workspace.id, active_client=setup.client.id)
    assert {item.job.id for item in again} == set(by_id)
    assert len(setup.step("get", submitting).events) == len(record.events)


def test_recovered_jobs_cannot_be_resubmitted(setup: JobSetup) -> None:
    job_id = setup.start()
    setup.step("begin_submit", job_id)
    setup.jobs.recover(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(JobAlreadySubmittedError):
        setup.step("begin_submit", job_id)


def test_other_client_cannot_see_jobs(setup: JobSetup) -> None:
    job_id = setup.start()
    other = setup.registry.create_client("Other")
    with pytest.raises(WorkspaceScopeError):
        setup.jobs.get(setup.workspace.id, job_id, active_client=other.id)
    with pytest.raises(WorkspaceScopeError):
        setup.jobs.recover(setup.workspace.id, active_client=other.id)


def test_archived_workspace_refuses_new_steps(setup: JobSetup) -> None:
    job_id = setup.start()
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.step("begin_submit", job_id)
    assert setup.step("get", job_id).job.state is S.APPROVED


def test_log_has_ids_states_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.jobs")
    configure_logging(stream, Redactor(), logger=logger)
    made = JobSetup(tmp_path, logger)
    try:
        job_id = made.collecting()
        made.step("store_result", job_id, ResultKind.SUCCESS, RESULT, rows=1)
        made.step("finish", job_id, succeeded=1, failed=1, unprocessed=0)
        made.jobs.recover(made.workspace.id, active_client=made.client.id)
    finally:
        made.close()
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    events = [line["event"] for line in lines if line["event"].startswith("job.")]
    assert events[:2] == ["job.started", "job.moved"]
    assert "job.result_stored" in events
    moved = [line for line in lines if line["event"] == "job.moved"]
    assert moved[-1]["fields"]["to_state"] == "Partial"
    assert moved[-1]["fields"]["reason"] == "counts_recorded"
    text = stream.getvalue()
    for value in ("Ann", "001000000000001AAA", "venkat", "Acme"):
        assert value not in text


def test_journal_errors_have_exit_codes() -> None:
    from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR, ExitCode
    from dataloaderpp.core.journal import JobConflictError, JobRecordInvalidError

    for error in (
        JobNotFoundError,
        JobAlreadySubmittedError,
        JobConflictError,
        JobRecordInvalidError,
        ResultNotCollectingError,
    ):
        assert EXIT_FOR_ERROR[error.code] == ExitCode.REFUSED
