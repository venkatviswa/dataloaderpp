"""Transform operations (INT-015, PREP-01 to 03, PREP-05; INT-017, PREP-04; SPEC §7.2).

Each operation is a typed command with a version, the columns it reads and writes, its
parameters and, where a value can fail to convert, an error strategy: ``block`` (the
default) refuses the whole run, ``quarantine`` moves failing rows to a second table with a
reason, and ``skip`` drops them, only when the caller explicitly authorizes it.

An operation's own parameters (fill values, maps, patterns) can be record values, so they
are kept only inside the workspace: state and logs hold the operation's name, version and a
hash of its JSON.
"""

from __future__ import annotations

import re
from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, ClassVar, Final, Literal, Protocol, Self

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count, EntityId, Sha256

LINEAGE_NAME: Final = "__dlpp_row"
RESERVED_PREFIX: Final = "__dlpp_"
_ZONE = re.compile(r"^(UTC|[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){1,2})$")
_OFFSET = re.compile(r"%[:#]?z")


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


def is_reserved_name(name: str) -> bool:
    """True for a name DataLoader++ keeps for its own columns: anything starting
    ``__dlpp_``, in any case, because DuckDB compares column names without case."""
    return name.casefold().startswith(RESERVED_PREFIX)


def _column_name(name: str) -> str:
    if is_reserved_name(name):
        raise ValueError("names starting __dlpp_ are kept for DataLoader++'s own columns")
    return name


def _pattern(pattern: str) -> str:
    try:
        re.compile(pattern)
    except re.error:
        raise ValueError("not a valid regular expression") from None
    return pattern


def _zone(name: str) -> str:
    if not _ZONE.fullmatch(name):
        raise ValueError("not an IANA time zone name")
    return name


def _format(fmt: str) -> str:
    if "%" not in fmt:
        raise ValueError("a format needs at least one % directive")
    return fmt


def _unique(names: list[str]) -> list[str]:
    if len(set(names)) != len(names):
        raise ValueError("names must be unique")
    return names


ColumnName = Annotated[str, Field(min_length=1, max_length=255), AfterValidator(_column_name)]
#: The most survivors one duplicate step can hold picked by hand.
MAX_KEEP_ROWS: Final = 10_000


def _unique_rows(rows: tuple[int, ...]) -> tuple[int, ...]:
    if len(set(rows)) != len(rows):
        raise ValueError("picked rows must be unique")
    return rows


Columns = Annotated[list[ColumnName], Field(min_length=1, max_length=1000), AfterValidator(_unique)]
Pattern = Annotated[str, Field(min_length=1, max_length=1000), AfterValidator(_pattern)]
Zone = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_zone)]
Format = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_format)]
Formats = Annotated[list[Format], Field(min_length=1, max_length=20)]
Scale = Annotated[int, Field(ge=0, le=18)]


class ErrorStrategy(StrEnum):
    """What happens to a value that cannot be converted (§7.2)."""

    BLOCK = "block"
    QUARANTINE = "quarantine"
    SKIP = "skip"


class _Operation(_Contract):
    version: Literal[1] = 1


class _Failing(_Operation):
    on_error: ErrorStrategy = ErrorStrategy.BLOCK


# PREP-01 text


class Trim(_Operation):
    op: Literal["trim"] = "trim"
    columns: Columns


class CollapseWhitespace(_Operation):
    """Trim, then turn every run of whitespace into one space."""

    op: Literal["collapse_whitespace"] = "collapse_whitespace"
    columns: Columns


class ChangeCase(_Operation):
    op: Literal["change_case"] = "change_case"
    columns: Columns
    case: Literal["upper", "lower", "title"]


class Replace(_Operation):
    """Replace every literal occurrence of ``find``."""

    op: Literal["replace"] = "replace"
    columns: Columns
    find: str = Field(min_length=1, max_length=1000)
    replace_with: str = Field(max_length=1000)


class RegexReplace(_Operation):
    op: Literal["regex_replace"] = "regex_replace"
    columns: Columns
    pattern: Pattern
    replace_with: str = Field(max_length=1000)


