"""INT-016: the recipe model, its file format, editing and history (PREP-06, §7.2, CLI-09)."""

import json

import pytest

from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.recipes import (
    MAX_HISTORY,
    MAX_RECIPE_BYTES,
    MAX_STEPS,
    Recipe,
    RecipeBlockedError,
    RecipeHistory,
    RecipeNotFoundError,
    RecipeStepExistsError,
    RecipeStepNotFoundError,
    RecipeTooLargeError,
    add_step,
    dump_recipe,
    move_step,
    parse_recipe,
    parse_step,
    recipe_sha256,
    remove_step,
    replace_step,
    skips,
    step_operation,
)
from dataloaderpp.core.transforms import OPERATION_NAMES, Trim

# The §7.2 example, with the steps INT-015 has: normalize_email is in the backlog and
# deduplicate_exact is INT-017, so a cast with quarantine and exclude stand in for them.
EXAMPLE = {
    "schema_version": 1,
    "recipe_id": "contact-preparation",
    "name": "Contact import preparation",
    "steps": [
        {"id": "trim-name", "op": "trim", "version": 1, "columns": ["FirstName", "LastName"]},
        {
            "id": "amount-number",
            "op": "cast",
            "version": 1,
            "columns": ["Amount"],
            "to": "integer",
            "on_error": "quarantine",
        },
        {
            "id": "payload-exclusions",
            "op": "exclude",
            "version": 1,
            "columns": ["SourceUpdatedAt", "LegacyAuditNote"],
        },
    ],
}


def _recipe(**changes: object) -> Recipe:
    return parse_recipe(json.dumps(EXAMPLE | changes))


def test_example_parses_with_flat_steps() -> None:
    recipe = _recipe()
    assert recipe.recipe_id == "contact-preparation"
    assert [step.id for step in recipe.steps] == [
        "trim-name",
        "amount-number",
        "payload-exclusions",
    ]
    assert [step.op for step in recipe.steps] == ["trim", "cast", "exclude"]
    operation = step_operation(recipe.steps[0])
    assert isinstance(operation, Trim)
    assert not hasattr(operation, "id")
    assert operation.columns == ["FirstName", "LastName"]


def test_dump_round_trips_and_keeps_steps_flat() -> None:
    recipe = _recipe(description="Monthly contact load")
    text = dump_recipe(recipe)
    data = json.loads(text)
    assert list(data["steps"][0])[:3] == ["id", "op", "version"]
    assert "operation" not in data["steps"][0]
    assert parse_recipe(text) == recipe
    assert text.endswith("\n")


def test_dump_leaves_out_an_empty_description() -> None:
    assert "description" not in json.loads(dump_recipe(_recipe()))


def test_every_operation_can_be_a_step() -> None:
    names = {step.op for step in _recipe().steps}
    assert names <= set(OPERATION_NAMES)
    for name in OPERATION_NAMES:
        assert (
            name
            in Recipe.model_json_schema()["$defs"][_step_def(name)]["properties"]["op"]["const"]
        )


def _step_def(name: str) -> str:
    return "".join(part.title() for part in name.split("_")) + "Step"


def test_the_spec_deduplicate_step_parses_and_round_trips() -> None:
    step = {
        "id": "deduplicate",
        "op": "deduplicate_exact",
        "version": 1,
        "keys": ["LegacyContactKey"],
        "survivor": "latest_by",
        "order_by": "SourceUpdatedAt",
        "on_conflict": "block",
    }
    steps = [*EXAMPLE["steps"][:2], step, EXAMPLE["steps"][2]]  # type: ignore[index]
    recipe = _recipe(steps=steps)
    assert [s.op for s in recipe.steps] == ["trim", "cast", "deduplicate_exact", "exclude"]
    assert parse_recipe(dump_recipe(recipe)) == recipe
    with pytest.raises(ContractError):
        _recipe(steps=[{**step, "order_by": None}])


def test_the_spec_payload_exclusion_and_null_steps_parse_and_round_trip() -> None:
    """INT-019: the §7.2 ``payload-exclusions`` step, and a ``null_columns`` step."""
    steps = [
        *EXAMPLE["steps"][:2],  # type: ignore[index]
        {"id": "blank-notes", "op": "null_columns", "version": 1, "columns": ["Notes"]},
        {
            "id": "payload-exclusions",
            "op": "exclude_from_payload",
            "version": 1,
            "columns": ["SourceUpdatedAt", "LegacyAuditNote"],
        },
    ]
    recipe = _recipe(steps=steps)
    assert [s.op for s in recipe.steps][-2:] == ["null_columns", "exclude_from_payload"]
    assert parse_recipe(dump_recipe(recipe)) == recipe


