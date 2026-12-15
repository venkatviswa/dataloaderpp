"""How much memory the computer has and how much is free, and free disk space (INT-053).

Standard library only. Linux reads ``/proc/meminfo`` (MemTotal, MemAvailable). macOS asks
``sysctl -n hw.memsize`` and counts free, inactive and speculative pages from ``vm_stat``
(memory the system hands out without swapping). Windows calls ``GlobalMemoryStatusEx``.
Any other platform, and any error, gives ``None``, which never refuses work.
"""

from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]

_TIMEOUT_SECONDS: Final = 5
_KB: Final = 1024
_MEMINFO: Final = Path("/proc/meminfo")
_PAGE_SIZE: Final = re.compile(r"page size of (\d+) bytes")
_PAGES: Final = re.compile(r"^Pages (free|inactive|speculative):\s+(\d+)\.?\s*$", re.MULTILINE)


def _run(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed program path, no shell, no user input
        list(args), capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False
    )


def parse_meminfo(text: str) -> tuple[int | None, int | None]:
    """(total, available) bytes from ``/proc/meminfo`` text."""
    values: dict[str, int] = {}
    for line in text.splitlines():
        name, _, rest = line.partition(":")
        parts = rest.split()
        if name in {"MemTotal", "MemAvailable"} and parts and parts[0].isdigit():
            values[name] = int(parts[0]) * _KB
    return values.get("MemTotal"), values.get("MemAvailable")


def parse_vm_stat(text: str) -> int | None:
    """Free bytes from ``vm_stat`` output: free, inactive and speculative pages."""
    size = _PAGE_SIZE.search(text)
    pages = dict(_PAGES.findall(text))
    if size is None or not pages:
        return None
    return sum(int(count) for count in pages.values()) * int(size.group(1))


class _MemoryStatus(ctypes.Structure):
    _fields_ = (
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    )


def _windows_status() -> tuple[int | None, int | None]:  # pragma: no cover - Windows only
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(_MemoryStatus)
    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined, unused-ignore]
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    return int(status.ullTotalPhys), int(status.ullAvailPhys)


class OsResourceProbe:
    """Asks the operating system; never raises."""

    def __init__(
        self, *, platform: str = sys.platform, run: Runner = _run, meminfo: Path = _MEMINFO
    ) -> None:
        self._platform = platform
        self._run = run
        self._meminfo = meminfo

    def physical_memory(self) -> int | None:
        try:
            if self._platform.startswith("linux"):
                return parse_meminfo(self._meminfo.read_text(encoding="ascii"))[0]
            if self._platform == "darwin":
                out = self._run(["/usr/sbin/sysctl", "-n", "hw.memsize"]).stdout.strip()
                return int(out) if out.isdigit() else None
            if self._platform == "win32":  # pragma: no cover - Windows only
                return _windows_status()[0]
        except OSError, subprocess.SubprocessError, ValueError:
            return None
        return None

    def available_memory(self) -> int | None:
        try:
            if self._platform.startswith("linux"):
                return parse_meminfo(self._meminfo.read_text(encoding="ascii"))[1]
            if self._platform == "darwin":
                return parse_vm_stat(self._run(["/usr/bin/vm_stat"]).stdout)
            if self._platform == "win32":  # pragma: no cover - Windows only
                return _windows_status()[1]
        except OSError, subprocess.SubprocessError, ValueError:
            return None
        return None

    def free_disk(self, folder: Path) -> int | None:
        try:
            return shutil.disk_usage(folder).free
        except OSError:
            return None
