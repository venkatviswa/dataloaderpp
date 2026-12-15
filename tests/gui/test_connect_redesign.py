"""INT-061: the Connect and Rebind dialogs in the Dec 15 visual standard (ENV-06, ENV-11,
ENV-12, CON-10, CON-13, GUI-04, GUI-05). Synthetic data, fake openers."""

from __future__ import annotations

import re
import threading

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QLineEdit, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.signin import ConnectedAppBlockedError
from dataloaderpp.ui.connect_dialog import ConnectDialog, RebindDialog
from dataloaderpp.ui.connect_view import Method
from dataloaderpp.ui.environments import NodeKind
from tests.gui.test_connect_dialog import (
    Rig,
    _child,
    _connect_sf,
    _open_connect,
    _wait,
    _when_confirm_shows,
)
from tests.gui.test_connect_dialog import rig as rig_fixture  # noqa: F401 - the rig fixture
from tests.unit._pkce_fakes import CONSUMER_KEY
from tests.unit._signin_fakes import ORG_ID, OTHER_ORG_ID, FakeSession


@pytest.fixture
def rig(request: pytest.FixtureRequest) -> Rig:
    """The window, dock and fake sign-ins of the INT-023 tests."""
    found = request.getfixturevalue("rig_fixture")
    assert isinstance(found, Rig)
    return found


def _states(dialog: ConnectDialog) -> list[str]:
    rows = dialog.findChildren(QFrame, options=Qt.FindChildOption.FindChildrenRecursively)
    steps = sorted(
        (row for row in rows if re.fullmatch(r"step_\d+", row.objectName()) and row.isVisible()),
        key=lambda row: row.objectName(),
    )
    return [str(row.property("state")) for row in steps]


def _sf(dialog: ConnectDialog) -> None:
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")


