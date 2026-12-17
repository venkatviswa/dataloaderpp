"""INT-106: the Validate page before any check has run (board 23)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_page import ValidationPage
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.test_step_strip import shell, window  # noqa: F401 - full-window fixtures
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_mapping_view import Schema, Tables

_ACTIONS = ("valFix", "valExclude", "valExportIssues", "valExportClean")


def _bench(tmp_path: Path, *, saved: bool) -> Workbench:
    b = Workbench(tmp_path)
    if saved:
        b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    return b


def _page(qtbot: QtBot, bench: Workbench) -> ValidationPage:
    session = TargetSession(schema=Schema())
    presenter = ValidationPresenter(
        bench.validation, bench.mappings, Tables(bench), lambda _e, _s: session, bench.exports
    )
    made = ValidationPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.show()
    qtbot.waitExposed(made)
    return made


@pytest.fixture
def saved(qtbot: QtBot, tmp_path: Path) -> Iterator[ValidationPage]:
    b = _bench(tmp_path, saved=True)
    yield _page(qtbot, b)
    b.close()


@pytest.fixture
def unsaved(qtbot: QtBot, tmp_path: Path) -> Iterator[ValidationPage]:
    b = _bench(tmp_path, saved=False)
    yield _page(qtbot, b)
    b.close()


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _run(qtbot: QtBot, page: ValidationPage) -> None:
    words: list[str] = []
    page.message.connect(words.append)
    page._run.click()
    qtbot.waitUntil(lambda: not page.busy and any(w.startswith("Checked") for w in words))


def test_the_setup_boxes_have_labels(saved: ValidationPage) -> None:
    for name, words in (("valTable", "Table"), ("valMapping", "Saved mapping")):
        box = find(saved, QComboBox, name)
        tied = [label for label in saved.findChildren(QLabel) if label.buddy() is box]
        assert [label.text() for label in tied] == [words], name
        assert tied[0].isVisible()
        assert (
            tied[0].mapTo(saved, tied[0].rect().bottomLeft()).y()
            <= box.mapTo(saved, box.rect().topLeft()).y()
        )


def test_with_no_saved_mapping_the_box_is_off_and_says_so(unsaved: ValidationPage) -> None:
    box = find(unsaved, QComboBox, "valMapping")
    assert not box.isEnabled()
    assert box.placeholderText() == "No saved mapping yet"


def test_before_a_run_the_tiles_say_not_checked_yet(saved: ValidationPage) -> None:
    for name in ("ready", "warning", "blocked", "unknown"):
        assert not find(saved, QLabel, f"valTileCount_{name}").isVisible(), name
        assert find(saved, QLabel, f"valTileShare_{name}").text() == "Not checked yet", name


def test_before_a_run_a_checklist_says_what_comes_first(unsaved: ValidationPage) -> None:
    card = find(unsaved, QFrame, "valChecklist")
    assert card.isVisible()
    assert find(unsaved, QLabel, "valChecklistTitle").text() == "Nothing checked yet"
    assert not find(unsaved, QWidget, "valSplitter").isVisible()
    assert find(unsaved, QWidget, "valStepImport").property("done") is True
    assert find(unsaved, QWidget, "valStepMapping").property("done") is False
    assert find(unsaved, QPushButton, "valGoToMap").isVisible()
    assert not find(unsaved, QPushButton, "valRun").isEnabled()
    assert not find(unsaved, QLabel, "valBanner").isVisible()
    assert "not a Salesforce dry run" in find(unsaved, QLabel, "valChecklistNote").text()


def test_once_a_mapping_is_saved_its_step_is_ticked(saved: ValidationPage) -> None:
    assert find(saved, QWidget, "valStepMapping").property("done") is True
    assert not find(saved, QPushButton, "valGoToMap").isVisible()
    assert find(saved, QPushButton, "valRun").isEnabled()


def test_the_actions_wait_for_a_run_that_finds_issues(qtbot: QtBot, saved: ValidationPage) -> None:
    for name in _ACTIONS:
        assert not find(saved, QPushButton, name).isVisible(), name
    _run(qtbot, saved)
    assert saved.presenter.issues()
    assert not find(saved, QFrame, "valChecklist").isVisible()
    assert find(saved, QWidget, "valSplitter").isVisible()
    for name in _ACTIONS:
        assert find(saved, QPushButton, name).isVisible(), name
    counts = [find(saved, QLabel, f"valTileCount_{n}") for n in ("ready", "blocked")]
    assert all(count.isVisible() for count in counts)


def test_go_to_map_opens_the_map_step(qtbot: QtBot, window: MainWindow) -> None:  # noqa: F811
    window.go("validate")
    go = window.findChild(QPushButton, "valGoToMap")
    assert go is not None
    assert go.isVisible()
    qtbot.mouseClick(go, Qt.MouseButton.LeftButton)
    assert window.current_page() == "map"
