"""INT-078: Map's Load fields button fetches an object's fields itself, on a worker thread,
and the target line never tells a signed-in user to sign in (§9.2, VAL-01, GUI-01)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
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
    return page


def _choose_object(page: MappingPage, name: str = "Account") -> None:
    page._object.setEditText(name)
    page._object.activated.emit(0)


def test_load_fields_sits_on_the_title_row(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench, Org())
    button = page._load_fields
    assert button.objectName() == "mapLoadFields"
    assert button.text() == "Load fields"
    assert button.parentWidget().objectName() == "mapTitleRow"
    assert button.isVisibleTo(page)
    assert button.isEnabled()


def test_load_fields_fills_the_object_list_and_the_fields(qtbot: QtBot, bench: Workbench) -> None:
    org = Org()
    page = _page(qtbot, bench, org)
    page.choose_table(bench.table.id)
    _choose_object(page)
    assert "sign in" not in page._banner.text().lower()
    assert page._canvas.fields_empty.title() == "No fields yet"
    assert page._canvas.fields_empty._hint.text() == "Load fields to list Account's fields."
    assert not page._suggest.isEnabled()
    words: list[str] = []
    page.message.connect(words.append)
    page._load_fields.click()
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert org.sign_ins == 1
    assert words[-1].startswith("Loaded 2 objects and Account's ")
    assert [page._object.itemText(i) for i in range(page._object.count())] == [
        "Account",
        "Contact",
    ]
    assert page._banner.text() == "Mapping to Account on Northwind sandbox, from saved fields."
    assert page._suggest.isEnabled()
    assert page._status.text().startswith("Account fields saved on this computer")
    assert page._load_fields.isEnabled()
    assert page._load_fields.text() == "Refresh fields"


def test_the_fetch_runs_off_the_window_thread(qtbot: QtBot, bench: Workbench) -> None:
    seen: list[bool] = []

    class Watched(Org):
        def port(self, environment_id: str, sign_in: bool) -> TargetSession | None:
            if sign_in:
                seen.append(threading.current_thread() is threading.main_thread())
            return super().port(environment_id, sign_in)

    page = _page(qtbot, bench, Watched())
    _choose_object(page)
    page._load_fields.click()
    assert page._load_fields.text() == "Loading…"
    assert not page._load_fields.isEnabled()
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert seen == [False]
    assert page._load_fields.text() == "Refresh fields"


def test_a_failed_load_is_reported_and_can_be_tried_again(qtbot: QtBot, bench: Workbench) -> None:
    class Refused(Org):
        def port(self, environment_id: str, sign_in: bool) -> TargetSession | None:
            if sign_in:
                raise DataLoaderError("The saved sign-in has expired.")
            return super().port(environment_id, sign_in)

    page = _page(qtbot, bench, Refused())
    _choose_object(page)
    words: list[str] = []
    page.message.connect(words.append)
    page._load_fields.click()
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert words[-1] == "The saved sign-in has expired."
    assert page._load_fields.isEnabled()


def test_without_an_environment_the_button_is_hidden(qtbot: QtBot, bench: Workbench) -> None:
    page = MappingPage(MappingPresenter(bench.mappings, Tables(bench), Org().port))
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    assert not page._load_fields.isVisibleTo(page)


def test_a_workspace_switch_during_load_fields_applies_when_it_ends(
    qtbot: QtBot, bench: Workbench
) -> None:
    """Review fix: a switch while Load fields runs is kept and applied when it ends, so
    Map (and Save) never stays on the old workspace."""
    page = _page(qtbot, bench, Org())
    _choose_object(page)
    page._load_fields.click()
    assert page.busy
    page.show_workspace("ws_other_example", bench.cid)
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert page.presenter.workspace_id == "ws_other_example"
