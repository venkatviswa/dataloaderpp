"""INT-071: a sent Bulk job's target and upload are rebuilt from what its plan froze and
checked against the payload the job bound before its first request, so its result files
can be matched to rows for errors and a retry table. Fake sinks stand in for Salesforce;
every name and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

import dataloaderpp.application.jobs.send as send_module
from dataloaderpp.application.jobs import ReconcileService
from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState
from dataloaderpp.core.journal import JobApi, JobRecord, ResultKind
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import (
    ReconcileInputError,
    ReconcileUploadChangedError,
    RowError,
    RowOutcome,
)
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.serialization import BulkPart
from tests.unit._workbench import ACCOUNT
from tests.unit.test_send_service import REMOTE, FakeBulk, SendSetup, Sinks, committed, sinks

COLUMNS = b"Legacy_Key__c,Name,Rating_Score__c"
ONE_SAVED = (
    b'"sf__Id","sf__Created",' + COLUMNS + b'\n"001000000000001AAA","true",QL-001,Alder Works,10\n'
)
ONE_FAILED = (
    b'"sf__Id","sf__Error",' + COLUMNS + b"\n"
    b'"","REQUIRED_FIELD_MISSING:Required fields are missing: [Phone]:Phone --",'
    b"QL-002,Birch Supply,20\n"
)
NONE_LEFT = COLUMNS + b"\n"


class PartialBulk(FakeBulk):
    """Salesforce saves the first row and fails the second."""

    def status(self, job_id: str) -> IngestJob:
        self.calls.append("status")
        return IngestJob(id=REMOTE, state=IngestJobState.JOB_COMPLETE, processed=2, failed=1)

    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        dest.write_bytes(self._result(job_id, kind))

    def _result(self, job_id: str, kind: ResultKind) -> bytes:
        self.calls.append(f"results:{kind.value}")
        return {
            ResultKind.SUCCESS: ONE_SAVED,
            ResultKind.FAILURE: ONE_FAILED,
            ResultKind.UNPROCESSED: NONE_LEFT,
        }[kind]


class Rebuild(SendSetup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.reconciler = ReconcileService(self.jobs, self.plans, self.workspaces, self.files)

    def describe_of(self, name: str) -> ObjectDescribe:
        assert name == "Account"
        return ACCOUNT

    def sent_bulk(self, bulk: FakeBulk) -> JobRecord:
        job = self.started(preferred=Adapter.BULK2)
        assert job.header.api is JobApi.BULK_INGEST
        self.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
        return job


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Rebuild]:
    made = Rebuild(tmp_path)
    yield made
    made.close()


def test_the_rebuilt_upload_is_the_one_that_was_sent(setup: Rebuild) -> None:
    bulk = FakeBulk()
    job = setup.sent_bulk(bulk)
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    assert target == bulk.targets[0]
    assert upload.data == bulk.uploaded[0]
    assert upload.lineage == (1, 2)


def test_the_rebuilt_upload_reconciles_a_partial_bulk_job_by_key(setup: Rebuild) -> None:
    job = setup.sent_bulk(PartialBulk())
    assert setup.state(job) is JobState.PARTIAL
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    rec = setup.reconciler.reconcile(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.COMMITTED, RowOutcome.FAILED]
    assert rec.rows[1].errors == (RowError(code="REQUIRED_FIELD_MISSING", fields=("Phone",)),)


def test_a_failed_bulk_row_makes_a_retry_table_and_no_job(setup: Rebuild) -> None:
    job = setup.sent_bulk(PartialBulk())
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    before = len(setup.jobs.list(setup.ws, active_client=setup.cid))
    made = setup.reconciler.create_retry(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert made.table.row_count == 1
    assert made.selection.rows == (2,)
    assert len(setup.jobs.list(setup.ws, active_client=setup.cid)) == before


def test_an_upload_that_no_longer_matches_what_was_sent_is_refused(
    setup: Rebuild, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = setup.sent_bulk(FakeBulk())
    real = send_module.bulk_parts

    def changed(*args: object, **kwargs: object) -> tuple[BulkPart, ...]:
        parts = real(*args, **kwargs)  # type: ignore[arg-type]
        first = parts[0]
        return (BulkPart(lineage=first.lineage, data=first.data.replace(b"Alder", b"Elder")),)

    monkeypatch.setattr(send_module, "bulk_parts", changed)
    with pytest.raises(ReconcileUploadChangedError) as raised:
        setup.sender.rebuild_bulk(
            setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
        )
    assert raised.value.code == "reconcile_upload_changed"
    assert "Elder" not in str(raised.value)
    assert "Alder" not in str(raised.value)


def test_a_collections_job_has_no_upload_to_rebuild(setup: Rebuild) -> None:
    job = setup.started()
    setup.send(job, ACCOUNT, sinks((committed(1), committed(2))))
    with pytest.raises(ReconcileInputError):
        setup.sender.rebuild_bulk(
            setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
        )


def test_a_bulk_job_that_bound_no_payload_is_refused(setup: Rebuild) -> None:
    job = setup.started(preferred=Adapter.BULK2)
    with pytest.raises(ReconcileInputError) as raised:
        setup.sender.rebuild_bulk(
            setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
        )
    assert "never" in str(raised.value)
