"""INT-088: Plan this load on the Load step. The panel opens with the table Validate handed
on, runs Quick Load's check, asks for the typed code and hands the job to the runner; in the
window, Run sits in the step footer where Continue sits on the other steps. Every name, key
and value here is made up."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.application.jobs import ReconcileService
from dataloaderpp.application.quick_load import QuickLoadService
from dataloaderpp.core.journal import JobRecord
from dataloaderpp.core.models import Operation
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.jobs_view import JobsPresenter
from dataloaderpp.ui.plan_load_panel import NOTHING_SENT, PlanLoadPanel
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.quick_load_view import VALIDATED_SOURCE
from dataloaderpp.ui.settings_view import locked_delete_note
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_view import HandOff
from tests.unit._workbench import ACCOUNT
from tests.unit.test_ui_quick_load_view import Runner, Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def _handed(setup: Setup) -> HandOff:
    target = setup.target()
    table = setup.quick.import_file(setup.ws, setup.clean, active_client=setup.cid)
    mapping = setup.quick.suggest(setup.ws, table.id, target, ACCOUNT, active_client=setup.cid)
    saved = setup.quick.save_mapping(setup.ws, mapping, active_client=setup.cid)
    return HandOff(table, mapping, saved.version, 1)


_PAGES: list[QWidget] = []


def _child[T: QWidget](widget: QWidget, kind: type[T], name: str) -> T:
    found = widget.findChild(kind, name)
    assert found is not None, name
    return found


def _panel(qtbot: QtBot, setup: Setup) -> PlanLoadPanel:
    """The panel inside a page, as the Load step holds it (the page is kept alive)."""
    page = QWidget()
    _PAGES.append(page)
    qtbot.addWidget(page)
    panel = PlanLoadPanel(setup.presenter(), page)
    page.resize(1200, 700)
    page.show()
    return panel


def _values(panel: PlanLoadPanel) -> dict[str, str]:
    captions = {
        label.objectName().removeprefix("planLoadCaption_"): label.text()
        for label in panel.findChildren(QLabel)
        if label.objectName().startswith("planLoadCaption_")
    }
    return {
        captions[label.objectName().removeprefix("planLoadValue_")]: label.text()
        for label in panel.findChildren(QLabel)
        if label.objectName().startswith("planLoadValue_")
    }


def test_the_panel_checks_asks_for_the_code_and_runs(qtbot: QtBot, setup: Setup) -> None:
    panel = _panel(qtbot, setup)
    assert not panel.is_open
    assert not panel.isVisible()
    panel.open_hand_off(_handed(setup))
    assert panel.is_open
    assert panel.isVisible()
    values = _values(panel)
    assert values["Table"] == f"{VALIDATED_SOURCE} · 2 rows"
    assert values["Rows"] == "2 to send · 1 left out, listed in the manifest"
    check = _child(panel, QPushButton, "planLoadCheck")
    approve = _child(panel, QWidget, "planLoadApprove")
    assert check.isVisible()
    assert not approve.isVisible()
    assert not panel.can_run()
    assert panel.footer_note() == "Check and plan first, then type the approval."
    check.click()
    panel.wait()
    assert approve.isVisible()
    approval = panel.presenter.approval()
    assert approval is not None
    type_line = _child(panel, QLabel, "planLoadTypeLine")
    assert approval.phrase in type_line.text()
    assert not panel.can_run()
    assert panel.footer_note() == NOTHING_SENT
    _child(panel, QLineEdit, "planLoadTyped").setText(approval.phrase)
    assert panel.can_run()
    assert setup.runner.ran == []
    panel.run()
    panel.wait()
    assert len(setup.runner.ran) == 1
    assert not panel.can_run()


def test_a_production_plan_needs_the_box_and_the_code(qtbot: QtBot, setup: Setup) -> None:
    """INT-148, board 45: Plan this load to production asks for the box first."""
    panel = _panel(qtbot, setup)
    panel.set_environment(setup.production.id, "NW Prod")
    panel.open_hand_off(_handed(setup))
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    approval = panel.presenter.approval()
    assert approval is not None
    ack = _child(panel, QCheckBox, "planLoadProductionAck")
    typed = _child(panel, QLineEdit, "planLoadTyped")
    assert ack.isVisible()
    assert not typed.isEnabled()
    ack.setChecked(True)
    typed.setText(approval.phrase)
    assert panel.can_run()
    ack.setChecked(False)
    assert not panel.can_run()
    ack.setChecked(True)
    typed.setText(approval.phrase)
    panel.run()
    panel.wait()
    assert len(setup.runner.ran) == 1


def test_a_workspace_change_closes_the_panel(qtbot: QtBot, setup: Setup) -> None:
    panel = _panel(qtbot, setup)
    panel.open_hand_off(_handed(setup))
    assert panel.is_open
    panel.show_workspace(None, None)
    assert not panel.is_open
    assert not panel.isVisible()


@pytest.fixture
def window(qtbot: QtBot, setup: Setup, tmp_path: Path) -> MainWindow:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(setup.cid)
    shell.open_workspace(setup.ws)
    reconciler = ReconcileService(setup.jobs, setup.plans, setup.workspaces, setup.files)
    jobs = JobsPresenter(setup.jobs, setup.plans, reconciler, setup.registry)
    win = MainWindow(shell, jobs=jobs, plan_load=setup.presenter())
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


def test_run_sits_in_the_step_footer_on_load(
    window: MainWindow, setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = window.findChild(PlanLoadPanel)
    assert panel is not None
    panel.set_environment(setup.sandbox.id, "NW UAT")
    handed = _handed(setup)
    presenter = SimpleNamespace(hand_off=lambda: handed, stale=lambda: None)
    validation = SimpleNamespace(presenter=presenter, shutdown=lambda: None)
    monkeypatch.setattr(window, "_validation_page", validation)
    assert window._hand_off_to_load()
    assert panel.is_open
    assert panel.isVisible()
    run = _child(window, QPushButton, "stepContinue")
    assert run.isVisible()
    assert not run.isEnabled()
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    assert run.text() == "Run insert on NW UAT"
    assert not run.isEnabled()
    approval = panel.presenter.approval()
    assert approval is not None
    _child(panel, QLineEdit, "planLoadTyped").setText(approval.phrase)
    assert run.isEnabled()
    assert run.toolTip() == NOTHING_SENT
    run.click()
    panel.wait()
    assert len(setup.runner.ran) == 1


def test_the_window_still_fits_900_px_after_the_check(window: MainWindow, setup: Setup) -> None:
    panel = window.findChild(PlanLoadPanel)
    assert panel is not None
    panel.set_environment(setup.sandbox.id, "NW UAT")
    panel.open_hand_off(_handed(setup))
    window.go("jobs")
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    assert window.minimumSizeHint().height() <= 900
    run = _child(window, QPushButton, "stepContinue")
    assert run.isVisible()


def _second_table(setup: Setup, tmp_path: Path, rows: int) -> HandOff:
    """A second validated table (made-up rows) on the first table's mapping."""
    first = _handed(setup)
    more = tmp_path / "more.csv"
    more.write_text(
        setup.clean.read_text(encoding="utf-8").splitlines()[0]
        + "\n"
        + "".join(f"QL-{i:04},Made Up {i},5,z\n" for i in range(rows)),
        encoding="utf-8",
    )
    table = setup.quick.import_file(setup.ws, more, active_client=setup.cid)
    return HandOff(table, first.mapping, first.version, 0)


