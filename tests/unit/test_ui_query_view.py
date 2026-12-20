"""INT-025: the Query page presenter, Qt-free (GUI-01). The words for refusals, the row
cap, paging and history, over the real workbench and a scripted reader."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.soql import SoqlCancelledError
from dataloaderpp.ui.query_view import (
    CANCELLED,
    HISTORY_SIZE,
    NO_ENVIRONMENT,
    NO_WORKSPACE,
    VALID,
    QueryPresenter,
    QuerySession,
)
from tests.unit._reads_fakes import SOURCE_ORG
from tests.unit.test_soql_workbench import FakeReader, Setup

SOQL = "SELECT Id, Name, BillingState FROM Account"


class EmptySchema:
    def objects(self) -> object:
        raise DataLoaderError("describe failed")

    def describe(self, object_name: str) -> object:
        raise DataLoaderError(f"no {object_name}")


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.store.close()


def _presenter(setup: Setup, total: int, *, row_cap: int = 50_000) -> QueryPresenter:
    bench = setup.bench(FakeReader(total), row_cap=row_cap)
    session = QuerySession(workbench=bench, schema=EmptySchema(), org_id=SOURCE_ORG)  # type: ignore[arg-type]
    presenter = QueryPresenter(lambda _env: session)
    presenter.set_environment("env_dev", "Northwind / Sales / DEV", production=False)
    return presenter


def _never() -> bool:
    return False


def test_without_an_environment_nothing_can_run() -> None:
    presenter = QueryPresenter(lambda _env: pytest.fail("connected"))
    assert presenter.banner() == NO_ENVIRONMENT
    assert presenter.validate(SOQL).runnable is False
    assert presenter.validate(SOQL).valid == VALID


def test_a_failed_sign_in_or_network_is_said_in_words() -> None:
    def refuse(_env: str) -> QuerySession:
        raise ConnectionRefusedError

    presenter = QueryPresenter(refuse)
    presenter.set_environment("env_dev", "DEV", production=True)
    assert "Couldn't reach Salesforce" in presenter.banner()
    assert "dlpp login" in presenter.banner()
    assert presenter.production is False


def test_a_sandbox_banner_says_read_only_without_production(setup: Setup) -> None:
    banner = _presenter(setup, 5).banner()
    assert banner.startswith("Read-only · Northwind / Sales / DEV")
    assert "Production" not in banner


def test_a_failed_describe_leaves_the_explorer_empty_or_says_why(setup: Setup) -> None:
    presenter = _presenter(setup, 5)
    assert presenter.objects() == ()
    assert presenter.fields("Account")[0][0].startswith("Couldn't read fields")


def test_history_keeps_the_newest_first_in_memory_only(setup: Setup) -> None:
    presenter = _presenter(setup, 5)
    for number in range(HISTORY_SIZE + 3):
        text = f"{SOQL} LIMIT {number + 1}"
        presenter.finished(text, presenter.run(text, include_deleted=False, cancelled=_never))
    history = presenter.history()
    assert len(history) == HISTORY_SIZE
    assert history[0].endswith(f"LIMIT {HISTORY_SIZE + 3}")
    presenter.finished(
        history[3], presenter.run(history[3], include_deleted=False, cancelled=_never)
    )
    assert presenter.history()[0] == history[3]
    assert len(presenter.history()) == HISTORY_SIZE


def test_a_capped_result_cannot_be_kept_and_says_why(setup: Setup) -> None:
    presenter = _presenter(setup, 300, row_cap=120)
    presenter.set_workspace(setup.workspace.id, setup.client.id)
    presenter.finished(SOQL, presenter.run(SOQL, include_deleted=False, cancelled=_never))
    assert presenter.results_title().startswith("Results: first 120 of 300 rows (row cap)")
    reason = presenter.keep_reason()
    assert reason is not None
    assert "row cap of 120" in reason
    with pytest.raises(DataLoaderError):
        presenter.open_dataset()


def test_without_a_workspace_results_cannot_be_kept(setup: Setup) -> None:
    presenter = _presenter(setup, 5)
    presenter.finished(SOQL, presenter.run(SOQL, include_deleted=False, cancelled=_never))
    assert presenter.keep_reason() == NO_WORKSPACE


def test_paging_stops_at_both_ends(setup: Setup) -> None:
    presenter = _presenter(setup, 150)
    presenter.finished(SOQL, presenter.run(SOQL, include_deleted=False, cancelled=_never))
    assert presenter.can_page() == (False, True)
    presenter.previous_page()
    assert presenter.page_line() == "Rows 1 to 100 of 150"
    presenter.next_page()
    presenter.next_page()
    assert presenter.page_line() == "Rows 101 to 150 of 150"
    page = presenter.grid_page()
    assert page is not None
    assert page.row_numbers[0] == 101


def test_failures_are_worded() -> None:
    assert QueryPresenter.failed(SoqlCancelledError()) == CANCELLED
    assert QueryPresenter.failed(DataLoaderError("Refused.")) == "✗ Refused."
    assert "unexpectedly" in QueryPresenter.failed(RuntimeError("secret value"))
    assert "secret value" not in QueryPresenter.failed(RuntimeError("secret value"))


# -- INT-123: Run as Bulk job (boards 26 and 27) ---------------------------------------


from dataclasses import dataclass  # noqa: E402
from datetime import UTC, datetime  # noqa: E402

from dataloaderpp.application.bulk_query import QueryExport  # noqa: E402
from dataloaderpp.application.bulk_query.service import QueryProgress  # noqa: E402
from dataloaderpp.core.bulk_query import (  # noqa: E402
    QueryJob,
    QueryJobAbortedError,
    QueryJobState,
    QueryOperation,
    QueryRequest,
)
from dataloaderpp.core.models import Artifact  # noqa: E402
from dataloaderpp.core.routing import Allocation, LimitValue, OrgLimits  # noqa: E402
from dataloaderpp.ui.query_view import BULK_ACTION, BulkReview  # noqa: E402

JOB = "750SYNTH0000Q01AAA"


@dataclass
class Field:
    name: str
    type: str


@dataclass
class Described:
    fields: list[Field]


class AddressSchema(EmptySchema):
    def describe(self, object_name: str) -> object:
        return Described([Field("Id", "id"), Field("BillingAddress", "address")])


class FakeLimits:
    def __init__(self, remaining: int = 9_997, fail: bool = False) -> None:
        self.remaining, self.fail = remaining, fail

    def read_limits(self) -> OrgLimits:
        if self.fail:
            raise DataLoaderError("limits failed")
        return OrgLimits(
            values={
                Allocation.DAILY_BULK_V2_QUERY_JOBS: LimitValue(
                    maximum=10_000, remaining=self.remaining
                )
            },
            read_at=datetime(2026, 12, 20, 9, 0, tzinfo=UTC),
        )


class FakeBulk:
    def __init__(self, table: Artifact | None = None, error: Exception | None = None) -> None:
        self.table, self.error = table, error
        self.runs: list[tuple[str, QueryRequest, frozenset[str]]] = []

    def run(
        self,
        workspace_id: str,
        request: QueryRequest,
        *,
        active_client: str | None,
        compound_fields: frozenset[str] = frozenset(),
        on_progress: object = None,
        cancelled: object = None,
    ) -> QueryExport:
        self.runs.append((workspace_id, request, compound_fields))
        if callable(on_progress):
            job = QueryJob(id=JOB, state=QueryJobState.IN_PROGRESS, records_processed=640_000)
            on_progress(QueryProgress(job=job, pages=0))
        if self.error is not None:
            raise self.error
        return QueryExport(
            job_id=JOB,
            operation=request.operation,
            pages=4,
            rows=1_284_330,
            source=None,
            table=self.table,
            pk_chunking=True,
        )


def _bulk_presenter(
    setup: Setup,
    total: int,
    *,
    bulk: FakeBulk | None = None,
    limits: FakeLimits | None = None,
    schema: object | None = None,
    workspace: bool = True,
) -> QueryPresenter:
    bench = setup.bench(FakeReader(total), row_cap=120)
    session = QuerySession(
        workbench=bench,
        schema=schema or EmptySchema(),  # type: ignore[arg-type]
        org_id=SOURCE_ORG,
        bulk=bulk or FakeBulk(),
        limits=limits or FakeLimits(),
    )
    presenter = QueryPresenter(lambda _env: session)
    presenter.set_environment("env_dev", "DEV", production=False)
    if workspace:
        presenter.set_workspace(setup.workspace.id, setup.client.id)
    return presenter


def test_a_capped_result_offers_a_bulk_job_by_name(setup: Setup) -> None:
    presenter = _bulk_presenter(setup, 300)
    assert presenter.bulk_offer() is None
    presenter.finished(SOQL, presenter.run(SOQL, include_deleted=False, cancelled=_never))
    offer = presenter.bulk_offer()
    assert offer is not None
    assert offer.startswith("The result stopped at the row cap of 120, so it isn't complete.")
    assert "costs 1 Bulk query job instead of 1 query call" in offer
    reason = presenter.keep_reason()
    assert reason is not None
    assert BULK_ACTION in reason


def test_the_review_shows_rows_budget_and_the_chunking_hint(setup: Setup) -> None:
    presenter = _bulk_presenter(setup, 1_284_330)
    review = presenter.review_bulk(f"{SOQL} ORDER BY Name", include_deleted=False)
    assert isinstance(review, BulkReview)
    assert review.refusal is None
    assert review.start_reason is None
    lines = dict(review.lines)
    assert lines["Object"] == "Account"
    assert lines["Rows"] == "about 1,284,330 rows"
    assert lines["Records"] == "live records only"
    assert "workspace table" in lines["Result"]
    assert lines["API budget"] == "Bulk query jobs today: 3 of 10,000 used"
    assert review.hint is not None
    assert "ORDER BY" in review.hint
    assert review.can_remove_order is True
    assert "ORDER BY" not in presenter.remove_order_by(review.text)


def test_a_refused_query_costs_no_job_and_no_call(setup: Setup) -> None:
    bulk = FakeBulk()
    presenter = _bulk_presenter(setup, 10, bulk=bulk)
    review = presenter.review_bulk(
        "SELECT Industry, COUNT(Id) FROM Account GROUP BY Industry", include_deleted=False
    )
    assert review.refusal is not None
    assert "GROUP BY" in review.refusal
    assert "no job was created" in review.refusal
    assert review.lines == ()
    assert bulk.runs == []


def test_compound_fields_from_the_describe_are_refused(setup: Setup) -> None:
    presenter = _bulk_presenter(setup, 10, schema=AddressSchema())
    review = presenter.review_bulk("SELECT Id, BillingAddress FROM Account", include_deleted=False)
    assert review.refusal is not None
    assert "address or location" in review.refusal


def test_no_budget_left_or_no_workspace_stops_the_start(setup: Setup) -> None:
    none_left = _bulk_presenter(setup, 10, limits=FakeLimits(remaining=0))
    review = none_left.review_bulk(SOQL, include_deleted=False)
    assert review.start_reason is not None
    assert "No Bulk query jobs are left today" in review.start_reason
    unread = _bulk_presenter(setup, 10, limits=FakeLimits(fail=True))
    assert dict(unread.review_bulk(SOQL, include_deleted=False).lines)["API budget"] == (
        "Couldn't read today's Bulk query job budget."
    )
    loose = _bulk_presenter(setup, 10, workspace=False)
    assert loose.review_bulk(SOQL, include_deleted=False).start_reason == NO_WORKSPACE


def test_starting_runs_the_service_and_keeps_the_table(setup: Setup) -> None:
    bulk = FakeBulk(table=None)
    presenter = _bulk_presenter(setup, 1_284_330, bulk=bulk)
    review = presenter.review_bulk(SOQL, include_deleted=True)
    cards: list[object] = []
    export = presenter.start_bulk(review, on_progress=cards.append, cancelled=_never)
    workspace_id, request, _compound = bulk.runs[0]
    assert workspace_id == setup.workspace.id
    assert request.operation is QueryOperation.QUERY_ALL
    assert request.soql == SOQL
    card = presenter.bulk_card(cards[0])  # type: ignore[arg-type]
    assert card.job_id == JOB
    assert dict(card.lines)["Records so far"] == "640,000"
    assert card.fraction == pytest.approx(640_000 / 1_284_330)
    done = presenter.bulk_finished(export)
    assert done.startswith("Done: 1,284,330 rows in 4 files")
    facts = dict(presenter.facts())
    assert facts["Bulk job"] == JOB
    assert facts["Split into chunks"] == "Yes"
    assert presenter.bulk_table() is None


def test_open_as_dataset_after_a_bulk_job_names_its_table(setup: Setup) -> None:
    presenter = _presenter(setup, 5)
    presenter.set_workspace(setup.workspace.id, setup.client.id)
    presenter.finished(SOQL, presenter.run(SOQL, include_deleted=False, cancelled=_never))
    kept = presenter.open_dataset()
    bulk = _bulk_presenter(setup, 10, bulk=FakeBulk(table=kept))
    review = bulk.review_bulk(SOQL, include_deleted=False)
    bulk.bulk_finished(bulk.start_bulk(review, on_progress=lambda _p: None, cancelled=_never))
    assert bulk.bulk_table() == kept.id


def test_bulk_failures_and_cancel_are_worded(setup: Setup) -> None:
    presenter = _bulk_presenter(setup, 10)
    cancelled = presenter.bulk_failed(QueryJobAbortedError("x"), cancelled=True)
    assert "stopped in Salesforce" in cancelled
    assert "Nothing was kept" in cancelled
    assert presenter.bulk_failed(DataLoaderError("Refused."), cancelled=False) == "✗ Refused."
    assert "secret" not in presenter.bulk_failed(RuntimeError("secret"), cancelled=False)
