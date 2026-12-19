"""INT-119: the Jobs page names the parts of a load sent as several Bulk jobs. The list
shows the plan's job with its part count, the detail lists each part with its state,
counts and Salesforce job, and the reconciled rows join every part's result files. Fake
sinks stand in for Salesforce; every value is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.journal import JobRecord
from dataloaderpp.ui.jobs_view import JobsPresenter
from tests.unit._workbench import ACCOUNT
from tests.unit.test_bulk_split_run import Split, SplitBulk, remote
from tests.unit.test_send_service import Sinks, sinks


class Uploads:
    def __init__(self, setup: Split) -> None:
        self.setup = setup

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[IngestTarget, IngestUpload]:
        return self.setup.sender.rebuild_bulk(
            workspace_id, job_id, self.setup.describe_of, active_client=active_client
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def presenter(setup: Split) -> JobsPresenter:
    shown = JobsPresenter(setup.jobs, setup.plans, setup.reconciler, setup.registry, Uploads(setup))
    shown.show_workspace(setup.ws, setup.cid)
    return shown


def test_the_list_shows_the_plans_job_with_its_part_count(setup: Split) -> None:
    job = setup.sent(SplitBulk(outcomes=("saved", "failed")))
    rows = presenter(setup).rows
    assert [row.job_id for row in rows] == [job.header.id]
    assert rows[0].api == "Bulk · 2 parts"
    assert "2 parts" in rows[0].search_text


def test_the_detail_lists_each_part_and_joins_their_results(setup: Split) -> None:
    job = setup.sent(SplitBulk(outcomes=("saved", "failed")))
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    assert detail.parts_heading == "Sent as 2 Bulk jobs, one after another"
    assert detail.parts == (
        f"Part 1 of 2: Succeeded · 1 committed, 0 failed, 0 not sent of 1 · Salesforce job "
        f"{remote(1)}",
        f"Part 2 of 2: Failed · 0 committed, 1 failed, 0 not sent of 1 · Salesforce job "
        f"{remote(2)}",
    )
    counts = detail.counts
    assert (counts.planned, counts.committed, counts.failed, counts.not_sent) == (2, 1, 1, 0)
    assert len(detail.records) == 2
    assert detail.can_retry


def test_a_part_never_started_says_so(setup: Split) -> None:
    job: JobRecord = setup.split_job()

    def cancel_once(_job_id: str) -> None:
        setup.jobs.request_cancel(setup.ws, job.header.id, active_client=setup.cid)

    setup.send(
        job, ACCOUNT, Sinks(collections=sinks().collections, bulk=SplitBulk(on_status=cancel_once))
    )
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    assert detail.parts[1] == "Part 2 of 2: not started · 1 row"
    assert detail.counts.not_sent == 2


def test_a_job_that_fits_one_bulk_job_shows_no_parts(setup: Split) -> None:
    job = setup.started()
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    assert detail.parts_heading == ""
    assert detail.parts == ()
    assert presenter(setup).rows[0].api in {"Bulk", "REST"}