class Split(_Operation):
    """Split one column into named new columns; extra pieces stay in the last one."""

    op: Literal["split"] = "split"
    column: ColumnName
    into: Annotated[list[ColumnName], Field(min_length=2, max_length=100), AfterValidator(_unique)]
    separator: str = Field(min_length=1, max_length=100)


class Concatenate(_Operation):
    """Join columns into a new one. ``skip`` leaves nulls out; ``null`` makes any null
    give null. All inputs null always gives null."""

    op: Literal["concatenate"] = "concatenate"
    columns: Annotated[
        list[ColumnName], Field(min_length=2, max_length=100), AfterValidator(_unique)
    ]
    into: ColumnName
    separator: str = Field(default="", max_length=100)
    nulls: Literal["skip", "null"] = "skip"


# PREP-02 columns


class Rename(_Operation):
    op: Literal["rename"] = "rename"
    mapping: Annotated[dict[ColumnName, ColumnName], Field(min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def _targets_unique(self) -> Self:
        _unique(list(self.mapping.values()))
        return self


class Reorder(_Operation):
    """Put the listed columns first, in this order; the rest keep their order after them."""

    op: Literal["reorder"] = "reorder"
    columns: Columns


class Exclude(_Operation):
    """Drop columns from the new table (export omission is ``exclude_from_payload``)."""

    op: Literal["exclude"] = "exclude"
    columns: Columns


class DeriveCopy(_Operation):
    """Copy a column under a new name, placed right after it."""

    op: Literal["derive_copy"] = "derive_copy"
    column: ColumnName
    into: ColumnName


_DEFAULT_TRUE: Final = ("true", "yes", "1")
_DEFAULT_FALSE: Final = ("false", "no", "0")


class Cast(_Failing):
    """Convert columns to a type. Text is trimmed first; a decimal is never rounded."""

    op: Literal["cast"] = "cast"
    columns: Columns
    to: Literal["text", "integer", "decimal", "boolean"]
    scale: Scale | None = None
    true_values: Annotated[list[str], Field(min_length=1, max_length=20)] = list(_DEFAULT_TRUE)
    false_values: Annotated[list[str], Field(min_length=1, max_length=20)] = list(_DEFAULT_FALSE)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.to == "decimal":
            if self.scale is None:
                object.__setattr__(self, "scale", 2)
        elif self.scale is not None:
            raise ValueError("scale applies only to decimal")
        truthy = {v.strip().lower() for v in self.true_values}
        falsy = {v.strip().lower() for v in self.false_values}
        if truthy & falsy or "" in truthy | falsy:
            raise ValueError("true and false spellings must differ and not be blank")
        return self


# PREP-03 blanks, fills, filters


class BlankToNull(_Operation):
    """Empty or whitespace-only text becomes null."""

    op: Literal["blank_to_null"] = "blank_to_null"
    columns: Columns


class FillNull(_Operation):
    """Fill nulls with a value, converted to the column's type."""

    op: Literal["fill_null"] = "fill_null"
    columns: Columns
    value: str = Field(max_length=10_000)


ConditionTest = Literal[
    "is_null",
    "not_null",
    "is_blank",
    "not_blank",
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "starts_with",
    "ends_with",
    "is_one_of",
    "matches",
    "not_matches",
]
NO_VALUE_TESTS = frozenset({"is_null", "not_null", "is_blank", "not_blank"})


def one_of_items(value: str) -> tuple[str, ...]:
    """The values of an "is one of" test: split on commas, trimmed, empty items dropped."""
    return tuple(item for item in (part.strip() for part in value.split(",")) if item)


class Condition(_Contract):
    """One test on one column (INT-091). Blank means null or only spaces; contains, starts
    with and ends with compare plain text, not a pattern."""

    column: ColumnName
    test: ConditionTest
    value: str | None = Field(default=None, max_length=10_000)

    @model_validator(mode="after")
    def _check(self) -> Self:
        needs_value = self.test not in NO_VALUE_TESTS
        if needs_value != (self.value is not None):
            raise ValueError("this test needs a value; the null and blank tests take none")
        if self.test in ("matches", "not_matches") and self.value is not None:
            _pattern(self.value)
        if self.test == "is_one_of" and not one_of_items(self.value or ""):
            raise ValueError("is one of needs at least one value")
        return self


class FilterRows(_Operation):
    """Keep (or drop) rows where all (or any) conditions hold. A null never equals, contains
    or matches anything. With ``ignore_case`` upper and lower case count as the same."""

    op: Literal["filter_rows"] = "filter_rows"
    conditions: Annotated[list[Condition], Field(min_length=1, max_length=50)]
    join: Literal["all", "any"] = "all"
    keep: bool = True
    ignore_case: bool = False


# PREP-05 dates, zones, decimals, maps


class ParseDate(_Failing):
    op: Literal["parse_date"] = "parse_date"
    columns: Columns
    formats: Formats


class ParseDatetime(_Failing):
    """Read date-times in the given formats; the result is UTC. Formats without an offset
    need ``source_zone``: the laptop's zone is never assumed (LDS-04). A local time that
    does not exist, or happens twice, at a DST change is a failure."""

    op: Literal["parse_datetime"] = "parse_datetime"
    columns: Columns
    formats: Formats
    source_zone: Zone | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        offsets = {bool(_OFFSET.search(fmt)) for fmt in self.formats}
        if len(offsets) > 1:
            raise ValueError("formats must all carry an offset or none")
        if offsets == {False} and self.source_zone is None:
            raise ValueError("a format without an offset needs a source time zone")
        return self

    @property
    def has_offset(self) -> bool:
        return bool(_OFFSET.search(self.formats[0]))


class ConvertTimeZone(_Operation):
    """Show date-time columns in another zone; the instant is unchanged."""

    op: Literal["convert_time_zone"] = "convert_time_zone"
    columns: Columns
    to_zone: Zone


class ParseDecimal(_Failing):
    """Read decimals written with a comma or a dot; more places than ``scale`` is a
    failure, never rounded."""

    op: Literal["parse_decimal"] = "parse_decimal"
    columns: Columns
    decimal_separator: Literal[".", ","] = "."
    grouping_separator: Literal["", ",", ".", " ", "'"] = ""
    scale: Scale = 2

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.decimal_separator == self.grouping_separator:
            raise ValueError("decimal and grouping separators must differ")
        return self


class MapValues(_Failing):
    """Replace exact values. Unmapped values are kept, made null or treated as failures."""

    op: Literal["map_values"] = "map_values"
    columns: Columns
    mapping: Annotated[dict[str, str | None], Field(min_length=1, max_length=10_000)]
    unmapped: Literal["keep", "null", "error"] = "keep"

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.unmapped != "error" and self.on_error is not ErrorStrategy.BLOCK:
            raise ValueError("an error strategy applies only when unmapped values are errors")
        return self


# SPEC §7.2 emails (INT-092)


class NormalizeEmail(_Failing):
    """Check emails (INT-092, SPEC §7.2): trim each address and lowercase the part after
    the @, or the whole address when picked, and find bad ones. A bad address is a
    failure (``if_bad`` "error", handled by ``on_error``) or is cleared and the row kept
    (``if_bad`` "clear"). A blank value is left as it is."""

    op: Literal["normalize_email"] = "normalize_email"
    columns: Columns
    lowercase: Literal["domain", "whole"] = "domain"
    if_bad: Literal["error", "clear"] = "error"

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.if_bad == "clear" and self.on_error is not ErrorStrategy.BLOCK:
            raise ValueError("clearing a bad address takes no error choice")
        return self


# PREP-04 exact duplicates


class DeduplicateExact(_Operation):
    """Remove identical copies of a row. ``keys`` names the business key columns; none
    means the whole row is the key. Rows that share a key but differ elsewhere are a
    conflict: ``block`` refuses the run, ``quarantine`` sets the whole group aside and
    ``keep_survivor`` keeps the row ``survivor`` picks and sets aside the rows that differ
    from it. Ties go to the earliest row, so the result is deterministic (§7.1).

    ``keep_rows`` holds survivors picked by hand on the Prepare screen (INT-018), as row
    numbers so the recipe holds no record value: a conflicting group with a picked row
    keeps it and sets aside the rows that differ from it, whatever ``on_conflict`` says;
    groups without a pick follow ``on_conflict``. A pick outside any conflicting group
    changes nothing."""

    op: Literal["deduplicate_exact"] = "deduplicate_exact"
    keys: Columns | None = None
    survivor: Literal["first", "last", "latest_by", "earliest_by", "most_complete"] = "first"
    order_by: ColumnName | None = None
    on_conflict: Literal["block", "quarantine", "keep_survivor"] = "block"
    keep_rows: (
        Annotated[
            tuple[Annotated[int, Field(ge=1)], ...],
            Field(min_length=1, max_length=MAX_KEEP_ROWS),
            AfterValidator(_unique_rows),
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        ordered = self.survivor in {"latest_by", "earliest_by"}
        if ordered and self.order_by is None:
            raise ValueError("this survivor rule needs order_by")
        if not ordered and self.order_by is not None:
            raise ValueError("order_by applies only to latest_by and earliest_by")
        return self


# §2 privacy row and PRV-06: whole fields (INT-019)


class NullColumns(_Operation):
    """Every value in the listed columns becomes null; the columns and their types stay.
    Dropping a whole column is ``exclude``."""

    op: Literal["null_columns"] = "null_columns"
    columns: Columns


class ExcludeFromPayload(_Operation):
    """Mark columns to be left out of every export. The table is unchanged, so the column
    can still be used for matching and lineage (§7.2). Columns made from a marked column
    later are marked too."""

    op: Literal["exclude_from_payload"] = "exclude_from_payload"
    columns: Columns


Operation = Annotated[
    Trim
    | CollapseWhitespace
    | ChangeCase
    | Replace
    | RegexReplace
    | Split
    | Concatenate
    | Rename
    | Reorder
    | Exclude
    | DeriveCopy
    | Cast
    | BlankToNull
    | FillNull
    | FilterRows
    | ParseDate
    | ParseDatetime
    | ConvertTimeZone
    | ParseDecimal
    | MapValues
    | NormalizeEmail
    | DeduplicateExact
    | NullColumns
    | ExcludeFromPayload,
    Field(discriminator="op"),
]

_CLASSES: Final[tuple[type[_Operation], ...]] = (
    Trim,
    CollapseWhitespace,
    ChangeCase,
    Replace,
    RegexReplace,
    Split,
    Concatenate,
    Rename,
    Reorder,
    Exclude,
    DeriveCopy,
    Cast,
    BlankToNull,
    FillNull,
    FilterRows,
    ParseDate,
    ParseDatetime,
    ConvertTimeZone,
    ParseDecimal,
    MapValues,
    NormalizeEmail,
    DeduplicateExact,
    NullColumns,
    ExcludeFromPayload,
)
OPERATION_NAMES: Final[tuple[str, ...]] = tuple(
    str(cls.model_fields["op"].default) for cls in _CLASSES
)
_FAILING: Final = frozenset(
    str(cls.model_fields["op"].default) for cls in _CLASSES if issubclass(cls, _Failing)
)


def can_fail(name: str) -> bool:
    """Whether the named operation takes an error strategy."""
    return name in _FAILING


class TransformResult(_Contract):
    """Counts for one run. ``cells_changed`` counts cells in existing columns whose text
    form changed, plus non-null cells in new columns. ``rows_deduplicated`` counts identical
    copies removed (INT-017)."""

    rows_in: Count
    rows_out: Count
    rows_quarantined: Count
    rows_skipped: Count
    rows_filtered: Count
    rows_deduplicated: Count = 0
    cells_changed: Count

    @model_validator(mode="after")
    def _adds_up(self) -> Self:
        gone = (
            self.rows_quarantined + self.rows_skipped + self.rows_filtered + self.rows_deduplicated
        )
        if self.rows_out + gone != self.rows_in:
            raise ValueError("row counts do not add up")
        return self


class TransformRecord(_Contract):
    """What ``state.sqlite`` keeps about a run: IDs, the operation's name and version, a
    hash of its JSON, the strategy and counts. No parameter, column name or value."""

    output_artifact_id: EntityId
    input_artifact_id: EntityId
    quarantine_artifact_id: EntityId | None
    operation: str = Field(min_length=1, max_length=64)
    operation_version: int = Field(ge=1)
    operation_sha256: Sha256
    on_error: ErrorStrategy | None
    rows_in: Count
    rows_out: Count
    rows_quarantined: Count
    rows_skipped: Count
    rows_filtered: Count
    rows_deduplicated: Count = 0
    created_at: AwareDatetime


# Errors. Messages never hold a value, a parameter or a column name; a column name the user
# typed is kept on the error as ``column`` for the caller to show.


class _ColumnError(DataLoaderError):
    _message: ClassVar[str] = ""

    def __init__(self, column: str) -> None:
        super().__init__(self._message)
        self.column = column


class TransformColumnMissingError(_ColumnError):
    code = "transform_column_missing"
    _message = "A column the operation names is not in the table."


class TransformColumnExistsError(_ColumnError):
    code = "transform_column_exists"
    _message = "A new column the operation names is already in the table."


class TransformColumnTypeError(_ColumnError):
    code = "transform_column_type"
    _message = "A column the operation names has the wrong type for it."


class TransformFillTypeError(_ColumnError):
    code = "transform_fill_type"
    _message = "The fill value cannot be converted to the column's type."


class TransformBadZoneError(DataLoaderError):
    code = "transform_bad_zone"

    def __init__(self) -> None:
        super().__init__("A time zone in the operation is not in the time zone database.")


class TransformBadPatternError(DataLoaderError):
    code = "transform_bad_pattern"

    def __init__(self) -> None:
        super().__init__("A pattern in the operation is not supported by the engine.")


class TransformNotATableError(DataLoaderError):
    code = "transform_not_a_table"

    def __init__(self) -> None:
        super().__init__("Only a parsed or transformed table can be transformed.")


class TransformSkipNotAuthorizedError(DataLoaderError):
    code = "transform_skip_not_authorized"

    def __init__(self) -> None:
        super().__init__("Skipping failing rows needs explicit authorization.")


class TransformBlockedError(DataLoaderError):
    """Some values failed and the strategy is ``block``; nothing was written. ``rows``
    holds up to 10 lineage row numbers, never values."""

    code = "transform_blocked"

    def __init__(self, count: int, rows: list[int]) -> None:
        super().__init__(
            f"{count} row(s) have values the operation cannot convert; nothing was written."
        )
        self.count = count
        self.rows = rows[:10]


class TransformDuplicateConflictError(TransformBlockedError):
    """Rows share a key but differ elsewhere and the strategy is ``block``; nothing was
    written. ``count`` is the number of rows in conflicting groups; ``rows`` holds up to 10
    of their lineage row numbers, never a key or value."""

    code = "transform_duplicate_conflict"

    def __init__(self, count: int, rows: list[int]) -> None:
        DataLoaderError.__init__(
            self,
            f"{count} row(s) share a key with rows that hold different values; "
            "nothing was written.",
        )
        self.count = count
        self.rows = rows[:10]


class TransformDuplicateCheckError(DataLoaderError):
    """Two rows that differ looked like copies (their row hashes matched) when every copy
    was compared value by value with the row kept (INT-053); nothing was written. This
    should never happen in practice; the check makes sure no row is lost if it does."""

    code = "transform_duplicate_check"

    def __init__(self) -> None:
        super().__init__(
            "Two different rows looked like copies of each other; nothing was written."
        )


class TransformStore(Protocol):
    """The workspace's lock, its scratch folder and its transform records."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def scratch(self, folder: str) -> Path: ...
    def record_transform(self, folder: str, record: TransformRecord) -> None: ...
    def list_transforms(self, folder: str) -> list[TransformRecord]: ...
