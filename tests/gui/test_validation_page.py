"""INT-031: the Validate page as laid out in mockup 07 (VAL-01 to VAL-08, VAL-11, GUI-01)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import polars as pl
import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.validation_page import ValidationPage
from dataloaderpp.ui.validation_view import FOOTER, ValidationPresenter
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


def _page(qtbot: QtBot, bench: Workbench) -> ValidationPage:
    session = TargetSession(schema=Schema())
    presenter = ValidationPresenter(
        bench.validation,
        bench.mappings,
        Tables(bench),
        lambda env, sign_in: session,
        bench.exports,
    )
    page = ValidationPage(presenter)
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    page.set_environment("env-1", "Northwind sandbox")
    return page


def _run(qtbot: QtBot, page: ValidationPage) -> list[str]:
    words: list[str] = []
    page.message.connect(words.append)
    page._run.click()
    qtbot.waitUntil(lambda: not page.busy and any(w.startswith("Checked") for w in words))
    return words


def test_before_a_run_the_page_says_what_to_do(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    assert page._table.currentData() == bench.table.id  # the only table is picked
    assert page._mapping.currentData() == "account-upsert"
    assert page._run.isEnabled(), page._run.toolTip()
    assert page._run.text() == "Run checks"
    assert not page._export_clean.isEnabled()
    assert not hasattr(page, "_load")  # INT-086: the window's step footer leads on to Load
    assert page.findChild(type(page._checked), "valFooterNote").text() == FOOTER


def test_a_run_fills_the_tiles_issues_and_rows(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    words = _run(qtbot, page)
    assert words[-1] == "Checked 6 rows: 4 blocked."
    counts = {caption.text(): count.text() for count, caption in page._tiles}
    assert counts["Blocked"] == "4"
    assert page._run.text() == "Re-run checks"
    assert page._issues.count() >= 3
    assert page._issues.currentRow() == 0
    assert page._rows.rowCount() >= 1
    assert page.presenter.run_result is not None
    assert page.presenter.run_result.summary.rows_blocked == 4


def test_fix_in_prepare_names_the_table_and_column(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    _run(qtbot, page)
    lines = page.presenter.issues()
    index = next(i for i, line in enumerate(lines) if line.code == "too_long")
    page._issues.setCurrentRow(index)
    assert page._heading.text() == "Too long · 1 rows blocked"
    asked: list[tuple[str, str]] = []
    page.fixRequested.connect(lambda table, column: asked.append((table, column)))
    page._fix.click()
    assert asked == [(bench.table.id, "Company")]


def test_excluding_and_putting_rows_back(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    words = _run(qtbot, page)
    lines = page.presenter.issues()
    page._issues.setCurrentRow(
        next(i for i, line in enumerate(lines) if line.code == "duplicate_key")
    )
    page._exclude.click()
    assert words[-1] == "2 rows set aside."
    assert "2 rows set aside" in page._excluded.text()
    assert page._include.isEnabled()
    page._include.click()
    assert words[-1] == "2 rows back in."
    assert page._excluded.isHidden()


def test_export_clean_rows_writes_the_file_and_keeps_a_table(
    qtbot: QtBot, bench: Workbench, tmp_path: Path
) -> None:
    page = _page(qtbot, bench)
    _run(qtbot, page)
    target = tmp_path / "clean.csv"
    page.pick_export_path = lambda which: (str(target), "csv")  # type: ignore[method-assign]
    kept: list[bool] = []
    page.tableKept.connect(lambda: kept.append(True))
    assert page._export_clean.isEnabled()
    page._export_clean.click()
    assert kept == [True]
    assert pl.read_csv(target).height == 2


def test_a_failed_run_is_worded_and_the_page_stays_usable(qtbot: QtBot, bench: Workbench) -> None:
    presenter = ValidationPresenter(
        bench.validation, bench.mappings, Tables(bench), lambda e, s: None, bench.exports
    )
    page = ValidationPage(presenter)
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    page.set_environment("env-1", "Northwind sandbox")
    words: list[str] = []
    page.message.connect(words.append)
    page._run.click()
    qtbot.waitUntil(lambda: not page.busy and len(words) >= 2)
    assert "Sign in once" in words[-1]
    assert page._run.isEnabled()
