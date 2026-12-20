"""INT-124: the Jobs page's "What Salesforce said about each part" card as drawn on board
28. A row per part, the hints, the "blank" note, and Salesforce's message closed behind
Show message until asked, never written to the log. Every value is made up."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QTableWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.ui.jobs_page import JobsPage
from tests.unit.test_bulk_split_run import Split
from tests.unit.test_ui_job_diagnosis import MESSAGE, SAID, SaidBulk
from tests.unit.test_ui_jobs_parts import presenter


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def _page(qtbot: QtBot, setup: Split) -> JobsPage:
    page = JobsPage(presenter(setup))
    qtbot.addWidget(page)
    page.resize(1280, 900)
    page.show()
    page.show_workspace(setup.ws, setup.cid)
    return page


def _find[T](page: JobsPage, kind: type[T], name: str) -> T:
    found = page.findChild(kind, name)  # type: ignore[arg-type]
    assert found is not None, name
    return found  # type: ignore[return-value]


def test_the_card_lists_each_part_as_drawn(qtbot: QtBot, setup: Split) -> None:
    job = setup.sent(SaidBulk(SAID, outcomes=("saved", "failed")))
    page = _page(qtbot, setup)
    page.show_job(job.header.id)
    card = _find(page, QFrame, "jobSaid")
    table = _find(page, QTableWidget, "jobSaidTable")
    assert card.isVisible()
    headers = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]  # type: ignore[union-attr]
    assert headers == [
        "Part",
        "Retries",
        "Processing time",
        "API",
        "Automation",
        "Run as",
        "Message",
    ]
    assert table.rowCount() == 2
    assert [table.item(1, c).text() for c in range(7)] == [  # type: ignore[union-attr]
        "2 of 2",
        "12",
        "96.0 s",
        "84.0 s",
        "72.0 s",
        "V2Ingest, Parallel",
        "Yes, below",
    ]
    hints = _find(page, QLabel, "jobSaidHints")
    assert "Part 2: Salesforce retried" in hints.text()
    assert "never shown as 0" in _find(page, QLabel, "jobSaidBlankNote").text()
    assert "DataLoaderPP" in _find(page, QLabel, "jobSaidCallNote").text()


def test_the_message_stays_closed_until_shown_and_never_reaches_the_log(
    qtbot: QtBot, setup: Split
) -> None:
    stream = io.StringIO()
    handler = configure_logging(stream, Redactor())
    try:
        _show_and_hide(qtbot, setup)
    finally:
        logging.getLogger().removeHandler(handler)
    assert MESSAGE not in stream.getvalue()


def _show_and_hide(qtbot: QtBot, setup: Split) -> None:
    job = setup.sent(SaidBulk(SAID, outcomes=("saved", "failed")))
    page = _page(qtbot, setup)
    page.show_job(job.header.id)
    heading = _find(page, QLabel, "jobSaidMessageHeading")
    text = _find(page, QLabel, "jobSaidMessage")
    button = _find(page, QPushButton, "jobSaidShowMessage")
    assert heading.text() == "Part 2: Salesforce's message"
    assert button.text() == "Show message"
    assert not text.isVisible()
    assert MESSAGE not in text.text()
    button.click()
    assert text.isVisible()
    assert text.text() == MESSAGE
    assert button.text() == "Hide message"
    button.click()
    assert not text.isVisible()
    assert text.text() == ""
    assert button.text() == "Show message"


def test_a_job_with_nothing_said_hides_the_card(qtbot: QtBot, setup: Split) -> None:
    job = setup.started()
    page = _page(qtbot, setup)
    page.show_job(job.header.id)
    assert not _find(page, QFrame, "jobSaid").isVisible()


def test_a_part_list_without_a_message_hides_the_message_row(qtbot: QtBot, setup: Split) -> None:
    job = setup.sent(SaidBulk({1: SAID[1]}))
    page = _page(qtbot, setup)
    page.show_job(job.header.id)
    assert _find(page, QFrame, "jobSaid").isVisible()
    assert not _find(page, QPushButton, "jobSaidShowMessage").isVisible()
