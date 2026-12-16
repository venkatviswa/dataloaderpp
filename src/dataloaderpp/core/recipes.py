"""Recipes: an ordered list of transform steps kept as a file (INT-016, PREP-06, §7.2).

A recipe is data, not code (CLI-09): a JSON object parsed by the standard library, with no
includes, paths or expressions, and unknown fields refused. Each step is one INT-015
operation written flat with its own ``id``, as in §7.2::

    {"id": "trim-name", "op": "trim", "version": 1, "columns": ["FirstName"]}

Editing never changes a recipe in place: ``add_step``, ``remove_step``, ``move_step`` and
``replace_step`` return a new one, and ``RecipeHistory`` keeps whole versions for undo and
redo. A recipe's parameters can be record values (fill values, maps), so the file stays in
the workspace; state and logs get ``recipe_sha256`` and counts only.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Annotated, Any, ClassVar, Final, Literal, Protocol, Self, get_args

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter

from dataloaderpp.core.errors import ContractError, DataLoaderError, FieldProblem, parse_contract
from dataloaderpp.core.models import Count, EntityId, Sha256
from dataloaderpp.core.transforms import (
    BlankToNull,
    Cast,
    ChangeCase,
    CollapseWhitespace,
    Concatenate,
    ConvertTimeZone,
    DeduplicateExact,
    DeriveCopy,
    ErrorStrategy,
    Exclude,
    ExcludeFromPayload,
    FillNull,
    FilterRows,
    MapValues,
    NormalizeEmail,
    NullColumns,
    Operation,
    ParseDate,
    ParseDatetime,
    ParseDecimal,
    RegexReplace,
    Rename,
    Reorder,
    Replace,
    Split,
    Trim,
)

SCHEMA_VERSION: Final = 1
MAX_STEPS: Final = 200
MAX_RECIPE_BYTES: Final = 1024 * 1024
MAX_HISTORY: Final = 100
SLUG_PATTERN: Final = r"^[a-z0-9][a-z0-9-]{0,63}$"
JSON_SCHEMA_DRAFT: Final = "https://json-schema.org/draft/2020-12/schema"

Slug = Annotated[str, Field(pattern=SLUG_PATTERN)]


class _Identified(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    id: Slug
    #: A step that is off stays in the recipe and never runs (INT-018). Written to the
    #: file only when off, so every recipe saved before it hashes the same.
    enabled: bool = True


# One step kind per INT-015 operation: the operation's fields plus the step's ``id``.


class TrimStep(_Identified, Trim):
    pass


class CollapseWhitespaceStep(_Identified, CollapseWhitespace):
    pass


class ChangeCaseStep(_Identified, ChangeCase):
    pass


class ReplaceStep(_Identified, Replace):
    pass


class RegexReplaceStep(_Identified, RegexReplace):
    pass


class SplitStep(_Identified, Split):
    pass


class ConcatenateStep(_Identified, Concatenate):
    pass


class RenameStep(_Identified, Rename):
    pass


class ReorderStep(_Identified, Reorder):
    pass


class ExcludeStep(_Identified, Exclude):
    pass


class DeriveCopyStep(_Identified, DeriveCopy):
    pass


class CastStep(_Identified, Cast):
    pass


class BlankToNullStep(_Identified, BlankToNull):
    pass


class FillNullStep(_Identified, FillNull):
    pass


class FilterRowsStep(_Identified, FilterRows):
    pass


class ParseDateStep(_Identified, ParseDate):
    pass


class ParseDatetimeStep(_Identified, ParseDatetime):
    pass


class ConvertTimeZoneStep(_Identified, ConvertTimeZone):
    pass


class ParseDecimalStep(_Identified, ParseDecimal):
    pass


class MapValuesStep(_Identified, MapValues):
    pass


class NormalizeEmailStep(_Identified, NormalizeEmail):
    pass


class DeduplicateExactStep(_Identified, DeduplicateExact):
    pass


class NullColumnsStep(_Identified, NullColumns):
    pass


class ExcludeFromPayloadStep(_Identified, ExcludeFromPayload):
    pass


Step = Annotated[
    TrimStep
    | CollapseWhitespaceStep
    | ChangeCaseStep
    | ReplaceStep
    | RegexReplaceStep
    | SplitStep
    | ConcatenateStep
    | RenameStep
    | ReorderStep
    | ExcludeStep
    | DeriveCopyStep
    | CastStep
    | BlankToNullStep
    | FillNullStep
    | FilterRowsStep
    | ParseDateStep
    | ParseDatetimeStep
    | ConvertTimeZoneStep
    | ParseDecimalStep
    | MapValuesStep
    | NormalizeEmailStep
    | DeduplicateExactStep
    | NullColumnsStep
    | ExcludeFromPayloadStep,
    Field(discriminator="op"),
]

_OPERATION: Final[TypeAdapter[Operation]] = TypeAdapter(Operation)

#: Each step kind by its ``op``, for building a step's form on the Prepare screen.
STEP_TYPES: Final[dict[str, type[BaseModel]]] = {
    kind.model_fields["op"].default: kind for kind in get_args(get_args(Step)[0])
}


def _unique_ids(steps: list[Step]) -> list[Step]:
    ids = [step.id for step in steps]
    if len(set(ids)) != len(ids):
        raise ValueError("step IDs must be unique")
    if not any(step.enabled for step in steps):
        raise ValueError("at least one step must be on")
    return steps


class Recipe(BaseModel):
    """A versioned list of steps (§7.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    schema_version: Literal[1] = SCHEMA_VERSION
    recipe_id: Slug
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    steps: Annotated[
        list[Step], Field(min_length=1, max_length=MAX_STEPS), AfterValidator(_unique_ids)
    ]


# Errors. Messages hold no value, parameter, column name or ID; a step ID is kept on the
# error as ``step_id`` for the caller to show.


class RecipeTooLargeError(DataLoaderError):
    code = "recipe_too_large"

    def __init__(self) -> None:
        super().__init__(f"A recipe file can be at most {MAX_RECIPE_BYTES} bytes.")


class _StepIdError(DataLoaderError):
    _message: ClassVar[str] = ""

    def __init__(self, step_id: str) -> None:
        super().__init__(self._message)
        self.step_id = step_id


class RecipeStepNotFoundError(_StepIdError):
    code = "recipe_step_not_found"
    _message = "The recipe has no step with that ID."


class RecipeStepExistsError(_StepIdError):
    code = "recipe_step_exists"
    _message = "The recipe already has a step with that ID."


class RecipeNotFoundError(DataLoaderError):
    code = "recipe_not_found"

    def __init__(self) -> None:
        super().__init__("The workspace has no recipe with that ID.")


class RecipeBlockedError(DataLoaderError):
    """A step stopped the recipe; nothing was stored. ``position`` counts from 1,
    ``step_code`` is the step's own error code, ``count`` the number of failing rows when
    values failed, ``rows`` up to 10 lineage row numbers and ``column`` the column the step
    named, when the step's error had one."""

    code = "recipe_blocked"

    def __init__(
        self,
        position: int,
        step_code: str,
        count: int | None,
        *,
        rows: list[int] | None = None,
        column: str | None = None,
    ) -> None:
        detail = "" if count is None else f", {count} row(s) failed"
        super().__init__(
            f"Step {position} stopped the recipe ({step_code}{detail}); nothing was stored."
        )
        self.position = position
        self.step_code = step_code
        self.count = count
        self.rows = (rows or [])[:10]
        self.column = column


# Reading and writing.


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        msg = "duplicate key"
        raise ValueError(msg)
    return dict(pairs)


def _no_constant(name: str) -> Any:
    msg = "not a JSON number"
    raise ValueError(msg)


def _not_json() -> ContractError:
    return ContractError("Recipe", (FieldProblem(loc=(), type="json_invalid"),))


def parse_recipe(text: str | bytes) -> Recipe:
    """A recipe from the text of its file. Only JSON is read; anything over
    ``MAX_RECIPE_BYTES``, any repeated key and any non-finite number is refused."""
    raw = text.encode("utf-8") if isinstance(text, str) else text
    if len(raw) > MAX_RECIPE_BYTES:
        raise RecipeTooLargeError
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_no_constant,
        )
    except ValueError, UnicodeDecodeError:
        raise _not_json() from None
    if not isinstance(data, dict):
        raise _not_json()
    return parse_contract(Recipe, data)


