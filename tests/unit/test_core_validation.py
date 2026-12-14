"""INT-050: `dlpp validate` checks a file against its contract (CLI-15). Problems are a
location and an error type, never the value that failed."""

import json
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import mapping_sha256, parse_mapping
from dataloaderpp.core.recipes import (
    MAX_RECIPE_BYTES,
    RecipeTooLargeError,
    parse_recipe,
    recipe_sha256,
)
from dataloaderpp.core.validation import FileKind, check_file

RECIPE = {
    "schema_version": 1,
    "recipe_id": "accounts-clean",
    "name": "Accounts clean",
    "steps": [
        {"id": "trim-names", "op": "trim", "version": 1, "columns": ["Name"]},
        {
            "id": "fill-region",
            "op": "fill_null",
            "version": 1,
            "columns": ["Region"],
            "value": "PlantedFillValue",
        },
    ],
}


def _raw(data: object) -> bytes:
    return json.dumps(data).encode()


def test_a_valid_recipe_gives_its_id_steps_and_hash() -> None:
    check = check_file(_raw(RECIPE))
    assert check.kind is FileKind.RECIPE
    assert check.valid
    assert check.problems == ()
    assert check.recipe_id == "accounts-clean"
    assert check.steps == 2
    assert check.sha256 == recipe_sha256(parse_recipe(_raw(RECIPE)))


def test_recipe_is_the_default_kind_then_mapping_and_overrides() -> None:
    assert list(FileKind) == [FileKind.RECIPE, FileKind.MAPPING, FileKind.XREF_OVERRIDES]
    assert check_file(_raw(RECIPE)).kind is FileKind.RECIPE
    assert check_file(_raw(RECIPE), FileKind.RECIPE).valid


def test_a_valid_mapping_carries_its_id_entry_count_and_hash() -> None:
    raw = (
        Path(__file__).resolve().parents[1] / "fixtures" / "mapping" / "account-upsert.json"
    ).read_bytes()
    check = check_file(raw, FileKind.MAPPING)
    assert check.valid
    assert (check.mapping_id, check.fields, check.recipe_id) == ("account-upsert", 3, None)
    assert check.sha256 == mapping_sha256(parse_mapping(raw))


def test_a_recipe_is_not_a_mapping() -> None:
    check = check_file(_raw(RECIPE), FileKind.MAPPING)
    assert not check.valid
    assert ((), "json_invalid") not in [(p.loc, p.type) for p in check.problems]
    assert (("mapping_id",), "missing") in [(p.loc, p.type) for p in check.problems]


def test_text_that_is_not_json_is_one_problem() -> None:
    check = check_file(b"{not json")
    assert not check.valid
    assert [(p.loc, p.type) for p in check.problems] == [((), "json_invalid")]
    assert check.recipe_id is None
    assert check.steps is None
    assert check.sha256 is None


def test_problems_name_locations_and_types_never_values() -> None:
    bad = json.loads(json.dumps(RECIPE))
    del bad["name"]
    bad["steps"][1]["value"] = {"nested": "PlantedBadValue"}
    bad["steps"][0]["op"] = "PlantedUnknownOp"
    check = check_file(_raw(bad))
    assert not check.valid
    assert ("name",) in [p.loc for p in check.problems]
    assert all(p.loc and p.type for p in check.problems)
    dumped = check.model_dump_json()
    assert "PlantedBadValue" not in dumped
    assert "PlantedUnknownOp" not in dumped
    assert "PlantedFillValue" not in dumped


def test_a_file_over_one_mebibyte_is_refused() -> None:
    with pytest.raises(RecipeTooLargeError):
        check_file(b" " * (MAX_RECIPE_BYTES + 1))


# INT-030: translation overrides

OVERRIDES = {
    "version": 1,
    "overrides": [
        {"reference_type": "user", "source_key": "gone@acme.example", "target_key": "kim@acme.uat"},
        {"reference_type": "queue", "source_key": "Old_Queue", "action": "exclude"},
    ],
}


def test_a_valid_overrides_file_gives_its_count_and_hash() -> None:
    from dataloaderpp.core.xref import overrides_sha256, parse_overrides

    check = check_file(_raw(OVERRIDES), FileKind.XREF_OVERRIDES)
    assert check.valid
    assert check.overrides == 2
    assert check.sha256 == overrides_sha256(parse_overrides(_raw(OVERRIDES)))


def test_a_bad_overrides_file_lists_problems_without_values() -> None:
    bad = json.loads(json.dumps(OVERRIDES))
    bad["overrides"][0]["reference_type"] = "PlantedType"
    del bad["overrides"][1]["action"]
    check = check_file(_raw(bad), FileKind.XREF_OVERRIDES)
    assert not check.valid
    assert all(p.loc and p.type for p in check.problems)
    assert "PlantedType" not in check.model_dump_json()
    assert "gone@acme.example" not in check.model_dump_json()
