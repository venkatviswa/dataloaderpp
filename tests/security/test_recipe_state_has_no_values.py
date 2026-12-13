"""INT-016: values, column names, step IDs, the recipe ID and its name stay in the workspace's
recipe file and never reach state, logs or error messages (ENC-06)."""

import io
import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.recipes import RecipeBlockedError, parse_recipe
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_FILE, FileWorkspaceStore
from tests.security._planted import RECORD_VALUES

COLUMN = "CanaryColumnSsn"
FILL = "CanaryFillValue4471"
MAPPED = "CanaryMappedValue8812"
RECIPE_ID = "canary-recipe-5521"
STEP_ID = "canary-step-9034"
NAME = "Canary Recipe Name 6610"


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def _recipe(*steps: dict[str, object]) -> str:
    return json.dumps(
        {
            "recipe_id": RECIPE_ID,
            "name": NAME,
            "steps": [{"id": f"{STEP_ID}-{i}", **step} for i, step in enumerate(steps, start=1)],
        }
    )


def test_recipe_state_logs_and_errors_hold_no_planted_value(tmp_path: Path) -> None:
    rows = "\n".join(f'"{value}"' for value in RECORD_VALUES) + "\n"
    source = tmp_path / "canary.csv"
    source.write_text(f"{COLUMN}\n{rows}", encoding="utf-8")
    stream = io.StringIO()
    logger = logging.getLogger("test.security.recipes")
    configure_logging(stream, Redactor(), logger=logger)
    store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    errors: list[str] = []
    try:
        registry = RegistryService(store)
        files = FileWorkspaceStore(tmp_path / "data")
        workspaces = WorkspaceService(store, registry, files, _Volume(), logger=logger)
        client = registry.create_client("Acme")
        workspace = workspaces.create(client.id, "Q4").workspace
        table = (
            ImportService(workspaces, files, logger=logger)
            .import_csv(workspace.id, source, CsvOptions(), active_client=client.id)
            .table
        )
        service = RecipeService(workspaces, files, logger=logger)
        recipe = parse_recipe(
            _recipe(
                {"op": "fill_null", "columns": [COLUMN], "value": FILL},
                {
                    "op": "map_values",
                    "columns": [COLUMN],
                    "mapping": {RECORD_VALUES[0]: MAPPED},
                    "unmapped": "error",
                    "on_error": "quarantine",
                },
            )
        )
        service.save(workspace.id, recipe, active_client=client.id)
        service.run(workspace.id, table.id, recipe, active_client=client.id)
        service.dry_run(workspace.id, table.id, recipe, active_client=client.id)
        blocking = parse_recipe(_recipe({"op": "cast", "columns": [COLUMN], "to": "integer"}))
        with pytest.raises(RecipeBlockedError) as blocked:
            service.run(workspace.id, table.id, blocking, active_client=client.id)
        errors.append(str(blocked.value))
    finally:
        store.close()
    saved = Path(workspace.folder) / "recipes" / f"{RECIPE_ID}.json"
    assert FILL in saved.read_text(encoding="utf-8")
    with closing(sqlite3.connect(Path(workspace.folder) / STATE_FILE)) as db:
        dump = "\n".join(db.iterdump())
    for planted in (*RECORD_VALUES, COLUMN, FILL, MAPPED, RECIPE_ID, STEP_ID, NAME):
        assert planted not in dump
        assert planted not in stream.getvalue()
        assert all(planted not in message for message in errors)
