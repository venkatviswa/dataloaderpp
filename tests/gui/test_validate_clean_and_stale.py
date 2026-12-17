"""INT-097: Validate after a clean run says no issues were found and folds the empty issue
panel away; once Map saves a newer mapping, the page says the checks are out of date
(VAL-01, VAL-09, AC-06, GUI-01, GUI-05)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.validation_page import ValidationPage
from tests.gui.test_validation_page import _page, _run
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_validation_hand_off import _set_aside_blocked


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


def _clean_run(qtbot: QtBot, bench: Workbench) -> ValidationPage:
    page = _page(qtbot, bench)
    _run(qtbot, page)
    _set_aside_blocked(page._presenter)
    page.refresh()
    return page


def test_a_clean_run_says_so_and_folds_the_detail_away(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    detail = page.findChild(QWidget, "valDetail")
    assert detail is not None
    assert not detail.isHidden()
    _run(qtbot, page)
    _set_aside_blocked(page._presenter)
    page.refresh()
    assert page._issues_empty.title() == "No issues found"
    assert page._issues_empty._hint.text() == "All 2 rows passed the checks. 4 rows are set aside."
    assert detail.isHidden()


def test_a_newer_mapping_says_the_checks_are_out_of_date(qtbot: QtBot, bench: Workbench) -> None:
    page = _clean_run(qtbot, bench)
    bench.mappings.save(
        bench.ws, upsert_mapping(excluded_sources=["Tier", "Parent Key"]), active_client=bench.cid
    )
    page.refresh()
    assert page._banner.text() == "Mapping v2 was saved after these checks. Run the checks again."
    assert not page._banner.isHidden()
