"""INT-135: Make up rows on the Import page (boards 39 and 40).

Venkat, Dec 25: "Build it as drawn". The Import page of an empty workspace gets a Make up
rows button beside Import file and a link in the drop area; the dialog makes rows for one
object from the schema saved for the environment picked in the tree, shows what it filled
and left out before any row is made, and stores a new table the steps treat like a file.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.application.fake_data import FakeDataService
from dataloaderpp.core.fake_data import plan_fake_fields
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.environment_dock import EnvironmentDock
from dataloaderpp.ui.environments import NodeKind
from dataloaderpp.ui.fake_rows_dialog import FakeRowsDialog
from dataloaderpp.ui.fake_rows_view import FakeRowsPresenter
from dataloaderpp.ui.home_view import NoOpenWorkspaceError
from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices
from tests.unit.test_fake_data import contact, typed
from tests.unit.test_fake_rows_view import Schema


class Rig:
    def __init__(self, window: MainWindow, shell: ShellPresenter, env: str, other: str) -> None:
        self.window = window
        self.shell = shell
        self.env = env
        self.other = other
        self.dialog: FakeRowsDialog | None = None
        self.schema = Schema()


def _find[W: QWidget](root: QWidget, kind: type[W], name: str) -> W:
    child = root.findChild(kind, name)
    assert child is not None, name
    return child


@pytest.fixture
def rig(qtbot: QtBot, fake_services: FakeServices) -> Iterator[Rig]:
    registry = fake_services.registry
    acme = registry.create_client("Acme Synthetic")
    family = registry.create_family(acme.id, "Sales")
    uat = registry.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    bare = registry.create_environment(family.id, "QA", ExpectedType.SANDBOX)
    shell = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
        tables=fake_services.mappings,
        imports=fake_services.imports,
    )
    shell.select_client(acme.id)
    holder: dict[str, Rig] = {}

    def target(env: str, sign_in: bool) -> TargetSession | None:
        return TargetSession(schema=holder["rig"].schema) if env == uat.id else None

    def client_of(env: str) -> str:
        return registry.get_family(registry.get_environment(env).org_family_id).client_id

    fake_rows = FakeRowsPresenter(target, FakeDataService(fake_services.imports), client_of)
    win = MainWindow(
        shell,
        data=DataPresenter(fake_services.previews, fake_services.profiles),
        fake_rows=fake_rows,
    )
    made = Rig(win, shell, uat.id, bare.id)
    holder["rig"] = made

    def show(dialog: FakeRowsDialog) -> None:
        made.dialog = dialog
        dialog.finished.connect(lambda _code: win.fake_rows_closed(dialog))
        dialog.show()

    win.show_fake_rows = show  # type: ignore[method-assign]
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    workspace = shell.create_workspace("Contact migration").workspace_id
    shell.open_workspace(workspace)
    win.refresh()
    win.go("data")
    yield made
    if made.dialog is not None:
        made.dialog.wait()
    shell.shutdown()


def _pick(rig: Rig, env: str) -> None:
    dock = rig.window.findChild(EnvironmentDock)
    assert dock is not None
    dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, env)


def _open(qtbot: QtBot, rig: Rig, env: str | None = None) -> FakeRowsDialog:
    _pick(rig, env or rig.env)
    rig.window.go("data")
    _find(rig.window, QPushButton, "makeUpRowsButton").click()
    dialog = rig.dialog
    assert dialog is not None
    qtbot.waitExposed(dialog)
    return dialog


def _tables(fake_services: FakeServices, rig: Rig) -> int:
    workspace = rig.shell.open_workspace_id
    assert workspace is not None
    choices = fake_services.previews.tables(workspace, active_client=rig.shell.active_client)
    return len([c for c in choices if c.rows is not None])


def test_the_import_page_offers_make_up_rows_beside_import_file(rig: Rig) -> None:
    button = _find(rig.window, QPushButton, "makeUpRowsButton")
    assert button.isVisible()
    assert button.text() == "Make up rows"
    link = _find(rig.window, QPushButton, "makeUpRowsLink")
    assert link.isVisible()
    assert link.text() == "Make up rows for one object"
    assert _find(rig.window, QLabel, "dropNoFile").text() == "No file yet?"


def test_the_link_opens_the_same_dialog(qtbot: QtBot, rig: Rig) -> None:
    _pick(rig, rig.env)
    rig.window.go("data")
    _find(rig.window, QPushButton, "makeUpRowsLink").click()
    assert rig.dialog is not None
    assert rig.dialog.windowTitle() == "Make up rows for one object"


def test_the_dialog_shows_the_plans_own_count_before_any_row(
    qtbot: QtBot, rig: Rig, fake_services: FakeServices
) -> None:
    dialog = _open(qtbot, rig)
    assert dialog.page == "choose"
    assert _find(dialog, QComboBox, "fakeObjectCombo").currentText() == "Contact"
    plan = plan_fake_fields(contact())
    assert _find(dialog, QLabel, "fillsTitle").text() == f"Fills {len(plan.columns)} fields"
    assert _find(dialog, QLabel, "leavesTitle").text() == f"Leaves out {len(plan.skipped)}"
    rows = [
        label.text()
        for label in dialog.findChildren(QLabel)
        if label.objectName().startswith("filledRow_")
    ]
    assert sum(len(text.split(", ")) for text in rows) == len(plan.columns)
    verdict = _find(dialog, QLabel, "requiredVerdict").text()
    assert verdict == "Every required field can be filled."
    assert _find(dialog, QLabel, "schemaSavedChip").text().startswith("Schema saved for ")
    make = _find(dialog, QPushButton, "makeRowsButton")
    assert make.text() == "Make 500 rows"
    assert make.isEnabled()
    assert _tables(fake_services, rig) == 0


def test_only_what_a_record_needs_redraws_the_right_side(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open(qtbot, rig)
    before = dialog.preview
    assert before is not None
    _find(dialog, QRadioButton, "fillRequiredOnly").setChecked(True)
    after = dialog.preview
    assert after is not None
    assert after.fill_count < before.fill_count
    assert _find(dialog, QLabel, "fillsTitle").text() == after.fills_text


def test_a_required_lookup_warns_and_the_button_says_anyway(qtbot: QtBot, rig: Rig) -> None:
    region = typed("Region__c", "reference", reference_to=("Region__c",), nillable=False)
    rig.schema = Schema(contact(region))
    dialog = _open(qtbot, rig)
    verdict = _find(dialog, QLabel, "requiredVerdict").text()
    assert verdict.startswith("Region__c is required and can't be made up")
    make = _find(dialog, QPushButton, "makeRowsButton")
    assert make.text() == "Make 500 rows anyway"
    assert make.isEnabled()


def test_make_stores_a_table_and_continue_opens_profile(
    qtbot: QtBot, rig: Rig, fake_services: FakeServices
) -> None:
    dialog = _open(qtbot, rig)
    _find(dialog, QComboBox, "fakeObjectCombo")
    spin = dialog.findChild(QWidget, "fakeRowsSpin")
    assert spin is not None
    spin.setValue(40)  # type: ignore[attr-defined]
    _find(dialog, QWidget, "fakeSeedEdit").setText("42")  # type: ignore[attr-defined]
    make = _find(dialog, QPushButton, "makeRowsButton")
    assert make.text() == "Make 40 rows"
    make.click()
    qtbot.waitUntil(lambda: dialog.page == "made", timeout=20_000)
    made = dialog.made
    assert made is not None
    filled = len(made.data.plan.columns)
    assert _find(dialog, QLabel, "fakeMadeTitle").text() == "Contact, made up"
    assert _find(dialog, QLabel, "fakeMadeSummary").text() == (
        f"Made 40 rows with {filled} fields filled. Nothing was loaded."
    )
    assert _find(dialog, QLabel, "fakeMadeChip_2").text() == "seed 42"
    assert _tables(fake_services, rig) == 1
    _find(dialog, QPushButton, "fakeContinueButton").click()
    qtbot.waitUntil(lambda: rig.window.current_page() == "profile", timeout=5_000)
    assert "Made 40 rows" in rig.window.statusBar().currentMessage()


def test_make_again_draws_a_new_seed(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open(qtbot, rig)
    _find(dialog, QWidget, "fakeSeedEdit").setText("7")  # type: ignore[attr-defined]
    _find(dialog, QPushButton, "makeRowsButton").click()
    qtbot.waitUntil(lambda: dialog.page == "made", timeout=20_000)
    _find(dialog, QPushButton, "makeAgainButton").click()
    assert dialog.page == "choose"
    seed = dialog.findChild(QWidget, "fakeSeedEdit")
    assert seed is not None
    assert seed.text().isdigit()  # type: ignore[attr-defined]


def test_no_saved_schema_asks_to_connect_once_first(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open(qtbot, rig, rig.other)
    assert dialog.page == "blocked"
    title = _find(dialog, QLabel, "fakeBlockedTitle").text()
    assert title.endswith("QA once first")
    connect = _find(dialog, QPushButton, "fakeConnectButton")
    assert connect.isVisible()
    with qtbot.waitSignal(dialog.connectRequested, timeout=1000) as signal:
        connect.click()
    assert signal.args == [rig.other]


def test_an_object_whose_fields_arent_saved_offers_refresh_schema(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open(qtbot, rig)
    dialog.select_object("Lead")
    refresh = _find(dialog, QPushButton, "refreshSchemaButton")
    assert refresh.isVisible()
    assert not _find(dialog, QPushButton, "makeRowsButton").isEnabled()
    refresh.click()
    qtbot.waitUntil(lambda: not dialog.busy, timeout=5_000)
    dialog.wait()
    assert rig.schema.refreshed == ["Lead"]


def test_without_an_open_workspace_the_window_says_so(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed() -> object:
        raise NoOpenWorkspaceError

    monkeypatch.setattr(rig.shell, "import_target", closed)
    _find(rig.window, QPushButton, "makeUpRowsButton").click()
    assert rig.dialog is None
    assert rig.window.statusBar().currentMessage() == str(NoOpenWorkspaceError())


def test_every_control_in_the_dialog_has_a_name_for_screen_readers(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open(qtbot, rig)
    unnamed = [
        widget.objectName()
        for kind in (QPushButton, QComboBox, QRadioButton, QLineEdit, QSpinBox)
        for widget in dialog.findChildren(kind)
        # Qt's own line edit inside the spin box takes the spin box's name.
        if widget.objectName() and not widget.objectName().startswith("qt_")
        if not widget.accessibleName()
    ]
    assert unnamed == []


def test_make_up_rows_shows_beside_import_file_only_until_a_table_is_in(
    qtbot: QtBot, rig: Rig
) -> None:
    dialog = _open(qtbot, rig)
    _find(dialog, QLineEdit, "fakeSeedEdit").setText("3")
    _find(dialog, QPushButton, "makeRowsButton").click()
    qtbot.waitUntil(lambda: dialog.page == "made", timeout=20_000)
    dialog.reject()
    rig.window.go("data")
    assert not _find(rig.window, QPushButton, "makeUpRowsButton").isVisible()
