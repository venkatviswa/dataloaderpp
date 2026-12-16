"""INT-018: the Prepare page from mockup 03, driven through real widgets over the real
services and a synthetic import. The rules are in the presenter
(tests/unit/test_ui_prepare_view.py); these tests check the wiring."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableView,
    QTableWidget,
    QToolButton,
)
from pytestqt.modeltest import ModelTester
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.prepare_page import PreparePage, StepDiffModel
from dataloaderpp.ui.prepare_view import CHANGED, FLAGGED, PreparePresenter
from dataloaderpp.ui.prepare_widgets import ColumnList
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.accessibility import unnamed_widgets, unreachable_by_tab
from tests.gui.harness.services import FakeServices

CSV = (
    b"Legacy_Id,Name,BillingState\n"
    b"NW-1, Ann,va\n"
    b"NW-1,Ann Co,va\n"
    b"NW-2,Bo ,Virginia\n"
    b"NW-3,Cy,Delware\n"
    b"NW-4,Di,MD\n"
)


@pytest.fixture
def opened(fake_services: FakeServices, tmp_path: Path) -> tuple[str, str]:
    client = fake_services.registry.create_client("Acme Synthetic")
    workspace = fake_services.workspaces.create(client.id, "Q4").workspace
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
    return workspace.id, client.id


@pytest.fixture
def page(qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str]) -> PreparePage:
    presenter = PreparePresenter(fake_services.previews, fake_services.recipes)
    widget = PreparePage(presenter)
    qtbot.addWidget(widget)
    widget.resize(1280, 800)
    widget.show()
    qtbot.waitExposed(widget)
    widget.show_workspace(*opened)
    return widget


def find[T](widget: PreparePage, kind: type[T], name: str) -> T:
    child = widget.findChild(kind, name)
    assert child is not None, name
    return child


def _add(page: PreparePage, op: str) -> None:
    page.add_step(op)


def test_step_diff_model_passes_the_model_tester(qtmodeltester: ModelTester) -> None:
    model = StepDiffModel()
    qtmodeltester.check(model)
    model.set_rows(
        ("Row", "State before", "State after"),
        [("1", "va", f"{CHANGED} VA"), ("3", "Virginia", f"{FLAGGED} Virginia (no map)")],
    )
    assert model.rowCount() == 2
    assert model.columnCount() == 3
    assert model.data(model.index(1, 2)) == f"{FLAGGED} Virginia (no map)"
    assert model.headerData(2, Qt.Orientation.Horizontal) == "State after"
    model.set_rows((), [])
    assert model.rowCount() == 0


def test_the_page_has_the_mockup_regions(page: PreparePage) -> None:
    assert find(page, QLabel, "stepsTitle").text() == "New recipe · applied steps"
    for name in ("undoButton", "redoButton", "replayButton", "saveButton", "exportButton"):
        find(page, QPushButton, name)
    add = find(page, QToolButton, "addStepButton")
    assert add.text() == "+ Add step ▾"
    menu = add.menu()
    assert menu is not None
    assert [a.text() for a in menu.actions() if a.isSeparator()] == [
        "Text",
        "Columns",
        "Rows",
        "Values",
    ]
    assert find(page, QLabel, "statusNote").text() == (
        "Changes apply on Save; the source file is never changed"
    )
    assert find(page, QComboBox, "tableCombo").currentText().startswith("Imported table · 5 rows")
    assert find(page, QLabel, "emptyStepsNote").isVisible()


def test_a_step_is_added_edited_applied_and_previewed(qtbot: QtBot, page: PreparePage) -> None:
    page.add_step("map_values")
    assert find(page, QLabel, "editorTitle").text() == "Add step: value map"
    find(page, ColumnList, "field_columns").set_picked(["BillingState"])
    table = find(page, QTableWidget, "field_mapping")
    find(page, QPushButton, "addMappingButton").click()
    table.item(0, 0).setText("va")
    table.item(0, 1).setText("VA")
    find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    assert steps.count() == 1
    assert steps.item(0).text() == "1 Map values: BillingState · 1 value"
    assert find(page, QLabel, "previewTitle").text() == "Preview: step 1"
    assert find(page, QLabel, "changedLabel").text() == "2 rows changed"
    assert find(page, QLabel, "errorsLabel").text() == "0 errors"
    preview = find(page, QTableView, "previewTable").model()
    assert preview.data(preview.index(0, 2)) == f"{CHANGED} VA"
    assert preview.rowCount() == 5
    find(page, QCheckBox, "changedOnlyCheck").setChecked(False)
    assert preview.rowCount() == 5


def test_a_bad_step_shows_why(page: PreparePage) -> None:
    page.add_step("trim")
    find(page, QPushButton, "applyButton").click()
    error = find(page, QLabel, "editorError")
    assert error.text() == "Check the step's settings: columns needs at least one column."
    assert find(page, QListWidget, "stepsList").count() == 0


def test_switching_off_and_undo(page: PreparePage) -> None:
    for op, column in (("trim", "Name"), ("exclude", "Legacy_Id")):
        page.add_step(op)
        find(page, ColumnList, "field_columns").set_picked([column])
        find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    steps.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert steps.item(0).text() == "1 Trim spaces: Name (off)"
    find(page, QPushButton, "undoButton").click()
    assert steps.item(0).checkState() == Qt.CheckState.Checked


def test_a_survivor_is_picked_for_each_duplicate_group(page: PreparePage) -> None:
    page.add_step("deduplicate_exact")
    find(page, ColumnList, "field_keys").set_picked(["Legacy_Id"])
    find(page, QPushButton, "applyButton").click()
    steps = find(page, QListWidget, "stepsList")
    assert "⚠ 1 group needs a survivor" in steps.item(0).text()
    assert find(page, QLabel, "groupsTitle").text() == "Step 1 duplicate groups: pick a survivor"
    choice = find(page, QComboBox, "survivor_1")
    choice.setCurrentText("Keep row 2")
    assert "⚠" not in steps.item(0).text()
    assert steps.item(0).checkState() == Qt.CheckState.Checked


def test_save_replay_and_export(
    page: PreparePage, fake_services: FakeServices, opened: tuple[str, str], tmp_path: Path
) -> None:
    find(page, QLineEdit, "recipeNameEdit").setText("Account cleanup")
    page.add_step("trim")
    find(page, ColumnList, "field_columns").set_picked(["Name"])
    find(page, QPushButton, "applyButton").click()
    find(page, QPushButton, "saveButton").click()
    assert find(page, QLabel, "messageLabel").text() == "Saved the recipe Account cleanup."
    workspace_id, client_id = opened
    assert [
        r.recipe_id for r in fake_services.recipes.list(workspace_id, active_client=client_id)
    ] == ["account-cleanup"]
    find(page, QPushButton, "replayButton").click()
    assert find(page, QLabel, "messageLabel").text().startswith("Replayed every step: 5 rows")
    target = tmp_path / "out.json"
    page.choose_export_path = lambda name: target
    find(page, QPushButton, "exportButton").click()
    assert json.loads(target.read_text())["recipe_id"] == "account-cleanup"


def test_import_recipe_loads_a_shared_file(
    page: PreparePage, fake_services: FakeServices, opened: tuple[str, str], tmp_path: Path
) -> None:
    """Added to INT-018 on Dec 14 at Venkat's request: a shared recipe file is checked,
    saved in the workspace and opened."""
    shared = tmp_path / "shared.json"
    shared.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "recipe_id": "shared-cleanup",
                "name": "Shared cleanup",
                "steps": [{"id": "trim-name", "op": "trim", "columns": ["Name"]}],
            }
        ),
        encoding="utf-8",
    )
    button = find(page, QPushButton, "importButton")
    assert button.isEnabled()
    page.choose_import_path = lambda: shared
    button.click()
    assert (
        find(page, QLabel, "messageLabel").text() == "Imported the recipe Shared cleanup: 1 step."
    )
    assert find(page, QComboBox, "recipeCombo").currentText() == "Shared cleanup"
    workspace_id, client_id = opened
    assert [
        r.recipe_id for r in fake_services.recipes.list(workspace_id, active_client=client_id)
    ] == ["shared-cleanup"]
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"not a recipe")
    page.choose_import_path = lambda: bad
    button.click()
    assert find(page, QLabel, "messageLabel").text().startswith("Couldn't import that file: ")
    page.choose_import_path = lambda: tmp_path / "missing.json"
    button.click()
    assert find(page, QLabel, "messageLabel").text() == "Couldn't read that file."


SKINS = [Theme.STANDARD, Theme.DARK, Theme.HIGH_CONTRAST, Theme.GLASS]


@pytest.mark.parametrize("theme", SKINS, ids=lambda t: t.value)
def test_the_prepare_page_is_named_and_reachable_by_tab_under_each_skin(
    qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str], theme: Theme
) -> None:
    workspace_id, client_id = opened
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    try:
        shell.select_client(client_id)
        shell.open_workspace(workspace_id)
        shell.set_theme(theme)
        window = MainWindow(
            shell,
            data=DataPresenter(fake_services.previews, fake_services.profiles),
            prepare=PreparePresenter(fake_services.previews, fake_services.recipes),
        )
        qtbot.addWidget(window)
        window.resize(1440, 900)
        window.show()
        qtbot.waitExposed(window)
        window.activateWindow()
        qtbot.waitUntil(window.isActiveWindow)
        window.findChild(QToolButton, "nav_prepare").click()
        qtbot.waitUntil(lambda: window.current_page() == "prepare")
        page = window.findChild(PreparePage, "preparePage")
        assert page is not None
        page.add_step("deduplicate_exact")
        assert unnamed_widgets(window) == []
        assert unreachable_by_tab(window) == []
    finally:
        shell.shutdown()


def test_open_in_prepare_from_the_data_page(
    qtbot: QtBot, fake_services: FakeServices, opened: tuple[str, str]
) -> None:
    workspace_id, client_id = opened
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    try:
        shell.select_client(client_id)
        shell.open_workspace(workspace_id)
        window = MainWindow(
            shell,
            data=DataPresenter(fake_services.previews, fake_services.profiles),
            prepare=PreparePresenter(fake_services.previews, fake_services.recipes),
        )
        qtbot.addWidget(window)
        window.show()
        window.findChild(QToolButton, "nav_data").click()
        window.findChild(QPushButton, "excludeButton").click()
        qtbot.waitUntil(lambda: window.current_page() == "prepare")
        steps = window.findChild(QListWidget, "stepsList")
        assert steps.item(0).text() == "1 Exclude columns: Legacy_Id"
        window.findChild(QToolButton, "nav_data").click()
        window.findChild(QPushButton, "addFixButton").click()
        qtbot.waitUntil(lambda: window.current_page() == "prepare")
        assert window.findChild(QLabel, "editorTitle").text() == "Add step: trim spaces"
    finally:
        shell.shutdown()


def test_with_no_steps_the_preview_shows_the_tables_rows(page: PreparePage) -> None:
    """INT-076 (Venkat's hand check of 0.2.0)."""
    assert find(page, QLabel, "previewTitle").text() == "Preview: the table before any step"
    preview = find(page, QTableView, "previewTable").model()
    assert preview.rowCount() == 5
    assert preview.headerData(1, Qt.Orientation.Horizontal) == "Legacy_Id"
    assert preview.data(preview.index(0, 2)) == " Ann"
    changed_only = find(page, QCheckBox, "changedOnlyCheck")
    assert not changed_only.isEnabled()
    assert not find(page, QLabel, "spacesNote").isVisible()


def test_a_trim_marks_the_spaces_it_removed(page: PreparePage) -> None:
    page.add_step("trim")
    find(page, ColumnList, "field_columns").set_picked(["Name"])
    find(page, QPushButton, "applyButton").click()
    assert find(page, QCheckBox, "changedOnlyCheck").isEnabled()
    preview = find(page, QTableView, "previewTable").model()
    assert preview.rowCount() == 2
    assert preview.data(preview.index(0, 1)) == "·Ann"
    assert preview.data(preview.index(1, 1)) == "Bo·"
    note = find(page, QLabel, "spacesNote")
    assert note.isVisible()
    assert note.text().startswith("· marks a space")
