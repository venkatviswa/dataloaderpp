"""Profiling contracts (INT-011, EXP-03 to EXP-06, SPEC §6 and §14).

A profile describes a parsed table column by column: counts, the type the text looks like,
distinct and duplicate counts, lengths, number and date summaries, top values and flags.
Row, null and blank counts are always exact; anything computed on a sample says so, with
the sample size (§14 processing correctness).

A profile may hold record values (top values) only when asked; by default it holds counts,
lengths and aggregates (§6). It is kept only as an artifact inside the workspace.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ProfileOptions(_Contract):
    """How to profile one table."""

    sample_rows: int | None = Field(default=None, ge=1000)
    top_values: int = Field(default=10, ge=0, le=100)
    include_values: bool = False
    high_cardinality_ratio: float = Field(default=0.9, gt=0, le=1)
    #: ``full`` adds numeric summaries, date ranges and top values; ``light`` keeps counts,
    #: types, distinct values, lengths and flags; ``auto`` (INT-052) is light above
    #: ``wide_columns`` columns, so a 300-column table profiles in reasonable time.
    depth: Literal["auto", "full", "light"] = "auto"
    wide_columns: int = Field(default=100, ge=1)


class InferredType(StrEnum):
    """What a text column looks like, narrowest first."""

    EMPTY = "empty"
    BOOLEAN = "boolean"
    INTEGER = "integer"
    DECIMAL = "decimal"
    DATE = "date"
    DATETIME = "datetime"
    TEXT = "text"


class ColumnFlag(StrEnum):
    """Advisory findings (EXP-06); a flag never removes a column."""

    ALL_NULL = "all_null"
    CONSTANT = "constant"
    HIGH_CARDINALITY = "high_cardinality"
    MIXED_FORMAT = "mixed_format"
    CANDIDATE_ID = "candidate_id"


class Method(_Contract):
    """Exact, or computed on a sample of ``sample_size`` rows."""

    kind: Literal["exact", "sampled"]
    sample_size: Count | None = None

    @model_validator(mode="after")
    def _size_matches_kind(self) -> Self:
        if (self.kind == "sampled") != (self.sample_size is not None):
            msg = "A sampled method has a sample size; an exact one has none."
            raise ValueError(msg)
        return self


class NumericSummary(_Contract):
    minimum: float
    maximum: float
    mean: float
    std: float | None
    p25: float
    p50: float
    p75: float


class ValueCount(_Contract):
    """One top value and how often it occurs; present only with include values on."""

    value: str
    count: Count


class ColumnProfile(_Contract):
    name: str
    position: int = Field(ge=1)
    rows: Count
    nulls: Count
    blanks: Count
    inferred_type: InferredType
    type_share: float = Field(ge=0, le=1)
    distinct: Count
    duplicates: Count
    min_length: Count | None = None
    max_length: Count | None = None
    mean_length: float | None = None
    numeric: NumericSummary | None = None
    earliest: str | None = None
    latest: str | None = None
    top_values: tuple[ValueCount, ...] = ()
    flags: tuple[ColumnFlag, ...] = ()
    method: Method


class DatasetProfile(_Contract):
    rows: Count
    duplicate_rows: Count
    columns: tuple[ColumnProfile, ...]
    method: Method
    include_values: bool
    #: The depth used; a profile stored before INT-052 has none and was full.
    depth: Literal["full", "light"] = "full"


# Errors


class ProfileNotATableError(DataLoaderError):
    code = "profile_not_a_table"

    def __init__(self) -> None:
        super().__init__("Only a parsed table can be profiled; import the file first.")


# Port


class ProfileStore(Protocol):
    """The workspace's locked database and its scratch folder."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...