class _StepModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    step: Step


def parse_step(data: dict[str, Any]) -> Step:
    """One step from its flat form."""
    return parse_contract(_StepModel, {"step": data}).step


def step_operation(step: Step) -> Operation:
    """The INT-015 operation a step runs, without its ``id``."""
    return _OPERATION.validate_python(step.model_dump(exclude={"id", "enabled"}))


#: Step fields left out of the file and the hash while they hold their default, so files
#: written before they existed keep their text and hash (INT-018).
_QUIET_DEFAULTS: Final[dict[str, object]] = {"enabled": True, "keep_rows": None}


def _step_data(step: Step) -> dict[str, Any]:
    data = step.model_dump(mode="json")
    for key, default in _QUIET_DEFAULTS.items():
        if key in data and data[key] == default:
            del data[key]
    return data


def _step_json(step: Step) -> dict[str, Any]:
    data = _step_data(step)
    lead = {key: data.pop(key) for key in ("id", "op", "version")}
    return lead | data


def _recipe_json(recipe: Recipe) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": recipe.schema_version,
        "recipe_id": recipe.recipe_id,
        "name": recipe.name,
    }
    if recipe.description is not None:
        data["description"] = recipe.description
    data["steps"] = [_step_json(step) for step in recipe.steps]
    return data


def dump_recipe(recipe: Recipe) -> str:
    """The recipe's file text: indented JSON, each step led by its ``id``, ``op`` and
    ``version``."""
    return json.dumps(_recipe_json(recipe), indent=2, ensure_ascii=False) + "\n"


