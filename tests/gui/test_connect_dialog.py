"""INT-023: Connect, Test connection, Disconnect and Rebind in the window (ENV-06, ENV-08,
ENV-11, ENV-12, CON-04, CON-10, CON-13, GUI-04, GUI-05). Synthetic data, fake openers."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest
from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.bindings import OrgIdentity
from dataloaderpp.core.registry import Environment, ExpectedType
from dataloaderpp.core.signin import ConnectedAppBlockedError
from dataloaderpp.infrastructure.registry.store import REGISTRY_FILE
from dataloaderpp.ui.connect_dialog import (
    WAITING,
    ConnectDialog,
    ConnectionController,
    RebindDialog,
)
from dataloaderpp.ui.connect_view import (
    CANCELLED,
    ORG_CHECKSUM,
    ORG_MATCHES,
    ORG_OTHER,
    ConnectionBook,
    ConnectPresenter,
    Method,
)
from dataloaderpp.ui.environment_dock import EnvironmentDetails, EnvironmentDock
from dataloaderpp.ui.environments import ConnectionState, EnvironmentPresenter, NodeKind
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices
from tests.unit._connect_estate import FilePort
from tests.unit._pkce_fakes import CONSUMER_KEY, REFRESH_TOKEN
from tests.unit._signin_fakes import (
    INSTANCE_URL,
    ORG_ID,
    OTHER_ORG_ID,
    USERNAME,
    FakeSession,
)


@dataclass
class Rig:
    port: FilePort
    controller: ConnectionController
    window: MainWindow
    dock: EnvironmentDock
    uat: Environment
    prod: Environment
    shell: ShellPresenter

    @property
    def book(self) -> ConnectionBook:
        return self.controller.presenter.book


@pytest.fixture
def rig(qtbot: QtBot, fake_services: FakeServices) -> Iterator[Rig]:
    port = FilePort(fake_services.data_dir / REGISTRY_FILE)
    uat = port.leaf()
    prod = port.leaf("PROD", ExpectedType.PRODUCTION)
    controller = ConnectionController(ConnectPresenter(ConnectionBook(port), port.client_of))
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.select_client(port.client.id)
    window = MainWindow(
        shell,
        EnvironmentPresenter(fake_services.registry, controller.presenter.book),
        connections=controller,
    )
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)
    dock = window.findChild(EnvironmentDock)
    assert dock is not None
    dock.expand_all()
    yield Rig(port, controller, window, dock, uat, prod, shell)
    window.close()
    shell.shutdown()


def _child[T](widget: object, kind: type[T], name: str) -> T:
    found = widget.findChild(kind, name)  # type: ignore[attr-defined]
    assert found is not None, name
    return found


def _open_connect(rig: Rig, leaf: Environment) -> ConnectDialog:
    rig.dock.select(leaf.id)
    rig.dock.run_action("connect", NodeKind.ENVIRONMENT, leaf.id)
    dialog = rig.dock.last_dialog
    assert isinstance(dialog, ConnectDialog)
    return dialog


def _wait(qtbot: QtBot, rig: Rig) -> None:
    qtbot.waitUntil(lambda: not rig.controller.busy, timeout=10000)


def _connect_sf(qtbot: QtBot, rig: Rig, leaf: Environment) -> ConnectDialog:
    dialog = _open_connect(rig, leaf)
    dialog.ask_confirm = lambda _found: True  # type: ignore[method-assign]
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    return dialog


def _tree_text(rig: Rig, leaf: Environment) -> str:
    return str(rig.dock.index_for(leaf.id).data())


# The Connect dialog (mockup 04)


def test_the_connect_dialog_has_the_mockup_regions(rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    assert dialog.windowTitle() == "Connect Acme Synthetic / Acme Core / UAT"
    declared = _child(dialog, QLabel, "connectDeclared").text()
    assert declared == "Declared type: Sandbox. Login host: test.salesforce.com"
    assert _child(dialog, QRadioButton, "method_browser").isChecked()
    assert _child(dialog, QRadioButton, "method_jwt").isEnabled() is False
    go = _child(dialog, QPushButton, "connectGo")
    assert go.text() == "Connect and verify"
    assert go.isEnabled() is False  # no consumer key yet
    dialog.set_method(Method.SF_CLI)
    assert go.isEnabled() is False
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    assert go.isEnabled() is True
    for field in dialog.findChildren(QLineEdit):
        assert field.echoMode() is QLineEdit.EchoMode.Normal  # no password field (CON-13)
    dialog.reject()


def test_connecting_with_sf_cli_verifies_off_the_window_thread(qtbot: QtBot, rig: Rig) -> None:
    threads: list[bool] = []
    signed_in_on: list[str] = []
    original = rig.port.sf.open_sf_cli

    def record(target: str) -> FakeSession:
        signed_in_on.append(threading.current_thread().name)
        return original(target)

    rig.port.sf.open_sf_cli = record  # type: ignore[method-assign]
    dialog = _open_connect(rig, rig.uat)

    def confirm(found: OrgIdentity) -> bool:
        threads.append(QThread.currentThread() is QApplication.instance().thread())  # type: ignore[union-attr]
        return found.org_id == ORG_ID

    dialog.ask_confirm = confirm  # type: ignore[method-assign]
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _child(dialog, QPushButton, "connectGo").click()
    assert "Connecting" in _tree_text(rig, rig.uat)
    _wait(qtbot, rig)
    assert signed_in_on == ["connections"]  # the worker, not the window
    assert threads == [True]  # the org was confirmed on the window's thread
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert "✓ Verified" in _tree_text(rig, rig.uat)
    assert rig.book.state(rig.uat.id) is ConnectionState.VERIFIED
    salesforce = _child(rig.window, QLabel, "statusSalesforce").text()
    assert salesforce == "Salesforce: Acme Synthetic / Acme Core / UAT verified"


def test_a_refused_org_keeps_the_dialog_open_and_saves_nothing(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    dialog.ask_confirm = lambda _found: False  # type: ignore[method-assign]
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert dialog.isVisible()
    result = _child(dialog, QLabel, "connectResult")
    assert result.isVisible()
    assert "nothing" in result.text().lower()
    assert rig.port.profiles(rig.uat.id) == []
    assert rig.book.state(rig.uat.id) is ConnectionState.NOT_CONFIGURED
    dialog.reject()


def _when_confirm_shows(qtbot: QtBot, dialog: ConnectDialog, act: Callable[[], None]) -> None:
    panel = _child(dialog, QWidget, "orgConfirm")

    def check() -> None:
        if panel.isVisible():
            try:
                act()
            except BaseException:  # never leave the question waiting, or the test hangs
                dialog.reject()
                raise
        else:
            QTimer.singleShot(20, check)

    QTimer.singleShot(20, check)


def test_the_org_is_typed_back_inside_the_connect_dialog(qtbot: QtBot, rig: Rig) -> None:
    """Dec 15 fix: the first-bind question was a bare second window that a typo refused
    silently; it now sits in this dialog and says what is wrong while you type."""
    dialog = _open_connect(rig, rig.uat)
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    seen: list[tuple[bool, str]] = []

    def answer() -> None:
        shown = _child(dialog, QLineEdit, "orgIdShown")
        typed = _child(dialog, QLineEdit, "orgIdTyped")
        bind = _child(dialog, QPushButton, "orgBind")
        match = _child(dialog, QLabel, "orgIdMatch")
        seen.append((shown.isReadOnly(), "shown" if shown.text() == ORG_ID else "other"))
        qtbot.keyClicks(typed, ORG_ID[:15] + "AAA")  # a slip in the last three
        seen.append((bind.isEnabled(), match.text()))
        typed.clear()
        qtbot.keyClicks(typed, OTHER_ORG_ID)
        seen.append((bind.isEnabled(), match.text()))
        typed.clear()
        qtbot.keyClicks(typed, ORG_ID[:15])  # the 15 character form binds too
        seen.append((bind.isEnabled(), match.text()))
        qtbot.mouseClick(bind, Qt.MouseButton.LeftButton)

    _when_confirm_shows(qtbot, dialog, answer)
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert seen == [
        (True, "shown"),
        (False, ORG_CHECKSUM),
        (False, ORG_OTHER),
        (True, ORG_MATCHES),
    ]
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert rig.book.state(rig.uat.id) is ConnectionState.VERIFIED


def test_not_this_org_keeps_nothing(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _when_confirm_shows(qtbot, dialog, lambda: _child(dialog, QPushButton, "orgRefuse").click())
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert dialog.isVisible()
    assert _child(dialog, QWidget, "orgConfirm").isHidden()
    assert rig.port.profiles(rig.uat.id) == []
    dialog.reject()


def test_closing_the_dialog_while_it_asks_binds_nothing(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _when_confirm_shows(qtbot, dialog, dialog.reject)
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert rig.port.profiles(rig.uat.id) == []
    assert rig.book.state(rig.uat.id) is not ConnectionState.VERIFIED


def test_a_browser_sign_in_shows_no_token_anywhere(qtbot: QtBot, rig: Rig) -> None:
    dialog = _open_connect(rig, rig.uat)
    dialog.ask_confirm = lambda _found: True  # type: ignore[method-assign]
    _child(dialog, QLineEdit, "consumerKey").setText(CONSUMER_KEY)
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    assert rig.book.state(rig.uat.id) is ConnectionState.VERIFIED
    rig.dock.run_action("test", NodeKind.ENVIRONMENT, rig.uat.id)
    _wait(qtbot, rig)
    rig.dock.select(rig.uat.id)
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.uat.id)
    shown = [w.text() for w in rig.window.findChildren(QLabel)]
    assert _child(rig.window, QLabel, "check_0_name").text() == "Org ID"  # the checks are shown
    joined = "\n".join(shown)
    for secret in (REFRESH_TOKEN, CONSUMER_KEY, USERNAME, INSTANCE_URL):
        assert secret not in joined
        assert secret not in rig.port.log.getvalue()


def test_a_blocked_app_offers_what_to_send_the_admin(qtbot: QtBot, rig: Rig) -> None:
    rig.port.sf.error = ConnectedAppBlockedError()
    dialog = _open_connect(rig, rig.uat)
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _child(dialog, QPushButton, "connectGo").click()
    _wait(qtbot, rig)
    admin = _child(dialog, QPushButton, "adminNoteButton")
    assert admin.isVisible()
    admin.click()
    assert "External Client App" in QApplication.clipboard().text()
    dialog.reject()


class _Gate:
    """Holds an `sf` sign-in until the test lets it go."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()


