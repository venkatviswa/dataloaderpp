"""INT-002 spike: start both executables of a built PyInstaller folder and report.

Runs the console dlpp and checks its output, starts the window offscreen with --smoke and
checks its marker, reads each Windows executable's PE subsystem (3 console, 2 windowed),
and prints one JSON report with the folder size. Exit 1 on any failure.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import struct
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dataloaderpp.cli.main import WELCOME_TITLE

APP = "DataLoaderPP"
PE_CONSOLE = 3
PE_WINDOWED = 2
TIMEOUT_SECONDS = 120

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


class SmokeError(Exception):
    """A smoke check failed."""


@dataclass(frozen=True)
class Executables:
    folder: Path
    window: Path
    console: Path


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


def check_console_output(stdout: str) -> None:
    if WELCOME_TITLE not in stdout:
        raise SmokeError("dlpp output lacks the welcome")


def folder_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink())


def run_smoke(
    dist: Path,
    system: str,
    *,
    runner: Runner = subprocess.run,
    work: Path | None = None,
) -> dict[str, Any]:
    """Run both executables and return the report; never raises for a failed check."""
    errors: list[str] = []
    found = find_executables(dist, system)
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    work_dir = work if work is not None else Path(tempfile.mkdtemp(prefix="int002-"))

    console = runner(
        [str(found.console)],
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
        env=env,
        check=False,
    )
    try:
        check_console_output(console.stdout or "")
    except SmokeError as exc:
        errors.append(str(exc))
    if console.returncode != 0:
        errors.append(f"dlpp exited {console.returncode}")

    marker = work_dir / "hello-window.marker"
    window = runner(
        [str(found.window), "--smoke", "--marker", str(marker)],
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
        env=env,
        check=False,
    )
    marker_text = marker.read_text(encoding="utf-8").strip() if marker.is_file() else None
    if marker_text is None:
        errors.append("window wrote no marker")
    if window.returncode != 0:
        errors.append(f"window exited {window.returncode}")

    subsystems: dict[str, int] | None = None
    if system == "Windows":
        subsystems = {"window": pe_subsystem(found.window), "console": pe_subsystem(found.console)}
        if subsystems != {"window": PE_WINDOWED, "console": PE_CONSOLE}:
            errors.append(f"unexpected PE subsystems {subsystems}")

    return {
        "ok": not errors,
        "errors": errors,
        "system": system,
        "folder": str(found.folder),
        "folder_bytes": folder_size(found.folder),
        "console": {
            "path": str(found.console),
            "returncode": console.returncode,
            "stdout": (console.stdout or "").strip(),
            "stderr": (console.stderr or "").strip()[-2000:],
        },
        "window": {
            "path": str(found.window),
            "returncode": window.returncode,
            "marker": marker_text,
            "stderr": (window.stderr or "").strip()[-2000:],
        },
        "pe_subsystem": subsystems,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        report = run_smoke(args.dist, platform.system())
    except FileNotFoundError as exc:
        report = {"ok": False, "errors": [str(exc)]}
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