def recipe_sha256(recipe: Recipe) -> str:
    """A hash of the recipe's canonical JSON: every field spelled out, keys sorted. Two
    files that differ only in key order, spacing or spelled-out defaults hash the same."""
    data = recipe.model_dump(mode="json")
    data["steps"] = [_step_data(step) for step in recipe.steps]
    canonical = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def recipe_json_schema() -> dict[str, Any]:
    """The published JSON Schema of a recipe file (CLI-15)."""
    schema = Recipe.model_json_schema()
    for definition in schema["$defs"].values():
        properties = definition.get("properties", {})
        if "op" in properties and "id" in properties:
            definition["required"] = sorted({*definition.get("required", []), "id", "op"})
    return {"$schema": JSON_SCHEMA_DRAFT, **schema}


def skips(recipe: Recipe) -> bool:
    """Whether any step drops failing rows, which needs explicit authorization."""
    return any(
        step.enabled and getattr(step, "on_error", None) is ErrorStrategy.SKIP
        for step in recipe.steps
    )


# Editing. Each function returns a new recipe and checks it again.


def _rebuilt(recipe: Recipe, steps: list[Step]) -> Recipe:
    data = recipe.model_dump(mode="json")
    data["steps"] = [step.model_dump(mode="json") for step in steps]
    return parse_contract(Recipe, data)


def _index(recipe: Recipe, step_id: str) -> int:
    for index, step in enumerate(recipe.steps):
        if step.id == step_id:
            return index
    raise RecipeStepNotFoundError(step_id)


def add_step(recipe: Recipe, step: Step, *, position: int | None = None) -> Recipe:
    """Add ``step`` at ``position`` (counted from 0, clamped to the ends), or last."""
    if any(existing.id == step.id for existing in recipe.steps):
        raise RecipeStepExistsError(step.id)
    steps = list(recipe.steps)
    steps.insert(len(steps) if position is None else max(position, 0), step)
    return _rebuilt(recipe, steps)


def remove_step(recipe: Recipe, step_id: str) -> Recipe:
    steps = list(recipe.steps)
    del steps[_index(recipe, step_id)]
    return _rebuilt(recipe, steps)


def move_step(recipe: Recipe, step_id: str, position: int) -> Recipe:
    """Move a step to ``position`` (counted from 0, clamped to the ends)."""
    steps = list(recipe.steps)
    step = steps.pop(_index(recipe, step_id))
    steps.insert(min(max(position, 0), len(steps)), step)
    return _rebuilt(recipe, steps)


def replace_step(recipe: Recipe, step_id: str, step: Step) -> Recipe:
    """Put ``step`` where ``step_id`` was. Its ID may change, but not to another step's."""
    index = _index(recipe, step_id)
    if step.id != step_id and any(existing.id == step.id for existing in recipe.steps):
        raise RecipeStepExistsError(step.id)
    steps = list(recipe.steps)
    steps[index] = step
    return _rebuilt(recipe, steps)


class RecipeHistory:
    """Whole recipe versions for undo and redo, at most ``MAX_HISTORY`` of them. Undo at
    the oldest version and redo at the newest leave the current version as it is."""

    def __init__(self, recipe: Recipe) -> None:
        self._versions: list[Recipe] = [recipe]
        self._at = 0

    @property
    def current(self) -> Recipe:
        return self._versions[self._at]

    @property
    def can_undo(self) -> bool:
        return self._at > 0

    @property
    def can_redo(self) -> bool:
        return self._at < len(self._versions) - 1

    def record(self, recipe: Recipe) -> Self:
        """Make ``recipe`` the current version; versions that could be redone are dropped."""
        if recipe == self.current:
            return self
        del self._versions[self._at + 1 :]
        self._versions.append(recipe)
        if len(self._versions) > MAX_HISTORY:
            del self._versions[0]
        self._at = len(self._versions) - 1
        return self

    def undo(self) -> Recipe:
        if self.can_undo:
            self._at -= 1
        return self.current

    def redo(self) -> Recipe:
        if self.can_redo:
            self._at += 1
        return self.current


# State.


class RecipeRunRecord(BaseModel):
    """What ``state.sqlite`` keeps about a recipe run: artifact IDs, the recipe's hash, its
    step count and row counts. No recipe ID, step ID, parameter or value."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    output_artifact_id: EntityId
    input_artifact_id: EntityId
    recipe_sha256: Sha256
    step_count: int = Field(ge=1, le=MAX_STEPS)
    rows_in: Count
    rows_out: Count
    rows_quarantined: Count
    rows_skipped: Count
    rows_filtered: Count
    rows_deduplicated: Count = 0
    created_at: AwareDatetime


class RecipeStore(Protocol):
    """The workspace's lock, its scratch folder, its ``recipes/`` folder and its recipe-run
    records."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...
    def save_recipe(self, folder: str, recipe_id: str, text: str) -> None: ...
    def load_recipe(self, folder: str, recipe_id: str) -> str: ...
    def list_recipes(self, folder: str) -> list[str]: ...
    def record_recipe_run(self, folder: str, record: RecipeRunRecord) -> None: ...
    def list_recipe_runs(self, folder: str) -> list[RecipeRunRecord]: ...