def test_cancel_removes_a_sign_in_that_finishes_afterwards(qtbot: QtBot, rig: Rig) -> None:
    _connect_sf(qtbot, rig, rig.uat)
    gate = _Gate()
    original = rig.port.pkce.sign_in

    def slow(login_url: str, consumer_key: str, prompt: object) -> object:
        gate.started.set()
        gate.release.wait(5)
        return original(login_url, consumer_key, prompt)  # type: ignore[arg-type]

    rig.port.pkce.sign_in = slow  # type: ignore[method-assign]
    dialog = _open_connect(rig, rig.uat)
    _child(dialog, QLineEdit, "consumerKey").setText(CONSUMER_KEY)
    _child(dialog, QPushButton, "connectGo").click()
    assert _child(dialog, QLabel, "connectProgress").text() == WAITING
    assert gate.started.wait(5)
    _child(dialog, QPushButton, "connectCancel").click()
    assert dialog.result() == QDialog.DialogCode.Rejected
    gate.release.set()
    _wait(qtbot, rig)
    assert "archive_profile" in rig.port.calls
    assert rig.port.pkce.revoked  # the browser token was revoked, not kept
    assert len(rig.port.profiles(rig.uat.id)) == 1  # only the first sign-in is kept
    assert rig.book.leaf(rig.uat.id).message == CANCELLED


