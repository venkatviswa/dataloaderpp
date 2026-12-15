"""INT-018: the recipe service previews one step and lists conflicting duplicate groups on
the dry-run sample, storing nothing (PREP-04, PREP-06)."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.recipes import Recipe, parse_recipe
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.transforms import TransformNotATableError
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceScopeError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = (
    b"Legacy_Id,Name,State\n"
    b"NW-1,Ann,va\nNW-1,Ann Co,va\nNW-2,Bo,Virginia\nNW-3,Cy,Delware\nNW-3,Cy,Delware\n"
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.data = tmp_path / "data"
        self.store = SqliteRegistry.open(self.data / "registry.sqlite")
        clock = Clock()
        registry = RegistryService(self.store, now=clock)
        self.files = FileWorkspaceStore(self.data)
        self.workspaces = WorkspaceService(self.store, registry, self.files, Volume(), now=clock)
        imports = ImportService(self.workspaces, self.files, now=clock)
        self.recipes = RecipeService(self.workspaces, self.files, now=clock, logger=logger)
        self.client = registry.create_client("Acme")
        self.other = registry.create_client("Other")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "accounts.csv"
        source.write_bytes(CSV)
        self.imported = imports.import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )

    def artifacts(self) -> int:
        return len(self.workspaces.list_artifacts(self.workspace.id, active_client=self.client.id))


def _recipe(*steps: dict[str, Any]) -> Recipe:
    return parse_recipe(
        json.dumps(
            {
                "recipe_id": "accounts",
                "name": "Accounts",
                "steps": [{"id": f"s{i}", "version": 1, **s} for i, s in enumerate(steps, 1)],
            }
        )
    )


MAP = {"op": "map_values", "columns": ["State"], "mapping": {"va": "VA", "Virginia": "VA"}}
DEDUPE = {"op": "deduplicate_exact", "keys": ["Legacy_Id"]}


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.store.close()


def test_preview_shows_one_step_and_stores_nothing(setup: Setup) -> None:
    before = setup.artifacts()
    diff = setup.recipes.preview_step(
        setup.workspace.id,
        setup.imported.table.id,
        _recipe(MAP),
        "s1",
        active_client=setup.client.id,
    )
    assert diff.rows_changed == 3
    assert diff.rows_flagged == 2
    assert diff.sample_rows == 5
    assert setup.artifacts() == before
    scratch = setup.files.scratch(setup.workspace.folder)
    assert not any(scratch.iterdir())


def test_conflict_groups_for_a_duplicate_step(setup: Setup) -> None:
    groups = setup.recipes.conflict_groups(
        setup.workspace.id,
        setup.imported.table.id,
        _recipe(MAP, DEDUPE),
        "s2",
        active_client=setup.client.id,
    )
    assert [(g.rows, g.columns) for g in groups] == [((1, 2), ("Name",))]


def test_conflict_groups_of_a_step_that_is_not_a_duplicate_step_is_empty(setup: Setup) -> None:
    groups = setup.recipes.conflict_groups(
        setup.workspace.id,
        setup.imported.table.id,
        _recipe(MAP),
        "s1",
        active_client=setup.client.id,
    )
    assert groups == ()


def test_a_run_skips_off_steps_and_stores_their_quarantine_by_step(setup: Setup) -> None:
    recipe = _recipe(MAP | {"enabled": False}, DEDUPE | {"keep_rows": [2]})
    run = setup.recipes.run(
        setup.workspace.id, setup.imported.table.id, recipe, active_client=setup.client.id
    )
    assert run.rows_out == 3
    assert run.rows_quarantined == 1


def test_another_clients_workspace_is_refused(setup: Setup) -> None:
    with pytest.raises(WorkspaceScopeError):
        setup.recipes.preview_step(
            setup.workspace.id,
            setup.imported.table.id,
            _recipe(MAP),
            "s1",
            active_client=setup.other.id,
        )


def test_a_source_is_not_a_table(setup: Setup) -> None:
    with pytest.raises(TransformNotATableError):
        setup.recipes.preview_step(
            setup.workspace.id,
            setup.imported.source.id,
            _recipe(MAP),
            "s1",
            active_client=setup.client.id,
        )


def test_logs_hold_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.prepare.preview")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        s.recipes.preview_step(
            s.workspace.id, s.imported.table.id, _recipe(MAP), "s1", active_client=s.client.id
        )
        s.recipes.conflict_groups(
            s.workspace.id,
            s.imported.table.id,
            _recipe(MAP, DEDUPE),
            "s2",
            active_client=s.client.id,
        )
    finally:
        s.store.close()
    text = stream.getvalue()
    assert "recipe.previewed" in text
    for value in ("Ann", "Virginia", "Delware", "NW-1", "State", "Legacy_Id"):
        assert value not in text


def test_a_sample_shows_the_first_rows_numbered_and_stores_nothing(setup: Setup) -> None:
    """INT-076: the Prepare preview before any step."""
    before = setup.artifacts()
    sample = setup.recipes.sample_table(
        setup.workspace.id, setup.imported.table.id, active_client=setup.client.id, rows=3
    )
    assert sample.columns == ("Legacy_Id", "Name", "State")
    assert [(r.row, r.cells) for r in sample.rows] == [
        (1, ("NW-1", "Ann", "va")),
        (2, ("NW-1", "Ann Co", "va")),
        (3, ("NW-2", "Bo", "Virginia")),
    ]
    assert (sample.sample_rows, sample.sample_limit) == (3, 3)
    assert setup.artifacts() == before
    scratch = setup.files.scratch(setup.workspace.folder)
    assert not scratch.exists() or not any(scratch.iterdir())


def test_a_sample_keeps_to_the_clients_scope(setup: Setup) -> None:
    with pytest.raises(WorkspaceScopeError):
        setup.recipes.sample_table(
            setup.workspace.id, setup.imported.table.id, active_client=setup.other.id
        )
