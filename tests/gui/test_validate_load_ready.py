"""INT-149 (board 46): Validate's Download load-ready CSV writes the ready rows as the CSV a
load would send, with the manifest beside it; it is off before the checks run, once a newer
mapping is saved, and when every row is blocked. Every value here is made up."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.application.exports import LoadReadyService
from dataloaderpp.core.exports import DATA_LOADER_NOTE
from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.validation_page import ValidationPage
from dataloaderpp.ui.validation_view import (
    LOAD_READY_ALL_BLOCKED,
    LOAD_READY_NOT_VALIDATED,
    ValidationPresenter,
)
from tests.gui.test_validation_page import _run
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


def _page(qtbot: QtBot, bench: Workbench, load_ready: Any = None) -> ValidationPage:
    session = TargetSession(schema=Schema())
    presenter = ValidationPresenter(
        bench.validation,
        bench.mappings,
        Tables(bench),
        lambda env, sign_in: session,
        bench.exports,
        load_ready
        or LoadReadyService(bench.workspaces, bench.validation, bench.mappings, bench.files),
    )
    page = ValidationPage(presenter)
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    page.set_environment("env-1", "Northwind sandbox")
    return page


def test_download_is_off_until_the_checks_run(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    assert page._download.text() == "Download load-ready CSV"
    assert not page._download.isEnabled()
    assert page._download.toolTip().startswith(LOAD_READY_NOT_VALIDATED)


def test_download_writes_the_ready_rows_and_the_manifest(
    qtbot: QtBot, bench: Workbench, tmp_path: Path
) -> None:
    page = _page(qtbot, bench)
    _run(qtbot, page)
    assert page._download.isEnabled(), page._download.toolTip()
    note = page.presenter.load_ready_note()
    assert note == (
        "2 ready rows, UTF-8, comma. The 4 rows that can't load are left out and listed "
        "in the manifest beside it."
    )
    assert page._download.toolTip() == f"{note}\n\n{DATA_LOADER_NOTE}"
    assert page.presenter.load_ready_name().endswith(".load-ready.csv")
    target = tmp_path / "accounts.csv"
    page.pick_load_ready_path = lambda: str(target)  # type: ignore[method-assign]
    words: list[str] = []
    page.message.connect(words.append)
    page._download.click()
    assert words[-1] == (
        "Wrote 2 rows to accounts.csv. Left out 4 rows that can't load, listed in "
        "accounts.manifest.json."
    )
    assert len(target.read_text(encoding="utf-8").splitlines()) == 3
    manifest = json.loads((tmp_path / "accounts.manifest.json").read_text(encoding="utf-8"))
    assert manifest["rows_left_out"] == 4


def test_download_is_off_once_a_newer_mapping_is_saved(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    _run(qtbot, page)
    bench.mappings.save(
        bench.ws, upsert_mapping(excluded_sources=["Tier", "Parent Key"]), active_client=bench.cid
    )
    page.refresh()
    assert not page._download.isEnabled()
    assert "Run the checks again" in page._download.toolTip()


class _NothingReady(LoadReadyService):
    def ready_rows(self, run: Any) -> int:
        return 0


def test_download_is_off_when_every_row_is_blocked(qtbot: QtBot, bench: Workbench) -> None:
    nothing = _NothingReady(bench.workspaces, bench.validation, bench.mappings, bench.files)
    page = _page(qtbot, bench, nothing)
    _run(qtbot, page)
    assert not page._download.isEnabled()
    assert page._download.toolTip().startswith(LOAD_READY_ALL_BLOCKED)
