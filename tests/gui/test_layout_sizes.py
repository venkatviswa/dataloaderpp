"""Every rail page fits each supported size with nothing cut off (INT-073, GUI-02, GUI-05).

The window is hosted (tests/gui/harness/layout.py), so these checks run at exactly 1280x800,
1440x900 and 1920x1080 on Linux, Windows and macOS, whatever the CI screen's size. The
geometry notice that the GUI harness ignores on Windows can't hide clipping here.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QPushButton, QStackedWidget, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.advisor_view import AdvisorPresenter
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.environments import EnvironmentPresenter
from dataloaderpp.ui.mapping_view import MappingPresenter
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_view import QueryPresenter
from dataloaderpp.ui.shell import NAV_PAGES, MainWindow
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.harness.layout import SUPPORTED_SIZES, clipped, hosted, resize
from tests.gui.harness.services import FakeServices
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_query_page import Opened
from tests.gui.test_ui_polish import shell  # noqa: F401 - the shell fixture
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables
from tests.unit.test_ui_quick_load_view import Setup as QuickSetup

#: The four skins Settings offers (the work pages' look differs by border and radius).
SKINS = [Theme.STANDARD, Theme.DARK, Theme.HIGH_CONTRAST, Theme.GLASS]
#: The pages the window shows: Privacy opens its own window, and Environments is a page
#: reached from the header rather than the rail.
PAGES = [key for key, _text in NAV_PAGES if key != "privacy"] + ["environments"]


def _no_target(_environment_id: str, _sign_in: bool) -> None:
    return None


def _check(qtbot: QtBot, win: MainWindow, keys: list[str]) -> list[str]:
    """Visit ``keys`` at every supported size and name what doesn't fit."""
    host = hosted(qtbot, win, SUPPORTED_SIZES[0])  # keep the host alive while checking
    win.refresh()
    found: list[str] = []
    for size in SUPPORTED_SIZES:
        resize(win, size)
        for key in keys:
            win.go(key)
            QApplication.processEvents()
            where = f"{key} at {size[0]}x{size[1]}"
            hint = win.minimumSizeHint()
            if hint.width() > size[0] or hint.height() > size[1]:
                found.append(f"{where}: needs at least {hint.width()}x{hint.height()}")
            if (win.width(), win.height()) != size:
                found.append(f"{where}: drawn at {win.width()}x{win.height()}")
            found += [f"{where}: {item}" for item in clipped(win)]
    host.close()
    return found


def _shell(setup: Bench | QuickSetup, tmp_path: Path, theme: Theme) -> ShellPresenter:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    made = ShellPresenter(
        setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
    )
    made.select_client(setup.client.id)
    made.open_workspace(setup.workspace.id)
    made.set_theme(theme)
    return made


@pytest.fixture
def quick(tmp_path: Path) -> Iterator[QuickSetup]:
    made = QuickSetup(tmp_path)
    yield made
    made.close()


@pytest.mark.parametrize("theme", SKINS)
def test_the_work_pages_fit_every_supported_size(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811 - the fixture imported above
    fake_services: FakeServices,
    theme: Theme,
) -> None:
    shell.set_theme(theme)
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
    keys = [key for key in PAGES if key not in ("jobs", "quick_load")]
    assert _check(qtbot, win, keys) == []


@pytest.mark.parametrize("theme", SKINS)
def test_jobs_fits_every_supported_size(
    qtbot: QtBot,
    bench: Bench,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
    theme: Theme,
) -> None:
    win = MainWindow(_shell(bench, tmp_path, theme), jobs=bench.presenter())
    bench.mixed()
    assert _check(qtbot, win, ["jobs"]) == []


@pytest.mark.parametrize("theme", SKINS)
def test_quick_load_fits_every_supported_size(
    qtbot: QtBot, quick: QuickSetup, tmp_path: Path, theme: Theme
) -> None:
    win = MainWindow(_shell(quick, tmp_path, theme), quick_load=quick.presenter())
    assert _check(qtbot, win, ["quick_load"]) == []


def test_the_host_keeps_the_size_on_a_small_screen(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811 - the fixture imported above
) -> None:
    win = MainWindow(shell)
    host = hosted(qtbot, win, (1920, 1080))
    assert win.isWindow() is False
    assert host.isWindow() is True
    assert (win.width(), win.height()) == (1920, 1080)
    assert host.width() <= 800


def test_the_check_names_a_squeezed_button_and_one_past_the_edge(qtbot: QtBot) -> None:
    win = QWidget()
    squeezed = QPushButton("Send the approved rows", win)
    squeezed.setObjectName("squeezed")
    squeezed.setGeometry(10, 10, 40, 30)
    outside = QPushButton("Go", win)
    outside.setObjectName("outside")
    host = hosted(qtbot, win, (300, 200))
    outside.setGeometry(280, 10, outside.minimumSizeHint().width(), 30)
    found = clipped(win)
    assert any(item.startswith("squeezed:") and "needs" in item for item in found)
    assert "outside: past the window edge" in found
    host.close()


def test_the_window_needs_room_only_for_the_page_shown(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811 - the fixture imported above
    fake_services: FakeServices,
) -> None:
    """Home with its context pane needn't fit Prepare's width (CI on Linux and macOS)."""
    win = MainWindow(
        shell,
        EnvironmentPresenter(fake_services.registry),
        prepare=PreparePresenter(fake_services.previews, fake_services.recipes),
    )
    host = hosted(qtbot, win, SUPPORTED_SIZES[0])
    pages = win.findChild(QStackedWidget, "pages")
    assert pages is not None
    for key in ("home", "prepare", "settings"):
        win.go(key)
        QApplication.processEvents()
        shown = pages.currentWidget()
        assert pages.minimumSizeHint() == shown.minimumSizeHint(), key
    win.go("prepare")
    wide = pages.minimumSizeHint().width()
    win.go("home")
    assert pages.minimumSizeHint().width() < wide
    host.close()
