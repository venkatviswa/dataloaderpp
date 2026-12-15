"""Test-wide guards (INT-001): no network, and never the real data or home folder.

INT-048: pytest-qt and the GUI suites load only when PySide6 is installed, so the headless
CLI job (CLI-17) runs without them.

INT-007 moves the default data folder rule into infrastructure; this file then imports it.
"""

import importlib.util
import os
import socket
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

QT_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytest_plugins = ("pytester", "pytestqt.plugin") if QT_AVAILABLE else ()
collect_ignore_glob = [] if QT_AVAILABLE else ["gui/*", "e2e/*"]

APP_FOLDER = "DataLoaderPP"
_BLOCKED_FAMILIES = {socket.AF_INET, socket.AF_INET6}


class NetworkBlockedError(RuntimeError):
    """Raised when a test opens a network connection without the `live` marker."""


def default_data_dir(env: Mapping[str, str], platform: str) -> Path:
    """The platform user data folder the app would use when DLPP_DATA_DIR is unset."""
    home = Path(env.get("USERPROFILE") or env.get("HOME") or Path.home())
    if platform == "win32":
        local = env.get("LOCALAPPDATA")
        root = Path(local) if local else home / "AppData" / "Local"
    elif platform == "darwin":
        root = home / "Library" / "Application Support"
    else:
        xdg = env.get("XDG_DATA_HOME")
        root = Path(xdg) if xdg else home / ".local" / "share"
    return root / APP_FOLDER


# Worked out at import, before the session fixture below changes HOME.
REAL_DEFAULT_DATA_DIR = default_data_dir(os.environ, sys.platform)
_REAL_EXISTED_BEFORE = REAL_DEFAULT_DATA_DIR.exists()


def real_folder_created(folder: Path, *, existed_before: bool) -> bool:
    """True when the run created a folder that was absent when it started."""
    return not existed_before and folder.exists()


@pytest.fixture(scope="session", autouse=True)
def _isolated_folders(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    base = tmp_path_factory.mktemp("isolated")
    home = base / "home"
    values = {
        "DLPP_DATA_DIR": base / "data",
        "HOME": home,
        "USERPROFILE": home,
        "LOCALAPPDATA": home / "AppData" / "Local",
        "APPDATA": home / "AppData" / "Roaming",
        "XDG_DATA_HOME": home / ".local" / "share",
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_CACHE_HOME": home / ".cache",
    }
    for path in values.values():
        path.mkdir(parents=True, exist_ok=True)
    with pytest.MonkeyPatch.context() as patch:
        for name, path in values.items():
            patch.setenv(name, str(path))
        yield


@pytest.fixture(autouse=True)
def _no_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("live"):
        return
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create = socket.create_connection
    # The browser sign-in's redirect listener (INT-022) is tested over 127.0.0.1 only.
    loopback = request.node.get_closest_marker("loopback") is not None

    def _to_loopback(address: object) -> bool:
        return loopback and isinstance(address, tuple) and address[:1] == ("127.0.0.1",)

    def _refuse(sock: socket.socket, address: object) -> None:
        if sock.family in _BLOCKED_FAMILIES and not _to_loopback(address):
            msg = "network is blocked in tests; only tests marked live may connect"
            raise NetworkBlockedError(msg)

    def connect(self: socket.socket, address: object) -> None:
        _refuse(self, address)
        real_connect(self, address)  # type: ignore[arg-type]  # forwards whatever the caller gave

    def connect_ex(self: socket.socket, address: object) -> int:
        _refuse(self, address)
        return real_connect_ex(self, address)  # type: ignore[arg-type]  # forwards whatever the caller gave

    def create_connection(address: object, *args: object, **kwargs: object) -> socket.socket:
        if _to_loopback(address):
            return real_create(address, *args, **kwargs)  # type: ignore[arg-type]  # loopback only
        del args, kwargs
        msg = "network is blocked in tests; only tests marked live may connect"
        raise NetworkBlockedError(msg)

    monkeypatch.setattr(socket, "create_connection", create_connection)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Fail the run if it created the real default data folder."""
    del exitstatus
    if real_folder_created(REAL_DEFAULT_DATA_DIR, existed_before=_REAL_EXISTED_BEFORE):
        sys.stderr.write(f"\nThe test run created the real data folder {REAL_DEFAULT_DATA_DIR}\n")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
