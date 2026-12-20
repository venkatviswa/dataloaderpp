"""INT-040: ReconcileService reads an ended job's stored result files, gives one outcome per
planned row and groups the errors; a retry is a new restricted table of the safe rows,
which goes through a new plan and a new approval (§11.3, AC-12, T-09)."""

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import polars as pl
import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import (
    BulkIngestRun,
    CollectionsRun,
    JobService,
    ReconcileService,
    RetryTable,
)
from dataloaderpp.application.transforms import is_table
from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState, IngestTarget, IngestUpload
from dataloaderpp.core.collections import CollectionsOutcomeUnknownError
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import JobApi, ResultKind
from dataloaderpp.core.models import Classification
from dataloaderpp.core.reconcile import (
    HoldReason,
    ReconcileFileError,
    ReconcileInputError,
    ReconcileNotEndedError,
    ReconcileNothingToRetryError,
    RowError,
    RowOutcome,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.transforms import LINEAGE_NAME
from dataloaderpp.core.workspace import ArtifactNotFoundError
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.plan_setup import PlanSetup
from tests.unit.test_bulk_ingest_run import POLICY, REMOTE, Waits
from tests.unit.test_bulk_ingest_run import FakeSink as BulkSink
from tests.unit.test_collections_run import REQUESTS, TARGET, committed, failed, rolled_back
from tests.unit.test_collections_run import FakeSink as CollectionsSink

OUT = RowOutcome
FIVE = b"Name,Phone\nAnn,555-0100\nBob,555-0101\nCy,555-0102\nDi,555-0103\nEd,555-0104\n"
BULK_TARGET = IngestTarget.from_properties({"object": "Contact", "operation": "insert"})
BULK_DATA = b"LastName,Email\n" + b"".join(f"N{n},n{n}@x.invalid\n".encode() for n in range(1, 6))
BULK_UPLOAD = IngestUpload(lineage=(1, 2, 3, 4, 5), data=BULK_DATA)
BULK_SUCCESS = b'"sf__Id","sf__Created",LastName,Email\n' + b"".join(
    f'"00300000000000{n}AAA","true",N{n},n{n}@x.invalid\n'.encode() for n in (5, 1, 2)
)
BULK_FAILED = (
    b'"sf__Id","sf__Error",LastName,Email\n'
    b'"","REQUIRED_FIELD_MISSING:Required fields are missing: [Phone]:Phone --",N4,n4@x.invalid\n'
)
BULK_LEFT = b"LastName,Email\nN3,n3@x.invalid\n"


class Setup(PlanSetup):
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        super().__init__(tmp_path, logger)
        self.jobs = JobService(
            self.workspaces, self.plans, self.files, now=self.clock, logger=self.logger
        )
        self.plan = self.create()
        self.approval = self.approve(self.plan)
        self.reconciler = ReconcileService(
            self.jobs, self.plans, self.workspaces, self.files, now=self.clock, logger=logger
        )

    def start(self, api: JobApi) -> str:
        # One approval starts one job (INT-066), so each later job is approved again.
        if self.jobs.approval_used(
            self.workspace.id, self.approval.id, active_client=self.client.id
        ):
            self.approval = self.approve(self.plan)
        record = self.jobs.start(
            self.workspace.id, self.plan.id, self.request(), api, active_client=self.client.id
        )
        return record.header.id

    def collections_job(self, *answers: object) -> str:
        job_id = self.start(JobApi.REST_COLLECTIONS)
        CollectionsRun(self.jobs, self.plans, CollectionsSink(*answers)).run(  # type: ignore[arg-type]
            self.workspace.id, job_id, TARGET, REQUESTS, active_client=self.client.id
        )
        return job_id

    def bulk_job(self, ended: IngestJob | None = None) -> str:
        job_id = self.start(JobApi.BULK_INGEST)
        sink = BulkSink(
            status=[
                ended
                or IngestJob(id=REMOTE, state=IngestJobState.JOB_COMPLETE, processed=4, failed=1)
            ],
            results={
                ResultKind.SUCCESS: [BULK_SUCCESS],
                ResultKind.FAILURE: [BULK_FAILED],
                ResultKind.UNPROCESSED: [BULK_LEFT],
            },
        )
        waits = Waits()
        BulkIngestRun(
            self.jobs, self.plans, sink, policy=POLICY, sleep=waits.sleep, clock=waits.clock
        ).run(self.workspace.id, job_id, BULK_TARGET, BULK_UPLOAD, active_client=self.client.id)
        return job_id

    def table_frame(self, artifact_id: str) -> pl.DataFrame:
        path = Path(self.workspace.folder) / ARTIFACTS / artifact_id
        return pl.read_parquet(io.BytesIO(path.read_bytes()))


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Setup]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Setup(tmp_path)
    yield made
    made.close()


