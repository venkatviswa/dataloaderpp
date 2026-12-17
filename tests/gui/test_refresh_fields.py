"""INT-096: once an object's fields are saved, Map's Load fields becomes Refresh fields,
which fetches them again and keeps the links (§9.2, MAP-01, CON-04, GUI-01)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Org, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _page(qtbot: QtBot, bench: Workbench, org: Org) -> MappingPage:
    page = MappingPage(MappingPresenter(bench.mappings, Tables(bench), org.port))
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    page.set_environment("env-1", "Northwind sandbox")
    page.choose_table(bench.table.id)
    page._object.setEditText("Account")
    page._object.activated.emit(0)
    return page


def test_saved_fields_offer_refresh_with_their_age(qtbot: QtBot, bench: Workbench) -> None:
    org = Org({"objects", "Account"})
    org.ages["Account"] = timedelta(days=2)
    page = _page(qtbot, bench, org)
    button = page._load_fields
    assert button.text() == "Refresh fields"
    assert button.isEnabled()
    assert button.toolTip() == (
        "Fetches Account's fields again from Northwind sandbox, read-only. "
        "The saved copy is from 2 days ago."
    )
    assert page._status.text().startswith("Account fields saved on this computer 2 days ago")


def test_refresh_fetches_again_and_keeps_the_links(qtbot: QtBot, bench: Workbench) -> None:
    org = Org({"objects", "Account"})
    org.ages["Account"] = timedelta(hours=4)
    page = _page(qtbot, bench, org)
    page._suggest.click()
    page._keep_all.click()
    kept = page._presenter.rows
    words: list[str] = []
    page.message.connect(words.append)
    page._load_fields.click()
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert org.refreshed == ["Account"]
    assert words[-1].startswith("Refreshed Account's ")
    assert page._presenter.rows == kept
    assert page._load_fields.text() == "Refresh fields"
    assert page._status.text().startswith("Account fields saved on this computer just now")


def test_unsaved_fields_still_read_load_fields(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench, Org({"objects"}))
    assert page._load_fields.text() == "Load fields"
    assert page._load_fields.isEnabled()
