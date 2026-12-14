"""File checks for `dlpp validate` (INT-050, CLI-15).

Files that users edit by hand are checked against their contracts. A problem is a location
and Pydantic's error type, never the value that failed. Recipes came in 0.2.0 and
mappings in INT-026, translation-table overrides in INT-030; policies and load settings
add their kinds in their own intents.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from dataloaderpp.core.errors import ContractError, FieldProblem
from dataloaderpp.core.mapping import MAX_MAPPING_BYTES, mapping_sha256, parse_mapping
from dataloaderpp.core.models import Count, Sha256, _Contract
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES, parse_recipe, recipe_sha256
from dataloaderpp.core.xref import MAX_OVERRIDES_BYTES, overrides_sha256, parse_overrides


class FileKind(StrEnum):
    RECIPE = "recipe"
    MAPPING = "mapping"
    XREF_OVERRIDES = "xref-overrides"


SIZE_LIMITS: dict[FileKind, int] = {
    FileKind.RECIPE: MAX_RECIPE_BYTES,
    FileKind.MAPPING: MAX_MAPPING_BYTES,
    FileKind.XREF_OVERRIDES: MAX_OVERRIDES_BYTES,
}


class FileCheck(_Contract):
    """The outcome of one check. A valid recipe carries its ID, step count and hash; a
    valid mapping its ID, entry count and hash; a valid overrides file its override count
    and hash."""

    kind: FileKind
    valid: bool
    problems: tuple[FieldProblem, ...] = ()
    recipe_id: str | None = None
    steps: Count | None = Field(default=None)
    mapping_id: str | None = None
    fields: Count | None = Field(default=None)
    overrides: Count | None = Field(default=None)
    sha256: Sha256 | None = None


def check_file(raw: bytes, kind: FileKind = FileKind.RECIPE) -> FileCheck:
    """Check the bytes of a file of ``kind``. A file over the kind's size limit raises its
    own error (``RecipeTooLargeError``, ``MappingTooLargeError``,
    ``XrefOverridesTooLargeError``); every other problem is reported."""
    if kind is FileKind.XREF_OVERRIDES:
        try:
            overrides = parse_overrides(raw)
        except ContractError as error:
            return FileCheck(kind=kind, valid=False, problems=error.problems)
        return FileCheck(
            kind=kind,
            valid=True,
            overrides=len(overrides.overrides),
            sha256=overrides_sha256(overrides),
        )
    if kind is FileKind.MAPPING:
        try:
            mapping = parse_mapping(raw)
        except ContractError as error:
            return FileCheck(kind=kind, valid=False, problems=error.problems)
        return FileCheck(
            kind=kind,
            valid=True,
            mapping_id=mapping.mapping_id,
            fields=len(mapping.fields),
            sha256=mapping_sha256(mapping),
        )
    try:
        recipe = parse_recipe(raw)
    except ContractError as error:
        return FileCheck(kind=kind, valid=False, problems=error.problems)
    return FileCheck(
        kind=kind,
        valid=True,
        recipe_id=recipe.recipe_id,
        steps=len(recipe.steps),
        sha256=recipe_sha256(recipe),
    )