def _mixed(setup: Setup) -> str:
    return setup.collections_job(
        (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
    )


def _outcomes(rec) -> list[RowOutcome]:  # type: ignore[no-untyped-def]
    return [row.outcome for row in rec.rows]


# Which jobs can be reconciled


def test_a_job_that_has_not_ended_is_refused(setup: Setup) -> None:
    job_id = setup.start(JobApi.REST_COLLECTIONS)
    with pytest.raises(ReconcileNotEndedError):
        setup.reconciler.reconcile(setup.workspace.id, job_id, active_client=setup.client.id)


def test_a_collections_job_takes_no_upload(setup: Setup) -> None:
    job_id = _mixed(setup)
    with pytest.raises(ReconcileInputError):
        setup.reconciler.reconcile(
            setup.workspace.id,
            job_id,
            target=BULK_TARGET,
            upload=BULK_UPLOAD,
            active_client=setup.client.id,
        )


def test_a_bulk_job_needs_its_target_and_upload(setup: Setup) -> None:
    job_id = setup.bulk_job()
    with pytest.raises(ReconcileInputError, match="target and the upload"):
        setup.reconciler.reconcile(setup.workspace.id, job_id, active_client=setup.client.id)


def test_a_bulk_upload_must_hold_the_plan_tables_rows(setup: Setup) -> None:
    job_id = setup.bulk_job()
    data = b"LastName,Email\n" + b"".join(f"N{n},n{n}@x.invalid\n".encode() for n in range(1, 6))
    upload = IngestUpload(lineage=(1, 2, 3, 4, 6), data=data)
    with pytest.raises(ReconcileInputError, match="plan's table"):
        setup.reconciler.reconcile(
            setup.workspace.id,
            job_id,
            target=BULK_TARGET,
            upload=upload,
            active_client=setup.client.id,
        )


def test_a_bulk_target_must_have_the_plans_operation(setup: Setup) -> None:
    job_id = setup.bulk_job()
    target = IngestTarget.from_properties({"object": "Contact", "operation": "update"})
    with pytest.raises(ReconcileInputError, match="operation"):
        setup.reconciler.reconcile(
            setup.workspace.id,
            job_id,
            target=target,
            upload=BULK_UPLOAD,
            active_client=setup.client.id,
        )


def test_a_job_with_two_files_of_one_kind_is_refused(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _mixed(setup)
    record = setup.jobs.get(setup.workspace.id, job_id, active_client=setup.client.id)
    doubled = record.model_copy(update={"results": record.results + record.results[:1]})
    monkeypatch.setattr(setup.jobs, "get", lambda *args, **kwargs: doubled)
    with pytest.raises(ReconcileFileError):
        setup.reconciler.reconcile(setup.workspace.id, job_id, active_client=setup.client.id)


def test_a_plan_whose_table_is_gone_is_refused(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _mixed(setup)
    listed = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    others = [a for a in listed if a.id != setup.table.id]
    monkeypatch.setattr(setup.workspaces, "list_artifacts", lambda *args, **kwargs: others)
    with pytest.raises(ArtifactNotFoundError):
        setup.reconciler.reconcile(setup.workspace.id, job_id, active_client=setup.client.id)


# Reconciling


def test_a_collections_job_is_reconciled_from_its_files(setup: Setup) -> None:
    rec = setup.reconciler.reconcile(
        setup.workspace.id, _mixed(setup), active_client=setup.client.id
    )
    assert _outcomes(rec) == [
        OUT.COMMITTED,
        OUT.COMMITTED,
        OUT.FAILED,
        OUT.ROLLED_BACK,
        OUT.COMMITTED,
    ]
    assert rec.unmatched == 0


def test_a_lost_answer_leaves_its_rows_unknown(setup: Setup) -> None:
    job_id = setup.collections_job(CollectionsOutcomeUnknownError("lost"))
    rec = setup.reconciler.reconcile(setup.workspace.id, job_id, active_client=setup.client.id)
    assert _outcomes(rec) == [
        OUT.UNKNOWN,
        OUT.UNKNOWN,
        OUT.UNPROCESSED,
        OUT.UNPROCESSED,
        OUT.UNPROCESSED,
    ]


def test_a_bulk_job_is_reconciled_by_key(setup: Setup) -> None:
    job_id = setup.bulk_job()
    rec = setup.reconciler.reconcile(
        setup.workspace.id,
        job_id,
        target=BULK_TARGET,
        upload=BULK_UPLOAD,
        active_client=setup.client.id,
    )
    assert _outcomes(rec) == [
        OUT.COMMITTED,
        OUT.COMMITTED,
        OUT.UNPROCESSED,
        OUT.FAILED,
        OUT.COMMITTED,
    ]
    assert rec.rows[4].record_id == "003000000000005AAA"
    assert rec.rows[3].errors == (RowError(code="REQUIRED_FIELD_MISSING", fields=("Phone",)),)


def test_errors_are_grouped_for_the_job(setup: Setup) -> None:
    groups = setup.reconciler.errors(
        setup.workspace.id, _mixed(setup), active_client=setup.client.id
    )
    assert [(g.field, g.code, g.rows, g.first_rows) for g in groups] == [
        ("LastName", "REQUIRED_FIELD_MISSING", 1, (3,)),
        (None, "ALL_OR_NONE_OPERATION_ROLLED_BACK", 1, (4,)),
    ]


# Retry


def test_a_retry_table_holds_only_the_safe_rows(setup: Setup) -> None:
    made = setup.reconciler.create_retry(
        setup.workspace.id, _mixed(setup), active_client=setup.client.id
    )
    assert isinstance(made, RetryTable)
    table = made.table
    assert is_table(table.step_version)
    assert table.step_version == "retry/1"
    assert table.parent_id == setup.table.id
    assert table.dataset_id == setup.table.dataset_id
    assert table.classification is Classification.DERIVED_RESTRICTED
    assert table.row_count == 2
    frame = setup.table_frame(table.id)
    assert frame.get_column(LINEAGE_NAME).to_list() == [3, 4]
    assert frame.get_column("Name").to_list() == ["Cy", "Di"]
    assert made.selection.rows == (3, 4)
    assert {row for row, _ in made.selection.held} == {1, 2, 5}


def test_a_retry_can_take_only_chosen_codes(setup: Setup) -> None:
    made = setup.reconciler.create_retry(
        setup.workspace.id,
        _mixed(setup),
        codes=frozenset({"DUPLICATE_VALUE"}),
        active_client=setup.client.id,
    )
    assert made.selection.rows == (4,)
    assert (3, HoldReason.OTHER_CODE) in made.selection.held


def test_unknown_rows_are_never_retried(setup: Setup) -> None:
    job_id = setup.collections_job(CollectionsOutcomeUnknownError("lost"))
    made = setup.reconciler.create_retry(setup.workspace.id, job_id, active_client=setup.client.id)
    assert made.selection.rows == (3, 4, 5)
    assert dict(made.selection.held) == {1: HoldReason.UNKNOWN, 2: HoldReason.UNKNOWN}


def test_a_bulk_retry_holds_the_failed_and_unprocessed_rows(setup: Setup) -> None:
    made = setup.reconciler.create_retry(
        setup.workspace.id,
        setup.bulk_job(),
        target=BULK_TARGET,
        upload=BULK_UPLOAD,
        active_client=setup.client.id,
    )
    assert setup.table_frame(made.table.id).get_column(LINEAGE_NAME).to_list() == [3, 4]


def test_nothing_to_retry_makes_no_table(setup: Setup) -> None:
    job_id = setup.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    before = len(setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id))
    with pytest.raises(ReconcileNothingToRetryError):
        setup.reconciler.create_retry(setup.workspace.id, job_id, active_client=setup.client.id)
    after = len(setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id))
    assert after == before


def test_a_retry_table_needs_a_new_plan_and_a_new_approval(setup: Setup) -> None:
    made = setup.reconciler.create_retry(
        setup.workspace.id, _mixed(setup), active_client=setup.client.id
    )
    request = setup.request(artifact_id=made.table.id)
    plan = setup.create(request)
    assert plan.artifact_id == made.table.id
    with pytest.raises(DataLoaderError) as refused:
        setup.require(plan, request)
    assert refused.value.code == "approval_mismatch"
    setup.approve(plan)
    approved, _ = setup.require(plan, request)
    assert approved.id == plan.id


def test_a_retry_in_an_archived_workspace_is_refused(setup: Setup) -> None:
    job_id = _mixed(setup)
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.reconciler.create_retry(setup.workspace.id, job_id, active_client=setup.client.id)


# Logs


def test_logs_carry_ids_and_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("test.reconcile.service")
    configure_logging(stream, Redactor(), logger=logger)
    made = Setup(tmp_path, logger)
    try:
        job_id = _mixed(made)
        retry = made.reconciler.create_retry(
            made.workspace.id, job_id, active_client=made.client.id
        )
    finally:
        made.close()
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    done = [line for line in lines if line["event"] == "reconcile.done"]
    assert done
    assert done[-1]["fields"]["committed"] == 3
    assert done[-1]["fields"]["rolled_back"] == 1
    created = [line for line in lines if line["event"] == "reconcile.retry_created"]
    assert created[-1]["fields"]["artifact_id"] == retry.table.id
    assert created[-1]["fields"]["rows"] == 2
    assert created[-1]["fields"]["held"] == 3


def test_a_retry_table_is_stamped_in_utc_by_default(setup: Setup) -> None:
    service = ReconcileService(setup.jobs, setup.plans, setup.workspaces, setup.files)
    made = service.create_retry(setup.workspace.id, _mixed(setup), active_client=setup.client.id)
    offset = made.table.created_at.utcoffset()
    assert offset is not None
    assert offset.total_seconds() == 0
