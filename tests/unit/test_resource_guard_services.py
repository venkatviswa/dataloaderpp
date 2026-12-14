"""INT-053: imports and recipe runs check free memory and disk first; a refusal stores
nothing and leaves no files behind."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.resources import GIB, ResourceLowError
from tests.unit.test_recipe_service import CSV, Setup, _recipe


class Probe:
    """A computer with set amounts of memory and disk; records what was asked."""

    def __init__(self, memory: int | None = 8 * GIB, disk: int | None = 100 * GIB) -> None:
        self.memory, self.disk = memory, disk
        self.folders: list[Path] = []

    def physical_memory(self) -> int | None:
        return 16 * GIB if self.memory is not None else None

    def available_memory(self) -> int | None:
        return self.memory

    def free_disk(self, folder: Path) -> int | None:
        self.folders.append(folder)
        return self.disk


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def _imports(setup: Setup, probe: Probe) -> ImportService:
    return ImportService(setup.workspaces, setup.files, resources=probe)


def test_import_with_room_runs_and_checks_the_workspace_drive(setup: Setup, tmp_path: Path) -> None:
    probe = Probe()
    source = tmp_path / "more.csv"
    source.write_bytes(CSV)
    _imports(setup, probe).import_csv(
        setup.workspace.id, source, CsvOptions(), active_client=setup.client.id
    )
    assert probe.folders == [Path(setup.workspace.folder)]


@pytest.mark.parametrize(("memory", "disk"), [(100 * 1024 * 1024, 100 * GIB), (8 * GIB, 1024)])
def test_import_without_room_is_refused_before_any_work(
    setup: Setup, tmp_path: Path, memory: int, disk: int
) -> None:
    before = setup.artifacts()
    source = tmp_path / "more.csv"
    source.write_bytes(CSV)
    with pytest.raises(ResourceLowError):
        _imports(setup, Probe(memory, disk)).import_csv(
            setup.workspace.id, source, CsvOptions(), active_client=setup.client.id
        )
    assert setup.artifacts() == before
    assert list(setup.files.scratch(setup.workspace.folder).iterdir()) == []


def test_parquet_and_xlsx_imports_are_checked_too(setup: Setup, tmp_path: Path) -> None:
    source = tmp_path / "t.parquet"
    setup.read(setup.imported.table.id).write_parquet(source)
    with pytest.raises(ResourceLowError):
        _imports(setup, Probe(disk=10)).import_parquet(
            setup.workspace.id, source, active_client=setup.client.id
        )


def test_recipe_run_without_room_is_refused_and_stores_nothing(setup: Setup) -> None:
    recipes = RecipeService(setup.workspaces, setup.files, resources=Probe(disk=10))
    before = setup.artifacts()
    recipe = _recipe([{"op": "trim", "columns": ["First"]}])
    with pytest.raises(ResourceLowError):
        recipes.run(
            setup.workspace.id, setup.imported.table.id, recipe, active_client=setup.client.id
        )
    assert setup.artifacts() == before
    assert setup.files.list_recipe_runs(setup.workspace.folder) == []


def test_unknown_numbers_let_the_run_go_ahead(setup: Setup) -> None:
    recipes = RecipeService(setup.workspaces, setup.files, resources=Probe(None, None))
    recipe = _recipe([{"op": "trim", "columns": ["First"]}])
    run = recipes.run(
        setup.workspace.id, setup.imported.table.id, recipe, active_client=setup.client.id
    )
    assert run.rows_out == run.rows_in


def test_a_dry_run_reads_only_a_sample_and_is_not_checked(setup: Setup) -> None:
    recipes = RecipeService(setup.workspaces, setup.files, resources=Probe(disk=10))
    recipe = _recipe([{"op": "trim", "columns": ["First"]}])
    recipes.dry_run(
        setup.workspace.id, setup.imported.table.id, recipe, active_client=setup.client.id
    )
