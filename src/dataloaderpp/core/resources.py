"""Memory and disk checks before big work (INT-053, §14).

An import or a recipe run that runs out of memory takes the app down with it, and one that
fills the disk leaves half-written files. Both are refused before any work starts, with
the numbers, when the computer plainly lacks the room. The numbers come from the INT-053
benchmarks (``docs/intents/INT-053-*/evidence/benchmarks.md``):

- Memory: an import runs in DuckDB, which may use up to its cap (``duckdb_memory_limit``)
  and needed about seven times a small file's size; recipe steps stream, so a run needs
  about the same memory whatever the table's size (under 2 GB at every benchmark size).
- Disk: an import writes the table and spills DuckDB's working copy, and a cp1252 file is
  first copied out as UTF-8; a recipe step writes its output while its input is still on
  disk, plus a quarantine file and the duplicate step's spill.

A number the operating system cannot give is never a reason to refuse.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Final, Literal, Protocol

from dataloaderpp.core.errors import DataLoaderError

GIB: Final = 1024**3
RECIPE_MEMORY: Final = 2 * GIB
IMPORT_MEMORY_FACTOR: Final = 7
IMPORT_MEMORY_EXTRA: Final = GIB
MIN_DISK: Final = 64 * 1024 * 1024
IMPORT_DISK_FACTOR: Final = 3
RECIPE_DISK_FACTOR: Final = 4
_DUCKDB_SHARE: Final = 0.4
_DUCKDB_UNKNOWN: Final = 2 * GIB

Resource = Literal["memory", "disk"]


class ResourceProbe(Protocol):
    """The computer's memory and what the operating system says is free; ``None`` when it
    cannot tell."""

    def physical_memory(self) -> int | None: ...

    def available_memory(self) -> int | None: ...

    def free_disk(self, folder: Path) -> int | None: ...


@dataclass(frozen=True, slots=True)
class Needs:
    """Bytes of free memory and free disk a piece of work needs."""

    memory: int
    disk: int


class ResourceLowError(DataLoaderError):
    code: ClassVar[str] = "resource_low"

    def __init__(self, resource: Resource, task: str, need: int, have: int) -> None:
        self.resource = resource
        self.need = need
        self.have = have
        if resource == "disk":
            text = (
                f"Not enough free disk space for this {task}: it needs about {_gb(need)} and "
                f"{_gb(have)} is free. Free some space on the drive that holds the data "
                "folder and try again."
            )
        else:
            text = (
                f"Not enough free memory for this {task}: it needs about {_gb(need)} and "
                f"{_gb(have)} is available. Close other programs and try again."
            )
        super().__init__(text)


def _gb(size: int) -> str:
    return f"{size / GIB:.1f} GB"


def import_needs(source_bytes: int, *, transcoded: bool, physical: int | None) -> Needs:
    """An import of a file of ``source_bytes`` on a computer with ``physical`` bytes of
    memory; ``transcoded`` for a cp1252 file, which is first copied out as UTF-8 (up to
    twice its size)."""
    duckdb = min(duckdb_memory_limit(physical), source_bytes * IMPORT_MEMORY_FACTOR)
    disk = source_bytes * IMPORT_DISK_FACTOR + (2 * source_bytes if transcoded else 0)
    return Needs(memory=duckdb + IMPORT_MEMORY_EXTRA, disk=max(disk, MIN_DISK))


def recipe_needs(table_bytes: int) -> Needs:
    """A recipe run on a stored table of ``table_bytes``."""
    return Needs(memory=RECIPE_MEMORY, disk=max(table_bytes * RECIPE_DISK_FACTOR, MIN_DISK))


def physical(probe: ResourceProbe | None) -> int | None:
    """The computer's memory from ``probe``; ``None`` with no probe."""
    return probe.physical_memory() if probe is not None else None


def check(needs: Needs, *, memory: int | None, disk: int | None, task: str) -> None:
    """Raise ``ResourceLowError`` when a known amount is below what ``needs`` asks."""
    if disk is not None and disk < needs.disk:
        raise ResourceLowError("disk", task, needs.disk, disk)
    if memory is not None and memory < needs.memory:
        raise ResourceLowError("memory", task, needs.memory, memory)


def guard(probe: ResourceProbe | None, needs: Needs, folder: Path, task: str) -> None:
    """Ask ``probe`` and check; no probe means no check."""
    if probe is None:
        return
    check(needs, memory=probe.available_memory(), disk=probe.free_disk(folder), task=task)


def duckdb_memory_limit(physical: int | None) -> int:
    """DuckDB's memory cap for a workspace: 40% of the computer's memory and at least
    1 GiB, so imports, profiles and the duplicate step spill to disk while the app, Polars
    and the operating system keep the rest. 2 GiB when the size is unknown."""
    if physical is None:
        return _DUCKDB_UNKNOWN
    return max(GIB, int(physical * _DUCKDB_SHARE))
