"""INT-098: the Load page after a run. Plan this load lists each warning under its chips
and the warning chip folds the list; after a run, Job history reads the journal again and
opens the new job. Every name, key and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QTableWidget, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.plan_load_panel import PlanLoadPanel
from dataloaderpp.ui.shell import MainWindow
from tests.gui.test_plan_this_load import _child, _handed, _panel
from tests.gui.test_plan_this_load import window as window
from tests.unit.test_ui_quick_load_view import Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def _warned(panel: PlanLoadPanel) -> tuple[str, ...]:
    """Check and plan with two rows that carry warnings, as Validate can pass them."""
    presenter = panel.presenter
    session, check = presenter.check_job()()
    warned = replace(check, validation=check.validation.model_copy(update={"rows_warning": 2}))
    assert presenter.checked((session, warned))
    panel.refresh()
    approval = presenter.approval()
    assert approval is not None
    assert approval.warnings
    return approval.warnings


def test_each_warning_is_listed_under_the_chips(qtbot: QtBot, setup: Setup) -> None:
    panel = _panel(qtbot, setup)
    panel.open_hand_off(_handed(setup))
    warnings = _warned(panel)
    box = _child(panel, QWidget, "planLoadWarnings")
    assert box.isVisible()
    shown = [_child(panel, QLabel, f"planLoadWarning_{i}").text() for i in range(len(warnings))]
    assert shown == list(warnings)
    chip = _child(panel, QPushButton, "planLoadWarningsChip")
    count = len(warnings)
    assert chip.text() == f"{count} warning{'' if count == 1 else 's'} to review"
    chip.click()
    assert not box.isVisible()
    chip.click()
    assert box.isVisible()


def test_a_clean_plan_shows_no_warning_list(qtbot: QtBot, setup: Setup) -> None:
    panel = _panel(qtbot, setup)
    panel.open_hand_off(_handed(setup))
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    assert not _child(panel, QWidget, "planLoadWarnings").isVisible()
    assert panel.findChild(QPushButton, "planLoadWarningsChip") is None


def test_after_a_run_job_history_opens_the_new_job(window: MainWindow, setup: Setup) -> None:
    panel = window.findChild(PlanLoadPanel)
    assert panel is not None
    panel.set_environment(setup.sandbox.id, "NW UAT")
    panel.open_hand_off(_handed(setup))
    window.go("jobs")
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    approval = panel.presenter.approval()
    assert approval is not None
    _child(panel, QLineEdit, "planLoadTyped").setText(approval.phrase)
    _child(window, QPushButton, "stepContinue").click()
    panel.wait()
    job = panel.presenter.job
    assert job is not None
    jobs = window._jobs_page
    assert jobs is not None
    detail = jobs.presenter.detail
    assert detail is not None
    assert detail.job_id == job.header.id
    history = jobs.findChild(QTableWidget, "jobsList")
    assert history is not None
    item = history.item(history.currentRow(), 0)
    assert item is not None
    assert item.data(0x0100) == job.header.id
