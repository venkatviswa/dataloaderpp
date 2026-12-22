"""INT-031: the Validate page as laid out in mockup 07 (VAL-01 to VAL-08, VAL-11, GUI-01)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.preview import TableChoice, TableKind
from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.validation_page import ValidationPage
from dataloaderpp.ui.validation_view import FOOTER, ValidationPresenter
from tests.unit._workbench import CSV, Workbench, upsert_mapping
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


class _TwoTables:
    def __init__(self, bench: Workbench, second: str) -> None:
        self.ids = (bench.table.id, second)

    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        return tuple(
            TableChoice(
                artifact_id=table_id,
                kind=TableKind.IMPORTED,
                rows=6,
                created_at=datetime(2026, 12, 15, tzinfo=UTC),
            )
            for table_id in self.ids
        )


def _gated_page(
    qtbot: QtBot, bench: Workbench, tmp_path: Path
) -> tuple[ValidationPage, threading.Event, str]:
    """A page with two made-up tables whose run waits on the gate."""
    source = tmp_path / "second.csv"
    source.write_bytes(CSV)
    second = bench.imports.import_csv(bench.ws, source, CsvOptions(), active_client=bench.cid)
    gate = threading.Event()
    session = TargetSession(schema=Schema())

    def target(environment_id: str | None, sign_in: bool) -> TargetSession:
        gate.wait(5)
        return session

    presenter = ValidationPresenter(
        bench.validation, bench.mappings, _TwoTables(bench, second.table.id), target, bench.exports
    )
    page = ValidationPage(presenter)
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    page.set_environment("env-1", "Northwind sandbox")
    page._table.setCurrentIndex(page._table.findData(bench.table.id))
    page._chosen()
    return page, gate, second.table.id


def test_picking_another_table_during_a_run_keeps_the_run_with_its_table(
    qtbot: QtBot, bench: Workbench, tmp_path: Path
) -> None:
    """Review: a run's result is never shown, exported or handed on under another table."""
    page, gate, second = _gated_page(qtbot, bench, tmp_path)
    page._run.click()
    assert page.busy
    index = page._table.findData(second)
    page._table.setCurrentIndex(index)
    page._table.activated.emit(index)
    gate.set()
    qtbot.waitUntil(lambda: not page.busy)
    qtbot.wait(20)
    run = page.presenter.run_result
    assert run is not None
    assert run.table.id == bench.table.id
    assert page.presenter.table_id == bench.table.id
    assert page._table.currentData() == bench.table.id


def test_a_workspace_switch_during_a_run_applies_when_it_ends(
    qtbot: QtBot, bench: Workbench, tmp_path: Path
) -> None:
    """Review: a workspace switch made while the checks run waits, then applies."""
    page, gate, _second = _gated_page(qtbot, bench, tmp_path)
    page._run.click()
    assert page.busy
    page.show_workspace(None, None)
    assert page.presenter.workspace_id == bench.ws  # the run keeps its workspace
    gate.set()
    qtbot.waitUntil(lambda: not page.busy)
    qtbot.wait(20)
    assert page.presenter.workspace_id is None
    assert page.presenter.run_result is None