def test_bytes_parse_the_same_as_text() -> None:
    assert parse_recipe(json.dumps(EXAMPLE).encode("utf-8")) == _recipe()


@pytest.mark.parametrize(
    "changes",
    [
        {"steps": [EXAMPLE["steps"][0], EXAMPLE["steps"][0]]},  # duplicate step IDs
        {"recipe_id": "Contact Prep"},  # not a slug
        {"recipe_id": "../outside"},
        {"steps": [{**EXAMPLE["steps"][0], "id": "Trim_Name"}]},
        {"schema_version": 2},
        {"unknown": True},
        {"steps": [{**EXAMPLE["steps"][0], "extra": 1}]},
        {"steps": [{**EXAMPLE["steps"][0], "op": "run_python"}]},
        {"steps": []},
        {"name": ""},
    ],
)
def test_bad_recipes_are_refused(changes: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        _recipe(**changes)


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[1, 2]",
        '{"schema_version": 1, "schema_version": 1, "recipe_id": "a", "name": "a", "steps": []}',
        '{"schema_version": NaN}',
    ],
)
def test_text_that_is_not_one_json_object_is_refused(text: str) -> None:
    with pytest.raises(ContractError):
        parse_recipe(text)


def test_too_large_is_refused_before_parsing() -> None:
    with pytest.raises(RecipeTooLargeError) as error:
        parse_recipe(" " * (MAX_RECIPE_BYTES + 1))
    assert error.value.code == "recipe_too_large"


def test_step_count_is_capped() -> None:
    steps = [{"id": f"s{i}", "op": "trim", "columns": ["A"]} for i in range(MAX_STEPS + 1)]
    with pytest.raises(ContractError):
        _recipe(steps=steps)
    assert len(_recipe(steps=steps[:MAX_STEPS]).steps) == MAX_STEPS


def test_hash_ignores_key_order_and_spelled_out_defaults() -> None:
    shuffled = {key: EXAMPLE[key] for key in reversed(list(EXAMPLE))}
    first = dict(EXAMPLE["steps"][0])
    first.pop("version")
    terse = EXAMPLE | {"steps": [first, *EXAMPLE["steps"][1:]]}
    hashes = {recipe_sha256(parse_recipe(json.dumps(data))) for data in (EXAMPLE, shuffled, terse)}
    assert len(hashes) == 1
    assert len(next(iter(hashes))) == 64
    assert recipe_sha256(_recipe(name="Other")) not in hashes


def test_add_step_appends_or_inserts() -> None:
    recipe = _recipe()
    step = parse_step({"id": "blank-null", "op": "blank_to_null", "columns": ["Email"]})
    assert [s.id for s in add_step(recipe, step).steps][-1] == "blank-null"
    assert next(s.id for s in add_step(recipe, step, position=0).steps) == "blank-null"
    assert recipe.steps[-1].id == "payload-exclusions"


def test_add_step_refuses_a_taken_id() -> None:
    with pytest.raises(RecipeStepExistsError) as error:
        add_step(_recipe(), parse_step({"id": "trim-name", "op": "trim", "columns": ["A"]}))
    assert error.value.code == "recipe_step_exists"
    assert error.value.step_id == "trim-name"
    assert "trim-name" not in str(error.value)


def test_remove_step() -> None:
    assert [s.id for s in remove_step(_recipe(), "amount-number").steps] == [
        "trim-name",
        "payload-exclusions",
    ]
    with pytest.raises(RecipeStepNotFoundError) as error:
        remove_step(_recipe(), "missing")
    assert error.value.code == "recipe_step_not_found"


def test_removing_the_last_step_is_refused() -> None:
    only = _recipe(steps=[EXAMPLE["steps"][0]])
    with pytest.raises(ContractError):
        remove_step(only, "trim-name")


def test_move_step_clamps_to_the_ends() -> None:
    recipe = _recipe()
    assert next(s.id for s in move_step(recipe, "payload-exclusions", 0).steps) == (
        "payload-exclusions"
    )
    assert [s.id for s in move_step(recipe, "trim-name", 99).steps][-1] == "trim-name"
    assert next(s.id for s in move_step(recipe, "trim-name", -5).steps) == "trim-name"
    with pytest.raises(RecipeStepNotFoundError):
        move_step(recipe, "missing", 0)


