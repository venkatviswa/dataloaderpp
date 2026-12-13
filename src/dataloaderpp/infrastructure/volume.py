"""ENC-01 volume check (INT-007): is the data folder on an OS-encrypted volume?

In 0.1.0 the answer only drives a warning. macOS asks ``fdesetup isactive`` (FileVault
covers the system volume). Windows reads the shell's ``System.Volume.BitLockerProtection``
property for the folder's drive, which needs no admin rights: 1 means protection on, 0 and
2 mean off; anything else is unknown. The exact method per OS stays TBC until it is tried
on Venkat's machines (SPEC ENC-01). Any other platform, and any error, is unknown.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path, PureWindowsPath
from typing import Final

from dataloaderpp.core.workspace import VolumeStatus

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]

_TIMEOUT_SECONDS: Final = 10
_DRIVE: Final = re.compile(r"^[A-Za-z]:$")
_BITLOCKER: Final = {
    "1": VolumeStatus.ENCRYPTED,
    "0": VolumeStatus.NOT_ENCRYPTED,
    "2": VolumeStatus.NOT_ENCRYPTED,
}


def _run(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed program path, no shell, no user input
        list(args), capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False
    )


class OsVolumeProbe:
    """Asks the operating system; never raises."""

    def __init__(
        self,
        *,
        platform: str = sys.platform,
        run: Runner = _run,
        system_root: str | None = None,
    ) -> None:
        self._platform = platform
        self._run = run
        self._system_root = system_root or os.environ.get("SYSTEMROOT", "C:\\Windows")

    def check(self, folder: Path) -> VolumeStatus:
        try:
            if self._platform == "darwin":
                return self._macos()
            if self._platform == "win32":
                return self._windows(folder)
        except OSError, subprocess.SubprocessError, ValueError:
            return VolumeStatus.UNKNOWN
        return VolumeStatus.UNKNOWN

    def _macos(self) -> VolumeStatus:
        result = self._run(["/usr/bin/fdesetup", "isactive"])
        answer = result.stdout.strip().lower()
        if answer == "true":
            return VolumeStatus.ENCRYPTED
        if answer == "false":
            return VolumeStatus.NOT_ENCRYPTED
        return VolumeStatus.UNKNOWN

    def _windows(self, folder: Path) -> VolumeStatus:
        drive = PureWindowsPath(str(folder)).drive
        if not _DRIVE.fullmatch(drive):
            return VolumeStatus.UNKNOWN
        powershell = str(
            PureWindowsPath(
                self._system_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
            )
        )
        command = (
            "(New-Object -ComObject Shell.Application).NameSpace("
            f"'{drive}').Self.ExtendedProperty('System.Volume.BitLockerProtection')"
        )
        result = self._run([powershell, "-NoProfile", "-NonInteractive", "-Command", command])
        return _BITLOCKER.get(result.stdout.strip(), VolumeStatus.UNKNOWN)
