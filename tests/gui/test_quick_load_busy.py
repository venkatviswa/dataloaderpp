"""INT-072: Quick Load follows workspace and environment changes that arrive while a step
runs (GUI-04, ENV-08, QL-03). The running step keeps its target; the change waits and is
applied when the step ends; an import or check whose workspace moved is set aside, and so
is a check when the tree moved off the load's environment, so approval needs a fresh
check. A run's outcome is said before Quick Load moves. Each step is held on its worker by
an event so the change lands mid-step. Synthetic only; no request is made."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.quick_load_page import QuickLoadPage
from dataloaderpp.ui.quick_load_view import (
    RUN_MOVED,
    SET_ASIDE_ENVIRONMENT,
    SET_ASIDE_WORKSPACE,
    WAIT_WORKSPACE,
    StepIndex,
)
from tests.gui.test_quick_load_page import find
from tests.unit.test_ui_quick_load_view import Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


class Held:
    """A page whose import, check and run wait on ``gate`` once ``hold`` names them."""

    def __init__(self, qtbot: QtBot, setup: Setup) -> None:
        self.qtbot = qtbot
        self.gate = threading.Event()
        self.hold: set[str] = set()
        self.said: list[str] = []
        presenter = setup.presenter()
        for name in ("import_job", "check_job", "run_job"):
            self._wrap(presenter, name)
        self.page = QuickLoadPage(presenter)
        qtbot.addWidget(self.page)
        self.page.pick_file = lambda: str(setup.clean)  # type: ignore[method-assign]
        self.page.message.connect(self.said.append)
        self.page.resize(1440, 900)
        self.page.show()
        qtbot.waitExposed(self.page)

    def _wrap(self, presenter: object, name: str) -> None:
        real: Callable[..., Callable[[], object]] = getattr(presenter, name)

        def held(*args: object) -> Callable[[], object]:
            job = real(*args)

            def run() -> object:
                if name in self.hold:
                    assert self.gate.wait(10)
                return job()

            return run

        setattr(presenter, name, held)

    def next(self) -> None:
        find(self.page, QPushButton, "qlNext").click()
        self.qtbot.waitUntil(lambda: not self.page.busy, timeout=10000)

    def start_held(self, name: str) -> None:
        """Press the step's button with ``name`` held: the page stays busy."""
        self.hold.add(name)
        find(self.page, QPushButton, "qlRun" if name == "run_job" else "qlNext").click()
        assert self.page.busy

    def release(self) -> None:
        self.gate.set()
        self.qtbot.waitUntil(lambda: not self.page.busy, timeout=10000)
        self.page.wait()

    def to_file(self) -> None:
        find(self.page, QComboBox, "qlObject").setCurrentText("Account")
        self.next()  # target

    def to_check(self) -> None:
        self.to_file()
        self.next()  # file
        self.next()  # mapping


def _other_workspace(setup: Setup) -> str:
    return setup.workspaces.create(setup.cid, "Contacts").workspace.id


def test_a_workspace_change_during_an_import_waits_then_sets_it_aside(
    qtbot: QtBot, setup: Setup
) -> None:
    held = Held(qtbot, setup)
    held.to_file()
    other = _other_workspace(setup)
    held.start_held("import_job")
    held.page.show_workspace(other, setup.cid)
    held.page.show_workspace(other, setup.cid)  # said once, however often the window asks
    assert held.said.count(WAIT_WORKSPACE) == 1
    assert held.page.presenter.workspace_id == setup.ws
    held.release()
    p = held.page.presenter
    assert p.workspace_id == other
    assert p.step is StepIndex.TARGET
    assert p.file_text == ""
    assert SET_ASIDE_WORKSPACE.format(step="import") in held.said
    assert find(held.page, QPushButton, "qlNext").isEnabled()


