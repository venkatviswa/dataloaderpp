"""INT-131 (boards 31-32): Review in Advisor on the Load page, the Advisor's "Review a
finished job" view, the past-failure warning's Review that job, and the Settings opt-in.
Made-up rows only; nothing is sent to Salesforce."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QWidget,
)
from pytestqt.qtbot import QtBot

import tests.plan_setup as plan_setup
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.models import Operation
from dataloaderpp.ui.advisor_page import AdvisorPage
from dataloaderpp.ui.advisor_view import AdvisorPresenter
from dataloaderpp.ui.failure_review_view import (
    EXPORTS_HOLD,
    SUGGESTIONS_ONLY,
    FailureReviewPresenter,
)
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.jobs_view import (
    REVIEW_NOTHING,
    REVIEW_RUNNING,
    REVIEW_TIP,
    JobsPresenter,
)
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.settings_page import (
    CLEAR_SUMMARIES,
    PAST_FAILURES,
    SettingsPage,
    kept_text,
)
from tests.gui.harness.services import FakeServices
from tests.unit.test_collections_run import committed
from tests.unit.test_failure_review import Review
from tests.unit.test_reconcile_service import FIVE
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Review]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Review(tmp_path)
    yield made
    made.close()


def _find[T: QWidget](root: QWidget, kind: type[T], name: str) -> T:
    found = root.findChild(kind, name)
    assert found is not None, name
    return found


def _jobs_page(qtbot: QtBot, bench: Review) -> JobsPage:
    presenter = JobsPresenter(
        bench.jobs, bench.plans, bench.reconciler, bench.registry, exporter=_Exporter(bench)
    )
    page = JobsPage(presenter)
    qtbot.addWidget(page)
    page.resize(1300, 800)
    page.show_workspace(bench.workspace.id, bench.client.id)
    return page


class _Exporter:
    """Save successes… and Save failures… need the export check: the result files are kept."""

    def __init__(self, bench: Review) -> None:
        self._check = bench.service.check

    def check(self, workspace_id: str, job_id: str, *, active_client: str | None) -> None:
        self._check(workspace_id, job_id, active_client=active_client)

    def save(self, *args: object, **kwargs: object) -> object:  # pragma: no cover - unused
        raise AssertionError


def _advisor(qtbot: QtBot, bench: Review) -> AdvisorPage:
    presenter = AdvisorPresenter(
        FakeTables(),
        FakeMappings(),
        FakeSources(),
        past=lambda workspace_id, client_id: bench.summaries.for_workspace(
            workspace_id, active_client=client_id
        ),
    )
    review = FailureReviewPresenter(bench.service, bench.jobs, None)
    page = AdvisorPage(presenter, review=review)
    qtbot.addWidget(page)
    page.resize(1440, 900)
    page.show()
    qtbot.waitExposed(page)
    page.show_workspace(bench.workspace.id, bench.client.id)
    return page


def _labels(root: QWidget) -> str:
    return "\n".join(label.text() for label in root.findChildren(QLabel))


# The Load page's Review in Advisor (board 32)


def test_review_in_advisor_is_on_for_a_finished_job_with_failures(
    qtbot: QtBot, bench: Review
) -> None:
    job_id = bench.mixed()
    page = _jobs_page(qtbot, bench)
    page.show_job(job_id)
    button = _find(page, QPushButton, "jobReviewInAdvisor")
    assert button.text() == "Review in Advisor"
    assert button.isEnabled()
    assert button.toolTip() == REVIEW_TIP
    with qtbot.waitSignal(page.reviewRequested) as seen:
        button.click()
    assert seen.args == [job_id]


def test_review_in_advisor_is_off_while_running_and_for_a_clean_job(
    qtbot: QtBot, bench: Review
) -> None:
    running = bench.start(JobApi.REST_COLLECTIONS)
    clean = bench.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    page = _jobs_page(qtbot, bench)
    button = _find(page, QPushButton, "jobReviewInAdvisor")
    page.show_job(running)
    assert not button.isEnabled()
    assert button.toolTip() == REVIEW_RUNNING
    page.show_job(clean)
    assert not button.isEnabled()
    assert button.toolTip() == REVIEW_NOTHING
    with qtbot.assertNotEmitted(page.reviewRequested):
        button.click()


# The Advisor's Review a finished job (board 31)


def test_the_review_matches_board_31(qtbot: QtBot, bench: Review) -> None:
    job_id = bench.mixed()
    page = _advisor(qtbot, bench)
    assert _find(page, QPushButton, "advSegmentPlan").isChecked()
    page.open_review(job_id)
    assert page.reviewing
    assert _find(page, QPushButton, "advSegmentReview").isChecked()
    assert not _find(page, QPushButton, "advGo").isVisible()
    assert _find(page, QLabel, "reviewHeading").text() == "Why 3 rows failed"
    assert _find(page, QLabel, "reviewSub").text().startswith("Contact insert into ")
    assert _find(page, QLabel, "reviewStatValue_failed").text() == "3"
    assert _find(page, QLabel, "reviewStatValue_groups").text() == "2"
    assert _find(page, QLabel, "reviewStatValue_biggest").text() == "67% mapping"
    assert _find(page, QLabel, "reviewStatValue_suggested").text() == "2 of 2"
    assert _find(page, QLabel, "reviewGroupCell_0_0").text() == "REQUIRED_FIELD_MISSING"
    assert _find(page, QLabel, "reviewGroupCell_0_1").text() == "LastName"
    assert _find(page, QLabel, "reviewGroupCell_0_2").text() == "2"
    assert _find(page, QLabel, "reviewGroupRule_0").text() == "FIX-REQUIRED"
    assert _find(page, QLabel, "reviewGroupRule_1").text() == "FIX-ROLLBACK"
    assert _find(page, QLabel, "reviewStatus").text() == "Advisor rules v1 · no model used"
    text = _labels(page)
    for words in (SUGGESTIONS_ONLY, EXPORTS_HOLD, "Opened from the Load page"):
        assert words in text


def test_show_rows_lists_the_input_rows_copies_them_and_makes_a_retry_table(
    qtbot: QtBot, bench: Review
) -> None:
    job_id = bench.mixed()
    page = _advisor(qtbot, bench)
    page.open_review(job_id)
    messages: list[str] = []
    page.message.connect(messages.append)
    body = _find(page, QWidget, "reviewGroupBody_0")
    assert not body.isVisible()
    toggle = _find(page, QPushButton, "reviewGroupToggle_0")
    toggle.click()
    assert body.isVisible()
    assert toggle.text() == "Hide rows"
    assert _find(page, QLabel, "reviewGroupRows_0").text() == "Input rows (2): 2, 3"
    _find(page, QPushButton, "reviewGroupCopy_0").click()
    assert QApplication.clipboard().text() == "2\n3"
    retry = _find(page, QPushButton, "reviewGroupRetry_0")
    assert retry.text() == "Create retry table of these 2 rows…"
    retry.click()
    assert messages[-1].startswith("Retry table made with 2 rows of REQUIRED_FIELD_MISSING.")
    assert "nothing was sent" in messages[-1]


def test_group_by_code_only_and_back_to_the_job(qtbot: QtBot, bench: Review) -> None:
    job_id = bench.mixed()
    page = _advisor(qtbot, bench)
    page.open_review(job_id)
    _find(page, QRadioButton, "reviewByCode").setChecked(True)
    assert _find(page, QLabel, "reviewGroupCell_0_1").text() == "(none)"
    with qtbot.waitSignal(page.jobRequested) as seen:
        _find(page, QPushButton, "reviewBack").click()
    assert seen.args == [job_id]


def test_exports_hold_codes_counts_and_rows_but_no_value_or_message(
    qtbot: QtBot, bench: Review, tmp_path: Path
) -> None:
    job_id = bench.mixed()
    page = _advisor(qtbot, bench)
    page.open_review(job_id)
    panel = page.review
    assert panel is not None
    out = {kind: tmp_path / f"review.{kind}" for kind in ("markdown", "json")}
    panel.pick_export_path = lambda kind: str(out[kind])  # type: ignore[method-assign]
    md, js = panel.export_buttons
    md.click()
    js.click()
    markdown = out["markdown"].read_text(encoding="utf-8")
    doc = json.loads(out["json"].read_text(encoding="utf-8"))
    assert "REQUIRED_FIELD_MISSING" in markdown
    assert doc["groups"][0]["input_rows"] == [2, 3]
    for text in (markdown, out["json"].read_text(encoding="utf-8"), _labels(page)):
        assert "synthetic message" not in text
        for line in FIVE.decode().splitlines()[1:]:
            for cell in line.split(","):
                assert cell not in text


def test_with_no_job_the_review_says_how_to_open_one(qtbot: QtBot, bench: Review) -> None:
    page = _advisor(qtbot, bench)
    _find(page, QPushButton, "advSegmentReview").click()
    assert page.reviewing
    assert _find(page, QWidget, "reviewEmpty").isVisible()
    assert "Review in Advisor" in _find(page, QLabel, "reviewEmptyHint").text()


# The past-failure warning (board 32)


def test_a_past_failure_warning_offers_review_that_job(qtbot: QtBot, bench: Review) -> None:
    bench.on = True
    job_id = bench.mixed()
    bench.reconciler.reconcile(bench.workspace.id, job_id, active_client=bench.client.id)
    page = _advisor(qtbot, bench)
    presenter = page.presenter
    presenter.set_name(0, "Contact")
    presenter.set_records(0, 5)
    presenter.set_operation(0, Operation.INSERT)
    page.refresh()
    page.get_advice()
    qtbot.waitUntil(lambda: page.presenter.view is not None and not page.busy, timeout=5000)
    buttons = [
        button
        for button in page.findChildren(QPushButton)
        if button.objectName().startswith("advLineReview_")
    ]
    assert len(buttons) == 1
    assert buttons[0].text() == "Review that job"
    buttons[0].click()
    assert page.reviewing
    assert _find(page, QLabel, "reviewHeading").text() == "Why 3 rows failed"


def test_with_the_setting_off_no_warning_and_no_button(qtbot: QtBot, bench: Review) -> None:
    job_id = bench.mixed()
    bench.reconciler.reconcile(bench.workspace.id, job_id, active_client=bench.client.id)
    page = _advisor(qtbot, bench)
    page.presenter.set_name(0, "Contact")
    page.presenter.set_records(0, 5)
    page.refresh()
    page.get_advice()
    qtbot.waitUntil(lambda: page.presenter.view is not None and not page.busy, timeout=5000)
    assert not [
        b for b in page.findChildren(QPushButton) if b.objectName().startswith("advLineReview_")
    ]
    lines = _find(page, QTableWidget, "advLines")
    for row in range(lines.rowCount()):
        item = lines.item(row, 2)
        assert item is None or "Past failures" not in item.text()


# Settings, Load Advisor card (board 32)


def test_settings_opt_in_saves_and_clear_removes_the_kept_summaries(
    qtbot: QtBot, bench: Review, fake_services: FakeServices
) -> None:
    shell = ShellPresenter(
        bench.registry,
        bench.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(bench.client.id)
    page = SettingsPage(shell, QComboBox(), None, lambda _folder: None, bench.summaries)
    qtbot.addWidget(page)
    box = _find(page, QCheckBox, "settingsPastFailures")
    assert box.text() == PAST_FAILURES
    assert not box.isChecked()
    assert _find(page, QLabel, "settingsKeptSummaries").text() == kept_text(0)
    clear = _find(page, QPushButton, "settingsClearSummaries")
    assert clear.text() == CLEAR_SUMMARIES
    assert not clear.isEnabled()
    box.setChecked(True)
    assert fake_services.preferences.load().preferences.advisor.past_failures is True
    bench.on = True
    job_id = bench.mixed()
    bench.reconciler.reconcile(bench.workspace.id, job_id, active_client=bench.client.id)
    page.show_kept()
    assert _find(page, QLabel, "settingsKeptSummaries").text() == "1 kept, from 1 job"
    clear.click()
    assert _find(page, QLabel, "settingsKeptSummaries").text() == kept_text(0)
    assert bench.summaries.kept(bench.client.id) == 0
    box.setChecked(False)
    assert fake_services.preferences.load().preferences.advisor.past_failures is False
    shell.shutdown()
