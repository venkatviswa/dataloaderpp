"""INT-042: the Jobs page as laid out in mockup 08, and the GUI-04 flows through real
widgets: cancel, retry, close and reopen during a job with no duplicate submission, the tree
selection never retargeting an open job (ENV-08), and reveal that is explicit and logged
without values."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import ReconcileService
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.journal import JobApi, JobReason
from dataloaderpp.core.models import JobState
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.jobs_view import CLOSING_NOTE, JobsPresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.unit.test_collections_run import committed, failed, rolled_back
from tests.unit.test_reconcile_service import BULK_TARGET, BULK_UPLOAD, FIVE, Setup


class Bench(Setup):
    def presenter(self) -> JobsPresenter:
        return JobsPresenter(self.jobs, self.plans, self.reconciler, self.registry)

    def mixed(self) -> str:
        return self.collections_job(
            (committed(1), committed(2)), (failed(3), rolled_back(4)), (committed(5),)
        )

    def running_bulk(self) -> str:
        job_id = self.start(JobApi.BULK_INGEST)
        self.jobs.begin_submit(self.workspace.id, job_id, active_client=self.client.id)
        self.jobs.submitted(
            self.workspace.id, job_id, "7505g00000ABCDEAAA", active_client=self.client.id
        )
        return job_id

    def record(self, job_id: str):  # type: ignore[no-untyped-def]
        return self.jobs.get(self.workspace.id, job_id, active_client=self.client.id)


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bench]:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    made = Bench(tmp_path)
    yield made
    made.close()


def _page(qtbot: QtBot, bench: Bench, presenter: JobsPresenter | None = None) -> JobsPage:
    page = JobsPage(presenter or bench.presenter())
    qtbot.addWidget(page)
    page.resize(1200, 800)
    page.show_workspace(bench.workspace.id, bench.client.id)
    return page


def _pick(page: JobsPage, job_id: str) -> None:
    table = page.findChild(QTableWidget, "jobsList")
    assert table is not None
    for row in range(table.rowCount()):
        item = table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == job_id:
            table.setCurrentCell(row, 0)
            return
    raise AssertionError("job not listed")


def _cell(table: QTableWidget, row: int, column: int) -> str:
    item = table.item(row, column)
    assert item is not None, (row, column)
    return item.text()


def _text(page: JobsPage, name: str) -> str:
    label = page.findChild(QLabel, name)
    assert label is not None, name
    return label.text()


def _button(page: JobsPage, name: str) -> QPushButton:
    found = page.findChild(QPushButton, name)
    assert found is not None, name
    return found


def test_the_page_matches_mockup_08(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.mixed()
    page = _page(qtbot, bench)
    jobs = page.findChild(QTableWidget, "jobsList")
    assert jobs is not None
    assert jobs.rowCount() == 1
    assert _text(page, "jobsClosingNote") == CLOSING_NOTE
    _pick(page, job_id)
    assert _text(page, "jobTitle") == "Insert to Acme UAT"
    assert "Partial 3 of 5" in _text(page, "jobState")
    assert _text(page, "jobTarget") == "Acme \u203a Acme Corp \u203a Acme UAT"
    assert "00D5g00000ABCDE" in _text(page, "jobOrg")
    counts = {caption.text(): count.text() for count, caption in page.tiles}
    assert counts == {
        "Rows in plan": "5",
        "Committed": "3",
        "Failed": "2",
        "Not sent": "0",
        "Unknown": "0",
    }
    assert _text(page, "jobsAccounting") == "3 + 2 + 0 = 5. Every row is accounted for."
    errors = page.findChild(QTableWidget, "jobErrors")
    assert errors is not None
    assert errors.rowCount() == 2
    headers = [errors.model().headerData(c, Qt.Orientation.Horizontal) for c in range(3)]
    assert headers == ["Error", "Rows", "What it usually means"]
    first = _cell(errors, 0, 0).split(" ")[0]
    assert _text(page, "jobErrorMeaning").startswith(f"{first}: ")
    errors.setCurrentCell(1, 0)
    second = _cell(errors, 1, 0).split(" ")[0]
    assert _text(page, "jobErrorMeaning").startswith(f"{second}: ")
    assert "without field values" in _text(page, "jobValuesNote")
    assert _text(page, "jobRowsShown").endswith("Values are hidden.")
    assert _button(page, "jobRetry").isEnabled()
    assert not _button(page, "jobCancel").isEnabled()
    assert _button(page, "jobCancel").isHidden()


def test_cancel_through_the_button_writes_the_request_once(
    qtbot: QtBot, bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = bench.running_bulk()
    page = _page(qtbot, bench)
    _pick(page, job_id)
    cancel = _button(page, "jobCancel")
    assert cancel.isEnabled()
    monkeypatch.setattr(page, "confirm", lambda text: "Salesforce" in text)
    cancel.click()
    record = bench.record(job_id)
    assert record.last.state is JobState.CANCEL_REQUESTED
    assert sum(1 for e in record.events if e.reason is JobReason.CANCEL_REQUESTED) == 1
    assert not cancel.isEnabled()
    assert _text(page, "jobState").startswith("■ ")


def test_declining_the_cancel_changes_nothing(
    qtbot: QtBot, bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = bench.running_bulk()
    page = _page(qtbot, bench)
    _pick(page, job_id)
    monkeypatch.setattr(page, "confirm", lambda text: False)
    _button(page, "jobCancel").click()
    assert bench.record(job_id).last.state is JobState.RUNNING


def test_retry_makes_a_table_and_starts_no_job(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.mixed()
    page = _page(qtbot, bench)
    words: list[str] = []
    page.message.connect(words.append)
    _pick(page, job_id)
    _button(page, "jobRetry").click()
    assert len(bench.jobs.list(bench.workspace.id, active_client=bench.client.id)) == 1
    assert words
    assert "new plan" in words[-1]
    assert "nothing was sent" in words[-1].lower()


class _Uploads:
    """Rebuilds the Bulk job's target and upload as the window's port does (INT-071)."""

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[IngestTarget, IngestUpload]:
        return BULK_TARGET, BULK_UPLOAD


def test_a_failed_bulk_job_shows_its_errors_and_makes_a_retry_table(
    qtbot: QtBot, bench: Bench
) -> None:
    job_id = bench.bulk_job()
    presenter = JobsPresenter(bench.jobs, bench.plans, bench.reconciler, bench.registry, _Uploads())
    page = _page(qtbot, bench, presenter)
    words: list[str] = []
    page.message.connect(words.append)
    _pick(page, job_id)
    retry = _button(page, "jobRetry")
    assert retry.isEnabled()
    errors = page.findChild(QTableWidget, "jobErrors")
    assert errors is not None
    assert errors.rowCount() == 1
    first = errors.item(0, 0)
    assert first is not None
    assert "REQUIRED_FIELD_MISSING" in first.text()
    retry.click()
    assert len(bench.jobs.list(bench.workspace.id, active_client=bench.client.id)) == 1
    assert "2 rows" in words[-1]
    assert "nothing was sent" in words[-1].lower()


def test_close_and_reopen_during_a_job_sends_nothing_again(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.start(JobApi.REST_COLLECTIONS)
    bench.jobs.begin_submit(bench.workspace.id, job_id, active_client=bench.client.id)
    first = _page(qtbot, bench)
    first.shutdown()
    first.close()
    again = _page(qtbot, bench, bench.presenter())
    _pick(again, job_id)
    record = bench.record(job_id)
    assert record.last.state is JobState.UNKNOWN
    assert record.last.reason is JobReason.INTERRUPTED
    assert sum(1 for e in record.events if e.reason is JobReason.SUBMIT_STARTED) == 1
    assert "closed" in _text(again, "jobState")
    assert not _button(again, "jobCancel").isEnabled()
    again.refresh()
    assert len(bench.record(job_id).events) == len(record.events)


def test_reveal_is_hidden_until_confirmed_and_logged_without_values(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plan_setup, "CSV", FIVE)
    stream = io.StringIO()
    logger = logging.getLogger("test.jobs.page")
    configure_logging(stream, Redactor(), logger=logger)
    made = Bench(tmp_path / "logged")
    made.reconciler = ReconcileService(
        made.jobs, made.plans, made.workspaces, made.files, now=made.clock, logger=logger
    )
    try:
        job_id = made.mixed()
        page = _page(qtbot, made)
        _pick(page, job_id)
        rows = page.findChild(QTableWidget, "jobRows")
        assert rows is not None
        page.findChild(QTableWidget, "jobErrors").setCurrentCell(0, 0)  # type: ignore[union-attr]
        shown = [
            _cell(rows, r, c) for r in range(rows.rowCount()) for c in range(rows.columnCount())
        ]
        assert "Cy" not in shown
        assert "Di" not in shown
        asked: list[str] = []

        def decline(text: str) -> bool:
            asked.append(text)
            return False

        monkeypatch.setattr(page, "confirm", decline)
        _button(page, "jobReveal").click()
        assert asked
        assert "this computer" in asked[0]
        shown = [
            _cell(rows, r, c) for r in range(rows.rowCount()) for c in range(rows.columnCount())
        ]
        assert "Cy" not in shown
        assert "Di" not in shown
        monkeypatch.setattr(page, "confirm", lambda text: True)
        _button(page, "jobReveal").click()
        shown = [
            _cell(rows, r, c) for r in range(rows.rowCount()) for c in range(rows.columnCount())
        ]
        assert "Cy" in shown or "Di" in shown
    finally:
        made.close()
    text = stream.getvalue()
    assert "reconcile.revealed" in text
    events = [json.loads(line) for line in text.splitlines()]
    revealed = [e for e in events if e["event"] == "reconcile.revealed"]
    assert len(revealed) == 1
    for value in ("Cy", "Di", "555-0102", "555-0103"):
        assert value not in text


@pytest.fixture
def window(qtbot: QtBot, bench: Bench, tmp_path: Path) -> MainWindow:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        bench.registry, bench.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(bench.client.id)
    shell.open_workspace(bench.workspace.id)
    win = MainWindow(shell, jobs=bench.presenter())
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


def test_jobs_is_a_real_screen_in_the_window(qtbot: QtBot, window: MainWindow) -> None:
    button = window.findChild(QToolButton, "nav_jobs")
    assert button is not None
    assert "arrives" not in button.toolTip()
    button.click()
    pages = window.findChild(QStackedWidget, "pages")
    assert pages is not None
    current = pages.currentWidget()
    assert current is not None
    assert current.objectName() == "page_jobs"
    assert window.findChild(QLabel, "note_jobs") is None


def test_the_tree_selection_never_retargets_an_open_job(
    qtbot: QtBot, window: MainWindow, bench: Bench
) -> None:
    job_id = bench.mixed()
    dev = bench.environment(ExpectedType.DEVELOPER, "Acme Dev")
    window.go("jobs")
    page = window.findChild(JobsPage, "jobsPage")
    assert page is not None
    page.refresh()
    _pick(page, job_id)
    assert _text(page, "jobTarget").endswith("Acme UAT")
    window.refresh()
    window._env_dock.select(dev.id)
    assert _text(page, "jobTarget").endswith("Acme UAT")
    assert page.presenter.detail is not None
    assert page.presenter.detail.job_id == job_id


def test_the_refresh_timer_runs_only_while_the_page_is_on_screen(
    qtbot: QtBot, bench: Bench
) -> None:
    bench.running_bulk()
    page = _page(qtbot, bench)
    page.show()
    qtbot.waitExposed(page)
    page.refresh()
    assert page._timer.isActive()
    page.hide()
    assert not page._timer.isActive()
    page.refresh()
    assert not page._timer.isActive()
    page.show()
    assert page._timer.isActive()
    page.close()
    assert not page._timer.isActive()


# INT-130: Save successes… and Save failures… (boards 29 and 30)


def _saving(qtbot: QtBot, bench: Bench) -> tuple[JobsPage, list[tuple[str, str, bool]]]:
    from dataloaderpp.application.jobs import ResultExport

    exporter = ResultExport(bench.reconciler, bench.jobs, bench.workspaces)
    presenter = JobsPresenter(
        bench.jobs, bench.plans, bench.reconciler, bench.registry, _Uploads(), exporter
    )
    page = _page(qtbot, bench, presenter)
    asked: list[tuple[str, str, bool]] = []
    return page, asked


def _answer(page: JobsPage, asked: list[tuple[str, str, bool]], path: Path, fmt: object) -> None:
    def pick(title: str, name: str, excel: bool) -> tuple[Path, object]:
        asked.append((title, name, excel))
        return path, fmt

    page.pick_save_file = pick  # type: ignore[method-assign,assignment]


def test_the_save_buttons_follow_retry_with_the_values_note(qtbot: QtBot, bench: Bench) -> None:
    from dataloaderpp.ui.jobs_view import SAVE_NOTE

    job_id = bench.mixed()
    page, _ = _saving(qtbot, bench)
    _pick(page, job_id)
    successes = _button(page, "jobSaveSuccesses")
    failures = _button(page, "jobSaveFailures")
    assert (successes.text(), failures.text()) == ("Save successes…", "Save failures…")
    assert successes.isEnabled()
    assert failures.isEnabled()
    assert "3 rows" in successes.toolTip()
    assert "2 rows" in failures.toolTip()
    page.show()
    qtbot.waitExposed(page)
    retry = _button(page, "jobRetry")
    assert retry.x() < successes.x() < failures.x()
    note = page.findChild(QLabel, "jobSaveNote")
    assert note is not None
    assert note.text() == SAVE_NOTE
    saved = page.findChild(QWidget, "jobSaved")
    assert saved is not None
    assert saved.isHidden()


def test_save_failures_writes_the_file_and_shows_where(
    qtbot: QtBot, bench: Bench, tmp_path: Path
) -> None:
    from dataloaderpp.core.result_export import ResultFormat

    job_id = bench.mixed()
    page, asked = _saving(qtbot, bench)
    _pick(page, job_id)
    target = tmp_path / "Documents" / "failures.csv"
    target.parent.mkdir()
    _answer(page, asked, target, ResultFormat.CSV)
    opened: list[Path] = []
    page.open_folder = opened.append  # type: ignore[method-assign]
    _button(page, "jobSaveFailures").click()
    title, name, excel = asked[0]
    assert title == "Save failures (2 rows)"
    assert name.endswith(" failures.csv")
    assert excel is True
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "Input row,Name,Phone,Error code,Error message"
    assert lines[1].startswith("3,Cy,555-0102,REQUIRED_FIELD_MISSING")
    saved = page.findChild(QWidget, "jobSaved")
    assert saved is not None
    assert not saved.isHidden()
    text = page.findChild(QLabel, "jobSavedText")
    assert text is not None
    assert text.text() == "2 failures saved as failures.csv in Documents."
    _button(page, "jobShowFolder").click()
    assert opened == [target.parent]


def test_save_successes_as_a_workbook_from_a_bulk_job(
    qtbot: QtBot, bench: Bench, tmp_path: Path
) -> None:
    import openpyxl

    from dataloaderpp.core.result_export import ResultFormat

    job_id = bench.bulk_job()
    page, asked = _saving(qtbot, bench)
    _pick(page, job_id)
    target = tmp_path / "successes.xlsx"
    _answer(page, asked, target, ResultFormat.XLSX)
    _button(page, "jobSaveSuccesses").click()
    sheet = openpyxl.load_workbook(target).active
    assert sheet is not None
    assert [cell.value for cell in sheet[1]] == ["Input row", "Salesforce ID", "Created"]
    assert sheet.max_row == 4


def test_a_running_job_cant_be_saved_yet(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.running_bulk()
    page, _ = _saving(qtbot, bench)
    _pick(page, job_id)
    assert not _button(page, "jobSaveSuccesses").isEnabled()
    assert not _button(page, "jobSaveFailures").isEnabled()
    note = page.findChild(QLabel, "jobSaveNote")
    assert note is not None
    assert note.text() == "You can save the results once the job finishes."


def test_an_archived_workspace_says_to_reopen_it(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.mixed()
    bench.workspaces.archive(bench.workspace.id, active_client=bench.client.id)
    page, _ = _saving(qtbot, bench)
    _pick(page, job_id)
    assert not _button(page, "jobSaveFailures").isEnabled()
    note = page.findChild(QLabel, "jobSaveNote")
    assert note is not None
    assert note.text() == "Reopen the workspace to save its results."


def test_save_failures_is_off_when_every_row_went_in(qtbot: QtBot, bench: Bench) -> None:
    job_id = bench.collections_job(
        (committed(1), committed(2)), (committed(3), committed(4)), (committed(5),)
    )
    page, _ = _saving(qtbot, bench)
    _pick(page, job_id)
    failures = _button(page, "jobSaveFailures")
    assert not failures.isEnabled()
    assert failures.toolTip() == "Every row went in."
    assert _button(page, "jobSaveSuccesses").isEnabled()


def test_excel_is_offered_only_when_the_rows_fit_a_sheet(
    qtbot: QtBot, bench: Bench, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import dataloaderpp.ui.jobs_view as view
    from dataloaderpp.core.result_export import ResultFormat

    monkeypatch.setattr(view, "EXCEL_ROW_LIMIT", 2)
    job_id = bench.mixed()
    page, asked = _saving(qtbot, bench)
    _pick(page, job_id)
    assert "CSV only" in _button(page, "jobSaveSuccesses").toolTip()
    _answer(page, asked, tmp_path / "s.csv", ResultFormat.CSV)
    _button(page, "jobSaveSuccesses").click()
    assert asked[0][2] is False
    _button(page, "jobSaveFailures").click()
    assert asked[1][2] is True
