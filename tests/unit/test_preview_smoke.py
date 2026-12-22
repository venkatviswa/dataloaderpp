"""INT-046, INT-049: the smoke run on a built preview folder (GUI-07, CLI-16).

The real runs happen on GitHub's Windows and macOS runners; here a fake runner stands in
for the executables, so each check is shown to pass and to fail.
"""

import json
import plistlib
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.unit._packaging import load_packaging

smoke = load_packaging("smoke_bundle")


def _windows_folder(dist: Path) -> Path:
    folder = dist / "DataLoaderPP"
    folder.mkdir(parents=True)
    for name in ("DataLoaderPP.exe", "dlpp.exe"):
        (folder / name).write_bytes(b"x")
    return folder


def _mac_app(dist: Path, name: str = "DataLoader++") -> Path:
    app = dist / "DataLoaderPP.app"
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True)
    for exe in ("DataLoaderPP", "dlpp"):
        (macos / exe).write_bytes(b"x")
    plist = {"CFBundleName": name, "CFBundleDisplayName": name}
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(plist))
    return app


class _FakeRunner:
    """Answers each command the smoke run sends, as the built programs would."""

    def __init__(self, version: str = "0.4.0", rows_out: int = 37, window_code: int = 0) -> None:
        self.version = version
        self.rows_out = rows_out
        self.window_code = window_code
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        self.envs.append(dict(kwargs["env"]))
        program = Path(args[0]).stem
        rest = args[1:]
        if program == "DataLoaderPP":
            return subprocess.CompletedProcess(args, self.window_code, "", "")
        if rest == ["--version"]:
            return subprocess.CompletedProcess(args, 0, f"dlpp {self.version}\n", "")
        if not rest:
            return subprocess.CompletedProcess(args, 0, f"{smoke.WELCOME_TITLE}\n", "")
        result: dict[str, Any]
        if "workspace" in rest:
            result = {"workspace": {"id": "ws_1"}}
        elif "import" in rest:
            result = {"table_id": "art_in", "rows": 42}
        else:
            result = {"table_id": "art_out", "rows_in": 42, "rows_out": self.rows_out}
        body = json.dumps({"ok": True, "exit_code": 0, "result": result})
        return subprocess.CompletedProcess(args, 0, body, "")


def _pe(path: Path, subsystem: int) -> None:
    import struct

    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x80 + 24 + 68, subsystem)
    path.write_bytes(bytes(data))


def test_finds_both_programs_in_each_layout(tmp_path: Path) -> None:
    _windows_folder(tmp_path / "w")
    found = smoke.find_executables(tmp_path / "w", "Windows")
    assert (found.window.name, found.console.name) == ("DataLoaderPP.exe", "dlpp.exe")
    _mac_app(tmp_path / "m")
    found = smoke.find_executables(tmp_path / "m", "Darwin")
    assert found.console == tmp_path / "m" / "DataLoaderPP.app" / "Contents" / "MacOS" / "dlpp"


def test_a_missing_program_is_named(tmp_path: Path) -> None:
    folder = _windows_folder(tmp_path)
    (folder / "dlpp.exe").unlink()
    with pytest.raises(FileNotFoundError, match=r"dlpp\.exe"):
        smoke.find_executables(tmp_path, "Windows")


def test_a_passing_run_checks_version_welcome_recipe_and_window(tmp_path: Path) -> None:
    _mac_app(tmp_path / "dist")
    runner = _FakeRunner()
    report = smoke.run_smoke(
        tmp_path / "dist", "Darwin", expected_version="0.4.0", runner=runner, work=tmp_path / "w"
    )
    assert report["ok"] is True, report["errors"]
    assert report["recipe"] == {"rows_in": 42, "rows_out": 37}
    assert report["info_plist"] == {
        "CFBundleName": "DataLoader++",
        "CFBundleDisplayName": "DataLoader++",
    }
    window_call = runner.calls[-1]
    assert window_call[1:] == ["--smoke"]
    # Every run uses a throwaway data folder, never the person's own.
    assert {env["DLPP_DATA_DIR"] for env in runner.envs} == {str(tmp_path / "w" / "data")}
    assert all(env["QT_QPA_PLATFORM"] == "offscreen" for env in runner.envs)


def test_the_recipe_runs_on_the_bundled_sample(tmp_path: Path) -> None:
    _mac_app(tmp_path / "dist")
    runner = _FakeRunner()
    smoke.run_smoke(
        tmp_path / "dist", "Darwin", expected_version="0.4.0", runner=runner, work=tmp_path / "w"
    )
    joined = [" ".join(call[1:]) for call in runner.calls]
    assert any(
        c.startswith("--json import ") and c.endswith("--workspace Smoke --unassigned")
        for c in joined
    )
    assert any("recipe run" in c and "art_in" in c for c in joined)


