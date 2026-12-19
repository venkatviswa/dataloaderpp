"""Load settings (INT-034, LDS-01, 02, 03, 04, 05, 08, 10, §9.3, §11.5).

``LoadSettings`` holds every choice about how values are written: assignment rules, the
duplicate-rule header, all-or-none, insert nulls, the source time zone, the date order, the
Bulk CSV options and the batch and job sizes. Each goes into the plan as a ``load.`` pair,
defaults included, so the plan hash records the choice and nothing is sent by default (B3).
This module also builds the request headers and Bulk 2.0 job properties, lists what Bulk 2.0
cannot honour, and holds the serializers' errors, which never carry a record value.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Final, Self

from pydantic import Field, ValidationError, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Mapping, Operation
from dataloaderpp.core.models import _Contract

#: Prefix of every load setting in a plan's settings.
SETTINGS_PREFIX: Final = "load."
#: REST sObject Collections take up to 200 records per request [S5].
MAX_COLLECTIONS_BATCH: Final = 200
#: Bulk 2.0 takes up to 150 MB per job; 100 MB of raw CSV leaves room for base64 [S2].
MAX_BULK_BYTES: Final = 100_000_000
MIN_BULK_BYTES: Final = 64
MAX_BULK_RECORDS: Final = 100_000_000
#: Bulk 2.0 takes ``assignmentRuleId`` for these objects only [S20].
BULK_ASSIGNMENT_OBJECTS: Final = frozenset({"case", "lead"})
#: Bulk 2.0 CSV: this value sets a field to null; an empty value means no change [S22].
BULK_NULL: Final = "#N/A"

AssignmentRuleId = Annotated[str, Field(pattern=r"^01Q[0-9A-Za-z]{12}(?:[0-9A-Za-z]{3})?$")]
#: An IANA time zone name such as ``Europe/London``; engines check it is a known zone.
TimeZoneName = Annotated[
    str, Field(pattern=r"^(?:UTC|[A-Za-z][A-Za-z_]*(?:/[A-Za-z0-9_+-]+){1,2})$", max_length=64)
]


class Assignment(StrEnum):
    """Which assignment rule runs on create and update (LDS-01)."""

    NONE = "none"
    ACTIVE = "active"
    RULE = "rule"


class DateOrder(StrEnum):
    """How a date that is not ISO is read (LDS-04). ISO dates are always read."""

    YMD = "ymd"
    DMY = "dmy"
    MDY = "mdy"


class ColumnDelimiter(StrEnum):
    """Bulk 2.0 ``columnDelimiter`` values (LDS-08)."""

    COMMA = "COMMA"
    PIPE = "PIPE"
    TAB = "TAB"
    SEMICOLON = "SEMICOLON"
    CARET = "CARET"
    BACKQUOTE = "BACKQUOTE"


DELIMITER_CHARS: Final[dict[ColumnDelimiter, str]] = {
    ColumnDelimiter.COMMA: ",",
    ColumnDelimiter.PIPE: "|",
    ColumnDelimiter.TAB: "\t",
    ColumnDelimiter.SEMICOLON: ";",
    ColumnDelimiter.CARET: "^",
    ColumnDelimiter.BACKQUOTE: "`",
}


class LineEnding(StrEnum):
    """Bulk 2.0 ``lineEnding`` values (LDS-08)."""

    LF = "LF"
    CRLF = "CRLF"


LINE_ENDING_CHARS: Final[dict[LineEnding, str]] = {LineEnding.LF: "\n", LineEnding.CRLF: "\r\n"}


class Adapter(StrEnum):
    """The write adapters of the MVP (§9.3)."""

    COLLECTIONS = "collections"
    BULK2 = "bulk2"


class LoadSettingsInvalidError(DataLoaderError):
    code = "load_settings_invalid"

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(
            f"The plan's load setting {name} is missing, unknown or not accepted "
            "(the value is not shown)."
        )


class TimeZoneUnknownError(DataLoaderError):
    code = "time_zone_unknown"

    def __init__(self) -> None:
        super().__init__(
            "The source time zone is not a known IANA zone name, such as Europe/London."
        )


class SerializationMappingError(DataLoaderError):
    code = "serialization_mapping_invalid"

    def __init__(self, reason: str) -> None:
        super().__init__(f"The mapping cannot be serialized: {reason}.")


class SerializationTableError(DataLoaderError):
    code = "serialization_table_invalid"

    def __init__(self) -> None:
        super().__init__("The table has no lineage column first, so it is not a ready table.")


@dataclass(frozen=True, slots=True)
class ValueProblem:
    """Values of one field that failed one check: a count, never the values."""

    field: str
    check: str
    rows: int


class SerializationValueError(DataLoaderError):
    code = "serialization_value_invalid"

    def __init__(self, problems: tuple[ValueProblem, ...]) -> None:
        self.problems = problems
        listed = ", ".join(f"{p.field} {p.check} ({p.rows} rows)" for p in problems)
        super().__init__(
            f"Some values cannot be written as they are: {listed}. Nothing was cut or guessed; "
            "run preflight to see the rows."
        )


class PayloadColumnExcludedError(DataLoaderError):
    code = "payload_column_excluded"

    def __init__(self, field: str) -> None:
        self.field = field
        super().__init__(
            f"The mapping fills {field} from a column marked to stay out of the payload."
        )


class ReferenceUnsupportedError(DataLoaderError):
    code = "reference_unsupported"

    def __init__(self, field: str) -> None:
        self.field = field
        super().__init__(
            f"{field} looks its parent up by a key, but its describe gives no relationship "
            "name to send the key under."
        )


class RowTooLargeForJobError(DataLoaderError):
    code = "row_too_large_for_job"

    def __init__(self) -> None:
        super().__init__(
            "One row is larger than the bytes per job setting allows; raise the setting."
        )


def _flag(value: bool) -> str:
    return "true" if value else "false"


class LoadSettings(_Contract):
    """How a plan writes its values. Every field has a safe default and is sent explicitly."""

    assignment: Assignment = Assignment.NONE
    assignment_rule_id: AssignmentRuleId | None = None
    duplicate_header: bool = False
    allow_save: bool = False
    include_record_details: bool = False
    run_as_current_user: bool = False
    all_or_none: bool = False
    insert_nulls: bool = False
    source_time_zone: TimeZoneName | None = None
    date_order: DateOrder = DateOrder.YMD
    column_delimiter: ColumnDelimiter = ColumnDelimiter.COMMA
    line_ending: LineEnding = LineEnding.LF
    collections_batch_size: int = Field(default=MAX_COLLECTIONS_BATCH, ge=1, le=200)
    bulk_records_per_job: int = Field(default=1_000_000, ge=1, le=MAX_BULK_RECORDS)
    bulk_bytes_per_job: int = Field(default=MAX_BULK_BYTES, ge=MIN_BULK_BYTES, le=MAX_BULK_BYTES)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.assignment is Assignment.RULE) != (self.assignment_rule_id is not None):
            raise ValueError("a named assignment rule needs its ID, and only then")
        options = (self.allow_save, self.include_record_details, self.run_as_current_user)
        if any(options) and not self.duplicate_header:
            raise ValueError("duplicate rule options need duplicate_header")
        return self

    def to_plan_settings(self) -> tuple[tuple[str, str], ...]:
        """Every setting as a ``load.<name>`` pair, defaults included."""
        pairs: list[tuple[str, str]] = []
        for name, value in self.model_dump(mode="json").items():
            if isinstance(value, bool):
                text = _flag(value)
            elif value is None:
                text = ""
            else:
                text = str(value)
            pairs.append((SETTINGS_PREFIX + name, text))
        return tuple(pairs)

    @classmethod
    def from_plan_settings(cls, pairs: Iterable[tuple[str, str]]) -> LoadSettings:
        """Read the ``load.`` pairs back; other keys are ignored. Every field must be there."""
        given = {
            name.removeprefix(SETTINGS_PREFIX): value
            for name, value in pairs
            if name.startswith(SETTINGS_PREFIX)
        }
        for name in given:
            if name not in cls.model_fields:
                raise LoadSettingsInvalidError(SETTINGS_PREFIX + name)
        for name in cls.model_fields:
            if name not in given:
                raise LoadSettingsInvalidError(SETTINGS_PREFIX + name)
        data = {name: (None if value == "" else value) for name, value in given.items()}
        try:
            return cls.model_validate(data)
        except ValidationError as error:
            first = error.errors(include_input=False, include_url=False)[0]["loc"]
            name = str(first[0]) if first else "settings"
            raise LoadSettingsInvalidError(SETTINGS_PREFIX + name) from None

    def summary_lines(self) -> tuple[str, ...]:
        """The settings in plain words, for the plan screen and ``dlpp plan show``."""
        assignment = {
            Assignment.NONE: "not run (Sforce-Auto-Assign: FALSE)",
            Assignment.ACTIVE: "the active rule runs (Sforce-Auto-Assign: TRUE)",
            Assignment.RULE: f"rule {self.assignment_rule_id} runs",
        }[self.assignment]
        if self.duplicate_header:
            duplicates = (
                f"allow save on alert {_yes(self.allow_save)}; include record details "
                f"{_yes(self.include_record_details)}; run as current user "
                f"{_yes(self.run_as_current_user)}"
            )
        else:
            duplicates = "the org's own settings (no header sent)"
        zone = (
            f"read as {self.source_time_zone}; a local time that happens twice or never is flagged"
            if self.source_time_zone
            else "refused"
        )
        dates = {
            DateOrder.YMD: "year-month-day only (2026-12-31)",
            DateOrder.DMY: "ISO, or day-first (31/12/2026)",
            DateOrder.MDY: "ISO, or month-first (12/31/2026)",
        }[self.date_order]
        return (
            f"Assignment rules: {assignment}.",
            f"Duplicate rules: {duplicates}.",
            "All or none: "
            + (
                "on; one failed record undoes its whole request."
                if self.all_or_none
                else "off; a failed record does not undo the others in its request."
            ),
            "Blank values: "
            + (
                "clear the fields marked to clear (insert nulls on); other blanks are no change."
                if self.insert_nulls
                else "no change (insert nulls off)."
            ),
            f"Times without a zone: {zone}.",
            f"Dates: {dates}.",
            f"Collections: up to {self.collections_batch_size} records per request.",
            f"Bulk CSV: {self.column_delimiter.value.lower()} delimiter, "
            f"{self.line_ending.value} line endings; up to {self.bulk_records_per_job:,} records "
            f"and {self.bulk_bytes_per_job:,} bytes per job; a bigger load goes as parts, "
            "one Bulk job each, one after another.",
        )


def _yes(value: bool) -> str:
    return "yes" if value else "no"


def collections_headers(settings: LoadSettings) -> tuple[tuple[str, str], ...]:
    """REST request headers. ``Sforce-Auto-Assign`` is always sent, since REST runs the
    active rule when it is omitted [S19]."""
    assign = {
        Assignment.NONE: "FALSE",
        Assignment.ACTIVE: "TRUE",
        Assignment.RULE: settings.assignment_rule_id or "",
    }[settings.assignment]
    headers = [("Sforce-Auto-Assign", assign)]
    if settings.duplicate_header:
        headers.append(
            (
                "Sforce-Duplicate-Rule-Header",
                f"allowSave={_flag(settings.allow_save)}; "
                f"includeRecordDetails={_flag(settings.include_record_details)}; "
                f"runAsCurrentUser={_flag(settings.run_as_current_user)}",
            )
        )
    return tuple(headers)


def bulk_job_properties(mapping: Mapping, settings: LoadSettings) -> dict[str, str]:
    """The Bulk 2.0 job definition for ``mapping`` [S20]."""
    props = {
        "object": mapping.object,
        "operation": mapping.operation.value,
        "contentType": "CSV",
        "columnDelimiter": settings.column_delimiter.value,
        "lineEnding": settings.line_ending.value,
    }
    if mapping.operation is Operation.UPSERT and mapping.external_id_field:
        props["externalIdFieldName"] = mapping.external_id_field
    if (
        settings.assignment is Assignment.RULE
        and settings.assignment_rule_id
        and mapping.object.lower() in BULK_ASSIGNMENT_OBJECTS
    ):
        props["assignmentRuleId"] = settings.assignment_rule_id
    return props


class AdapterGap(_Contract):
    """A setting an adapter cannot honour. The router shows it as a warning (INT-035)."""

    code: str
    message: str


def adapter_gaps(
    settings: LoadSettings, adapter: Adapter, object_name: str
) -> tuple[AdapterGap, ...]:
    """What ``adapter`` cannot do of ``settings`` for ``object_name``."""
    if adapter is not Adapter.BULK2:
        return ()
    gaps: list[AdapterGap] = []
    if settings.duplicate_header:
        gaps.append(
            AdapterGap(
                code="duplicate_rules_not_on_bulk",
                message="Bulk 2.0 has no duplicate-rule header; duplicate rules run as the org "
                "has them set.",
            )
        )
    if settings.assignment is Assignment.ACTIVE:
        gaps.append(
            AdapterGap(
                code="assignment_active_not_on_bulk",
                message="Bulk 2.0 needs an assignment rule ID; the active rule is not run.",
            )
        )
    if (
        settings.assignment is Assignment.RULE
        and object_name.lower() not in BULK_ASSIGNMENT_OBJECTS
    ):
        gaps.append(
            AdapterGap(
                code="assignment_rule_object_not_on_bulk",
                message="Bulk 2.0 runs an assignment rule for Case and Lead only; the rule is "
                "not run.",
            )
        )
    return tuple(gaps)


__all__ = [
    "BULK_NULL",
    "DELIMITER_CHARS",
    "LINE_ENDING_CHARS",
    "MAX_BULK_BYTES",
    "MAX_COLLECTIONS_BATCH",
    "SETTINGS_PREFIX",
    "Adapter",
    "AdapterGap",
    "Assignment",
    "AssignmentRuleId",
    "ColumnDelimiter",
    "DateOrder",
    "LineEnding",
    "LoadSettings",
    "LoadSettingsInvalidError",
    "PayloadColumnExcludedError",
    "ReferenceUnsupportedError",
    "RowTooLargeForJobError",
    "SerializationMappingError",
    "SerializationTableError",
    "SerializationValueError",
    "TimeZoneName",
    "TimeZoneUnknownError",
    "ValueProblem",
    "adapter_gaps",
    "bulk_job_properties",
    "collections_headers",
]
