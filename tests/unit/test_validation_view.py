"""INT-031: the Validate page presenter, without Qt (VAL-01 to VAL-08, VAL-11, mockup 07)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.validation_view import (
    CHECK_WORDS,
    FOOTER,
    ValidationPresenter,
)
from tests.unit._workbench import ACCOUNT, Workbench, upsert_mapping
from tests.unit.test_mapping_view import Schema, Tables


class Finder:
    def __init__(self) -> None:
        self.asked = 0

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        self.asked += 1
        return []


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


def _presenter(
    bench: Workbench, session: TargetSession | None = None, *, bound: bool = True
) -> ValidationPresenter:
    chosen = session or TargetSession(schema=Schema())
    presenter = ValidationPresenter(
        bench.validation,
        bench.mappings,
        Tables(bench),
        lambda env, sign_in: chosen if bound else None,
        bench.exports,
    )
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    presenter.tables()
    presenter.choose(bench.table.id, "account-upsert")
    return presenter


def test_every_check_code_has_words() -> None:
    from dataloaderpp.core.validation_runs import ALL_CHECKS

    assert set(ALL_CHECKS) <= set(CHECK_WORDS)
    assert "not a Salesforce dry run" in FOOTER


def test_the_page_says_what_is_missing(bench: Workbench) -> None:
    presenter = ValidationPresenter(
        bench.validation, bench.mappings, Tables(bench), lambda e, s: None, bench.exports
    )
    assert presenter.can_run() == "Open a workspace to validate one of its tables."
    presenter.set_workspace(bench.ws, bench.cid)
    assert presenter.mappings()[0] == ("account-upsert", "account-upsert · v1")
    assert presenter.can_run() == "Pick a table to check."
    presenter.choose(bench.table.id, "account-upsert")
    assert presenter.can_run() == "Pick a target environment in the left panel."
    with pytest.raises(DataLoaderError):
        presenter.run()


def test_an_unbound_environment_asks_for_a_sign_in(bench: Workbench) -> None:
    presenter = _presenter(bench, bound=False)
    with pytest.raises(DataLoaderError, match="Sign in once"):
        presenter.run()


def test_an_offline_run_fills_the_tiles_and_issues(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.run() == "Checked 6 rows: 4 blocked."
    tiles = {t.label: t.count for t in presenter.tiles()}
    assert tiles["Blocked"] == 4
    assert sum(tiles.values()) == 6
    assert "offline, lookups not checked" in presenter.checked()
    assert presenter.title().endswith("mapping v1 → Account upsert on Northwind sandbox")
    issues = presenter.issues()
    assert issues[0].readiness is Readiness.BLOCKED
    assert {i.code for i in issues} >= {"too_long", "duplicate_key", "not_a_number"}
    run = presenter.run_result
    assert run is not None
    assert run.summary.rows_blocked == 4  # what the step footer reads (INT-086)


def test_an_issue_shows_its_rows(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    index = next(i for i, line in enumerate(presenter.issues()) if line.code == "too_long")
    detail = presenter.select_issue(index)
    assert detail is not None
    assert detail.heading == "Too long · 1 rows blocked"
    assert detail.headers == ("Row", "Legacy Key", "Company", "Length")
    assert detail.rows[0][0] == "3"
    assert detail.rows[0][-1] == "270"
    assert detail.rows[0][2].endswith("…")  # long values are cut for the screen only
    assert detail.shown == "Showing 1 of 1"
    assert presenter.select_issue(99) is None


def test_setting_rows_aside_and_putting_them_back(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    index = next(i for i, line in enumerate(presenter.issues()) if line.code == "duplicate_key")
    presenter.select_issue(index)
    assert presenter.exclude_issue() == "2 rows set aside."
    assert "2 rows set aside" in presenter.excluded_note()
    assert presenter.include_all() == "2 rows back in."
    assert presenter.excluded_note() == ""
    assert presenter.include_all() == "No rows are set aside."


def test_exporting_clean_rows_keeps_a_table_first(bench: Workbench, tmp_path: Path) -> None:
    presenter = _presenter(bench)
    assert presenter.can_export() == "Run the checks first."
    presenter.run()
    target = tmp_path / "clean.csv"
    message = presenter.export("clean", str(target), "csv")
    assert message == "Kept 2 clean rows as a new table and exported them."
    assert pl.read_csv(target).height == 2


def test_exporting_issue_rows_adds_the_issues_column(bench: Workbench, tmp_path: Path) -> None:
    presenter = _presenter(bench)
    presenter.run()
    target = tmp_path / "issues.csv"
    presenter.export("issues", str(target), "csv")
    assert "Issues" in pl.read_csv(target).columns


def test_a_signed_in_run_looks_parents_up(bench: Workbench) -> None:
    lookup = upsert_mapping(
        mapping_id="account-parent",
        fields=[
            {"target": "Legacy_Key__c", "source": "Legacy Key"},
            {
                "target": "ParentId",
                "source": "Parent Key",
                "lookup": {"object": "Account", "field": "Legacy_Key__c"},
            },
        ],
        excluded_sources=["Company", "Score", "Tier", "Fax"],
    )
    bench.mappings.save(bench.ws, lookup, active_client=bench.cid)
    finder = Finder()
    presenter = _presenter(bench, TargetSession(schema=Schema(), finder=finder))
    presenter.choose(bench.table.id, "account-parent")
    presenter.run(sign_in=True)
    assert finder.asked == 1
    assert "lookups checked in the org" in presenter.checked()


def test_changing_the_table_clears_the_result(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    presenter.choose(None, "account-upsert")
    assert presenter.run_result is None
    assert presenter.tiles() == ()
    assert presenter.banner() == "Pick a table to check."


def _unused(describe: ObjectDescribe) -> ObjectDescribe:  # keeps ACCOUNT imported for Schema
    return describe or ACCOUNT


def test_an_issue_names_the_column_to_fix(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.issue_source() is None
    presenter.run()
    index = next(i for i, line in enumerate(presenter.issues()) if line.code == "too_long")
    presenter.select_issue(index)
    assert presenter.issue_source() == (bench.table.id, "Company")


# -- INT-097: a clean run, and checks made with an older mapping ---------------------------


def _clean(presenter: ValidationPresenter) -> None:
    from tests.unit.test_validation_hand_off import _set_aside_blocked

    _set_aside_blocked(presenter)


def test_a_clean_run_says_no_issues_were_found(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.issues_empty() == ("No issues yet", "Run the checks first.")
    presenter.run()
    _clean(presenter)
    assert presenter.issues() == ()
    assert presenter.issues_empty() == (
        "No issues found",
        "All 2 rows passed the checks. 4 rows are set aside.",
    )


def test_a_newer_mapping_puts_the_checks_out_of_date(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    _clean(presenter)
    assert presenter.stale() is None
    bench.mappings.save(
        bench.ws, upsert_mapping(excluded_sources=["Tier", "Parent Key"]), active_client=bench.cid
    )
    words = "Mapping v2 was saved after these checks. Run the checks again."
    assert presenter.stale() == words
    assert presenter.banner() == words
    with pytest.raises(DataLoaderError, match="Run the checks again"):
        presenter.hand_off()
    presenter.run()
    assert presenter.stale() is None
    assert presenter.title().endswith("mapping v2 → Account upsert on Northwind sandbox")
