"""INT-119: the Jobs page shows the parts of a load sent as several Bulk jobs in a card
on the overview, and hides that card for a job that went as one. Every value is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFrame, QLabel
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.jobs_page import JobsPage
from tests.unit.test_bulk_split_run import Split, SplitBulk, remote
from tests.unit.test_ui_jobs_parts import presenter


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Split]:
    made = Split(tmp_path)
    yield made
    made.close()


def _page(qtbot: QtBot, setup: Split) -> JobsPage:
    page = JobsPage(presenter(setup))
    qtbot.addWidget(page)
    page.resize(1200, 800)
    page.show()
    page.show_workspace(setup.ws, setup.cid)
    return page


def test_the_overview_lists_each_part(qtbot: QtBot, setup: Split) -> None:
    job = setup.sent(SplitBulk(outcomes=("saved", "failed")))
    page = _page(qtbot, setup)
    page.show_job(job.header.id)
    card = page.findChild(QFrame, "jobParts")
    heading = page.findChild(QLabel, "jobPartsHeading")
    lines = page.findChild(QLabel, "jobPartLines")
    assert card is not None
    assert heading is not None
    assert lines is not None
    assert card.isVisible()
    assert heading.text() == "Sent as 2 Bulk jobs, one after another"
    assert "Part 2 of 2: Failed" in lines.text()
    assert remote(2) in lines.text()


def test_a_job_sent_as_one_hides_the_parts_card(qtbot: QtBot, setup: Split) -> None:
    job = setup.started()
    page = _page(qtbot, setup)
    page.show_job(job.header.id)
    card = page.findChild(QFrame, "jobParts")
    assert card is not None
    assert not card.isVisible()
