"""INT-077: the Settings page as cards across the page (Venkat's Dec 15 hand check)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import OutputFormat
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.settings_page import TWO_COLUMNS_FROM, SettingsPage
from dataloaderpp.ui.settings_view import InstallInfo
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices

CARDS = (
    "settingsAppearanceCard",
    "settingsWorkspacesCard",
    "settingsLoadingCard",
    "settingsCommandLineCard",
    "settingsInstallCard",
    "settingsAdvisorCard",
)


def _window(
    qtbot: QtBot, fake_services: FakeServices, tmp_path: Path, environ: dict[str, str]
) -> Iterator[MainWindow]:
    registry = fake_services.registry
    acme = registry.create_client("Acme Synthetic")
    shell = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ=environ,
    )
    shell.select_client(acme.id)
    info = InstallInfo(
        version="0.4.0.dev1",
        data_folder=tmp_path / "data",
        preferences_file=fake_services.preferences.path,
    )
    window = MainWindow(shell, install=info)
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    qtbot.waitExposed(window)
    window.go("settings")
    yield window
    shell.shutdown()


@pytest.fixture
def presenter_for_page(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    yield shell
    shell.shutdown()


@pytest.fixture
def window(qtbot: QtBot, fake_services: FakeServices, tmp_path: Path) -> Iterator[MainWindow]:
    yield from _window(qtbot, fake_services, tmp_path, {})


def find[T](window: MainWindow, kind: type[T], name: str) -> T:
    widget = window.findChild(kind, name)
    assert widget is not None, name
    return widget


def _left(root: QWidget, name: str) -> int:
    card = root.findChild(QFrame, name)
    assert card is not None, name
    return card.mapTo(root, card.rect().topLeft()).x()


def test_every_card_is_shown(window: MainWindow) -> None:
    for name in CARDS:
        assert find(window, QFrame, name).isVisible(), name


def test_the_cards_sit_in_two_columns_and_fold_to_one_when_narrow(
    qtbot: QtBot, presenter_for_page: ShellPresenter
) -> None:
    # The page alone, so the runner's screen size (1024 wide on some CI machines) does
    # not decide the width.
    page = SettingsPage(presenter_for_page, QComboBox(), None, lambda _folder: None)
    page.setObjectName("settingsPage")
    qtbot.addWidget(page)
    page.resize(TWO_COLUMNS_FROM + 200, 700)
    page.show()
    qtbot.waitExposed(page)

    def two_columns() -> bool:
        return _left(page, "settingsAppearanceCard") < _left(page, "settingsLoadingCard")

    qtbot.waitUntil(two_columns)
    page.resize(TWO_COLUMNS_FROM - 200, 700)
    qtbot.waitUntil(lambda: not two_columns())
    page.resize(TWO_COLUMNS_FROM + 200, 700)
    qtbot.waitUntil(two_columns)


def test_the_text_size_saves_and_says_where_it_came_from(
    window: MainWindow, fake_services: FakeServices
) -> None:
    combo = find(window, QComboBox, "settingsTextSize")
    assert combo.currentText() == "100%"
    assert find(window, QLabel, "settingsTextSizeSource").text() == "Default"
    combo.setCurrentIndex(combo.findText("125%"))
    assert fake_services.preferences.load().preferences.appearance.font_scale == 1.25
    assert find(window, QLabel, "settingsTextSizeSource").text() == "Saved on this computer"
    assert "next time" in find(window, QLabel, "settingsTextSizeNote").text()


def test_the_output_format_saves(window: MainWindow, fake_services: FakeServices) -> None:
    combo = find(window, QComboBox, "settingsOutput")
    assert [combo.itemText(i) for i in range(combo.count())] == ["Text", "JSON"]
    combo.setCurrentIndex(combo.findText("JSON"))
    assert fake_services.preferences.load().preferences.cli.output is OutputFormat.JSON


def test_a_variable_greys_its_control_and_names_itself(
    qtbot: QtBot, fake_services: FakeServices, tmp_path: Path
) -> None:
    for window in _window(qtbot, fake_services, tmp_path, {"DLPP_CLI_OUTPUT": "json"}):
        combo = find(window, QComboBox, "settingsOutput")
        assert combo.currentText() == "JSON"
        assert not combo.isEnabled()
        source = find(window, QLabel, "settingsOutputSource").text()
        assert source == "Set by DLPP_CLI_OUTPUT for this session"


def test_loading_and_install_facts_are_shown(window: MainWindow, tmp_path: Path) -> None:
    loading = find(window, QFrame, "settingsLoadingCard")
    texts = [label.text() for label in loading.findChildren(QLabel)]
    assert "2,000 records" in texts
    assert "60.0 or newer" in texts
    install = find(window, QFrame, "settingsInstallCard")
    texts = [label.text() for label in install.findChildren(QLabel)]
    assert "0.4.0.dev1" in texts
    assert str(tmp_path / "data") in texts


def test_show_folder_opens_the_data_folder(
    qtbot: QtBot, window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(window, "open_folder", opened.append)
    qtbot.mouseClick(find(window, QPushButton, "settingsShowDataFolder"), Qt.MouseButton.LeftButton)
    assert opened == [tmp_path / "data"]


def test_the_existing_controls_keep_their_names(window: MainWindow) -> None:
    find(window, QComboBox, "settingsSkin")
    find(window, QCheckBox, "rememberRecents")
    for name in ("clearRecentsHere", "clearRecentsAll", "resetPreferences"):
        assert find(window, QPushButton, name).isVisible(), name
