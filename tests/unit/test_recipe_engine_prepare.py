"""INT-018: steps that are off are skipped, and one step's change is shown as a diff of the
table before and after it, by row number (PREP-06)."""

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.core.recipes import Recipe, RecipeStepNotFoundError, parse_recipe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.recipes import apply_recipe, preview_step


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
            LINEAGE_COLUMN: [1, 2, 3, 4, 5],
            "Name": [" Ann", "Bo", "Cy ", "Di", "Ed"],
            "State": ["va", "Virginia", "VA", "Delware", None],
            "Amount": ["10", "x", "30", "40", "50"],
        }
    ).write_parquet(path)
    return path


MAP = {
    "op": "map_values",
    "version": 1,
    "columns": ["State"],
    "mapping": {"va": "VA", "Virginia": "VA"},
}


def test_a_step_that_is_off_is_skipped(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {"op": "trim", "version": 1, "columns": ["Name"], "enabled": False},
        MAP,
    )
    out = apply_recipe(source, tmp_path / "w", recipe)
    frame = pl.read_parquet(out.table)
    assert frame["Name"].to_list() == [" Ann", "Bo", "Cy ", "Di", "Ed"]
    assert [step.step_id for step in out.steps] == ["s2"]


def test_preview_shows_the_chosen_step_only(source: Path, tmp_path: Path) -> None:
    recipe = _recipe({"op": "trim", "version": 1, "columns": ["Name"]}, MAP)
    diff = preview_step(source, tmp_path / "w", recipe, "s2", rows=1000)
    assert diff.step_id == "s2"
    assert diff.columns == ("State",)
    assert diff.sample_rows == 5
    assert diff.rows_changed == 2
    changed = [(r.row, r.before, r.after) for r in diff.rows if any(r.changed)]
    assert changed == [(1, ("va",), ("VA",)), (2, ("Virginia",), ("VA",))]


def test_values_a_value_map_left_alone_are_flagged(source: Path, tmp_path: Path) -> None:
    diff = preview_step(source, tmp_path / "w", _recipe(MAP), "s1", rows=1000)
    flagged = [r.row for r in diff.rows if any(r.flagged)]
    assert flagged == [3, 4]
    assert diff.rows_flagged == 2
    assert all(r.row != 5 for r in diff.rows if any(r.flagged))


def test_untouched_rows_are_listed_too(source: Path, tmp_path: Path) -> None:
    diff = preview_step(source, tmp_path / "w", _recipe(MAP), "s1", rows=1000)
    assert [r.row for r in diff.rows] == [1, 2, 3, 4, 5]


def test_a_rename_pairs_old_and_new_names(source: Path, tmp_path: Path) -> None:
    recipe = _recipe({"op": "rename", "version": 1, "mapping": {"State": "BillingState"}})
    diff = preview_step(source, tmp_path / "w", recipe, "s1", rows=1000)
    assert diff.columns == ("BillingState",)
    assert diff.rows[0].before == ("va",)
    assert diff.rows[0].after == ("va",)
    assert diff.rows_changed == 0


def test_removed_and_set_aside_rows_are_counted(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(
        {
            "op": "cast",
            "version": 1,
            "columns": ["Amount"],
            "to": "integer",
            "on_error": "quarantine",
        },
        {
            "op": "filter_rows",
            "version": 1,
            "conditions": [{"column": "Name", "test": "equals", "value": "Di"}],
            "keep": False,
        },
    )
    first = preview_step(source, tmp_path / "w1", recipe, "s1", rows=1000)
    assert first.rows_quarantined == 1
    second = preview_step(source, tmp_path / "w2", recipe, "s2", rows=1000)
    assert second.rows_removed == 1
    assert second.sample_rows == 5


def test_the_sample_limits_the_rows(source: Path, tmp_path: Path) -> None:
    diff = preview_step(source, tmp_path / "w", _recipe(MAP), "s1", rows=2)
    assert diff.sample_rows == 2
    assert diff.sample_limit == 2
    assert [r.row for r in diff.rows] == [1, 2]


def test_an_off_step_can_still_be_previewed(source: Path, tmp_path: Path) -> None:
    recipe = _recipe(MAP | {"enabled": False}, {"op": "trim", "version": 1, "columns": ["Name"]})
    assert preview_step(source, tmp_path / "w", recipe, "s1", rows=1000).rows_changed == 2


def test_an_unknown_step_is_refused(source: Path, tmp_path: Path) -> None:
    with pytest.raises(RecipeStepNotFoundError):
        preview_step(source, tmp_path / "w", _recipe(MAP), "nope", rows=1000)


def test_the_work_folder_is_emptied(source: Path, tmp_path: Path) -> None:
    work = tmp_path / "w"
    preview_step(source, work, _recipe(MAP), "s1", rows=1000)
    assert not any(work.iterdir())
