"""GUI test harness wiring (INT-048, GUI-02).

Every GUI test fails on any Qt warning, gets the fake transport (reads only) and the fake
services (the real services over a throwaway data folder), and waits only on signals or
conditions, never on time.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import GridDensity
from dataloaderpp.ui import components
from tests.gui.harness.services import FakeServices, open_fake_services
from tests.gui.harness.transport import FakeTransport

GUI_ROOT = Path(__file__).resolve().parent
E2E_ROOT = GUI_ROOT.parent / "e2e"

# The offscreen platform plugin prints these for every top-level window, and the last two
# for a popup such as the SOQL editor's completion list (INT-060); they are not defects.
# The last one is Windows: its CI screen is 1024 pixels wide, so a window asked for wider,
# or a dialog shorter than its contents, is fitted by Windows and Qt says so (INT-067).
# Ignoring it can't hide clipping: test_layout_sizes.py hosts the window at each supported
# size, where Windows never fits it, and checks every page there (INT-073).
OFFSCREEN_NOTICES = (
    r"This plugin does not support propagateSizeHints\(\)",
    r"This plugin does not support raise\(\)",
    r"This plugin does not support grabbing the keyboard",
    r"QWindowsWindow::setGeometry: Unable to set geometry",
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        path = Path(str(item.path))
        if path.is_relative_to(GUI_ROOT) or path.is_relative_to(E2E_ROOT):
            item.add_marker(pytest.mark.qt_log_level_fail("WARNING"))
            item.add_marker(pytest.mark.qt_log_ignore(*OFFSCREEN_NOTICES))


def wait_for_import(qtbot: QtBot, window: object, timeout: int = 10_000) -> None:
    """INT-121: an import reads on the worker; wait until its outcome reached the window."""
    qtbot.waitUntil(lambda: not window.importing, timeout=timeout)


@pytest.fixture
def fake_transport() -> Iterator[FakeTransport]:
    transport = FakeTransport()
    yield transport
    transport.assert_nothing_refused()


@pytest.fixture
def fake_services(tmp_path: Path, fake_transport: FakeTransport) -> Iterator[FakeServices]:
    with open_fake_services(tmp_path / "data", fake_transport) as services:
        yield services


@pytest.fixture(autouse=True)
def comfortable_grids() -> Iterator[None]:
    """INT-075: the grid density is the application's, so each test starts and ends with
    the default, comfortable rows."""
    yield
    components.apply_density(GridDensity.COMFORTABLE)
