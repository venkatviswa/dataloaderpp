"""INT-016: a recipe's steps run in order with the INT-015 engine (PREP-06, §7.2)."""

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.core.recipes import Recipe, RecipeBlockedError, parse_recipe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.recipes import apply_recipe
from dataloaderpp.engines.transforms import FAILED_COLUMN, REASON_COLUMN


def _recipe(*steps: dict[str, Any]) -> Recipe:
    return parse_recipe(
        json.dumps(
            {
                "recipe_id": "test",
                "name": "Test",
                "steps": [{"id": f"s{i}", **step} for i, step in enumerate(steps, start=1)],
            }
        )
    )


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "in.parquet"
    pl.DataFrame(
        {
            LINEAGE_COLUMN: [1, 2, 3, 4],
            "Name": ["  ann ", "bob", " cy", "di "],
            "Amount": ["10", "x", "30", "y"],
            "Code": ["a", "b", "c", "d"],
        },
        schema={
            LINEAGE_COLUMN: pl.Int64,
            "Name": pl.String,
            "Amount": pl.String,
            "Code": pl.String,
        },
    ).write_parquet(path)
    return path


def test_steps_run_in_order(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {"op": "trim", "columns": ["Name"]},
        {"op": "change_case", "columns": ["Name"], "case": "upper"},
        {"op": "derive_copy", "column": "Name", "into": "Shout"},
        {"op": "exclude", "columns": ["Code"]},
    )
    outcome = apply_recipe(source, tmp_path / "work", recipe)
    table = pl.read_parquet(outcome.table)
    assert table.columns == [LINEAGE_COLUMN, "Name", "Shout", "Amount"]
    assert table["Shout"].to_list() == ["ANN", "BOB", "CY", "DI"]
    assert [step.step_id for step in outcome.steps] == ["s1", "s2", "s3", "s4"]
    assert outcome.rows_in == outcome.rows_out == 4
    assert outcome.steps[0].result.cells_changed == 3
    assert all(step.quarantine is None for step in outcome.steps)
    assert pl.read_parquet(source)["Name"].to_list()[0] == "  ann "


def test_each_quarantining_step_keeps_its_own_file(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"},
        {"op": "trim", "columns": ["Name"]},
        {
            "op": "map_values",
            "columns": ["Code"],
            "mapping": {"a": "A"},
            "unmapped": "error",
            "on_error": "quarantine",
        },
    )
    outcome = apply_recipe(source, tmp_path / "work", recipe)
    first, second, third = outcome.steps
    assert first.result.rows_quarantined == 2
    assert second.quarantine is None
    assert third.result.rows_quarantined == 1
    assert first.quarantine is not None
    assert third.quarantine is not None
    assert pl.read_parquet(first.quarantine)[LINEAGE_COLUMN].to_list() == [2, 4]
    held = pl.read_parquet(third.quarantine)
    assert held[LINEAGE_COLUMN].to_list() == [3]
    assert held[FAILED_COLUMN].to_list() == ["Code"]
    assert held[REASON_COLUMN].to_list() == ["unmapped_value"]
    assert outcome.rows_out == 1
    assert outcome.rows_quarantined == 3
    assert pl.read_parquet(outcome.table)[LINEAGE_COLUMN].to_list() == [1]


def test_skipped_and_filtered_rows_are_counted(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "skip"},
        {
            "op": "filter_rows",
            "conditions": [{"column": "Code", "test": "equals", "value": "a"}],
            "keep": False,
        },
    )
    outcome = apply_recipe(source, tmp_path / "work", recipe)
    assert (outcome.rows_skipped, outcome.rows_filtered, outcome.rows_out) == (2, 1, 1)


def test_a_blocking_step_names_its_position(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {"op": "trim", "columns": ["Name"]},
        {"op": "cast", "columns": ["Amount"], "to": "integer"},
        {"op": "trim", "columns": ["Code"]},
    )
    with pytest.raises(RecipeBlockedError) as error:
        apply_recipe(source, tmp_path / "work", recipe)
    assert (error.value.position, error.value.step_code, error.value.count) == (
        2,
        "transform_blocked",
        2,
    )
    assert error.value.rows == [2, 4]


def test_a_step_naming_a_missing_column_stops_the_recipe(source: Path, tmp_path: Path) -> None:
    recipe = _recipe({"op": "trim", "columns": ["Nope"]})
    with pytest.raises(RecipeBlockedError) as error:
        apply_recipe(source, tmp_path / "work", recipe)
    assert (error.value.position, error.value.step_code, error.value.count) == (
        1,
        "transform_column_missing",
        None,
    )
    assert error.value.column == "Nope"
    assert "Nope" not in str(error.value)


def test_first_rows_only_for_a_dry_run(source: Path, tmp_path: Path) -> None:
    recipe = _recipe({"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "skip"})
    outcome = apply_recipe(source, tmp_path / "work", recipe, rows=2)
    assert outcome.rows_in == 2
    assert outcome.rows_out == 1
    assert pl.read_parquet(outcome.table)[LINEAGE_COLUMN].to_list() == [1]


def test_intermediate_tables_are_removed(source: Path, tmp_path: Path) -> None:
    work = tmp_path / "work"
    recipe = _recipe(
        {"op": "trim", "columns": ["Name"]},
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"},
        {"op": "trim", "columns": ["Code"]},
    )
    outcome = apply_recipe(source, work, recipe)
    held = outcome.steps[1].quarantine
    assert held is not None
    assert {path.name for path in work.iterdir()} == {outcome.table.name, held.name}


def test_same_recipe_twice_gives_the_same_bytes(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {"op": "trim", "columns": ["Name"]},
        {"op": "cast", "columns": ["Amount"], "to": "integer", "on_error": "quarantine"},
    )
    first = apply_recipe(source, tmp_path / "a", recipe)
    second = apply_recipe(source, tmp_path / "b", recipe)
    assert first.table.read_bytes() == second.table.read_bytes()
