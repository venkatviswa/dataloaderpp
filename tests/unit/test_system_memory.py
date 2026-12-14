"""INT-053: how much memory the computer has and how much is free, from the standard
library only (no new library)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from dataloaderpp.infrastructure import system_memory
from dataloaderpp.infrastructure.system_memory import OsResourceProbe

MEMINFO = """MemTotal:       16384000 kB
MemFree:         1200000 kB
MemAvailable:    9000000 kB
Buffers:          100000 kB
"""

VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               10000.
Pages active:                            200000.
Pages inactive:                           50000.
Pages speculative:                         4000.
Pages throttled:                              0.
Pages wired down:                         90000.
Pages purgeable:                           3000.
"""


def test_linux_numbers_come_from_proc_meminfo() -> None:
    assert system_memory.parse_meminfo(MEMINFO) == (16384000 * 1024, 9000000 * 1024)


def test_meminfo_without_the_lines_is_unknown() -> None:
    assert system_memory.parse_meminfo("Bogus: 1 kB\n") == (None, None)


def test_macos_free_memory_is_free_inactive_and_speculative_pages() -> None:
    assert system_memory.parse_vm_stat(VM_STAT) == (10000 + 50000 + 4000) * 16384


def test_vm_stat_without_a_page_size_is_unknown() -> None:
    assert system_memory.parse_vm_stat("Pages free: 10.\n") is None


def test_macos_asks_sysctl_and_vm_stat() -> None:
    calls: list[list[str]] = []

    def run(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        out = "17179869184\n" if args[0].endswith("sysctl") else VM_STAT
        return subprocess.CompletedProcess(list(args), 0, out, "")

    probe = OsResourceProbe(platform="darwin", run=run)
    assert probe.physical_memory() == 17179869184
    assert probe.available_memory() == (10000 + 50000 + 4000) * 16384
    assert calls == [["/usr/sbin/sysctl", "-n", "hw.memsize"], ["/usr/bin/vm_stat"]]


def test_errors_and_other_platforms_are_unknown() -> None:
    def broken(_args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired("vm_stat", 5)

    probe = OsResourceProbe(platform="darwin", run=broken)
    assert probe.physical_memory() is None
    assert probe.available_memory() is None
    other = OsResourceProbe(platform="sunos5")
    assert other.physical_memory() is None
    assert other.available_memory() is None


def test_a_missing_meminfo_is_unknown(tmp_path: Path) -> None:
    probe = OsResourceProbe(platform="linux", meminfo=tmp_path / "missing")
    assert probe.physical_memory() is None
    assert probe.available_memory() is None


@pytest.mark.skipif(sys.platform == "darwin", reason="real reading checked on Linux and Windows")
def test_this_computer_reports_its_memory() -> None:
    probe = OsResourceProbe()
    physical, available = probe.physical_memory(), probe.available_memory()
    assert physical is not None
    assert available is not None
    assert 0 < available <= physical


def test_free_disk_is_read_for_the_folder(tmp_path: Path) -> None:
    free = OsResourceProbe().free_disk(tmp_path)
    assert free is not None
    assert free > 0
    assert OsResourceProbe().free_disk(tmp_path / "missing" / "deeper") is None
