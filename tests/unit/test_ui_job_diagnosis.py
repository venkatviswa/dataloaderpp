"""INT-124: the Jobs page's card "What Salesforce said about each part" (board 28). One
row per part with retries, processing times and how Salesforce ran it, "blank" for a
number Salesforce didn't give (never 0), the Advisor hints named by part, and Salesforce's
message read from its restricted file only when asked. Fake sinks stand in for
Salesforce; every value is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.bulk_ingest import IngestJob, IngestJobState
from dataloaderpp.core.bulk_query import JobDiagnostics
from dataloaderpp.ui.jobs_view import BLANK, DiagnosisRow
from tests.unit.test_bulk_split_run import Split, SplitBulk
from tests.unit.test_ui_jobs_parts import presenter

MESSAGE = "InvalidBatch : Field name not found : Synthetic_Field__c"

SAID = {
    1: JobDiagnostics(
        retries=0,
        total_processing_ms=41_200,
        api_active_processing_ms=30_400,
        apex_processing_ms=9_800,
        job_type="V2Ingest",
        concurrency_mode="Parallel",
    ),
    2: JobDiagnostics(
        error_message=MESSAGE,
        retries=12,
        total_processing_ms=96_000,
        api_active_processing_ms=84_000,
        apex_processing_ms=72_000,
        job_type="V2Ingest",
        concurrency_mode="Parallel",
    ),
}


class SaidBulk(SplitBulk):
    """A split load whose parts carry what Salesforce said about each, from ``said``."""

    def __init__(self, said: dict[int, JobDiagnostics], **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.said = said

    def status(self, job_id: str) -> IngestJob:
        ended = super().status(job_id)
        if ended.state is not IngestJobState.JOB_COMPLETE:
            return ended
        diagnostics = self.said.get(int(job_id[-3:]), JobDiagnostics())
        return ended.model_copy(update={"diagnostics": diagnostics})


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def test_each_part_gets_a_row_with_salesforces_numbers(setup: Split) -> None:
    job = setup.sent(SaidBulk(SAID, outcomes=("saved", "failed")))
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    first, second = detail.diagnoses
    assert (first.part, first.retries, first.total, first.api, first.automation) == (
        "1 of 2",
        "0",
        "41.2 s",
        "30.4 s",
        "9.8 s",
    )
    assert first.run_as == "V2Ingest, Parallel"
    assert first.message == "None"
    assert not first.has_message
    assert (second.part, second.retries, second.total) == ("2 of 2", "12", "96.0 s")
    assert second.message == "Yes, below"
    assert second.has_message


def test_a_number_salesforce_left_out_reads_blank_never_zero(setup: Split) -> None:
    said = {1: JobDiagnostics(retries=1, total_processing_ms=38_700), 2: JobDiagnostics()}
    job = setup.sent(SaidBulk(said))
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    first, second = detail.diagnoses
    assert (first.api, first.automation, first.run_as) == (BLANK, BLANK, BLANK)
    assert BLANK == "blank"
    assert (second.retries, second.total) == (BLANK, BLANK)
    assert "0" not in (second.retries, second.total, second.api, second.automation)


def test_the_hints_name_the_part_they_are_about(setup: Split) -> None:
    job = setup.sent(SaidBulk(SAID, outcomes=("saved", "failed")))
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    assert detail.diagnosis_hints == (
        "Part 2: Salesforce retried this job's batches many times; try smaller parts or "
        "check for record locks.",
        "Part 2: Most time went to triggers, flows or other automation on this object.",
    )


def test_the_message_is_read_only_when_asked_and_never_held_in_the_detail(
    setup: Split,
) -> None:
    job = setup.sent(SaidBulk(SAID, outcomes=("saved", "failed")))
    shown = presenter(setup)
    detail = shown.select(job.header.id)
    assert detail is not None
    assert MESSAGE not in repr(detail)
    second = detail.diagnoses[1]
    assert isinstance(second, DiagnosisRow)
    assert shown.diagnosis_message(second.job_id) == MESSAGE
    assert shown.diagnosis_message(detail.diagnoses[0].job_id) is None


def test_a_job_with_nothing_said_has_no_rows(setup: Split) -> None:
    job = setup.started()
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    assert detail.diagnoses == ()
    assert detail.diagnosis_hints == ()


def test_a_job_sent_as_one_is_named_this_job(setup: Split) -> None:
    job = setup.started()
    setup.jobs.record_diagnosis(
        setup.ws, job.header.id, JobDiagnostics(retries=3), active_client=setup.cid
    )
    detail = presenter(setup).select(job.header.id)
    assert detail is not None
    (row,) = detail.diagnoses
    assert (row.part, row.retries, row.job_id) == ("This job", "3", job.header.id)
