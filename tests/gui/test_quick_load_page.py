"""INT-044 part 2: the Quick Load page through real widgets (mockup 10, GUI-04): the title
row and context line, the stepper, each step's panel, the one primary at the bottom, the
blocked banners for production and strict privacy, the tree note, the approval screen
with its summary and safeguards, the typed code right above Run, and the window wiring.
Synthetic only; no request is made."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.quick_load_page import QuickLoadPage
from dataloaderpp.ui.quick_load_view import NO_RUNNER, NOT_MAPPED, SENT_NOTE
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.unit.test_quick_load_service import _with_unknown
from tests.unit.test_ui_quick_load_view import Setup


def find[W: QObject](root: QWidget, kind: type[W], name: str) -> W:
    found = root.findChild(kind, name)
    assert found is not None, name
    return found


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def _page(qtbot: QtBot, setup: Setup, *, runner: bool = True) -> QuickLoadPage:
    made = QuickLoadPage(setup.presenter(runner=runner))
    qtbot.addWidget(made)
    made.pick_file = lambda: str(setup.clean)  # type: ignore[method-assign]
    made.resize(1440, 900)
    made.show()
    qtbot.waitExposed(made)
    return made


def _next(qtbot: QtBot, page: QuickLoadPage) -> None:
    find(page, QPushButton, "qlNext").click()
    qtbot.waitUntil(lambda: not page.busy, timeout=10000)


def _to_check(qtbot: QtBot, page: QuickLoadPage) -> None:
    find(page, QComboBox, "qlObject").setCurrentText("Account")
    _next(qtbot, page)  # target
    _next(qtbot, page)  # file
    _next(qtbot, page)  # mapping


def _to_run(qtbot: QtBot, page: QuickLoadPage) -> None:
    _to_check(qtbot, page)
    _next(qtbot, page)  # check
    page.wait()


def _steps(page: QuickLoadPage) -> list[str]:
    return [find(page, QLabel, f"qlStep_{n}").property("chip") for n in range(1, 6)]


def test_the_title_row_and_the_one_primary(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    row = find(page, QWidget, "qlTitleRow")
    assert find(row, QLabel, "qlMark").property("pageMark") is True
    assert find(row, QLabel, "qlTitle").text() == "Quick Load"
    context = find(row, QLabel, "qlContext").text()
    assert "NW UAT" in context
    assert "Sandbox" in context
    primaries = [
        b for b in page.findChildren(QPushButton) if b.property("primary") and b.isVisible()
    ]
    assert primaries == [find(page, QPushButton, "qlNext")]
    assert find(page, QPushButton, "qlNext").text() == "Next: choose file"
    assert _steps(page) == ["info", "neutral", "neutral", "neutral", "neutral"]
    assert not find(page, QPushButton, "qlBack").isEnabled()


def test_the_object_box_lists_the_cached_objects_and_upsert_keys(
    qtbot: QtBot, setup: Setup
) -> None:
    page = _page(qtbot, setup)
    objects = find(page, QComboBox, "qlObject")
    assert [objects.itemText(i) for i in range(objects.count())] == ["Account", "Contact"]
    objects.setCurrentText("Account")
    key = find(page, QComboBox, "qlKey")
    assert not key.isEnabled()
    operation = find(page, QComboBox, "qlOperation")
    operation.setCurrentIndex(operation.findData("upsert"))
    assert key.isEnabled()
    assert key.count() > 0


def test_the_file_and_mapping_steps(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    find(page, QComboBox, "qlObject").setCurrentText("Account")
    _next(qtbot, page)
    stack = find(page, QStackedWidget, "qlSteps")
    assert stack.currentIndex() == 1
    assert find(page, QPushButton, "qlNext").text() == "Choose file…"
    _next(qtbot, page)
    assert stack.currentIndex() == 2
    assert find(page, QLabel, "qlFile").text() == "clean.csv · 2 rows"
    table = find(page, QTableWidget, "qlMap")
    assert table.rowCount() == 4
    notes = table.cellWidget(3, 1)
    assert isinstance(notes, QComboBox)
    assert notes.currentText() == NOT_MAPPED
    notes.setCurrentText("AnnualRevenue")
    assert find(page, QLabel, "qlMapSummary").text() == "4 mapped · 0 left out"
    assert _steps(page) == ["success", "success", "info", "neutral", "neutral"]


def test_the_check_shows_tiles_and_advice(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    find(page, QComboBox, "qlObject").setCurrentText("Account")
    _next(qtbot, page)
    page.pick_file = lambda: str(setup.tmp / "accounts.csv")  # type: ignore[method-assign]
    _next(qtbot, page)
    _next(qtbot, page)
    assert find(page, QPushButton, "qlNext").text() == "Run check"
    _next(qtbot, page)
    page.wait()
    stack = find(page, QStackedWidget, "qlSteps")
    assert stack.currentIndex() == 3
    assert find(page, QLabel, "qlTileValue_mapping").property("chip") == "danger"
    assert find(page, QLabel, "qlTileValue_api").text() == "REST Collections"
    assert find(page, QWidget, "qlReasons").isVisible()
    assert find(page, QLabel, "qlReason_0").text()
    assert page.findChild(QWidget, "qlAdviceLine_0") is not None


def test_the_approval_screen_and_the_typed_code(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    _to_run(qtbot, page)
    assert find(page, QStackedWidget, "qlSteps").currentIndex() == 4
    assert find(page, QLabel, "qlSumValue_0").text() == "Account · Insert"
    assert find(page, QLabel, "qlGuard_4").text() == "Plan frozen"
    assert find(page, QLabel, "qlGuard_0").property("chip") == "success"
    run = find(page, QPushButton, "qlRun")
    assert run.text() == "Run insert on NW UAT"
    assert not find(page, QPushButton, "qlNext").isVisible()
    visible = [b for b in page.findChildren(QPushButton) if b.property("primary") and b.isVisible()]
    assert visible == [run]
    assert not run.isEnabled()
    approval = page.presenter.approval()
    assert approval is not None
    assert find(page, QLabel, "qlTypeLine").text() == f"Type {approval.phrase} to approve"
    assert find(page, QLabel, "qlSentNote").text() == SENT_NOTE
    typed = find(page, QLineEdit, "qlTyped")
    typed.setText("WRONG")
    assert not run.isEnabled()
    typed.setText(approval.phrase)
    assert run.isEnabled()
    run.click()
    outcome = find(page, QLabel, "qlOutcome")
    qtbot.waitUntil(lambda: outcome.text() == "2 rows sent", timeout=10000)
    assert setup.runner.ran
    assert not find(page, QPushButton, "qlBack").isEnabled()


def test_a_production_load_needs_the_box_and_the_code(qtbot: QtBot, setup: Setup) -> None:
    """INT-148, board 45: the box comes first, the code box opens once it is ticked, and
    Run needs both."""
    page = _page(qtbot, setup)
    page.set_environment(setup.production.id, "Northwind / Northwind Corp / NW Prod")
    _to_run(qtbot, page)
    assert find(page, QStackedWidget, "qlSteps").currentIndex() == 4
    ack = find(page, QCheckBox, "qlProductionAck")
    assert ack.isVisible()
    assert ack.text() == "I understand this is a production load"
    assert "NW Prod" in find(page, QLabel, "qlProductionNote").text()
    typed = find(page, QLineEdit, "qlTyped")
    run = find(page, QPushButton, "qlRun")
    assert not typed.isEnabled()
    approval = page.presenter.approval()
    assert approval is not None
    ack.setChecked(True)
    assert typed.isEnabled()
    typed.setText(approval.phrase)
    assert run.isEnabled()
    ack.setChecked(False)
    assert typed.text() == ""
    assert not run.isEnabled()
    ack.setChecked(True)
    typed.setText(approval.phrase)
    run.click()
    outcome = find(page, QLabel, "qlOutcome")
    qtbot.waitUntil(lambda: outcome.text() == "2 rows sent", timeout=10000)
    plan = page.presenter.plan
    assert plan is not None
    shown = setup.plans.show(setup.ws, plan.plan.id, active_client=setup.cid)
    assert shown.approvals[0].production_acknowledged is True


def test_a_sandbox_load_shows_no_production_box(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    _to_run(qtbot, page)
    assert not find(page, QCheckBox, "qlProductionAck").isVisible()
    assert find(page, QLineEdit, "qlTyped").isEnabled()


def test_without_a_runner_run_shows_its_reason(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup, runner=False)
    _to_run(qtbot, page)
    approval = page.presenter.approval()
    assert approval is not None
    find(page, QLineEdit, "qlTyped").setText(approval.phrase)
    assert not find(page, QPushButton, "qlRun").isEnabled()
    assert find(page, QLabel, "qlRunReason").text() == NO_RUNNER


def test_back_from_the_approval_clears_the_code(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    _to_run(qtbot, page)
    approval = page.presenter.approval()
    assert approval is not None
    find(page, QLineEdit, "qlTyped").setText(approval.phrase)
    find(page, QPushButton, "qlBack").click()
    find(page, QPushButton, "qlBack").click()
    assert page.presenter.plan is None
    assert find(page, QLineEdit, "qlTyped").text() == ""


def test_read_only_and_strict_show_their_own_banners(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    banner = find(page, QWidget, "qlBlocked")
    assert not banner.isVisible()
    page.set_environment(setup.locked.id, "Northwind / Northwind Corp / NW Locked")
    find(page, QComboBox, "qlObject").setCurrentText("Account")
    find(page, QPushButton, "qlNext").click()
    assert banner.isVisible()
    chip = find(page, QLabel, "qlBlockedChip")
    assert chip.text() == "Read-only environment"
    assert chip.property("chip") == "warning"
    assert not find(page, QPushButton, "qlNext").isEnabled()
    page.set_environment(setup.sandbox.id, "NW UAT")
    assert not banner.isVisible()
    setup.gate.on = True
    find(page, QPushButton, "qlNext").click()
    assert chip.text() == "Strict privacy"
    assert chip.property("chip") == "warning"


def test_the_tree_note_says_the_load_stays(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    find(page, QComboBox, "qlObject").setCurrentText("Account")
    _next(qtbot, page)
    note = find(page, QLabel, "qlTreeNote")
    assert not note.isVisible()
    page.set_environment(setup.other.id, "NW Dev")
    assert note.isVisible()
    assert "stays on NW UAT" in note.text()
    assert "NW UAT" in find(page, QLabel, "qlContext").text()


def test_the_page_takes_a_new_skin(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    page.set_skin(SKINS[SkinId.DARK])
    assert page.findChild(QLabel, "qlMark") is not None


def test_the_window_builds_the_page_and_the_context_steps_aside(
    qtbot: QtBot, setup: Setup, tmp_path: Path
) -> None:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(setup.client.id)
    shell.open_workspace(setup.workspace.id)
    shell.set_theme(Theme.DARK)
    window = MainWindow(shell, quick_load=setup.presenter())
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)
    context = window.findChild(QDockWidget, "contextPane")
    assert context is not None
    window.go("quick_load")
    assert not context.isVisible()
    page = window.findChild(QuickLoadPage)
    assert page is not None
    assert page.presenter.workspace_id == setup.workspace.id
    window.close()


# INT-069: unknown results wait at the check for an on-screen confirm


def test_unknown_results_wait_for_a_confirm_before_the_plan(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    presenter = page.presenter
    real = presenter.check_job

    def unknown_job():  # type: ignore[no-untyped-def]
        job = real()
        return lambda: (lambda result: (result[0], _with_unknown(result[1])))(job())

    presenter.check_job = unknown_job  # type: ignore[method-assign]
    _to_run(qtbot, page)
    # Still at the check: the plan waits for the confirm.
    assert find(page, QStackedWidget, "qlSteps").currentIndex() == 3
    assert presenter.plan is None
    card = find(page, QWidget, "qlUnknown")
    assert card.isVisible()
    assert find(page, QLabel, "qlUnknownLine_0").text() == (
        "1 row(s) could not be fully checked, so their result is unknown."
    )
    accept = find(page, QCheckBox, "qlUnknownAccept")
    button = find(page, QPushButton, "qlNext")
    assert button.text() == "Continue with unknown results"
    assert not accept.isChecked()
    assert not button.isEnabled()
    accept.setChecked(True)
    assert button.isEnabled()
    _next(qtbot, page)
    assert find(page, QStackedWidget, "qlSteps").currentIndex() == 4
    assert presenter.plan is not None
    guards = [
        label.text()
        for label in page.findChildren(QLabel)
        if label.objectName().startswith("qlGuard_")
    ]
    assert "1 unknown result accepted" in guards
    assert find(page, QLabel, "qlWarning_0").text() == (
        "1 row(s) could not be fully checked, so their result is unknown."
    )


def test_a_clean_check_shows_no_unknown_card(qtbot: QtBot, setup: Setup) -> None:
    page = _page(qtbot, setup)
    _to_check(qtbot, page)
    assert not find(page, QWidget, "qlUnknown").isVisible()