# Test connection, disconnect and the details panel (CON-04, ENV-07, ENV-10)


def test_the_header_says_connected_for_a_verified_environment(qtbot: QtBot, rig: Rig) -> None:
    """INT-058: the concept's header reads "Connected" once the environment is verified."""
    rig.dock.select(rig.uat.id)
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.uat.id)
    crumb = _child(rig.window, QLabel, "breadcrumb")
    assert crumb.text().endswith("· Not connected")
    _connect_sf(qtbot, rig, rig.uat)
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.uat.id)
    assert crumb.text().endswith("UAT · Connected")
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.prod.id)
    assert crumb.text().endswith("· Not connected")


def test_test_connection_fills_the_last_verification(qtbot: QtBot, rig: Rig) -> None:
    _connect_sf(qtbot, rig, rig.uat)
    rig.dock.select(rig.uat.id)
    rig.dock.nodeSelected.emit(NodeKind.ENVIRONMENT.value, rig.uat.id)
    rig.dock.run_action("test", NodeKind.ENVIRONMENT, rig.uat.id)
    _wait(qtbot, rig)
    details = rig.window.findChild(EnvironmentDetails)
    assert details is not None
    # INT-058: the details are on the Environment Manager page, the checks under History.
    rig.window.go("environments")
    details.tabs.setCurrentIndex(2)
    assert _child(details, QWidget, "checksList").isVisible()
    assert [_child(details, QLabel, f"check_{r}_name").text() for r in range(4)] == [
        "Org ID",
        "Org type",
        "User",
        "API version",
    ]
    assert _child(details, QLabel, "check_0_result").text() == "✓ Match"
    detail = _child(details, QLabel, "check_0_detail").text()
    assert detail == f"Expected {ORG_ID} (bound)\nFound {ORG_ID}"
    for row in range(4):  # nothing is cut off in the narrow pane (mockup 04)
        name = _child(details, QLabel, f"check_{row}_name")
        assert name.width() >= name.sizeHint().width()
        assert _child(details, QLabel, f"check_{row}_detail").width() <= details.width()
    assert rig.window.minimumSizeHint().height() <= 900  # the pane scrolls, the window fits
    assert _child(details, QLabel, "connectionMessage").text() == (
        "Test passed: every check matches."
    )
    assert _child(details, QPushButton, "addProfileButton").isEnabled()