def test_the_header_has_the_mark_title_and_declared_line(rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    mark = _child(dialog, QLabel, "connectMark")
    assert mark.property("pageMark") is True
    assert mark.property("iconName") == "key-round"
    assert _child(dialog, QLabel, "connectTitle").text() == (
        "Connect Acme Synthetic / Acme Core / UAT"
    )
    assert _child(dialog, QLabel, "connectDeclared").isVisible()
    dialog.reject()


def test_only_the_picked_card_shows_its_fields(rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    browser = _child(dialog, QFrame, "methodCard_browser")
    sf_cli = _child(dialog, QFrame, "methodCard_sf_cli")
    assert browser.property("panel") is True
    assert browser.property("selected") is True
    assert sf_cli.property("selected") is False
    assert _child(dialog, QWidget, "browserFields").isVisible()
    assert not _child(dialog, QWidget, "sfCliFields").isVisible()
    dialog.set_method(Method.SF_CLI)
    assert sf_cli.property("selected") is True
    assert browser.property("selected") is False
    assert _child(dialog, QWidget, "sfCliFields").isVisible()
    assert not _child(dialog, QWidget, "browserFields").isVisible()
    dialog.reject()


def test_clicking_anywhere_on_a_card_picks_it(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    card = _child(dialog, QFrame, "methodCard_sf_cli")
    qtbot.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(card.width() - 8, 8))
    assert dialog.method() is Method.SF_CLI
    dialog.reject()


def test_the_certificate_card_is_greyed_with_a_v1_chip(rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    card = _child(dialog, QFrame, "methodCard_jwt")
    assert card.isEnabled() is False
    chip = _child(dialog, QLabel, "methodChip_jwt")
    assert chip.text() == "V1"
    assert chip.property("chip") == "neutral"
    dialog.reject()


def test_verifying_hides_the_choices_and_marks_the_steps(qtbot: QtBot, rig: Rig) -> None:
    started, release = threading.Event(), threading.Event()
    original = rig.port.sf.open_sf_cli

    def held(target: str) -> FakeSession:
        started.set()
        release.wait(5)
        return original(target)

    rig.port.sf.open_sf_cli = held  # type: ignore[method-assign]
    dialog = _open_connect(rig, rig.uat)
    dialog.ask_confirm = lambda _found: True  # type: ignore[method-assign]
    _sf(dialog)
    _child(dialog, QPushButton, "connectGo").click()
    try:
        assert started.wait(5)
        assert not _child(dialog, QWidget, "connectChoose").isVisible()
        assert _child(dialog, QFrame, "connectSteps").isVisible()
        texts = [_child(dialog, QLabel, f"step_{i}_text").text() for i in range(3)]
        assert texts == [
            "Read the sf CLI sign-in",
            "Confirm the org",
            "Verify the org and user",
        ]
        assert _states(dialog) == ["active", "waiting", "waiting"]
        assert not _child(dialog, QPushButton, "connectGo").isVisible()
    finally:
        release.set()
    _wait(qtbot, rig)
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_the_org_question_comes_after_the_sign_in_step(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    _sf(dialog)
    seen: list[list[str]] = []

    def answer() -> None:
        seen.append(_states(dialog))
        typed = _child(dialog, QLineEdit, "orgIdTyped")
        qtbot.keyClicks(typed, ORG_ID)
        _child(dialog, QPushButton, "orgBind").click()

    _when_confirm_shows(qtbot, dialog, answer)
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert seen == [["done", "active", "waiting"]]
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_a_failure_shows_where_it_stopped_with_details_to_open(qtbot: QtBot, rig: Rig) -> None:
    rig.port.sf.error = ConnectedAppBlockedError()
    dialog = _open_connect(rig, rig.uat)
    _sf(dialog)
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert _states(dialog) == ["stopped", "waiting", "waiting"]
    card = _child(dialog, QFrame, "connectResultCard")
    assert card.isVisible()
    assert card.property("tone") == "warning"
    assert _child(dialog, QPushButton, "adminNoteButton").isVisible()
    toggle = _child(dialog, QPushButton, "detailsToggle")
    details = _child(dialog, QLabel, "connectDetails")
    assert toggle.isVisible()
    assert not details.isVisible()
    toggle.click()
    assert details.isVisible()
    assert "ConnectedAppBlockedError" in details.text()
    assert "Use my sf CLI sign-in" in details.text()
    toggle.click()
    assert not details.isVisible()
    go = _child(dialog, QPushButton, "connectGo")
    assert go.text() == "Try again"
    _child(dialog, QPushButton, "connectBack").click()
    assert _child(dialog, QWidget, "connectChoose").isVisible()
    assert not _child(dialog, QFrame, "connectSteps").isVisible()
    assert not card.isVisible()
    assert go.text() == "Connect and verify"
    dialog.reject()


def test_browser_details_never_show_the_consumer_key(qtbot: QtBot, rig: Rig) -> None:
    rig.port.pkce.error = ConnectedAppBlockedError()
    dialog = _open_connect(rig, rig.uat)
    _child(dialog, QLineEdit, "consumerKey").setText(CONSUMER_KEY)
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    _child(dialog, QPushButton, "detailsToggle").click()
    text = _child(dialog, QLabel, "connectDetails").text()
    assert "http://127.0.0.1:1717/callback" in text
    assert CONSUMER_KEY not in text
    dialog.reject()


def test_icons_are_drawn_in_the_window_skin(rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    assert not _child(dialog, QLabel, "connectMark").pixmap().isNull()
    assert not _child(dialog, QLabel, "methodIcon_browser").pixmap().isNull()
    dialog.reject()


def test_the_rebind_dialog_has_a_warning_card_and_a_plans_card(qtbot: QtBot, rig: Rig) -> None:
    _connect_sf(qtbot, rig, rig.uat)
    rig.port.refreshed()
    rig.dock.run_action("test", NodeKind.ENVIRONMENT, rig.uat.id)
    _wait(qtbot, rig)
    _child(rig.window, QPushButton, "rebindReviewButton").click()
    dialog = rig.window.last_dialog
    assert isinstance(dialog, RebindDialog)
    mark = _child(dialog, QLabel, "rebindMark")
    assert mark.property("pageMark") is True
    assert not mark.pixmap().isNull()
    warning = _child(dialog, QFrame, "rebindWarning")
    assert warning.property("tone") == "warning"
    assert _child(warning, QLabel, "rebindText").text()
    assert _child(dialog, QFrame, "rebindPlansCard").isVisible()
    assert _child(dialog, QFrame, "rebindFormCard").isVisible()
    _child(dialog, QLineEdit, "rebindOrg").setText(OTHER_ORG_ID)
    _child(dialog, QPushButton, "rebindGo").click()
    _wait(qtbot, rig)
    assert dialog.result() == QDialog.DialogCode.Accepted