def test_replace_step_keeps_the_position() -> None:
    recipe = _recipe()
    new = parse_step({"id": "upper-name", "op": "change_case", "columns": ["A"], "case": "upper"})
    replaced = replace_step(recipe, "trim-name", new)
    assert [s.id for s in replaced.steps] == ["upper-name", "amount-number", "payload-exclusions"]
    with pytest.raises(RecipeStepExistsError):
        replace_step(recipe, "trim-name", parse_step({**EXAMPLE["steps"][1]}))
    same_id = parse_step({"id": "trim-name", "op": "trim", "columns": ["Other"]})
    assert replace_step(recipe, "trim-name", same_id).steps[0] == same_id


def test_parse_step_refuses_bad_input() -> None:
    with pytest.raises(ContractError):
        parse_step({"op": "trim", "columns": ["A"]})


def test_history_undo_and_redo() -> None:
    first = _recipe()
    history = RecipeHistory(first)
    assert not history.can_undo
    second = remove_step(first, "trim-name")
    third = remove_step(second, "amount-number")
    history.record(second)
    history.record(third)
    assert history.undo() == second
    assert history.undo() == first
    assert history.undo() == first
    assert history.redo() == second
    other = add_step(second, parse_step({"id": "x", "op": "trim", "columns": ["A"]}))
    history.record(other)
    assert not history.can_redo
    assert history.redo() == other
    assert history.current == other


def test_history_keeps_at_most_the_last_versions() -> None:
    recipe = _recipe()
    history = RecipeHistory(recipe)
    for i in range(MAX_HISTORY + 10):
        history.record(_recipe(name=f"v{i}"))
    steps = 0
    while history.can_undo:
        history.undo()
        steps += 1
    assert steps == MAX_HISTORY - 1
    assert history.current.name == "v10"


def test_recording_the_same_version_adds_nothing() -> None:
    history = RecipeHistory(_recipe())
    history.record(_recipe())
    assert not history.can_undo


def test_skips_names_a_recipe_with_any_skip_step() -> None:
    assert not skips(_recipe())
    step = {**EXAMPLE["steps"][1], "on_error": "skip"}
    assert skips(_recipe(steps=[step]))


def test_errors_hold_no_value() -> None:
    blocked = RecipeBlockedError(2, "transform_blocked", 3)
    assert blocked.code == "recipe_blocked"
    assert (blocked.position, blocked.step_code, blocked.count) == (2, "transform_blocked", 3)
    assert "2" in str(blocked)
    assert "transform_blocked" in str(blocked)
    assert RecipeNotFoundError().code == "recipe_not_found"
    assert "row" not in str(RecipeBlockedError(1, "transform_column_missing", None))


# INT-018: steps can be switched off; the file and the hash change only when one is.


def test_a_step_is_on_unless_switched_off_and_the_file_says_so_only_when_off() -> None:
    recipe = _recipe()
    assert all(step.enabled for step in recipe.steps)
    assert '"enabled"' not in dump_recipe(recipe)
    off = replace_step(recipe, "trim-name", recipe.steps[0].model_copy(update={"enabled": False}))
    text = dump_recipe(off)
    assert '"enabled": false' in text
    assert parse_recipe(text).steps[0].enabled is False


def test_switching_on_is_the_same_recipe_and_hash() -> None:
    recipe = _recipe()
    spelled = json.loads(json.dumps(EXAMPLE))
    spelled["steps"][0]["enabled"] = True
    again = parse_recipe(json.dumps(spelled))
    assert recipe_sha256(again) == recipe_sha256(recipe)
    assert dump_recipe(again) == dump_recipe(recipe)
    off = replace_step(recipe, "trim-name", recipe.steps[0].model_copy(update={"enabled": False}))
    assert recipe_sha256(off) != recipe_sha256(recipe)


def test_the_operation_of_a_step_leaves_out_on_and_off() -> None:
    step = parse_step({"id": "t", "op": "trim", "version": 1, "columns": ["A"], "enabled": False})
    assert step_operation(step) == Trim(columns=("A",))


def test_a_recipe_with_every_step_off_is_refused() -> None:
    spelled = json.loads(json.dumps(EXAMPLE))
    for step in spelled["steps"]:
        step["enabled"] = False
    with pytest.raises(ContractError):
        parse_recipe(json.dumps(spelled))


def test_hand_picked_survivors_are_written_only_when_set() -> None:
    step = parse_step({"id": "d", "op": "deduplicate_exact", "version": 1, "keys": ["K"]})
    recipe = Recipe(recipe_id="r", name="R", steps=[step])
    assert "keep_rows" not in dump_recipe(recipe)
    picked = replace_step(recipe, "d", step.model_copy(update={"keep_rows": (4, 9)}))
    assert '"keep_rows"' in dump_recipe(picked)
    assert recipe_sha256(picked) != recipe_sha256(recipe)
