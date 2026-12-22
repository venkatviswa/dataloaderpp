"""INT-046: the preview build's PyInstaller spec (REL-05, CLI-16, INT-089).

One folder holds the real windowed app and the console dlpp, with the package's own files
(fonts, icons, help, schemas), its version metadata, and the third-party notices.
"""

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from tests.unit._packaging import PACKAGING


class _Recorder:
    def __init__(self) -> None:
        self.analyses: list[dict[str, Any]] = []
        self.exes: list[dict[str, Any]] = []
        self.collects: list[dict[str, Any]] = []
        self.bundles: list[dict[str, Any]] = []
        self.hooks: list[tuple[str, str]] = []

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
            "SPECPATH": str(PACKAGING),
            "__name__": "__main__",
        }


class _Part:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


def _fake_pyinstaller(monkeypatch: pytest.MonkeyPatch, recorder: _Recorder) -> None:
    """The spec imports PyInstaller's hooks and version resource, which tests don't install."""
    versioninfo = types.ModuleType("PyInstaller.utils.win32.versioninfo")
    for name in (
        "VSVersionInfo",
        "FixedFileInfo",
        "StringFileInfo",
        "StringTable",
        "StringStruct",
        "VarFileInfo",
        "VarStruct",
    ):
        setattr(versioninfo, name, type(name, (_Part,), {}))
    hooks = types.ModuleType("PyInstaller.utils.hooks")

    def collect_data_files(package: str, **_: Any) -> list[tuple[str, str]]:
        recorder.hooks.append(("data", package))
        return [(f"{package}-data", package)]

    def collect_submodules(package: str, **kwargs: Any) -> list[str]:
        recorder.hooks.append(("submodules", package))
        names = [package, f"{package}.cli.main", f"{package}.ui.app", f"{package}.ui.shell"]
        keep = kwargs.get("filter")
        return [n for n in names if keep is None or keep(n)]

    def copy_metadata(package: str, **_: Any) -> list[tuple[str, str]]:
        recorder.hooks.append(("metadata", package))
        return [(f"{package}.dist-info", f"{package}.dist-info")]

    hooks.collect_data_files = collect_data_files  # type: ignore[attr-defined]
    hooks.collect_submodules = collect_submodules  # type: ignore[attr-defined]
    hooks.copy_metadata = copy_metadata  # type: ignore[attr-defined]
    for parent in ("PyInstaller", "PyInstaller.utils", "PyInstaller.utils.win32"):
        monkeypatch.setitem(sys.modules, parent, types.ModuleType(parent))
    monkeypatch.setattr(
        sys.modules["PyInstaller.utils.win32"], "versioninfo", versioninfo, raising=False
    )
    monkeypatch.setattr(sys.modules["PyInstaller.utils"], "hooks", hooks, raising=False)
    monkeypatch.setitem(sys.modules, versioninfo.__name__, versioninfo)
    monkeypatch.setitem(sys.modules, hooks.__name__, hooks)


