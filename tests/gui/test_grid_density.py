"""A compact or comfortable grid density (INT-075, §3.2, STO-03, GUI-01).

Grid rows on the Settings page's Appearance card: comfortable by default, compact 8 px
tighter. The choice is saved in preferences.toml and applies to every data grid at once,
a grid made later included. Tables whose rows hold controls keep their height, and compact
never cuts a line of text.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QTableView, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import GridDensity
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui import components
from dataloaderpp.ui.advisor_view import AdvisorPresenter
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.design.tokens import row_height
from dataloaderpp.ui.environments import EnvironmentPresenter
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.mapping_view import MappingPresenter
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_view import QueryPresenter
from dataloaderpp.ui.quick_load_page import QuickLoadPage
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.harness.services import FakeServices
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_query_page import Opened
from tests.gui.test_settings_page import _window, find
from tests.gui.test_settings_page import window as window
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables
from tests.unit.test_ui_quick_load_view import Setup as QuickSetup

#: The data grids of the work pages, with their comfortable row height.
WORK_GRIDS = {
    "recentTable": 32,
    "dataGrid": 36,
    "previewTable": 32,
    "resultsGrid": 32,
    "mapGrid": 32,
    "valRows": 32,
    "advLines": 32,
    "advApiTable": 32,
}
#: Tables whose rows hold controls: they keep their height.
CONTROL_TABLES = {"advRows": 40}


def _no_target(_environment_id: str, _sign_in: bool) -> None:
    return None


def _rows(view: QTableView) -> int:
    return view.verticalHeader().defaultSectionSize()


def _work_window(qtbot: QtBot, fake_services: FakeServices, tmp_path: Path) -> MainWindow:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        store,
        loaded=store.load().preferences,
        environ={},
    )
    client = fake_services.registry.create_client("Acme Synthetic")
    shell.select_client(client.id)
    win = MainWindow(
        shell,
        EnvironmentPresenter(fake_services.registry),
        data=DataPresenter(fake_services.previews, fake_services.profiles),
        prepare=PreparePresenter(fake_services.previews, fake_services.recipes),
        query=QueryPresenter(Opened(fake_services, 250)),
        mapping=MappingPresenter(fake_services.mappings, fake_services.previews, _no_target),
        validation=ValidationPresenter(
            fake_services.validation,
            fake_services.mappings,
            fake_services.previews,
            _no_target,
            fake_services.exports,
        ),
        advisor=AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources()),
    )
    qtbot.addWidget(win)
    return win


def _grid(win: QWidget, name: str) -> QTableView:
    view = win.findChild(QTableView, name)
    assert view is not None, name
    return view


def _pick(window: MainWindow, density: GridDensity) -> None:
    box = find(window, QComboBox, "settingsGridRows")
    box.setCurrentIndex(box.findData(density.value))


@pytest.fixture
def work(qtbot: QtBot, fake_services: FakeServices, tmp_path: Path) -> MainWindow:
    return _work_window(qtbot, fake_services, tmp_path)


def test_grid_rows_sit_on_the_appearance_card(window: MainWindow) -> None:
    box = find(window, QComboBox, "settingsGridRows")
    card = find(window, QWidget, "settingsAppearanceCard")
    assert card.isAncestorOf(box)
    assert [box.itemText(i) for i in range(box.count())] == ["Comfortable", "Compact"]
    assert box.currentData() == "comfortable"
    assert find(window, QLabel, "settingsGridRowsSource").text() == "Default"
    assert find(window, QLabel, "settingsGridRowsNote").text() == "Applies to every grid at once"


def test_every_data_grid_is_comfortable_by_default(work: MainWindow) -> None:
    for name, comfortable in WORK_GRIDS.items():
        assert _rows(_grid(work, name)) == comfortable, name


def test_compact_saves_and_shrinks_every_grid_at_once(work: MainWindow, tmp_path: Path) -> None:
    _pick(work, GridDensity.COMPACT)
    for name, comfortable in WORK_GRIDS.items():
        assert _rows(_grid(work, name)) == row_height(GridDensity.COMPACT, comfortable), name
    saved = PreferencesStore(tmp_path / "prefs" / "preferences.toml").load().preferences
    assert saved.grid.density is GridDensity.COMPACT
    assert find(work, QLabel, "settingsGridRowsSource").text() == "Saved on this computer"
    _pick(work, GridDensity.COMFORTABLE)
    for name, comfortable in WORK_GRIDS.items():
        assert _rows(_grid(work, name)) == comfortable, name


def test_a_grid_made_later_follows_the_choice(work: MainWindow) -> None:
    _pick(work, GridDensity.COMPACT)
    later = QTableView()
    components.style_table(later)
    assert _rows(later) == row_height(GridDensity.COMPACT, components.ROW_HEIGHT)
    later.deleteLater()


def test_tables_with_controls_keep_their_height(work: MainWindow) -> None:
    _pick(work, GridDensity.COMPACT)
    for name, height in CONTROL_TABLES.items():
        assert _rows(_grid(work, name)) == height, name


def test_quick_load_mapping_keeps_its_height(qtbot: QtBot, tmp_path: Path) -> None:
    setup = QuickSetup(tmp_path)
    try:
        components.apply_density(GridDensity.COMPACT)
        page = QuickLoadPage(setup.presenter())
        qtbot.addWidget(page)
        assert _rows(_grid(page, "qlMap")) == 40
    finally:
        setup.close()


def test_the_jobs_grids_follow_the_choice(
    qtbot: QtBot,
    bench: Bench,  # noqa: F811 - the fixture imported above
) -> None:
    components.apply_density(GridDensity.COMPACT)
    page = JobsPage(bench.presenter())
    qtbot.addWidget(page)
    assert _rows(_grid(page, "jobsList")) == row_height(GridDensity.COMPACT, 58)
    assert _rows(_grid(page, "jobRecords")) == row_height(GridDensity.COMPACT, 32)


def test_compact_never_cuts_a_line_of_text(qtbot: QtBot) -> None:
    components.apply_density(GridDensity.COMPACT)
    view = QTableView()
    qtbot.addWidget(view)
    big = QFont(view.font())
    big.setPixelSize(18)  # a bigger text size: one line needs more than compact's 24 px
    view.setFont(big)
    line = QFontMetrics(big).height() + 8
    assert row_height(GridDensity.COMPACT, components.ROW_HEIGHT) < line <= components.ROW_HEIGHT
    components.style_table(view)
    assert _rows(view) == line


def test_a_variable_greys_grid_rows_and_applies_at_start(
    qtbot: QtBot, fake_services: FakeServices, tmp_path: Path
) -> None:
    for opened in _window(qtbot, fake_services, tmp_path, {"DLPP_GRID_DENSITY": "compact"}):
        box = find(opened, QComboBox, "settingsGridRows")
        assert not box.isEnabled()
        assert box.currentData() == "compact"
        source = find(opened, QLabel, "settingsGridRowsSource").text()
        assert source == "Set by DLPP_GRID_DENSITY for this session"
        assert _rows(_grid(opened, "recentTable")) == row_height(GridDensity.COMPACT, 32)


def test_the_saved_density_applies_when_the_window_opens(
    qtbot: QtBot, fake_services: FakeServices, tmp_path: Path
) -> None:
    store = fake_services.preferences
    store.save(store.load().preferences.with_setting("grid.density", "compact"))
    for opened in _window(qtbot, fake_services, tmp_path, {}):
        assert find(opened, QComboBox, "settingsGridRows").currentData() == "compact"
        assert _rows(_grid(opened, "recentTable")) == row_height(GridDensity.COMPACT, 32)


def test_reset_brings_comfortable_back(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    _pick(window, GridDensity.COMPACT)
    monkeypatch.setattr(window, "confirm", lambda _text: True)
    find(window, QPushButton, "resetPreferences").click()
    assert find(window, QComboBox, "settingsGridRows").currentData() == "comfortable"
    assert _rows(_grid(window, "recentTable")) == 32
