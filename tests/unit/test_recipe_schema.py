"""INT-016: the published recipe JSON Schema is generated from the model (CLI-15)."""

import json
from importlib import resources

from dataloaderpp.core.mapping import mapping_json_schema
from dataloaderpp.core.recipes import recipe_json_schema
from dataloaderpp.core.transforms import OPERATION_NAMES
from dataloaderpp.core.xref import overrides_json_schema
from dataloaderpp.schemas import (
    MAPPING_SCHEMA,
    RECIPE_SCHEMA,
    XREF_OVERRIDES_SCHEMA,
    published,
    render,
)
from tests.unit.test_core_recipes import EXAMPLE


def test_published_schema_matches_the_model() -> None:
    text = (resources.files("dataloaderpp.schemas") / RECIPE_SCHEMA).read_text(encoding="utf-8")
    assert text == render(RECIPE_SCHEMA), "run: uv run python -m dataloaderpp.schemas"
    assert published(RECIPE_SCHEMA) == text
    assert json.loads(text) == recipe_json_schema()


def test_schema_names_its_draft_and_refuses_unknown_fields() -> None:
    schema = recipe_json_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"recipe_id", "name", "steps"}


def test_schema_has_one_step_kind_per_operation() -> None:
    schema = recipe_json_schema()
    mapping = schema["properties"]["steps"]["items"]["discriminator"]["mapping"]
    assert set(mapping) == set(OPERATION_NAMES)
    for definition in (schema["$defs"][ref.rsplit("/", 1)[1]] for ref in mapping.values()):
        assert definition["additionalProperties"] is False
        assert {"id", "op"} <= set(definition["required"])


def test_example_fits_the_schema_shape() -> None:
    schema = recipe_json_schema()
    assert set(EXAMPLE) <= set(schema["properties"])
    mapping = schema["properties"]["steps"]["items"]["discriminator"]["mapping"]
    for step in EXAMPLE["steps"]:
        definition = schema["$defs"][mapping[step["op"]].rsplit("/", 1)[1]]
        assert set(step) <= set(definition["properties"])
        assert set(definition["required"]) <= set(step)


def test_published_mapping_schema_matches_the_model() -> None:
    text = (resources.files("dataloaderpp.schemas") / MAPPING_SCHEMA).read_text(encoding="utf-8")
    assert text == render(MAPPING_SCHEMA), "run: uv run python -m dataloaderpp.schemas"
    assert published(MAPPING_SCHEMA) == text
    assert json.loads(text) == mapping_json_schema()


def test_published_xref_overrides_schema_matches_the_model() -> None:
    name = XREF_OVERRIDES_SCHEMA
    text = (resources.files("dataloaderpp.schemas") / name).read_text(encoding="utf-8")
    assert text == render(name), "run: uv run python -m dataloaderpp.schemas"
    assert published(name) == text
    assert json.loads(text) == overrides_json_schema()
