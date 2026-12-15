"""INT-064: the Jobs page presenter as an operations console (Qt-free). Each job row has
an icon, a chip tone, its state and API in words and the text a search matches; the detail
leads with the outcome and its counts, and carries the quality bar's segments, the stages
with the time each was reached, the journal as a timeline, the stored result files and the
reconciled rows, never a field value."""

from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.core.journal import JobApi
from dataloaderpp.ui.jobs_view import (
    STATE_ICONS,
    ArtifactLine,
    JobRow,
    JobsPresenter,
    RecordLine,
    Stage,
    TimelineLine,
    matches,
)
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import FIVE, Setup


class Console(Setup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.presenter = JobsPresenter(self.jobs, self.plans, self.reconciler, self.registry)

    def open(self) -> JobsPresenter:
        self.presenter.show_workspace(self.workspace.id, self.client.id)
        return self.presenter

    def mixed(self) -> str:
        return self.collections_job(
            (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
        )

    def clean(self) -> str:
        return self.collections_job(
            (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
        )

    def running_bulk(self) -> str:
        job_id = self.start(JobApi.BULK_INGEST)
        self.jobs.begin_submit(self.workspace.id, job_id, active_client=self.client.id)
        self.jobs.submitted(
            self.workspace.id, job_id, "7505g00000ABCDEAAA", active_client=self.client.id
        )
        return job_id


@pytest.fixture
def console(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Console]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Console(tmp_path)
    yield made
    made.close()


def _row(presenter: JobsPresenter, job_id: str) -> JobRow:
    return next(row for row in presenter.rows if row.job_id == job_id)


def test_a_row_has_an_icon_a_chip_and_its_state_and_api_in_words(console: Console) -> None:
    ended = console.mixed()
    live = console.running_bulk()
    presenter = console.open()
    partial = _row(presenter, ended)
    assert partial.state_word == "Partial 3 of 5"
    assert partial.icon == "triangle-alert"
    assert partial.chip == "warning"
    assert partial.api == "REST"
    running = _row(presenter, live)
    assert running.state_word == "Running"
    assert running.icon == "refresh-cw"
    assert running.chip == "info"
    assert running.api == "Bulk"


def test_every_state_has_an_icon_already_in_the_app() -> None:
    shipped = {p.stem for p in Path("src/dataloaderpp/ui/icons").glob("*.svg")}
    assert set(STATE_ICONS.values()) <= shipped


def test_search_matches_every_word_in_title_environment_state_api_or_time(
    console: Console,
) -> None:
    ended = console.mixed()
    console.running_bulk()
    presenter = console.open()
    partial = _row(presenter, ended)
    assert matches(partial, "")
    assert matches(partial, "  ")
    assert matches(partial, "insert")
    assert matches(partial, "UAT partial")
    assert matches(partial, "rest")
    assert not matches(partial, "bulk")
    assert not matches(partial, "insert running")
    assert [row.job_id for row in presenter.rows if matches(row, "running")] != [ended]


def test_an_ended_job_leads_with_its_outcome_and_next_action(console: Console) -> None:
    job_id = console.mixed()
    detail = console.open().select(job_id)
    assert detail is not None
    assert detail.outcome == "Insert to Acme UAT completed with errors"
    assert detail.outcome_line == "3 committed · 2 failed · 0 not sent"
    assert detail.chip == "warning"
    assert detail.icon == "triangle-alert"
    assert detail.error_rows == 2


def test_a_clean_job_says_it_completed(console: Console) -> None:
    job_id = console.clean()
    detail = console.open().select(job_id)
    assert detail is not None
    assert detail.outcome == "Insert to Acme UAT completed"
    assert detail.chip == "success"
    assert detail.error_rows == 0


def test_a_running_job_says_so_and_has_no_counts_line(console: Console) -> None:
    job_id = console.running_bulk()
    detail = console.open().select(job_id)
    assert detail is not None
    assert detail.outcome == "Insert to Acme UAT is running"
    assert detail.outcome_line == ""
    assert detail.chip == "info"
    assert detail.distribution == ()


def test_the_bar_splits_the_planned_rows_by_outcome(console: Console) -> None:
    job_id = console.mixed()
    detail = console.open().select(job_id)
    assert detail is not None
    assert [tone for tone, _ in detail.distribution] == ["success", "danger", "warning", "neutral"]
    shares = [share for _, share in detail.distribution]
    assert shares == pytest.approx([0.6, 0.4, 0.0, 0.0])


def test_stages_show_how_far_the_job_got_and_when(console: Console) -> None:
    ended = console.mixed()
    live = console.running_bulk()
    presenter = console.open()
    detail = presenter.select(ended)
    assert detail is not None
    assert [stage.name for stage in detail.stages] == [
        "Approved",
        "Sending",
        "Running",
        "Collecting results",
        "Partial",
    ]
    assert all(isinstance(stage, Stage) for stage in detail.stages)
    assert all(stage.reached for stage in detail.stages)
    assert all(stage.at for stage in detail.stages)
    assert detail.stages[-1].tone == "warning"
    assert detail.stages[-1].current
    running = presenter.select(live)
    assert running is not None
    assert [stage.reached for stage in running.stages] == [True, True, True, False, False]
    assert running.stages[2].current
    assert running.stages[-1].name == "Outcome"
    assert running.stages[-1].at == ""


def test_the_timeline_is_the_journal_in_words(console: Console) -> None:
    job_id = console.mixed()
    detail = console.open().select(job_id)
    assert detail is not None
    lines = detail.timeline
    assert all(isinstance(line, TimelineLine) for line in lines)
    assert [line.state for line in lines] == [
        "Approved, not sent",
        "Sending",
        "Running",
        "Collecting results",
        "Partial",
    ]
    assert lines[0].what == "The plan was approved."
    assert lines[1].counts == "5 rows sent"
    assert lines[-1].counts == "3 committed · 2 failed · 0 not sent"
    assert lines[-1].tone == "warning"
    assert all(line.at for line in lines)


def test_artifacts_list_the_stored_result_files(console: Console) -> None:
    job_id = console.mixed()
    detail = console.open().select(job_id)
    assert detail is not None
    assert detail.artifacts == (
        ArtifactLine(kind="Success results", rows=3, stored_as=detail.artifacts[0].stored_as),
        ArtifactLine(kind="Failure results", rows=2, stored_as=detail.artifacts[1].stored_as),
    )
    assert detail.artifacts[0].stored_as.startswith("art_")
    assert detail.artifacts[0].rows_text == "3 rows"


def test_records_list_every_row_with_its_outcome_id_and_codes_never_values(
    console: Console,
) -> None:
    job_id = console.mixed()
    detail = console.open().select(job_id)
    assert detail is not None
    records = detail.records
    assert all(isinstance(line, RecordLine) for line in records)
    assert [(line.row, line.outcome) for line in records] == [
        (1, "Committed"),
        (2, "Committed"),
        (3, "Failed"),
        (4, "Rolled back"),
        (5, "Committed"),
    ]
    assert records[0].record_id == "003000000000001AAA"
    assert records[0].tone == "success"
    assert records[2].record_id == ""
    assert records[2].errors == "REQUIRED_FIELD_MISSING (LastName)"
    assert records[2].tone == "danger"
    assert records[3].errors == "ALL_OR_NONE_OPERATION_ROLLED_BACK"
    joined = " ".join(f"{line.record_id} {line.errors}" for line in records)
    for value in ("Cy", "Di", "555-0102", "555-0103"):
        assert value not in joined
    assert detail.records_note == ""


def test_a_bulk_job_has_no_records_and_says_why(console: Console) -> None:
    job_id = console.running_bulk()
    detail = console.open().select(job_id)
    assert detail is not None
    assert detail.records == ()
    assert detail.records_note
