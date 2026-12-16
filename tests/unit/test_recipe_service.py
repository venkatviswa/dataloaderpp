"""INT-016: RecipeService saves recipes in the workspace and runs them as one new table with
lineage (PREP-06, §5.3, §7.2, AC-02)."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.recipes import STEP_VERSION, RecipeService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import recipe_service
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Classification
from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.core.recipes import (
    Recipe,
    RecipeBlockedError,
    RecipeNotFoundError,
    parse_recipe,
    recipe_sha256,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.transforms import (
    OPERATION_NAMES,
    Operation,
    TransformNotATableError,
    TransformSkipNotAuthorizedError,
)
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = (
    b"Id,First,Last,Amount,Price,Born,Seen,Stamp,Code,Notes,Flag\n"
    b'001,  ann ,lee,10,"1.234,50",2024-01-31,2024-03-10 08:00,2024-03-10 08:00,a,x  y,yes\n'
    b'002,bob,  ray,x,"2,00",2024-02-01,2024-03-10 09:30,2024-03-10 09:30,b,,no\n'
    b'003,cy,fox,30,"3,10",2024-02-02,2024-03-11 10:00,2024-03-11 10:00,c,z,1\n'
)

# One step of every INT-015 and INT-017 operation type.
EVERY_OPERATION: list[dict[str, Any]] = [
    {"op": "trim", "columns": ["First", "Last"]},
    {"op": "collapse_whitespace", "columns": ["Notes"]},
    {"op": "change_case", "columns": ["First"], "case": "title"},
    {"op": "replace", "columns": ["Last"], "find": "ray", "replace_with": "Ray"},
    {"op": "regex_replace", "columns": ["Id"], "pattern": "^0+", "replace_with": ""},
    {"op": "split", "column": "Seen", "into": ["SeenDate", "SeenTime"], "separator": " "},
    {"op": "concatenate", "columns": ["First", "Last"], "into": "FullName", "separator": " "},
    {"op": "rename", "mapping": {"Code": "Kind"}},
    {"op": "reorder", "columns": ["FullName", "Id"]},
    {"op": "exclude", "columns": ["SeenTime"]},
    {"op": "derive_copy", "column": "FullName", "into": "Display"},
    {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"},
    {"op": "blank_to_null", "columns": ["Notes"]},
    {"op": "fill_null", "columns": ["Notes"], "value": "none"},
    {
        "op": "filter_rows",
        "conditions": [{"column": "Kind", "test": "equals", "value": "c"}],
        "keep": False,
    },
    {"op": "parse_date", "columns": ["Born"], "formats": ["%Y-%m-%d"]},
    {
        "op": "parse_datetime",
        "columns": ["Stamp"],
        "formats": ["%Y-%m-%d %H:%M"],
        "source_zone": "Europe/Paris",
    },
    {"op": "convert_time_zone", "columns": ["Stamp"], "to_zone": "UTC"},
    {
        "op": "parse_decimal",
        "columns": ["Price"],
        "decimal_separator": ",",
        "grouping_separator": ".",
    },
    {"op": "map_values", "columns": ["Flag"], "mapping": {"yes": "true", "no": "false"}},
    {"op": "deduplicate_exact", "keys": ["FullName"]},
    {"op": "null_columns", "columns": ["SeenDate"]},
    {"op": "normalize_email", "columns": ["SeenDate"]},
    {"op": "exclude_from_payload", "columns": ["Display"]},
]
ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


def _recipe(steps: list[dict[str, Any]], recipe_id: str = "every-op") -> Recipe:
    return parse_recipe(
        json.dumps(
            {
                "recipe_id": recipe_id,
                "name": "Every operation",
                "steps": [{"id": f"s{i:02d}", **step} for i, step in enumerate(steps, start=1)],
            }
        )
    )


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.files = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.files, Volume(), now=clock
        )
        self.recipes = RecipeService(self.workspaces, self.files, now=clock, logger=logger)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "contacts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, self.files, now=clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )

    def artifacts(self) -> list[Any]:
        return self.workspaces.list_artifacts(self.workspace.id, active_client=self.client.id)

    def read(self, artifact_id: str) -> pl.DataFrame:
        content = self.workspaces.read_artifact(
            self.workspace.id, artifact_id, active_client=self.client.id
        )
        return pl.read_parquet(io.BytesIO(content))

    def run(self, recipe: Recipe, **kwargs: Any) -> Any:
        return self.recipes.run(
            self.workspace.id,
            self.imported.table.id,
            recipe,
            active_client=self.client.id,
            **kwargs,
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def test_every_operation_type_is_in_the_test_recipe() -> None:
    assert {step["op"] for step in EVERY_OPERATION} == set(OPERATION_NAMES)


def test_save_list_and_load(setup: Setup) -> None:
    recipe = _recipe(EVERY_OPERATION)
    other = _recipe(EVERY_OPERATION[:1], "another")
    digest = setup.recipes.save(setup.workspace.id, recipe, active_client=setup.client.id)
    setup.recipes.save(setup.workspace.id, other, active_client=setup.client.id)
    assert digest == recipe_sha256(recipe)
    path = Path(setup.workspace.folder) / "recipes" / "every-op.json"
    assert path.is_file()
    assert parse_recipe(path.read_text(encoding="utf-8")) == recipe
    listed = setup.recipes.list(setup.workspace.id, active_client=setup.client.id)
    assert [r.recipe_id for r in listed] == ["another", "every-op"]
    loaded = setup.recipes.load(setup.workspace.id, "every-op", active_client=setup.client.id)
    assert loaded == recipe


def test_saving_again_replaces_the_file(setup: Setup) -> None:
    first = _recipe(EVERY_OPERATION[:1])
    second = _recipe(EVERY_OPERATION[:2])
    setup.recipes.save(setup.workspace.id, first, active_client=setup.client.id)
    setup.recipes.save(setup.workspace.id, second, active_client=setup.client.id)
    assert setup.recipes.load(setup.workspace.id, "every-op", active_client=setup.client.id) == (
        second
    )


def test_missing_recipe(setup: Setup) -> None:
    with pytest.raises(RecipeNotFoundError):
        setup.recipes.load(setup.workspace.id, "nope", active_client=setup.client.id)
    with pytest.raises(RecipeNotFoundError):
        setup.recipes.load(setup.workspace.id, "../x", active_client=setup.client.id)
    assert setup.recipes.list(setup.workspace.id, active_client=setup.client.id) == []


def test_every_operation_runs_end_to_end(setup: Setup) -> None:
    before = {a.id for a in setup.artifacts()}
    input_bytes = setup.workspaces.read_artifact(
        setup.workspace.id, setup.imported.table.id, active_client=setup.client.id
    )
    run = setup.run(_recipe(EVERY_OPERATION))
    table = setup.read(run.table.id)
    assert run.table.parent_id == setup.imported.table.id
    assert run.table.step_version == STEP_VERSION == "recipe/1"
    assert run.table.classification is Classification.DERIVED_RESTRICTED
    assert table.columns[:4] == [LINEAGE_COLUMN, "FullName", "Display", "Id"]
    assert "SeenTime" not in table.columns
    assert table[LINEAGE_COLUMN].to_list() == [1]
    assert table["FullName"].to_list() == ["Ann lee"]
    assert table["Display"].to_list() == ["Ann lee"]
    assert table["Id"].to_list() == ["1"]
    assert table["Amount"].to_list() == [10]
    assert table["Flag"].to_list() == ["true"]
    assert table["Notes"].to_list() == ["x y"]
    assert str(table["Price"].dtype) == "Decimal(precision=38, scale=2)"
    assert table["Stamp"].dt.strftime("%Y-%m-%dT%H:%M%z").to_list() == ["2024-03-10T07:00+0000"]
    assert table["SeenDate"].to_list() == [None]
    assert (run.rows_in, run.rows_out, run.rows_quarantined, run.rows_filtered) == (3, 1, 1, 1)
    assert len(run.quarantines) == 1
    step_id, held = run.quarantines[0]
    assert step_id == "s12"
    assert held.parent_id == run.table.id
    assert setup.read(held.id)[LINEAGE_COLUMN].to_list() == [2]
    after = {a.id for a in setup.artifacts()}
    assert after - before == {run.table.id, held.id}
    assert (
        setup.workspaces.read_artifact(
            setup.workspace.id, setup.imported.table.id, active_client=setup.client.id
        )
        == input_bytes
    )


def test_same_recipe_twice_gives_the_same_table_bytes(setup: Setup) -> None:
    recipe = _recipe(EVERY_OPERATION)
    first = setup.run(recipe)
    second = setup.run(recipe)
    assert first.table.id != second.table.id
    assert first.table.sha256 == second.table.sha256
    assert first.quarantines[0][1].sha256 == second.quarantines[0][1].sha256


def test_run_is_recorded_without_ids_from_the_recipe(setup: Setup) -> None:
    recipe = _recipe(EVERY_OPERATION)
    run = setup.run(recipe)
    (record,) = setup.files.list_recipe_runs(setup.workspace.folder)
    assert record.output_artifact_id == run.table.id
    assert record.input_artifact_id == setup.imported.table.id
    assert record.recipe_sha256 == recipe_sha256(recipe)
    assert record.step_count == len(EVERY_OPERATION)
    assert (record.rows_in, record.rows_out, record.rows_quarantined) == (3, 1, 1)
    assert (record.rows_skipped, record.rows_filtered) == (0, 1)
    assert record.rows_deduplicated == 0


def test_deduplicated_rows_are_counted_and_recorded(setup: Setup) -> None:
    others = ["Id", "First", "Last", "Amount", "Price", "Born", "Seen", "Stamp", "Notes", "Flag"]
    run = setup.run(
        _recipe(
            [
                {"op": "map_values", "columns": ["Code"], "mapping": {"b": "a"}},
                {"op": "exclude", "columns": others},
                {"op": "deduplicate_exact"},
            ]
        )
    )
    assert setup.read(run.table.id)["Code"].to_list() == ["a", "c"]
    assert (run.rows_in, run.rows_out, run.rows_deduplicated) == (3, 2, 1)
    (record,) = setup.files.list_recipe_runs(setup.workspace.folder)
    assert record.rows_deduplicated == 1


def test_block_stores_nothing(setup: Setup) -> None:
    before = setup.artifacts()
    recipe = _recipe([EVERY_OPERATION[0], {"op": "cast", "columns": ["Amount"], "to": "integer"}])
    with pytest.raises(RecipeBlockedError) as error:
        setup.run(recipe)
    assert error.value.position == 2
    assert setup.artifacts() == before
    assert setup.files.list_recipe_runs(setup.workspace.folder) == []
    assert list(setup.files.scratch(setup.workspace.folder).iterdir()) == []


def test_skip_needs_authorization_before_any_work(setup: Setup) -> None:
    recipe = _recipe([{"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "skip"}])
    with pytest.raises(TransformSkipNotAuthorizedError):
        setup.run(recipe)
    with pytest.raises(TransformSkipNotAuthorizedError):
        setup.recipes.dry_run(
            setup.workspace.id, setup.imported.table.id, recipe, active_client=setup.client.id
        )
    run = setup.run(recipe, authorize_skip=True)
    assert run.rows_skipped == 1
    assert run.quarantines == ()


def test_dry_run_stores_nothing_and_names_its_sample(setup: Setup) -> None:
    before = setup.artifacts()
    dry = setup.recipes.dry_run(
        setup.workspace.id,
        setup.imported.table.id,
        _recipe(EVERY_OPERATION),
        active_client=setup.client.id,
        rows=2,
    )
    assert dry.sample_rows == 2
    assert dry.rows_out == 1
    assert next(step.step_id for step in dry.steps) == "s01"
    assert dry.steps[11].result.rows_quarantined == 1
    assert setup.artifacts() == before
    assert setup.files.list_recipe_runs(setup.workspace.folder) == []
    assert list(setup.files.scratch(setup.workspace.folder).iterdir()) == []


def test_dry_run_default_sample_is_1000_rows(setup: Setup) -> None:
    dry = setup.recipes.dry_run(
        setup.workspace.id,
        setup.imported.table.id,
        _recipe(EVERY_OPERATION[:1]),
        active_client=setup.client.id,
    )
    assert dry.sample_rows == 3
    assert dry.sample_limit == 1000


def test_recipe_output_can_be_profiled_transformed_and_fed_again(setup: Setup) -> None:
    run = setup.run(_recipe(EVERY_OPERATION))
    profile = ProfileService(setup.workspaces, setup.files).profile(
        setup.workspace.id, run.table.id, ProfileOptions(), active_client=setup.client.id
    )
    assert profile.profile.rows == 1
    trim = ADAPTER.validate_python({"op": "trim", "columns": ["FullName"]})
    transformed = TransformService(setup.workspaces, setup.files).apply(
        setup.workspace.id, run.table.id, trim, active_client=setup.client.id
    )
    assert transformed.table.parent_id == run.table.id
    again = setup.recipes.run(
        setup.workspace.id,
        transformed.table.id,
        _recipe([{"op": "change_case", "columns": ["FullName"], "case": "upper"}], "upper"),
        active_client=setup.client.id,
    )
    assert setup.read(again.table.id)["FullName"].to_list() == ["ANN LEE"]


def test_only_tables_and_active_workspaces(setup: Setup) -> None:
    recipe = _recipe(EVERY_OPERATION[:1])
    with pytest.raises(TransformNotATableError):
        setup.recipes.run(
            setup.workspace.id, setup.imported.source.id, recipe, active_client=setup.client.id
        )
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.run(recipe)
    with pytest.raises(RegistryArchivedError):
        setup.recipes.save(setup.workspace.id, recipe, active_client=setup.client.id)


def test_log_holds_ids_hash_and_counts(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.recipe.service")
    configure_logging(stream, Redactor(), logger=logger)
    setup = Setup(tmp_path, logger=logger)
    recipe = _recipe(EVERY_OPERATION)
    try:
        setup.recipes.save(setup.workspace.id, recipe, active_client=setup.client.id)
        run = setup.run(recipe)
    finally:
        setup.registry_store.close()
    events = {e["event"]: e for e in map(json.loads, stream.getvalue().splitlines())}
    assert events["recipe.saved"]["fields"] == {
        "workspace_id": setup.workspace.id,
        "recipe_sha256": recipe_sha256(recipe),
        "steps": len(EVERY_OPERATION),
    }
    assert events["recipe.ran"]["fields"] == {
        "workspace_id": setup.workspace.id,
        "input_artifact_id": setup.imported.table.id,
        "output_artifact_id": run.table.id,
        "recipe_sha256": recipe_sha256(recipe),
        "steps": len(EVERY_OPERATION),
        "quarantines": 1,
        "rows_in": 3,
        "rows_out": 1,
        "rows_quarantined": 1,
        "rows_skipped": 0,
        "rows_filtered": 1,
        "rows_deduplicated": 0,
    }


def test_bootstrap_wiring(tmp_path: Path) -> None:
    with recipe_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert isinstance(service, RecipeService)
