"""INT-046, INT-049: smoke-run a built preview folder (SPEC GUI-07, CLI-16).

On the build runner, with a throwaway data folder and Qt's offscreen platform:

1. `dlpp --version` prints the version in pyproject.toml.
2. `dlpp` alone prints the welcome, from the console program.
3. One offline journey from the console program: create a workspace, import the synthetic
   examples/accounts.csv and run examples/tidy-accounts.recipe.json; the row counts must be
   42 in and 37 out.
4. The windowed app opens its window with real services, draws it and closes (`--smoke`).
5. Windows: the app is windowed and dlpp is a console program (PE subsystem 2 and 3).
   macOS: Info.plist names the app DataLoader++.

Prints one JSON report and exits 1 on any failed check. A real display and a person are
still needed for the rest of RELEASE.md's packaged smoke test (INT-049).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import plistlib
import struct
import subprocess
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dataloaderpp.cli.main import WELCOME_TITLE

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SAMPLE = EXAMPLES / "accounts.csv"
RECIPE = EXAMPLES / "tidy-accounts.recipe.json"
SAMPLE_ROWS_IN = 42
SAMPLE_ROWS_OUT = 37
APP = "DataLoaderPP"
NAME = "DataLoader++"
WORKSPACE = "Smoke"
PE_CONSOLE = 3
PE_WINDOWED = 2
TIMEOUT_SECONDS = 180
#: The return code recorded for a program the smoke run had to stop.
TIMED_OUT = -1

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class Executables:
    folder: Path
    window: Path
    console: Path


def project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def pe_subsystem(path: Path) -> int:
    """Return the Subsystem field of a Windows PE executable."""
    data = path.read_bytes()[:4096]
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError(f"{path.name} is not a PE executable")
    (e_lfanew,) = struct.unpack_from("<I", data, 0x3C)
    if data[e_lfanew : e_lfanew + 4] != b"PE\0\0":
        raise ValueError(f"{path.name} is not a PE executable")
    (subsystem,) = struct.unpack_from("<H", data, e_lfanew + 24 + 68)
    return int(subsystem)


def find_executables(dist: Path, system: str) -> Executables:
    """Find the windowed app and the console dlpp in a PyInstaller dist folder."""
    if system == "Darwin":
        folder = dist / f"{APP}.app"
        macos = folder / "Contents" / "MacOS"
        window, console = macos / APP, macos / "dlpp"
    else:
        folder = dist / APP
        suffix = ".exe" if system == "Windows" else ""
        window, console = folder / f"{APP}{suffix}", folder / f"dlpp{suffix}"
    missing = [p.name for p in (window, console) if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"missing from {folder}: {', '.join(missing)}")
    return Executables(folder=folder, window=window, console=console)


def _command_name(args: Sequence[str]) -> str:
    """`dlpp` and its command words, without --json or the file and table arguments."""
    words = [a for a in args if a != "--json"]
    head = []
    for word in words[:2]:
        if not word.isalpha():
            break
        head.append(word)
    return " ".join(["dlpp", *(head or words[:1])])


def _result(run: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        body = json.loads(run.stdout or "")
    except json.JSONDecodeError:
        return {}
    result = body.get("result") if isinstance(body, dict) else None
    return result if isinstance(result, dict) else {}


def _recipe_check(
    console: Callable[..., subprocess.CompletedProcess[str]], errors: list[str]
) -> dict[str, Any]:
    """Create a workspace, import the sample and run the recipe; return its row counts."""
    scope = ["--workspace", WORKSPACE, "--unassigned"]
    console("--json", "workspace", "create", WORKSPACE, "--unassigned")
    imported = _result(console("--json", "import", str(SAMPLE), *scope))
    if imported.get("rows") != SAMPLE_ROWS_IN:
        errors.append(f"import: rows {imported.get('rows')!r}, expected {SAMPLE_ROWS_IN}")
        return {}
    table = imported.get("table_id")
    if not table:
        errors.append("import: no table in the result")
        return {}
    ran = _result(console("--json", "recipe", "run", str(RECIPE), str(table), *scope))
    recipe = {"rows_in": ran.get("rows_in"), "rows_out": ran.get("rows_out")}
    if recipe != {"rows_in": SAMPLE_ROWS_IN, "rows_out": SAMPLE_ROWS_OUT}:
        errors.append(
            f"recipe: rows_in {recipe['rows_in']!r}, rows_out {recipe['rows_out']!r}, "
            f"expected {SAMPLE_ROWS_IN} and {SAMPLE_ROWS_OUT}"
        )
    return recipe


def _pe_check(found: Executables, errors: list[str]) -> dict[str, int]:
    subsystems = {"window": pe_subsystem(found.window), "console": pe_subsystem(found.console)}
    if subsystems != {"window": PE_WINDOWED, "console": PE_CONSOLE}:
        errors.append(f"unexpected PE subsystems {subsystems}")
    return subsystems


def _plist_check(found: Executables, errors: list[str]) -> dict[str, Any]:
    info = plistlib.loads((found.folder / "Contents" / "Info.plist").read_bytes())
    names = {key: info.get(key) for key in ("CFBundleName", "CFBundleDisplayName")}
    if set(names.values()) != {NAME}:
        errors.append(f"Info.plist names the app {names}")
    return names


def run_smoke(
    dist: Path,
    system: str,
    *,
    expected_version: str,
    runner: Runner = subprocess.run,
    work: Path | None = None,
) -> dict[str, Any]:
    """Run the checks and return the report; never raises for a failed check."""
    errors: list[str] = []
    found = find_executables(dist, system)
    work_dir = work if work is not None else Path(tempfile.mkdtemp(prefix="dlpp-smoke-"))
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["DLPP_DATA_DIR"] = str(work_dir / "data")

    def run(program: Path, *args: str, name: str) -> subprocess.CompletedProcess[str]:
        try:
            return runner(
                [str(program), *args],
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired:
            errors.append(f"{name} timed out after {TIMEOUT_SECONDS} s")
            return subprocess.CompletedProcess([str(program), *args], TIMED_OUT, "", "")

    def console(*args: str) -> subprocess.CompletedProcess[str]:
        name = _command_name(args)
        done = run(found.console, *args, name=name)
        if done.returncode not in (0, TIMED_OUT):
            errors.append(f"{name} exited {done.returncode}")
        return done

    shown = (console("--version").stdout or "").strip()
    if shown != f"dlpp {expected_version}":
        errors.append(f"version: dlpp printed {shown!r}, expected {expected_version!r}")
    if WELCOME_TITLE not in (console().stdout or ""):
        errors.append("dlpp output lacks the welcome")
    recipe = _recipe_check(console, errors)
    window = run(found.window, "--smoke", name="window")
    if window.returncode not in (0, TIMED_OUT):
        errors.append(f"window exited {window.returncode}")
    subsystems = _pe_check(found, errors) if system == "Windows" else None
    plist_names = _plist_check(found, errors) if system == "Darwin" else None
    return {
        "ok": not errors,
        "errors": errors,
        "system": system,
        "version": shown,
        "recipe": recipe,
        "window": {"returncode": window.returncode, "stderr": (window.stderr or "")[-2000:]},
        "pe_subsystem": subsystems,
        "info_plist": plist_names,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        report = run_smoke(args.dist, platform.system(), expected_version=project_version())
    except (FileNotFoundError, ValueError) as exc:
        report = {"ok": False, "errors": [str(exc)]}
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
