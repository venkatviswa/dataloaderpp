"""INT-119: a Bulk plan too big for one Bulk job splits into parts on row boundaries by
its own frozen load settings, each part under the limits, and the results of every part
join back into one reconciliation matched to the source rows, so errors and a retry table
work across parts. Fake sinks stand in for Salesforce; every name and value here is made
up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.bulk_ingest import (
    IngestInputError,
    IngestTarget,
    IngestUpload,
    join_uploads,
)
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.models import JobState
from dataloaderpp.core.reconcile import (
    BulkPartFiles,
    ReconcileInputError,
    RowError,
    RowOutcome,
    reconcile_bulk_parts,
)
from tests.unit._workbench import ACCOUNT
from tests.unit.test_bulk_split_run import COLUMNS, Split, SplitBulk
from tests.unit.test_send_service import Sinks, sinks


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


# The split


def test_a_load_over_one_bulk_job_splits_into_parts_on_row_boundaries(setup: Split) -> None:
    bulk = SplitBulk()
    job = setup.split_job()
    result = setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert result.rows == 2
    first, second = bulk.uploaded
    assert first.split(b"\n")[0] == second.split(b"\n")[0] == COLUMNS
    assert first.count(b"\n") == second.count(b"\n") == 2
    assert b"Alder Works" in first
    assert b"Birch Supply" in second
    assert result.job.state is JobState.SUCCEEDED


def test_each_part_stays_under_the_plans_byte_limit(setup: Split) -> None:
    limit = 64
    job = setup.started(preferred=Adapter.BULK2, settings=LoadSettings(bulk_bytes_per_job=limit))
    bulk = SplitBulk()
    setup.send(job, ACCOUNT, Sinks(collections=sinks().collections, bulk=bulk))
    assert len(bulk.uploaded) == 2
    assert all(len(data) <= limit for data in bulk.uploaded)


def test_the_split_is_fixed_in_the_plan_hash(setup: Split) -> None:
    whole = setup.started(preferred=Adapter.BULK2)
    split = setup.split_job()
    assert whole.header.plan_hash != split.header.plan_hash


# Results across parts


def test_the_results_of_every_part_join_into_one_reconciliation(setup: Split) -> None:
    job = setup.sent(SplitBulk(outcomes=("saved", "failed")))
    assert setup.record(job.header.id).last.state is JobState.PARTIAL
    target, upload = setup.sender.rebuild_bulk(
        setup.ws, job.header.id, setup.describe_of, active_client=setup.cid
    )
    assert upload.lineage == (1, 2)
    assert upload.data.count(COLUMNS) == 1
    rec = setup.reconciler.reconcile(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.COMMITTED, RowOutcome.FAILED]
    assert rec.rows[1].errors == (RowError(code="REQUIRED_FIELD_MISSING", fields=("Phone",)),)
    made = setup.reconciler.create_retry(
        setup.ws, job.header.id, target=target, upload=upload, active_client=setup.cid
    )
    assert made.selection.rows == (2,)


def test_a_part_rebuilds_its_own_upload(setup: Split) -> None:
    bulk = SplitBulk()
    job = setup.sent(bulk)
    second = setup.parts(job)[1]
    _, upload = setup.sender.rebuild_bulk(
        setup.ws, second.header.id, setup.describe_of, active_client=setup.cid
    )
    assert upload.lineage == (2,)
    assert upload.data == bulk.uploaded[1]


# The core pieces


def _target() -> IngestTarget:
    return IngestTarget.from_properties({"object": "Contact", "operation": "insert"})


def test_the_same_key_in_two_parts_is_not_ambiguous() -> None:
    upload = IngestUpload(lineage=(1, 2), data=b"LastName\nAnn\nAnn\n")
    saved = b'"sf__Id","sf__Created",LastName\n"003000000000001AAA","true",Ann\n'
    failed = b'"sf__Id","sf__Error",LastName\n"","REQUIRED_FIELD_MISSING:x:Phone --",Ann\n'
    rec = reconcile_bulk_parts(
        _target(),
        upload,
        (BulkPartFiles(rows=(1,), success=saved), BulkPartFiles(rows=(2,), failure=failed)),
    )
    assert [row.outcome for row in rec.rows] == [RowOutcome.COMMITTED, RowOutcome.FAILED]
    assert rec.ambiguous == 0


def test_parts_must_cover_rows_once_each() -> None:
    upload = IngestUpload(lineage=(1, 2), data=b"LastName\nAnn\nBob\n")
    with pytest.raises(ReconcileInputError):
        reconcile_bulk_parts(
            _target(), upload, (BulkPartFiles(rows=(1,)), BulkPartFiles(rows=(1, 2)))
        )


def test_joined_parts_read_as_one_csv_in_part_order() -> None:
    joined = join_uploads(
        (
            IngestUpload(lineage=(1,), data=b"LastName\r\nAnn\r\n"),
            IngestUpload(lineage=(2,), data=b"LastName\r\nBob\r\n"),
        )
    )
    assert joined.lineage == (1, 2)
    assert joined.data == b"LastName\r\nAnn\r\nBob\r\n"
    with pytest.raises(IngestInputError):
        join_uploads(
            (
                IngestUpload(lineage=(1,), data=b"LastName\nAnn\n"),
                IngestUpload(lineage=(2,), data=b"FirstName\nBob\n"),
            )
        )


def test_the_plain_words_settings_say_a_bigger_load_goes_as_parts() -> None:
    bulk = LoadSettings().summary_lines()[-1]
    assert bulk.startswith("Bulk CSV:")
    assert "a bigger load goes as parts, one Bulk job each, one after another." in bulk
