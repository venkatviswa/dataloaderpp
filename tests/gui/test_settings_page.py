"""INT-077: the Settings page as cards across the page (Venkat's Dec 15 hand check)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import OutputFormat
from dataloaderpp.core.workspace import StrictStorage, VolumeStatus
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
    "settingsPrivacyCard",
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


# Board 44 (Venkat's yes, Dec 26): the job data delete and the Privacy and storage card.


class Storage:
    """A scripted privacy port: what the disk check says, and each ask."""

    def __init__(self, volume: VolumeStatus, sealed: int = 0, waiting: int = 0) -> None:
        self.volume = volume
        self.sealed = sealed
        self.waiting = waiting
        self.asked: list[tuple[str | None, bool]] = []

    def storage(self, active_client: str | None, *, again: bool = False) -> StrictStorage:
        self.asked.append((active_client, again))
        return StrictStorage(self.volume, self.sealed, self.waiting)


def _texts(page: QWidget, card: str) -> list[str]:
    frame = page.findChild(QFrame, card)
    assert frame is not None, card
    return [label.text() for label in frame.findChildren(QLabel)]


def test_the_job_data_delete_saves_off_by_default(
    window: MainWindow, fake_services: FakeServices
) -> None:
    box = find(window, QCheckBox, "settingsDeleteJobData")
    assert box.text() == "Delete job data at Salesforce after results are saved"
    assert not box.isChecked()
    assert find(window, QLabel, "settingsDeleteJobDataSource").text() == "Default"
    assert (
        "Strict workspaces always delete"
        in find(window, QLabel, "settingsDeleteJobDataNote").text()
    )
    box.setChecked(True)
    assert fake_services.preferences.load().preferences.jobs.delete_job_data is True
    assert find(window, QLabel, "settingsDeleteJobDataSource").text() == "Saved on this computer"


def test_the_variable_locks_the_job_data_delete(
    qtbot: QtBot, fake_services: FakeServices, tmp_path: Path
) -> None:
    environ = {"DLPP_JOBS_DELETE_JOB_DATA": "true"}
    for window in _window(qtbot, fake_services, tmp_path, environ):
        box = find(window, QCheckBox, "settingsDeleteJobData")
        assert box.isChecked()
        assert not box.isEnabled()
        source = find(window, QLabel, "settingsDeleteJobDataSource").text()
        assert source == "Set by DLPP_JOBS_DELETE_JOB_DATA for this session"


def _page(qtbot: QtBot, presenter: ShellPresenter, storage: Storage, platform: str) -> SettingsPage:
    page = SettingsPage(presenter, QComboBox(), None, lambda _folder: None, None, storage, platform)
    qtbot.addWidget(page)
    return page


def test_the_privacy_card_says_what_the_disk_check_found(
    qtbot: QtBot, presenter_for_page: ShellPresenter
) -> None:
    storage = Storage(VolumeStatus.ENCRYPTED, sealed=3, waiting=1)
    page = _page(qtbot, presenter_for_page, storage, "darwin")
    texts = _texts(page, "settingsPrivacyCard")
    assert "FileVault is on, for the data folder's disk" in texts
    assert "3 sealed, 1 waiting to seal on next use, for this client" in texts
    assert "Kept in this computer's keychain, one per strict workspace" in texts
    assert "Recipes and mappings stay plain in every workspace." in texts
    assert not any("user-match files stay" in text for text in texts)
    assert storage.asked == [(presenter_for_page.active_client, False)]


@pytest.mark.parametrize(
    ("volume", "platform", "said", "note"),
    [
        (VolumeStatus.ENCRYPTED, "win32", "BitLocker is on", "says is encrypted"),
        (VolumeStatus.NOT_ENCRYPTED, "darwin", "FileVault is off", "Turn FileVault on"),
        (VolumeStatus.NOT_ENCRYPTED, "win32", "BitLocker is off", "Turn BitLocker on"),
        (VolumeStatus.UNKNOWN, "darwin", "Can't tell", "counts as not encrypted"),
        (VolumeStatus.ENCRYPTED, "linux", "Can't tell", "This shows on Linux"),
    ],
)
def test_the_disk_line_in_its_other_states(
    qtbot: QtBot,
    presenter_for_page: ShellPresenter,
    volume: VolumeStatus,
    platform: str,
    said: str,
    note: str,
) -> None:
    page = _page(qtbot, presenter_for_page, Storage(volume), platform)
    value = page.findChild(QLabel, "settingsPrivacyFact0")
    assert value is not None
    assert value.text().startswith(said)
    shown = page.findChild(QLabel, "settingsPrivacyFact0Note")
    assert shown is not None
    assert note in shown.text()
    assert "None for this client" in _texts(page, "settingsPrivacyCard")


def test_check_again_asks_the_operating_system_afresh(
    qtbot: QtBot, presenter_for_page: ShellPresenter
) -> None:
    storage = Storage(VolumeStatus.NOT_ENCRYPTED)
    page = _page(qtbot, presenter_for_page, storage, "darwin")
    storage.volume = VolumeStatus.ENCRYPTED
    button = page.findChild(QPushButton, "settingsCheckDisk")
    assert button is not None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert storage.asked[-1][1] is True
    value = page.findChild(QLabel, "settingsPrivacyFact0")
    assert value is not None
    assert value.text().startswith("FileVault is on")


def test_without_a_privacy_port_the_disk_line_cant_tell(
    qtbot: QtBot, presenter_for_page: ShellPresenter
) -> None:
    page = SettingsPage(presenter_for_page, QComboBox(), None, lambda _folder: None)
    qtbot.addWidget(page)
    value = page.findChild(QLabel, "settingsPrivacyFact0")
    assert value is not None
    assert value.text() == "Can't tell"
