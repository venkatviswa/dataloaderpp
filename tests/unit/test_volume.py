"""INT-007: the ENC-01 volume probe (warn only in 0.1.0)."""

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.volume import OsVolumeProbe


def _runner(stdout: str = "", returncode: int = 0, *, error: Exception | None = None):  # type: ignore[no-untyped-def]
    calls: list[list[str]] = []

    def run(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        if error is not None:
            raise error
        return subprocess.CompletedProcess(list(args), returncode, stdout, "")

    return run, calls


def test_macos_filevault_on() -> None:
    run, calls = _runner("true\n", 0)
    probe = OsVolumeProbe(platform="darwin", run=run)
    assert probe.check(Path("/Users/me/Library")) is VolumeStatus.ENCRYPTED
    assert calls == [["/usr/bin/fdesetup", "isactive"]]


def test_macos_filevault_off() -> None:
    run, _ = _runner("false\n", 1)
    assert OsVolumeProbe(platform="darwin", run=run).check(Path("/x")) is (
        VolumeStatus.NOT_ENCRYPTED
    )


@pytest.mark.parametrize(
    ("stdout", "status"),
    [
        ("1\r\n", VolumeStatus.ENCRYPTED),
        ("2\r\n", VolumeStatus.NOT_ENCRYPTED),
        ("0\r\n", VolumeStatus.NOT_ENCRYPTED),
        ("5\r\n", VolumeStatus.UNKNOWN),
        ("\r\n", VolumeStatus.UNKNOWN),
    ],
)
def test_windows_bitlocker_property(stdout: str, status: VolumeStatus) -> None:
    run, calls = _runner(stdout)
    probe = OsVolumeProbe(platform="win32", run=run, system_root="C:\\Windows")
    assert probe.check(Path("D:\\Data\\DataLoaderPP")) is status
    assert calls[0][0].endswith("powershell.exe")
    assert "'D:'" in calls[0][-1]


def test_windows_odd_drive_is_unknown_without_running() -> None:
    run, calls = _runner("1")
    probe = OsVolumeProbe(platform="win32", run=run, system_root="C:\\Windows")
    assert probe.check(Path("\\\\server\\share\\x")) is VolumeStatus.UNKNOWN
    assert calls == []


@pytest.mark.parametrize(
    "error", [OSError("missing"), subprocess.TimeoutExpired("x", 5), ValueError("bad")]
)
def test_errors_give_unknown(error: Exception) -> None:
    run, _ = _runner(error=error)
    assert OsVolumeProbe(platform="darwin", run=run).check(Path("/x")) is VolumeStatus.UNKNOWN


def test_other_platforms_are_unknown_without_running() -> None:
    run, calls = _runner("true")
    assert OsVolumeProbe(platform="linux", run=run).check(Path("/x")) is VolumeStatus.UNKNOWN
    assert calls == []


def test_real_probe_answers(tmp_path: Path) -> None:
    assert OsVolumeProbe().check(tmp_path) in set(VolumeStatus)
    if not sys.platform.startswith(("darwin", "win32")):
        assert OsVolumeProbe().check(tmp_path) is VolumeStatus.UNKNOWN
