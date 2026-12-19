"""INT-118, board 06: Map's Match owner by, Check owners, the counts and the default owner.

Every name, email and ID here is made up (the users are ``test_user_match``'s fakes).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.mapping import Operation
from dataloaderpp.ui.mapping_page import PARENT_COLUMN, MappingPage
from dataloaderpp.ui.mapping_view import OWNER_MATCH_WORDS, MappingPresenter, TargetSession
from tests.unit.test_mapping_view import Schema
from tests.unit.test_owner_translation_view import ORG, Bench, OwnerTables
from tests.unit.test_user_match import ANN1, BOB, JANE, OLD


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = Bench(tmp_path)
    yield made
    made.close()


@pytest.fixture
def page(qtbot: QtBot, bench: Bench) -> MappingPage:
    def target(environment_id: str, sign_in: bool) -> TargetSession:
        return TargetSession(
            schema=Schema(),
            org_id=ORG if sign_in else "",
            references=bench.reader if sign_in else None,
        )

    presenter = MappingPresenter(bench.mappings, OwnerTables(bench.owners.id), target)
    made = MappingPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 860)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.choose_table(bench.owners.id)
    presenter.set_object("Account", Operation.INSERT)
    presenter.link("Name", "Name")
    presenter.link("Owner Email", "OwnerId")
    made.refresh()
    made.show()
    qtbot.waitExposed(made)
    return made


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _owner_row(page: MappingPage) -> int:
    index = page.presenter.row_index("Owner Email", "OwnerId")
    assert index is not None
    page._grid.selectRow(index)
    return index


def _match_by_email(page: MappingPage) -> int:
    index = _owner_row(page)
    keys = find(page, QComboBox, "mapParentKey")
    keys.setCurrentIndex(keys.findText("Email"))
    keys.activated.emit(keys.currentIndex())
    page._grid.selectRow(index)
    return index


def _check(qtbot: QtBot, page: MappingPage) -> None:
    button = find(page, QPushButton, "mapCheckOwners")
    assert button.isEnabled()
    said: list[str] = []
    page.message.connect(said.append)
    button.click()
    assert said == ["Reading users from Northwind sandbox, read-only…"]
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert said[-1].startswith("Matched ")


def test_the_owner_row_offers_match_owner_by(page: MappingPage) -> None:
    _owner_row(page)
    assert find(page, QLabel, "mapParentKeyLabel").text() == "Match owner by"
    keys = find(page, QComboBox, "mapParentKey")
    assert tuple(keys.itemText(i) for i in range(keys.count())) == OWNER_MATCH_WORDS
    assert keys.currentIndex() == -1
    assert not find(page, QComboBox, "mapParentObject").isVisible()
    assert not find(page, QWidget, "mapOwnerPanel").isVisible()


def test_matching_by_email_shows_the_translation_panel(page: MappingPage) -> None:
    index = _match_by_email(page)
    assert page.presenter.owner_match_at(index) == "email"
    assert page._grid.item(index, PARENT_COLUMN).text() == "Email (User)"
    panel = find(page, QWidget, "mapOwnerPanel")
    assert panel.isVisible()
    assert find(page, QLabel, "mapOwnerHeading").text() == "Translation: User.Email"
    assert "Check owners reads the org's users" in find(page, QLabel, "mapOwnerHint").text()
    assert find(page, QPushButton, "mapCheckOwners").isEnabled()
    assert not find(page, QPushButton, "mapOwnerValues").isVisible()


def test_check_owners_shows_the_counts_and_the_values(qtbot: QtBot, page: MappingPage) -> None:
    _match_by_email(page)
    _check(qtbot, page)
    page._grid.selectRow(page.presenter.row_index("Owner Email", "OwnerId") or 0)
    counts = find(page, QLabel, "mapOwnerCounts").text()
    assert "Matched one user" in counts
    assert "3 rows" in counts
    assert "Matched 2+ users" in counts
    assert find(page, QLabel, "mapOwnerChip").text() == "1 ambiguous, 1 inactive, 1 not found"
    assert (
        find(page, QLabel, "mapOwnerChecked")
        .text()
        .startswith("User list read from Northwind sandbox at ")
    )
    values = find(page, QPushButton, "mapOwnerValues")
    assert values.isVisible()
    assert values.text() == "See the 3 values and their rows"
    values.click()
    listed = find(page, QLabel, "mapOwnerValueList")
    assert listed.isVisible()
    lines = listed.text().splitlines()
    assert lines[:2] == ["ann@northwind.example", "    Matches 2+ users · 1 row"]
    flat = listed.text() + counts
    for user_id in (JANE, BOB, ANN1, OLD):
        assert user_id not in flat


def test_a_default_queue_is_kept_and_a_bad_name_is_refused(qtbot: QtBot, page: MappingPage) -> None:
    _match_by_email(page)
    kind = find(page, QComboBox, "mapDefaultOwner")
    assert kind.currentData() == "block"
    kind.setCurrentIndex(kind.findData("queue"))
    kind.activated.emit(kind.currentIndex())
    name = find(page, QLineEdit, "mapDefaultOwnerName")
    assert name.isVisible()
    name.setText("two words")
    with qtbot.waitSignal(page.message, timeout=2000) as said:
        name.editingFinished.emit()
    assert said.args == ["Type the default owner's username or queue name, with no spaces."]
    assert page.presenter.default_owner_choice() == ("block", "")
    name.setText("Support_Tier1")
    name.editingFinished.emit()
    assert page.presenter.default_owner_choice() == ("queue", "Support_Tier1")
    _check(qtbot, page)
    page._grid.selectRow(page.presenter.row_index("Owner Email", "OwnerId") or 0)
    assert "Go to the default queue" in find(page, QLabel, "mapOwnerCounts").text()


def test_record_id_hides_the_panel_again(page: MappingPage) -> None:
    index = _match_by_email(page)
    keys = find(page, QComboBox, "mapParentKey")
    keys.setCurrentIndex(keys.findText("Record ID"))
    keys.activated.emit(keys.currentIndex())
    assert page.presenter.owner_match_at(index) is None
    page._grid.selectRow(index)
    assert not find(page, QWidget, "mapOwnerPanel").isVisible()
    assert page._grid.item(index, PARENT_COLUMN).text() == "Record ID"