def _run_spec(platform: str, monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    spec = PACKAGING / "dataloaderpp.spec"
    if not spec.is_file():
        pytest.fail("packaging/dataloaderpp.spec is missing")
    monkeypatch.setattr(sys, "platform", platform)
    recorder = _Recorder()
    _fake_pyinstaller(monkeypatch, recorder)
    exec(compile(spec.read_text(encoding="utf-8"), str(spec), "exec"), recorder.globals())  # noqa: S102
    return recorder


def _analysis(rec: _Recorder, script: str) -> dict[str, Any]:
    return next(a for a in rec.analyses if Path(a["scripts"][0]).name == script)


def _version_strings(version: Any) -> dict[str, str]:
    table = version.kwargs["kids"][0].args[0][0]
    return {s.args[0]: s.args[1] for s in table.args[1]}


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_the_real_app_and_the_real_cli_are_built(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = _run_spec(platform, monkeypatch)
    by_name = {e["name"]: e for e in rec.exes}
    assert set(by_name) == {"DataLoaderPP", "dlpp"}
    assert by_name["DataLoaderPP"]["console"] is False
    assert by_name["dlpp"]["console"] is True
    scripts = sorted(Path(s).name for a in rec.analyses for s in a["scripts"])
    assert scripts == ["app_entry.py", "dlpp_entry.py"]


def test_the_entry_scripts_start_the_app_and_the_cli() -> None:
    app = (PACKAGING / "app_entry.py").read_text(encoding="utf-8")
    cli = (PACKAGING / "dlpp_entry.py").read_text(encoding="utf-8")
    assert "from dataloaderpp.ui.app import main" in app
    assert "from dataloaderpp.cli.main import run" in cli
    assert "spike" not in (app + cli).lower()


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_package_files_and_version_metadata_ship(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = _run_spec(platform, monkeypatch)
    assert ("data", "dataloaderpp") in rec.hooks
    assert ("metadata", "dataloaderpp") in rec.hooks
    window = _analysis(rec, "app_entry.py")
    assert ("dataloaderpp-data", "dataloaderpp") in window["datas"]
    assert ("dataloaderpp.dist-info", "dataloaderpp.dist-info") in window["datas"]


def test_the_console_leaves_qt_and_the_ui_package_out(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _run_spec("win32", monkeypatch)
    console = _analysis(rec, "dlpp_entry.py")
    assert {"PySide6", "shiboken6", "dataloaderpp.ui"} <= set(console["excludes"])
    assert not [m for m in console["hiddenimports"] if m.startswith("dataloaderpp.ui")]
    window = _analysis(rec, "app_entry.py")
    assert "dataloaderpp.ui.app" in window["hiddenimports"]


def test_the_notices_ship_in_the_folder_when_generated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    notices = tmp_path / "THIRD_PARTY_NOTICES.txt"
    notices.write_text("notices\n", encoding="utf-8")
    monkeypatch.setenv("DLPP_NOTICES", str(notices))
    rec = _run_spec("win32", monkeypatch)
    assert (str(notices), ".") in _analysis(rec, "app_entry.py")["datas"]


def test_a_missing_notices_file_stops_the_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DLPP_NOTICES", str(tmp_path / "absent.txt"))
    with pytest.raises(SystemExit, match="notices"):
        _run_spec("win32", monkeypatch)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_one_folder_named_dataloaderpp(platform: str, monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _run_spec(platform, monkeypatch)
    assert [c["name"] for c in rec.collects] == ["DataLoaderPP"]
    names = {getattr(a, "name", None) for a in rec.collects[0]["args"]}
    assert {"DataLoaderPP", "dlpp"} <= names


def test_windows_programs_are_named_dataloader_plus_plus(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _run_spec("win32", monkeypatch)
    by_name = {e["name"]: e for e in rec.exes}
    window = _version_strings(by_name["DataLoaderPP"]["version"])
    console = _version_strings(by_name["dlpp"]["version"])
    assert window["ProductName"] == console["ProductName"] == "DataLoader++"
    assert console["OriginalFilename"] == "dlpp.exe"
    assert all(e["icon"].endswith("DLPP.ico") for e in rec.exes)
    assert rec.bundles == []


def test_macos_app_is_named_and_needs_macos_14(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _run_spec("darwin", monkeypatch)
    [bundle] = rec.bundles
    assert bundle["name"] == "DataLoaderPP.app"
    assert bundle["bundle_identifier"] == "com.venkatviswa.dataloaderpp"
    assert bundle["icon"].endswith("DLPP.icns")
    plist = bundle["info_plist"]
    assert plist["CFBundleName"] == plist["CFBundleDisplayName"] == "DataLoader++"
    assert plist["LSMinimumSystemVersion"] == "14.0"
    assert plist["NSHighResolutionCapable"] is True


def test_a_short_version_still_gives_four_windows_version_numbers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = types.ModuleType("tomllib")
    fake.load = lambda _handle: {"project": {"version": "1.0"}}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tomllib", fake)
    rec = _run_spec("win32", monkeypatch)
    for exe in rec.exes:
        ffi = exe["version"].kwargs["ffi"]
        assert ffi.kwargs["filevers"] == (1, 0, 0, 0)
        assert ffi.kwargs["prodvers"] == (1, 0, 0, 0)