@pytest.mark.parametrize(
    ("runner", "error"),
    [
        (_FakeRunner(version="0.1.0.dev0"), "version"),
        (_FakeRunner(rows_out=42), "rows_out"),
        (_FakeRunner(window_code=1), "window exited 1"),
    ],
)
def test_each_failed_check_is_reported(tmp_path: Path, runner: _FakeRunner, error: str) -> None:
    _mac_app(tmp_path / "dist")
    report = smoke.run_smoke(
        tmp_path / "dist", "Darwin", expected_version="0.4.0", runner=runner, work=tmp_path / "w"
    )
    assert report["ok"] is False
    assert any(error in e for e in report["errors"]), report["errors"]


def test_a_mac_app_named_python_fails(tmp_path: Path) -> None:
    _mac_app(tmp_path / "dist", name="Python")
    report = smoke.run_smoke(
        tmp_path / "dist",
        "Darwin",
        expected_version="0.4.0",
        runner=_FakeRunner(),
        work=tmp_path / "w",
    )
    assert any("Info.plist" in e for e in report["errors"])


def test_windows_programs_must_be_windowed_and_console(tmp_path: Path) -> None:
    folder = _windows_folder(tmp_path / "dist")
    _pe(folder / "DataLoaderPP.exe", 2)
    _pe(folder / "dlpp.exe", 2)
    report = smoke.run_smoke(
        tmp_path / "dist",
        "Windows",
        expected_version="0.4.0",
        runner=_FakeRunner(),
        work=tmp_path / "w",
    )
    assert report["pe_subsystem"] == {"window": 2, "console": 2}
    assert any("PE subsystems" in e for e in report["errors"])


def test_expected_version_comes_from_pyproject() -> None:
    assert (
        smoke.project_version()
        == __import__("tomllib").loads(
            (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]["version"]
    )


def test_main_writes_the_report_and_exits_1_on_a_missing_folder(tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    code = smoke.main(["--dist", str(tmp_path / "none"), "--out", str(out)])
    assert code == 1
    assert json.loads(out.read_text(encoding="utf-8"))["ok"] is False


class _HangingWindow(_FakeRunner):
    """A windowed app that never closes: the smoke run times it out."""

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if Path(args[0]).stem == "DataLoaderPP":
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        return super().__call__(args, **kwargs)


class _NoTable(_FakeRunner):
    """An import that reports its rows but no table."""

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "import" in args[1:]:
            body = json.dumps({"ok": True, "exit_code": 0, "result": {"rows": 42}})
            return subprocess.CompletedProcess(args, 0, body, "")
        return super().__call__(args, **kwargs)


class _RecipeRefused(_FakeRunner):
    """`dlpp recipe run` exits 3 and reads the wrong number of rows."""

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "recipe" in args[1:]:
            result = {"rows_in": 41, "rows_out": 37}
            body = json.dumps({"ok": False, "exit_code": 3, "result": result})
            return subprocess.CompletedProcess(args, 3, body, "")
        return super().__call__(args, **kwargs)


def test_a_program_that_hangs_is_reported_not_raised(tmp_path: Path) -> None:
    _mac_app(tmp_path / "dist")
    report = smoke.run_smoke(
        tmp_path / "dist",
        "Darwin",
        expected_version="0.4.0",
        runner=_HangingWindow(),
        work=tmp_path / "w",
    )
    assert report["ok"] is False
    assert any("window timed out" in e for e in report["errors"]), report["errors"]


def test_an_import_with_no_table_is_reported_not_raised(tmp_path: Path) -> None:
    _mac_app(tmp_path / "dist")
    report = smoke.run_smoke(
        tmp_path / "dist",
        "Darwin",
        expected_version="0.4.0",
        runner=_NoTable(),
        work=tmp_path / "w",
    )
    assert report["ok"] is False
    assert any("import: no table" in e for e in report["errors"]), report["errors"]


def test_errors_name_the_command_and_both_row_counts(tmp_path: Path) -> None:
    _mac_app(tmp_path / "dist")
    report = smoke.run_smoke(
        tmp_path / "dist",
        "Darwin",
        expected_version="0.4.0",
        runner=_RecipeRefused(),
        work=tmp_path / "w",
    )
    assert "dlpp recipe run exited 3" in report["errors"]
    assert any("rows_in 41" in e and "rows_out 37" in e for e in report["errors"]), report["errors"]
