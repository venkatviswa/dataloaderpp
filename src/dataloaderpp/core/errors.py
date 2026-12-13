"""Typed errors (INT-005).

Every error carries a stable ``code`` and a message written by the author, never built
from input data, so an error can be logged or shown without leaking a secret or a record
value (§13 Logging: no plaintext exception bodies).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from pydantic import BaseModel, ValidationError


class DataLoaderError(Exception):
    """Base for every DataLoader++ error. ``message`` must not contain input values."""

    code: ClassVar[str] = "dataloader_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class FieldProblem:
    """One failed check: where it failed and Pydantic's error type, never the input."""

    loc: tuple[str | int, ...]
    type: str


class ContractError(DataLoaderError):
    """Data did not match a contract. Holds field locations and error types only."""

    code: ClassVar[str] = "contract_invalid"

    def __init__(self, model: str, problems: tuple[FieldProblem, ...]) -> None:
        fields = ", ".join(".".join(str(part) for part in p.loc) or "<root>" for p in problems)
        super().__init__(f"{model} failed validation: {len(problems)} problem(s) at {fields}.")
        self.model = model
        self.problems = problems


class InvalidTransitionError(DataLoaderError):
    """A job was asked to move between states the §11.2 table does not connect."""

    code: ClassVar[str] = "job_transition_invalid"

    def __init__(self, current: str, requested: str) -> None:
        super().__init__(f"A job in state {current} cannot move to {requested}.")
        self.current = current
        self.requested = requested


class ApprovalMismatchError(DataLoaderError):
    """A write was attempted without an approval bound to the exact plan hash (CLI-05)."""

    code: ClassVar[str] = "approval_mismatch"


def _problem(error: dict[str, object]) -> FieldProblem:
    kind = str(error["type"])
    raw_loc = error["loc"]
    loc: tuple[str | int, ...] = (
        tuple(part for part in raw_loc if isinstance(part, str | int))
        if isinstance(raw_loc, tuple)
        else ()
    )
    if kind == "extra_forbidden" and loc:
        # The unexpected key name comes from the input, so it is not shown.
        loc = (*loc[:-1], "<extra>")
    return FieldProblem(loc=loc, type=kind)


def parse_contract[M: BaseModel](model: type[M], data: object) -> M:
    """Validate ``data`` as ``model``; raise ContractError with no input values on failure."""
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = tuple(
            _problem(dict(item)) for item in error.errors(include_input=False, include_url=False)
        )
        raise ContractError(model.__name__, problems) from None