def test_a_workspace_changed_back_before_the_step_ends_keeps_the_import(
    qtbot: QtBot, setup: Setup
) -> None:
    held = Held(qtbot, setup)
    held.to_file()
    held.start_held("import_job")
    held.page.show_workspace(_other_workspace(setup), setup.cid)
    held.page.show_workspace(setup.ws, setup.cid)
    held.release()
    p = held.page.presenter
    assert p.workspace_id == setup.ws
    assert p.step is StepIndex.MAP
    assert p.file_text == "clean.csv · 2 rows"


def test_an_environment_change_during_an_import_applies_after_and_keeps_it(
    qtbot: QtBot, setup: Setup
) -> None:
    held = Held(qtbot, setup)
    held.to_file()
    held.start_held("import_job")
    held.page.set_environment(setup.other.id, "NW Dev")
    note = find(held.page, QLabel, "qlTreeNote")
    assert not note.isVisible()
    held.release()
    p = held.page.presenter
    assert p.step is StepIndex.MAP
    assert p.load_environment_id == setup.sandbox.id
    assert note.isVisible()
    assert "stays on NW UAT" in note.text()


def test_an_environment_change_during_the_check_needs_a_fresh_check(
    qtbot: QtBot, setup: Setup
) -> None:
    held = Held(qtbot, setup)
    held.to_check()
    held.start_held("check_job")
    held.page.set_environment(setup.other.id, "NW Dev")
    held.release()
    p = held.page.presenter
    assert p.step is StepIndex.CHECK
    assert p.check is None
    assert p.plan is None
    assert p.approval() is None
    assert held.said[-1] == SET_ASIDE_ENVIRONMENT
    assert find(held.page, QLabel, "qlTreeNote").isVisible()
    # The tree comes back to the load's environment; a fresh check drafts the plan.
    held.page.set_environment(setup.sandbox.id, "NW UAT")
    held.hold.clear()
    held.next()
    held.page.wait()
    assert p.step is StepIndex.RUN
    assert p.plan is not None


def test_the_same_environment_during_the_check_keeps_it(qtbot: QtBot, setup: Setup) -> None:
    held = Held(qtbot, setup)
    held.to_check()
    held.start_held("check_job")
    held.page.set_environment(setup.sandbox.id, "NW UAT")
    held.release()
    p = held.page.presenter
    assert p.step is StepIndex.RUN
    assert p.plan is not None


def test_a_workspace_change_during_the_check_sets_it_aside(qtbot: QtBot, setup: Setup) -> None:
    held = Held(qtbot, setup)
    held.to_check()
    other = _other_workspace(setup)
    held.start_held("check_job")
    held.page.show_workspace(other, setup.cid)
    held.release()
    p = held.page.presenter
    assert p.workspace_id == other
    assert p.step is StepIndex.TARGET
    assert p.plan is None
    assert SET_ASIDE_WORKSPACE.format(step="check") in held.said


def test_a_run_keeps_its_workspace_and_its_outcome_is_said_before_the_move(
    qtbot: QtBot, setup: Setup
) -> None:
    held = Held(qtbot, setup)
    held.to_check()
    held.next()  # check
    held.page.wait()
    p = held.page.presenter
    approval = p.approval()
    assert approval is not None
    find(held.page, QLineEdit, "qlTyped").setText(approval.phrase)
    other = _other_workspace(setup)
    held.start_held("run_job")
    held.page.show_workspace(other, setup.cid)
    assert p.workspace_id == setup.ws
    held.release()
    assert setup.runner.ran[0][0] == setup.ws
    assert held.said[-1] == f"2 rows sent {RUN_MOVED}"
    assert p.workspace_id == other
    assert p.step is StepIndex.TARGET


def test_a_failed_step_still_applies_the_waiting_change(qtbot: QtBot, setup: Setup) -> None:
    held = Held(qtbot, setup)
    held.to_file()
    other = _other_workspace(setup)
    held.page.pick_file = lambda: str(setup.tmp / "missing.csv")  # type: ignore[method-assign]
    held.start_held("import_job")
    held.page.show_workspace(other, setup.cid)
    held.release()
    p = held.page.presenter
    assert p.workspace_id == other
    assert p.step is StepIndex.TARGET
    assert held.said[-1] != WAIT_WORKSPACE
