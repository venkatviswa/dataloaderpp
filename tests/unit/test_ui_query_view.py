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
