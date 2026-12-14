"""INT-053: refuse an import or a recipe run that would run out of memory or disk, with a
clear message, before any work starts."""

from __future__ import annotations

import pytest

from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR, ExitCode
from dataloaderpp.core import resources
from dataloaderpp.core.resources import GIB, Needs, ResourceLowError

MIB = 1024 * 1024


def test_import_needs_disk_for_the_table_and_the_spill() -> None:
    needs = resources.import_needs(1000 * MIB, transcoded=False, physical=16 * GIB)
    assert needs.disk == 1000 * MIB * resources.IMPORT_DISK_FACTOR


@pytest.mark.parametrize(
    ("size", "physical", "memory"),
    [
        # A small file: about seven times its size, plus room for the app.
        (300 * MIB, 16 * GIB, 7 * 300 * MIB + GIB),
        # A big file: DuckDB stops at its cap and spills, so the cap plus room for the app.
        (3 * GIB, 16 * GIB, int(16 * GIB * 0.4) + GIB),
        # Memory unknown: DuckDB's cap is 2 GiB.
        (3 * GIB, None, 3 * GIB),
    ],
)
def test_import_needs_memory_up_to_the_duckdb_cap(
    size: int, physical: int | None, memory: int
) -> None:
    assert resources.import_needs(size, transcoded=False, physical=physical).memory == memory


def test_a_transcoded_import_needs_room_for_the_utf8_copy() -> None:
    plain = resources.import_needs(1000 * MIB, transcoded=False, physical=None)
    transcoded = resources.import_needs(1000 * MIB, transcoded=True, physical=None)
    assert transcoded.disk == plain.disk + 2 * 1000 * MIB


def test_recipe_needs_disk_for_two_step_files_and_the_spill() -> None:
    needs = resources.recipe_needs(500 * MIB)
    assert needs == Needs(
        memory=resources.RECIPE_MEMORY, disk=500 * MIB * resources.RECIPE_DISK_FACTOR
    )


def test_small_jobs_still_ask_for_a_little_disk() -> None:
    assert resources.recipe_needs(10).disk == resources.MIN_DISK
    assert resources.import_needs(10, transcoded=False, physical=None).disk == resources.MIN_DISK


def test_physical_memory_comes_from_the_probe() -> None:
    class Probe:
        def physical_memory(self) -> int | None:
            return 8 * GIB

        def available_memory(self) -> int | None:
            return None

        def free_disk(self, folder: object) -> int | None:
            return None

    assert resources.physical(Probe()) == 8 * GIB
    assert resources.physical(None) is None


def test_enough_room_passes() -> None:
    resources.check(Needs(GIB, 2 * GIB), memory=4 * GIB, disk=10 * GIB, task="import")


def test_unknown_numbers_never_refuse() -> None:
    resources.check(Needs(GIB, 2 * GIB), memory=None, disk=None, task="import")


def test_low_disk_is_refused_with_both_numbers() -> None:
    with pytest.raises(ResourceLowError) as caught:
        resources.check(Needs(GIB, 3 * GIB), memory=8 * GIB, disk=GIB // 2, task="recipe run")
    error = caught.value
    assert error.code == "resource_low"
    assert error.resource == "disk"
    assert error.message == (
        "Not enough free disk space for this recipe run: it needs about 3.0 GB and 0.5 GB "
        "is free. Free some space on the drive that holds the data folder and try again."
    )


def test_low_memory_is_refused_with_both_numbers() -> None:
    with pytest.raises(ResourceLowError) as caught:
        resources.check(Needs(GIB, GIB), memory=300 * MIB, disk=100 * GIB, task="import")
    assert caught.value.resource == "memory"
    assert caught.value.message == (
        "Not enough free memory for this import: it needs about 1.0 GB and 0.3 GB is "
        "available. Close other programs and try again."
    )


def test_resource_low_exits_as_refused() -> None:
    assert EXIT_FOR_ERROR["resource_low"] is ExitCode.REFUSED


@pytest.mark.parametrize(
    ("physical", "limit"),
    [(None, 2 * GIB), (GIB, GIB), (2 * GIB, GIB), (16 * GIB, int(16 * GIB * 0.4))],
)
def test_duckdb_memory_cap_is_forty_percent_and_at_least_one_gib(
    physical: int | None, limit: int
) -> None:
    assert resources.duckdb_memory_limit(physical) == limit
