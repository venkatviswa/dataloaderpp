"""INT-088: Plan this load on the Load step. The panel opens with the table Validate handed
on, runs Quick Load's check, asks for the typed code and hands the job to the runner; in the
window, Run sits in the step footer where Continue sits on the other steps. Every name, key
and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.application.jobs import ReconcileService
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.jobs_view import JobsPresenter
from dataloaderpp.ui.plan_load_panel import NOTHING_SENT, PlanLoadPanel
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.quick_load_view import VALIDATED_SOURCE
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_view import HandOff
from tests.unit._workbench import ACCOUNT
from tests.unit.test_ui_quick_load_view import Setup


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
