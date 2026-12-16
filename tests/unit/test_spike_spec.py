"""INT-002: the PyInstaller spec builds two executables into one folder (CLI-16)."""

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from tests.unit._spike import SPIKE_DIR


class _Recorder:
    def __init__(self) -> None:
        self.analyses: list[dict[str, Any]] = []
        self.exes: list[dict[str, Any]] = []
        self.collects: list[dict[str, Any]] = []
        self.bundles: list[dict[str, Any]] = []

    def globals(self) -> dict[str, Any]:
        recorder = self

        class Analysis:
            def __init__(self, scripts: list[str], **kwargs: Any) -> None:
                self.scripts = [("script", s) for s in scripts]
                self.pure = ["pure"]
                self.binaries = ["bin"]
                self.datas = ["data"]
                recorder.analyses.append({"scripts": scripts, **kwargs})

        class PYZ:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

        class EXE:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self.name = kwargs.get("name")
                recorder.exes.append({"obj": self, **kwargs})

        class COLLECT:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                recorder.collects.append({"args": args, **kwargs})

        class BUNDLE:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                recorder.bundles.append({"args": args, **kwargs})

        return {
            "Analysis": Analysis,
            "PYZ": PYZ,
            "EXE": EXE,
            "COLLECT": COLLECT,
            "BUNDLE": BUNDLE,
            "SPECPATH": str(SPIKE_DIR),
            "__name__": "__main__",
        }


class _Part:
    """Stands in for one PyInstaller version-resource class and keeps what it was given."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


def _fake_versioninfo(monkeypatch: pytest.MonkeyPatch) -> None:
    """The spec builds the Windows version resource from PyInstaller, which tests don't install."""
    module = types.ModuleType("PyInstaller.utils.win32.versioninfo")
    for name in (
        "VSVersionInfo",
        "FixedFileInfo",
        "StringFileInfo",
        "StringTable",
        "StringStruct",
        "VarFileInfo",
        "VarStruct",
    ):
        setattr(module, name, type(name, (_Part,), {}))
    parents = ("PyInstaller", "PyInstaller.utils", "PyInstaller.utils.win32")
    for parent in parents:
        monkeypatch.setitem(sys.modules, parent, types.ModuleType(parent))
    monkeypatch.setattr(
        sys.modules["PyInstaller.utils.win32"], "versioninfo", module, raising=False
    )
    monkeypatch.setitem(sys.modules, module.__name__, module)


def _version_strings(version: Any) -> dict[str, str]:
    string_file = version.kwargs["kids"][0]
    table = string_file.args[0][0]
    return {s.args[0]: s.args[1] for s in table.args[1]}


def _run_spec(platform: str, monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    spec = SPIKE_DIR / "dataloaderpp.spec"
    if not spec.is_file():
        pytest.fail("spikes/int002/dataloaderpp.spec is missing")
    monkeypatch.setattr(sys, "platform", platform)
    _fake_versioninfo(monkeypatch)
    recorder = _Recorder()
    exec(compile(spec.read_text(encoding="utf-8"), str(spec), "exec"), recorder.globals())  # noqa: S102
    return recorder


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_two_executables_windowed_app_and_console_dlpp(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = _run_spec(platform, monkeypatch)
    by_name = {e["name"]: e for e in rec.exes}
    assert set(by_name) == {"DataLoaderPP", "dlpp"}
    assert by_name["DataLoaderPP"]["console"] is False
    assert by_name["dlpp"]["console"] is True
    assert all(e["exclude_binaries"] is True for e in rec.exes)
    scripts = sorted(Path(s).name for a in rec.analyses for s in a["scripts"])
    assert scripts == ["dlpp_console.py", "hello_window.py"]


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_both_executables_are_collected_into_one_folder(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = _run_spec(platform, monkeypatch)
    assert len(rec.collects) == 1
    collect = rec.collects[0]
    assert collect["name"] == "DataLoaderPP"
    names = {getattr(a, "name", None) for a in collect["args"]}
    assert {"DataLoaderPP", "dlpp"} <= names


def test_macos_wraps_the_folder_in_one_app(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _run_spec("darwin", monkeypatch)
    assert [b["name"] for b in rec.bundles] == ["DataLoaderPP.app"]


def test_windows_builds_no_app_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run_spec("win32", monkeypatch).bundles == []


def test_console_analysis_leaves_pyside6_out(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _run_spec("win32", monkeypatch)
    console = next(a for a in rec.analyses if a["scripts"][0].endswith("dlpp_console.py"))
    assert "PySide6" in console.get("excludes", [])


def test_windows_programs_carry_a_version_resource_named_dataloaderpp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rec = _run_spec("win32", monkeypatch)
    by_name = {e["name"]: e for e in rec.exes}
    window = _version_strings(by_name["DataLoaderPP"]["version"])
    console = _version_strings(by_name["dlpp"]["version"])
    assert window["ProductName"] == console["ProductName"] == "DataLoader++"
    assert window["FileDescription"] == "DataLoader++"
    assert window["OriginalFilename"] == "DataLoaderPP.exe"
    assert console["OriginalFilename"] == "dlpp.exe"
    assert all(e["icon"].endswith("DLPP.ico") for e in rec.exes)


def test_macos_bundle_is_named_dataloaderpp_with_its_identifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rec = _run_spec("darwin", monkeypatch)
    bundle = rec.bundles[0]
    assert bundle["bundle_identifier"] == "com.venkatviswa.dataloaderpp"
    assert bundle["icon"].endswith("DLPP.icns")
    assert bundle["info_plist"]["CFBundleName"] == "DataLoader++"
    assert bundle["info_plist"]["CFBundleDisplayName"] == "DataLoader++"
    assert all(e.get("version") is None for e in rec.exes)