def test_a_hand_off_during_the_check_waits_for_it(
    qtbot: QtBot, setup: Setup, tmp_path: Path
) -> None:
    """Review: a second Continue to Load while A's check runs must not get a plan drafted
    from A's check; the new table opens once the check ends, with nothing to run yet."""
    gate = threading.Event()
    real = setup.port

    def gated(environment_id: str, connected: bool) -> object:
        if connected:
            gate.wait(5)
        return real(environment_id, connected)

    setup.port = gated  # type: ignore[assignment]
    panel = _panel(qtbot, setup)
    first = _handed(setup)
    second = _second_table(setup, tmp_path, 7)
    panel.open_hand_off(first)
    _child(panel, QPushButton, "planLoadCheck").click()
    assert panel.busy
    panel.open_hand_off(second)
    gate.set()
    qtbot.waitUntil(lambda: not panel.busy)
    panel.wait()
    assert panel.is_open
    assert _values(panel)["Table"] == f"{VALIDATED_SOURCE} · 7 rows"
    assert panel.presenter.approval() is None
    assert not panel.can_run()


class _GatedRunner(Runner):
    def __init__(self) -> None:
        super().__init__()
        self.gate = threading.Event()

    def __call__(self, workspace_id: str, job: JobRecord, *, active_client: str | None) -> str:
        self.gate.wait(5)
        return super().__call__(workspace_id, job, active_client=active_client)


