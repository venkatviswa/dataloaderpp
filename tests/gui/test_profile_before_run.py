"""INT-104: the Profile page before the profile has run (board 21, "Good with mockups").

Venkat's hand test, Dec 17, after importing the clean accounts file: the Column profile listed
Total rows, Filled, Missing and the rest with no values beside them, Profile now sat at the
foot of the panel, cut off, and the table's name showed twice (title and table chooser).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.ui.data_page import DataPage
from dataloaderpp.ui.data_view import DataPresenter
from tests.gui.harness.services import FakeServices
from tests.gui.test_data_page import CSV, opened, page  # noqa: F401 - an imported table

#: What waits for the profile: the findings and the fix buttons.
AFTER_PROFILE = (
    "issuesTitle",
    "issuesList",
    "showRowsButton",
    "detailsButton",
    "addFixButton",
    "excludeButton",
    "formatsTitle",
    "openPrepareButton",
)


def _find[W: QWidget](root: QWidget, kind: type[W], name: str) -> W:
    child = root.findChild(kind, name)
    assert child is not None, name
    return child


def _shown(root: QWidget, name: str) -> bool:
    return _find(root, QWidget, name).isVisible()


def test_before_the_profile_the_panel_says_so(page: DataPage) -> None:  # noqa: F811
    card = _find(page, QFrame, "noProfileCard")
    assert card.isVisible()
    assert _find(card, QLabel, "noProfileTitle").text() == "No profile yet"
    assert _find(card, QPushButton, "profileNowButton").isVisible()
    assert _shown(page, "profilePreview")
    # No figure's label shows without its value.
    for label in page.findChildren(QLabel):
        if label.objectName().startswith("profile_") and label.objectName().endswith("Label"):
            assert label.isVisible() is False, label.objectName()


def test_the_findings_and_fixes_wait_for_the_profile(page: DataPage) -> None:  # noqa: F811
    assert [name for name in AFTER_PROFILE if _shown(page, name)] == []
    _find(page, QPushButton, "titleProfileButton").click()
    assert [name for name in AFTER_PROFILE if not _shown(page, name)] == []
    assert _shown(page, "noProfileCard") is False
    assert _shown(page, "profilePreview") is False
    assert _find(page, QLabel, "profile_Rows").text() == "11"
    assert _find(page, QLabel, "profile_RowsLabel").isVisible()


def test_profile_now_leads_beside_the_title_until_the_profile(
    qtbot: QtBot,
    page: DataPage,  # noqa: F811
) -> None:
    title = _find(page, QPushButton, "titleProfileButton")
    assert title.isVisible()
    assert title.text() == "Profile now"
    primary = [b.objectName() for b in page.findChildren(QPushButton) if b.property("primary")]
    assert "titleProfileButton" in primary
    assert _find(page, QPushButton, "importFileButton").text() == "Add another table"  # INT-112
    qtbot.mouseClick(title, Qt.MouseButton.LeftButton)
    assert title.text() == "Profile again"
    assert title.property("primary") is False


def test_the_table_chooser_shows_with_two_tables(
    qtbot: QtBot,
    fake_services: FakeServices,
    opened: tuple[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    widget = DataPage(DataPresenter(fake_services.previews, fake_services.profiles))
    qtbot.addWidget(widget)
    widget.resize(1100, 700)
    widget.show()
    qtbot.waitExposed(widget)
    widget.show_workspace(*opened)
    chooser = _find(widget, QComboBox, "tableCombo")
    assert chooser.isVisible() is False
    second = tmp_path / "contacts.csv"
    second.write_bytes(CSV)
    fake_services.imports.import_csv(opened[0], second, CsvOptions(), active_client=opened[1])
    widget.reload(*opened)
    assert chooser.isVisible()
    assert chooser.count() == 2


@pytest.mark.parametrize("name", ["noProfileCard", "profilePreview"])
def test_the_placeholders_go_once_profiled(page: DataPage, name: str) -> None:  # noqa: F811
    _find(page, QPushButton, "profileNowButton").click()
    assert _shown(page, name) is False
