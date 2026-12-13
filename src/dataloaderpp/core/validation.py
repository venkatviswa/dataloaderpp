"""File checks for `dlpp validate` (INT-050, CLI-15).

Files that users edit by hand are checked against their contracts. A problem is a location
and Pydantic's error type, never the value that failed. 0.2.0 checks recipes; mappings,
policies, load settings and translation-table overrides add their kinds in their own
intents.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from dataloaderpp.core.errors import ContractError, FieldProblem
from dataloaderpp.core.models import Count, Sha256, _Contract
from dataloaderpp.core.recipes import parse_recipe, recipe_sha256


class FileKind(StrEnum):
    RECIPE = "recipe"


class FileCheck(_Contract):
    """The outcome of one check. A valid recipe carries its ID, step count and hash."""

    kind: FileKind
    valid: bool
    problems: tuple[FieldProblem, ...] = ()
    recipe_id: str | None = None
    steps: Count | None = Field(default=None)
    sha256: Sha256 | None = None


def check_file(raw: bytes, kind: FileKind = FileKind.RECIPE) -> FileCheck:
    """Check the bytes of a file of ``kind``. A file over the kind's size limit raises its
    own error (for recipes ``RecipeTooLargeError``); every other problem is reported."""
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