def test_a_hand_off_during_a_run_keeps_the_run_reported(
    qtbot: QtBot, setup: Setup, tmp_path: Path
) -> None:
    """Review: a run's end is reported for the job that ran (Job history opens on it), and
    the next table opens after it, not under "2 rows sent"."""
    runner = _GatedRunner()
    setup.runner = runner
    panel = _panel(qtbot, setup)
    second = _second_table(setup, tmp_path, 7)
    panel.open_hand_off(_handed(setup))
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    approval = panel.presenter.approval()
    assert approval is not None
    _child(panel, QLineEdit, "planLoadTyped").setText(approval.phrase)
    opened: list[str] = []
    panel.ran.connect(opened.append)
    panel.run()
    assert panel.busy
    job = panel.presenter.job
    assert job is not None
    panel.open_hand_off(second)
    runner.gate.set()
    qtbot.waitUntil(lambda: not panel.busy)
    panel.wait()
    assert [ran[1] for ran in runner.ran] == [job.header.id]
    assert opened == [job.header.id]
    assert _values(panel)["Table"] == f"{VALIDATED_SOURCE} · 7 rows"
    assert panel.presenter.job is None
    assert panel.presenter.outcome == ""


# INT-143 + board 44: a strict workspace plans here, and the delete shows locked on


def test_a_strict_workspace_plans_here_with_the_delete_locked_on(
    qtbot: QtBot, setup: Setup
) -> None:
    """Quick Load refuses a strict workspace (QL-04); Plan this load runs over the same
    service with that refusal off, as the window builds it, and the plan service's strict
    release checks decide (tests/unit/test_strict_load_route.py)."""
    setup.quick = QuickLoadService(
        setup.registry,
        setup.workspaces,
        setup.imports,
        setup.mappings,
        setup.validation,
        setup.plans,
        setup.jobs,
        privacy=setup.gate,
        delete_job_data=lambda: False,
        refuse_strict=False,
    )
    handed = _handed(setup)
    setup.gate.on = True
    panel = _panel(qtbot, setup)
    panel.open_hand_off(handed)
    assert panel.is_open
    assert panel.presenter.blocked is None
    _child(panel, QPushButton, "planLoadCheck").click()
    panel.wait()
    approval = panel.presenter.approval()
    assert approval is not None
    box = _child(panel, QCheckBox, f"planLoadSetting_{len(approval.settings) - 1}Box")
    assert box.text() == "Delete job data at Salesforce after results are saved"
    assert box.isChecked()
    assert not box.isEnabled()
    note = _child(panel, QLabel, f"planLoadSetting_{len(approval.settings) - 1}Note")
    assert note.text() == "On and locked: Accounts is a strict workspace."
    # The other settings stay lines of text.
    assert _child(panel, QLabel, "planLoadSetting_0").text() == approval.settings[0]


def test_the_quick_load_page_still_refuses_a_strict_workspace(qtbot: QtBot, setup: Setup) -> None:
    setup.gate.on = True
    made = setup.presenter()
    assert not made.choose_target("Account", Operation.INSERT, None)
    assert made.blocked is not None
    assert made.blocked.kind == "strict"


def test_only_the_locked_delete_line_becomes_a_box() -> None:
    assert (
        locked_delete_note(
            "Delete job data at Salesforce after results are saved: on and locked, Q1 is a "
            "strict workspace."
        )
        == "On and locked: Q1 is a strict workspace."
    )
    assert (
        locked_delete_note(
            "Delete job data at Salesforce after results are saved: on, from Settings."
        )
        is None
    )
