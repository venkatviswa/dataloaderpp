"""INT-002: the bundle smoke check reads PE subsystems, finds both executables and checks dlpp."""

import struct
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit._spike import load_spike

NOT_BUILT = "DataLoader++ is not built yet: this is the 0.1.0 repository skeleton (INT-001)."


def _smoke() -> ModuleType:
    return load_spike("smoke_bundle")


def _pe_file(path: Path, subsystem: int, *, pe32_plus: bool = True) -> Path:
    e_lfanew = 0x80
    header = bytearray(0x200)
    header[0:2] = b"MZ"
    header[0x3C:0x40] = struct.pack("<I", e_lfanew)
    header[e_lfanew : e_lfanew + 4] = b"PE\0\0"
    optional = e_lfanew + 24
    header[optional : optional + 2] = struct.pack("<H", 0x20B if pe32_plus else 0x10B)
    header[optional + 68 : optional + 70] = struct.pack("<H", subsystem)
    path.write_bytes(bytes(header))
    return path


@pytest.mark.parametrize("pe32_plus", [True, False])
def test_pe_subsystem_reads_console_and_windowed(tmp_path: Path, pe32_plus: bool) -> None:
    smoke = _smoke()
    assert smoke.pe_subsystem(_pe_file(tmp_path / "c.exe", 3, pe32_plus=pe32_plus)) == 3
    assert smoke.pe_subsystem(_pe_file(tmp_path / "w.exe", 2, pe32_plus=pe32_plus)) == 2


def test_pe_subsystem_refuses_a_file_that_is_not_pe(tmp_path: Path) -> None:
    bad = tmp_path / "notpe.exe"
    bad.write_bytes(b"#!/bin/sh\n" + b"\0" * 200)
    with pytest.raises(ValueError, match="not a PE"):
        _smoke().pe_subsystem(bad)


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    return path


def test_finds_both_executables_in_the_windows_folder(tmp_path: Path) -> None:
    window = _touch(tmp_path / "DataLoaderPP" / "DataLoaderPP.exe")
    console = _touch(tmp_path / "DataLoaderPP" / "dlpp.exe")
    found = _smoke().find_executables(tmp_path, "Windows")
    assert found.window == window
    assert found.console == console
    assert found.folder == tmp_path / "DataLoaderPP"


def test_finds_both_executables_inside_the_macos_app(tmp_path: Path) -> None:
    macos = tmp_path / "DataLoaderPP.app" / "Contents" / "MacOS"
    window = _touch(macos / "DataLoaderPP")
    console = _touch(macos / "dlpp")
    found = _smoke().find_executables(tmp_path, "Darwin")
    assert (found.window, found.console) == (window, console)
    assert found.folder == tmp_path / "DataLoaderPP.app"


def test_missing_console_executable_is_named(tmp_path: Path) -> None:
    _touch(tmp_path / "DataLoaderPP" / "DataLoaderPP.exe")
    with pytest.raises(FileNotFoundError, match=r"dlpp\.exe"):
        _smoke().find_executables(tmp_path, "Windows")


def test_console_output_must_carry_the_not_built_line() -> None:
    smoke = _smoke()
    smoke.check_console_output(NOT_BUILT + "\n")
    with pytest.raises(smoke.SmokeError, match="not-built line"):
        smoke.check_console_output("")


def test_folder_size_counts_every_file(tmp_path: Path) -> None:
    (tmp_path / "a").write_bytes(b"12345")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b").write_bytes(b"123")
    assert _smoke().folder_size(tmp_path) == 8


def test_run_smoke_reports_both_runs_with_a_fake_runner(tmp_path: Path) -> None:
    smoke = _smoke()
    macos = tmp_path / "DataLoaderPP.app" / "Contents" / "MacOS"
    _touch(macos / "DataLoaderPP")
    _touch(macos / "dlpp")
    calls: list[list[str]] = []

    def runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        env = kwargs["env"]
        assert isinstance(env, dict)
        if "--smoke" in cmd:
            assert env["QT_QPA_PLATFORM"] == "offscreen"
            Path(cmd[cmd.index("--marker") + 1]).write_text("hello-window ok Qt 6.12.1\n", "utf-8")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0, NOT_BUILT + "\n", "")

    report = smoke.run_smoke(tmp_path, "Darwin", runner=runner, work=tmp_path)
    assert report["ok"] is True
    assert report["console"]["stdout"].startswith("DataLoader++ is not built yet")
    assert report["window"]["marker"] == "hello-window ok Qt 6.12.1"
    assert report["folder_bytes"] == 2
    assert report["pe_subsystem"] is None
    assert len(calls) == 2


def test_run_smoke_fails_when_window_writes_no_marker(tmp_path: Path) -> None:
    smoke = _smoke()
    _touch(tmp_path / "DataLoaderPP" / "DataLoaderPP")
    _touch(tmp_path / "DataLoaderPP" / "dlpp")

    def runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        out = "" if "--smoke" in cmd else NOT_BUILT
        return subprocess.CompletedProcess(cmd, 0, out, "")

    report = smoke.run_smoke(tmp_path, "Linux", runner=runner, work=tmp_path)
    assert report["ok"] is False
    assert any("marker" in e for e in report["errors"])
