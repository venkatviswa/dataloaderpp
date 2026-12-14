"""INT-036: the job journal in a workspace's state.sqlite (schema 10). Rows are never
deleted or updated; an event whose sequence number is taken is refused, so two processes
cannot both move one job."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.core.errors import ApprovalMismatchError
from dataloaderpp.core.journal import (
    JobApi,
    JobConflictError,
    JobEvent,
    JobHeader,
    JobNotFoundError,
    JobReason,
    JobRecordInvalidError,
    JobResult,
    ResultKind,
)
from dataloaderpp.core.models import (
    Approval,
    ApprovalMethod,
    Artifact,
    Classification,
    ExecutionPlan,
    JobState,
    Operation,
    new_id,
)
from dataloaderpp.core.registry import new_client_id, new_environment_id
from dataloaderpp.core.workspace import ArtifactNotFoundError, WorkspaceState, new_workspace_id
from dataloaderpp.infrastructure.workspace import (
    STATE_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
)

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> FileWorkspaceStore:
    return FileWorkspaceStore(tmp_path / "data")


@pytest.fixture
def folder(store: FileWorkspaceStore) -> str:
    state = WorkspaceState(
        workspace_id=new_workspace_id(),
        client_id=new_client_id(),
        schema_version=STATE_SCHEMA_VERSION,
    )
    path = store.default_folder(state.client_id, state.workspace_id)
    store.create(path, state)
    return path


def _approved_plan(store: FileWorkspaceStore, folder: str) -> tuple[ExecutionPlan, Approval]:
    plan = ExecutionPlan.model_validate(
        {
            "id": new_id("plan"),
            "artifact_id": new_id("art"),
            "artifact_sha256": "a" * 64,
            "mapping_sha256": "b" * 64,
            "target_org_id": "00D5g00000ABCDE",
            "target_environment_id": new_environment_id(),
            "target_binding_id": new_id("bind"),
            "target_profile_id": new_id("prof"),
            "operation": Operation.INSERT,
            "api_version": "66.0",
            "created_at": NOW,
        }
    )
    approval = Approval(
        id=new_id("apr"),
        plan_id=plan.id,
        plan_hash=plan.plan_hash,
        approved_by="venkat",
        method=ApprovalMethod.TERMINAL,
        approved_at=NOW,
    )
    store.record_plan(folder, plan)
    store.record_approval(folder, approval)
    return plan, approval


def _job(store: FileWorkspaceStore, folder: str, at: datetime = NOW) -> JobHeader:
    plan, approval = _approved_plan(store, folder)
    header = JobHeader(
        id=new_id("job"),
        plan_id=plan.id,
        plan_hash=plan.plan_hash,
        approval_id=approval.id,
        api=JobApi.REST_COLLECTIONS,
        expected=3,
        created_at=at,
    )
    store.create_job(
        folder,
        header,
        JobEvent(
            job_id=header.id, seq=1, state=JobState.APPROVED, reason=JobReason.APPROVED, at=at
        ),
    )
    return header


def _submitting(header: JobHeader) -> JobEvent:
    return JobEvent(
        job_id=header.id,
        seq=2,
        state=JobState.SUBMITTING,
        reason=JobReason.SUBMIT_STARTED,
        submitted=3,
        at=NOW + timedelta(seconds=1),
    )


def test_schema_10_adds_the_journal_tables(store: FileWorkspaceStore, folder: str) -> None:
    assert STATE_SCHEMA_VERSION >= 10
    store.list_jobs(folder)
    with closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw:
        columns = {
            table: [row[1] for row in raw.execute(f"PRAGMA table_info({table})")]
            for table in ("jobs", "job_events", "job_results")
        }
    assert columns["jobs"] == [
        "id", "plan_id", "plan_hash", "approval_id", "api", "expected", "created_at",
    ]  # fmt: skip
    assert columns["job_events"] == [
        "job_id", "seq", "state", "reason", "remote_job_id", "submitted", "succeeded",
        "failed", "unprocessed", "at",
    ]  # fmt: skip
    assert columns["job_results"] == ["artifact_id", "job_id", "kind", "rows"]


def test_round_trip(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    store.append_event(folder, _submitting(header))
    found = store.get_job(folder, header.id)
    assert found is not None
    assert found.header == header
    assert [event.state for event in found.events] == [JobState.APPROVED, JobState.SUBMITTING]
    assert found.job.submitted == 3
    assert store.get_job(folder, new_id("job")) is None


def test_jobs_listed_oldest_first(store: FileWorkspaceStore, folder: str) -> None:
    later = _job(store, folder, NOW + timedelta(minutes=5))
    earlier = _job(store, folder, NOW)
    assert [record.header.id for record in store.list_jobs(folder)] == [earlier.id, later.id]


def test_job_needs_a_stored_plan_and_approval(store: FileWorkspaceStore, folder: str) -> None:
    header = JobHeader(
        id=new_id("job"),
        plan_id=new_id("plan"),
        plan_hash="a" * 64,
        approval_id=new_id("apr"),
        api=JobApi.BULK_INGEST,
        expected=1,
        created_at=NOW,
    )
    first = JobEvent(
        job_id=header.id, seq=1, state=JobState.APPROVED, reason=JobReason.APPROVED, at=NOW
    )
    with pytest.raises(ApprovalMismatchError):
        store.create_job(folder, header, first)
    assert store.list_jobs(folder) == []


def test_taken_sequence_is_a_conflict(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    store.append_event(folder, _submitting(header))
    with pytest.raises(JobConflictError):
        store.append_event(folder, _submitting(header))


def test_same_job_id_twice_is_a_conflict(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    first = JobEvent(
        job_id=header.id, seq=1, state=JobState.APPROVED, reason=JobReason.APPROVED, at=NOW
    )
    with pytest.raises(JobConflictError):
        store.create_job(folder, header, first)


def test_event_must_follow_the_last_one(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    skipped = _submitting(header).model_copy(update={"seq": 3})
    with pytest.raises(JobConflictError):
        store.append_event(folder, skipped)


def test_event_for_a_missing_job(store: FileWorkspaceStore, folder: str) -> None:
    event = JobEvent(
        job_id=new_id("job"), seq=2, state=JobState.SUBMITTING, reason=JobReason.SUBMIT_STARTED,
        at=NOW,
    )  # fmt: skip
    with pytest.raises(JobNotFoundError):
        store.append_event(folder, event)


@pytest.mark.parametrize("table", ["jobs", "job_events", "job_results"])
@pytest.mark.parametrize("action", ["DELETE FROM {t}", "UPDATE {t} SET rowid = rowid"])
def test_journal_rows_are_never_deleted_or_updated(
    store: FileWorkspaceStore, folder: str, table: str, action: str
) -> None:
    header = _job(store, folder)
    artifact = _artifact()
    store.put_artifact(folder, artifact, b"Id,Success\n001,true\n")
    store.record_result(
        folder,
        JobResult(job_id=header.id, kind=ResultKind.SUCCESS, artifact_id=artifact.id, rows=1),
    )
    with (
        closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw,
        pytest.raises(sqlite3.DatabaseError, match="never"),
    ):
        raw.execute(action.format(t=table))


def _artifact() -> Artifact:
    import hashlib

    content = b"Id,Success\n001,true\n"
    return Artifact(
        id=new_id("art"),
        dataset_id=new_id("ds"),
        classification=Classification.RAW_RESTRICTED,
        sha256=hashlib.sha256(content).hexdigest(),
        schema_hash=hashlib.sha256(b"Id,Success").hexdigest(),
        row_count=1,
        step_version="job-result/1",
        created_at=NOW,
    )


def test_results_are_linked_to_their_job(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    artifact = _artifact()
    store.put_artifact(folder, artifact, b"Id,Success\n001,true\n")
    result = JobResult(job_id=header.id, kind=ResultKind.SUCCESS, artifact_id=artifact.id, rows=1)
    store.record_result(folder, result)
    found = store.get_job(folder, header.id)
    assert found is not None
    assert found.results == (result,)


def test_result_needs_a_stored_artifact(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    result = JobResult(job_id=header.id, kind=ResultKind.FAILURE, artifact_id=new_id("art"), rows=0)
    with pytest.raises(ArtifactNotFoundError):
        store.record_result(folder, result)


def test_result_for_a_missing_job(store: FileWorkspaceStore, folder: str) -> None:
    result = JobResult(
        job_id=new_id("job"), kind=ResultKind.FAILURE, artifact_id=new_id("art"), rows=0
    )
    with pytest.raises(JobNotFoundError):
        store.record_result(folder, result)


def test_tampered_journal_is_refused(store: FileWorkspaceStore, folder: str) -> None:
    header = _job(store, folder)
    with closing(sqlite3.connect(Path(folder) / STATE_FILE)) as raw:
        raw.execute("DROP TRIGGER job_events_never_updated")
        raw.execute("UPDATE job_events SET state = 'Running' WHERE job_id = ?", (header.id,))
        raw.commit()
    with pytest.raises(JobRecordInvalidError):
        store.get_job(folder, header.id)
    with pytest.raises(JobRecordInvalidError):
        store.list_jobs(folder)