def test_disconnect_asks_then_revokes(qtbot: QtBot, rig: Rig) -> None:
    _connect_sf(qtbot, rig, rig.uat)
    asked: list[str] = []
    rig.dock.confirm = lambda text, title="Archive": asked.append(title) or False  # type: ignore[method-assign]
    rig.dock.run_action("disconnect", NodeKind.ENVIRONMENT, rig.uat.id)
    assert asked == ["Disconnect"]
    assert "disconnect" not in rig.port.calls
    rig.dock.confirm = lambda text, title="Archive": True  # type: ignore[method-assign]
    rig.dock.run_action("disconnect", NodeKind.ENVIRONMENT, rig.uat.id)
    _wait(qtbot, rig)
    assert rig.port.calls.count("disconnect") == 1
    assert "○ Disconnected" in _tree_text(rig, rig.uat)


def test_open_query_editor_goes_to_the_query_page(qtbot: QtBot, rig: Rig) -> None:
    _connect_sf(qtbot, rig, rig.uat)
    rig.dock.run_action("query_editor", NodeKind.ENVIRONMENT, rig.uat.id)
    assert rig.window.current_page() == "query"


def test_choosing_in_the_tree_never_changes_source_or_target(qtbot: QtBot, rig: Rig) -> None:
    rig.dock.run_action("set_source", NodeKind.ENVIRONMENT, rig.prod.id)
    rig.dock.run_action("set_target", NodeKind.ENVIRONMENT, rig.uat.id)
    source = _child(rig.dock, QLabel, "envSource").text()
    target = _child(rig.dock, QLabel, "envTarget").text()
    for leaf in (rig.prod, rig.uat, rig.prod):
        rig.dock.tree.setCurrentIndex(rig.dock.index_for(leaf.id))
    assert _child(rig.dock, QLabel, "envSource").text() == source
    assert _child(rig.dock, QLabel, "envTarget").text() == target
    _connect_sf(qtbot, rig, rig.uat)
    assert f"org {ORG_ID} ✓ Verified" in _child(rig.dock, QLabel, "envTarget").text()


# Rebind after a refresh (ENV-12)


def test_a_refresh_shows_the_banner_and_rebind_clears_it(qtbot: QtBot, rig: Rig) -> None:
    _connect_sf(qtbot, rig, rig.uat)
    banner = _child(rig.window, QLabel, "rebindBannerText")
    assert not banner.isVisible()
    rig.port.refreshed()
    rig.dock.run_action("test", NodeKind.ENVIRONMENT, rig.uat.id)
    _wait(qtbot, rig)
    assert banner.isVisible()
    assert "Rebind needed: Acme Synthetic / Acme Core / UAT" in banner.text()
    assert "⚠ Identity mismatch" in _tree_text(rig, rig.uat)
    _child(rig.window, QPushButton, "rebindReviewButton").click()
    dialog = rig.window.last_dialog
    assert isinstance(dialog, RebindDialog)
    go = _child(dialog, QPushButton, "rebindGo")
    assert go.isEnabled() is False
    _child(dialog, QLineEdit, "rebindOrg").setText(ORG_ID)  # the old org is refused
    assert go.isEnabled() is False
    _child(dialog, QLineEdit, "rebindOrg").setText(OTHER_ORG_ID)
    go.click()
    _wait(qtbot, rig)
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert not banner.isVisible()
    assert rig.book.state(rig.uat.id) is ConnectionState.VERIFIED
    binding = rig.port.binding(rig.uat.id)
    assert binding is not None
    assert binding.org_id == OTHER_ORG_ID
    assert binding.version == 2


def test_closing_the_window_answers_a_waiting_question_with_no(qtbot: QtBot, rig: Rig) -> None:
    gate = _Gate()
    dialog = _open_connect(rig, rig.uat)

    def confirm(_found: OrgIdentity) -> bool:
        gate.started.set()
        return True

    dialog.ask_confirm = confirm  # type: ignore[method-assign]
    rig.controller.shutdown()
    dialog.set_method(Method.SF_CLI)
    _child(dialog, QLineEdit, "sfAlias").setText("synthetic-uat")
    _child(dialog, QPushButton, "connectGo").click()
    assert not gate.started.is_set()
    assert rig.port.profiles(rig.uat.id) == []
    dialog.reject()
