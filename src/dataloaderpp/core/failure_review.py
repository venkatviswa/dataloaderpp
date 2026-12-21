"""Review a finished job's failures in the Load Advisor (INT-131, §11.8, ADV-05, ADV-07).

A job's failed, rolled-back and unprocessed rows are grouped by Salesforce's error code and
the field names its error gave, with the row count, the share of failed rows and the input
row numbers. Each group gets one fix suggestion from a fixed rule table, with a rule ID
(ADV-07): a recipe step, a mapping change, a missing parent or owner, automation in the
org, a record lock, access, or retry as is. A code the table doesn't know gets "No rule
for this error yet", never a guess. Groups never use the text of Salesforce's message,
since it can quote record values.

A ``FailureSummary`` is what the optional past-failure warnings keep for a job: its object
and operation, error codes, field names and counts, the job ID and the date. No value and
no row number. The Advisor's next scenario for the same object and operation adds a warning
line that cites the job.

Nothing here reads a file, the network or a clock; it is the same for the same rows.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Protocol

from pydantic import AwareDatetime, Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count, EntityId, Operation, _Contract
from dataloaderpp.core.reconcile import Reconciliation, RowOutcome
from dataloaderpp.core.schema import ApiName

#: The code a row Salesforce never processed is grouped under (as in saved failures).
UNPROCESSED_CODE: Final = "UNPROCESSED"
#: The code a rolled-back row with no error of its own is grouped under.
ROLLED_BACK_CODE: Final = "ROLLED_BACK"
#: The code a failed row whose result gave no error code is grouped under.
NO_CODE: Final = "NO_CODE"
#: How many groups a kept summary holds, largest first.
SUMMARY_GROUPS: Final = 10
#: The rule set's version, shown on the Advisor's status line.
RULES_VERSION: Final = "Advisor rules v1"
NO_RULE: Final = "No rule for this error yet."

_GROUP_CODE: Final = r"^[A-Z][A-Z0-9_]{0,79}$"


class FailureReviewNotEndedError(DataLoaderError):
    code: ClassVar[str] = "review_not_ended"

    def __init__(self) -> None:
        super().__init__("The job hasn't finished, so there are no failures to review yet.")


class FailureReviewPartError(DataLoaderError):
    code: ClassVar[str] = "review_job_part"

    def __init__(self, parent_id: str) -> None:
        super().__init__(
            f"This job is one part of a larger load; review the whole load from job "
            f"{parent_id}, which joins every part."
        )


class FailureReviewNothingError(DataLoaderError):
    code: ClassVar[str] = "review_no_failures"

    def __init__(self) -> None:
        super().__init__("Every row of this job was saved, so there are no failures to review.")


class FailureGrouping(StrEnum):
    """How failed rows are grouped: by error code and field, or by error code only."""

    CODE_AND_FIELD = "code_and_field"
    CODE = "code"


class FixKind(StrEnum):
    """The kind of fix a rule suggests (ADV-07)."""

    RECIPE = "recipe"
    MAPPING = "mapping"
    PARENT = "parent"
    OWNER = "owner"
    AUTOMATION = "automation"
    LOCK = "lock"
    ACCESS = "access"
    DUPLICATE = "duplicate"
    DELETED = "deleted"
    RETRY = "retry"
    NONE = "none"


_KIND_WORDS: Final = {
    FixKind.RECIPE: "Recipe step",
    FixKind.MAPPING: "Mapping",
    FixKind.PARENT: "Missing parent",
    FixKind.OWNER: "Owner",
    FixKind.AUTOMATION: "Automation in the org",
    FixKind.LOCK: "Record lock",
    FixKind.ACCESS: "Access",
    FixKind.DUPLICATE: "Duplicates",
    FixKind.DELETED: "Deleted record",
    FixKind.RETRY: "Retry as is",
    FixKind.NONE: "No rule",
}


def kind_words(kind: FixKind) -> str:
    """The plain words for a kind of fix, as the review's suggestions open."""
    return _KIND_WORDS[kind]


@dataclass(frozen=True, slots=True)
class FixRule:
    """One rule of the table: its ID, kind, a short label for the CLI and its words."""

    id: str
    kind: FixKind
    short: str
    text: str


class FailureGroup(_Contract):
    """Rows that failed with one code (on one field, when grouped by field)."""

    code: Annotated[str, Field(pattern=_GROUP_CODE)]
    field: ApiName | None = None
    rows: Annotated[int, Field(ge=1)]
    share: Annotated[float, Field(ge=0, le=1)]
    input_rows: Annotated[tuple[Annotated[int, Field(ge=1)], ...], Field(min_length=1)]
    rule_id: str | None = None
    kind: FixKind = FixKind.NONE
    short: str = ""
    suggestion: str

    @property
    def percent(self) -> int:
        """The share as a whole percent, rounded half up."""
        return int(self.share * 100 + 0.5)


class FailureReview(_Contract):
    """A finished job's failures, grouped, with a fix suggestion per group."""

    job_id: EntityId
    object: ApiName
    operation: Operation
    environment: str = ""
    parts: Count = 0
    rows: Count
    failed: Count
    grouping: FailureGrouping = FailureGrouping.CODE_AND_FIELD
    rules_version: str = RULES_VERSION
    groups: tuple[FailureGroup, ...]

    @property
    def with_rule(self) -> int:
        return sum(1 for group in self.groups if group.rule_id is not None)

    def group(self, code: str, field: str | None) -> FailureGroup:
        """The group for ``code`` and ``field``, or KeyError."""
        for found in self.groups:
            if found.code == code and found.field == field:
                return found
        raise KeyError(code)


class SummaryGroup(_Contract):
    code: Annotated[str, Field(pattern=_GROUP_CODE)]
    field: ApiName | None = None
    rows: Annotated[int, Field(ge=1)]


class FailureSummary(_Contract):
    """What past-failure warnings keep for a job: no value and no row number."""

    job_id: EntityId
    object: ApiName
    operation: Operation
    environment: Annotated[str, Field(max_length=120)] = ""
    finished_at: AwareDatetime
    failed: Annotated[int, Field(ge=1)]
    groups: Annotated[tuple[SummaryGroup, ...], Field(min_length=1, max_length=SUMMARY_GROUPS)]


class FailureSummaryStore(Protocol):
    """Where a workspace keeps its failure summaries (state table V14)."""

    def record_failure_summary(self, folder: str, summary: FailureSummary) -> None: ...

    def failure_summaries(self, folder: str) -> list[FailureSummary]: ...

    def clear_failure_summaries(self, folder: str) -> int: ...


# The rule table (ADV-07).


def _parent_of(field: str) -> str | None:
    """The parent a standard lookup field names (``AccountId`` is Account), or None."""
    if field.endswith("Id") and len(field) > 2 and field != "OwnerId":
        return field[:-2]
    return None


def _is_lookup(field: str | None) -> bool:
    return field is not None and (
        (field.endswith("Id") and len(field) > 2 and field != "OwnerId") or field.endswith("__c")
    )


def _on(field: str | None) -> str:
    return field if field is not None else "the field Salesforce names on the Errors tab"


def _rule(rule_id: str, kind: FixKind, short: str, text: str) -> tuple[str, FixKind, str, str]:
    return (rule_id, kind, short, text)


#: Rules that need only the code; ``{field}`` is the group's field (ADV-07).
_BY_CODE: Final[dict[str, tuple[str, FixKind, str, str]]] = {
    "INVALID_EMAIL_ADDRESS": _rule(
        "FIX-EMAIL",
        FixKind.RECIPE,
        "Recipe step: Check emails",
        "Recipe step. Add Check emails on Prepare, then fix or drop the rows it flags.",
    ),
    "INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST": _rule(
        "FIX-PICKLIST",
        FixKind.RECIPE,
        "Recipe step: picklist values",
        "Recipe step. Change the values in {field} to ones the picklist allows, on Prepare.",
    ),
    "STRING_TOO_LONG": _rule(
        "FIX-LENGTH",
        FixKind.RECIPE,
        "Recipe step: shorten values",
        "Recipe step. Shorten the values in {field} on Prepare, or map a shorter column.",
    ),
    "INVALID_TYPE_ON_FIELD_IN_RECORD": _rule(
        "FIX-FORMAT",
        FixKind.RECIPE,
        "Recipe step: format the values",
        "Recipe step. Format the values in {field} the way the field expects, such as dates "
        "as YYYY-MM-DD and numbers without separators, on Prepare.",
    ),
    "MALFORMED_ID": _rule(
        "FIX-ID",
        FixKind.MAPPING,
        "Mapping: not Salesforce IDs",
        "Mapping. {field} holds values that aren't Salesforce IDs; look them up with Match "
        "parent by on Map, or fix them on Prepare.",
    ),
    "INVALID_FIELD": _rule(
        "FIX-FIELD",
        FixKind.MAPPING,
        "Mapping: field can't be set",
        "Mapping. This load can't set {field}; take it out of the mapping, or ask your admin "
        "about access to the field.",
    ),
    "FIELD_CUSTOM_VALIDATION_EXCEPTION": _rule(
        "FIX-AUTOMATION",
        FixKind.AUTOMATION,
        "Automation in the org",
        "Automation in the org. A validation rule turned these rows down; ask your admin "
        "which one. Salesforce's message is on the Errors tab.",
    ),
    "CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY": _rule(
        "FIX-TRIGGER",
        FixKind.AUTOMATION,
        "Automation in the org",
        "Automation in the org. A trigger or flow failed on these rows; ask your admin. "
        "Salesforce's message is on the Errors tab.",
    ),
    "UNABLE_TO_LOCK_ROW": _rule(
        "FIX-LOCK",
        FixKind.LOCK,
        "Record lock: fewer parts, serial",
        "Record lock. Retry these rows as fewer parts or in serial mode.",
    ),
    "DUPLICATE_VALUE": _rule(
        "FIX-DUPLICATE",
        FixKind.DUPLICATE,
        "Duplicates: upsert or drop",
        "Duplicates. Another record already has this value, or a duplicate rule blocked it; "
        "upsert by an external ID, or drop the duplicates on Prepare.",
    ),
    "INSUFFICIENT_ACCESS_OR_READONLY": _rule(
        "FIX-ACCESS",
        FixKind.ACCESS,
        "Access: ask your admin",
        "Access. The signed-in user can't edit these records or a related one; ask your "
        "admin for access.",
    ),
    "ENTITY_IS_DELETED": _rule(
        "FIX-DELETED",
        FixKind.DELETED,
        "Deleted record: drop or insert",
        "Deleted record. The record was deleted in Salesforce; drop these rows, or insert "
        "them as new records.",
    ),
    "ALL_OR_NONE_OPERATION_ROLLED_BACK": _rule(
        "FIX-ROLLBACK",
        FixKind.RETRY,
        "Retry as is, after the others",
        "Retry as is. Salesforce didn't save these rows because another row in the same "
        "batch failed; fix the other groups, then retry.",
    ),
    UNPROCESSED_CODE: _rule(
        "FIX-UNPROCESSED",
        FixKind.RETRY,
        "Retry as is",
        "Retry as is. Salesforce never processed these rows; retry them.",
    ),
    "REQUEST_RUNNING_TOO_LONG": _rule(
        "FIX-TIMEOUT",
        FixKind.RETRY,
        "Retry as is, as fewer parts",
        "Retry as is. Salesforce stopped the request; retry these rows, ideally as fewer parts.",
    ),
}
#: Codes that share another code's rule.
_SAME_AS: Final[dict[str, str]] = {
    "INVALID_RESTRICTED_PICKLIST": "INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST",
    "NUMBER_OUTSIDE_VALID_RANGE": "INVALID_TYPE_ON_FIELD_IN_RECORD",
    "INVALID_FIELD_FOR_INSERT_UPDATE": "INVALID_FIELD",
    "DUPLICATES_DETECTED": "DUPLICATE_VALUE",
    "INSUFFICIENT_ACCESS_ON_CROSS_REFERENCE_ENTITY": "INSUFFICIENT_ACCESS_OR_READONLY",
    ROLLED_BACK_CODE: "ALL_OR_NONE_OPERATION_ROLLED_BACK",
}
_REQUIRED: Final = "REQUIRED_FIELD_MISSING"
_LOOKUP_CODES: Final = frozenset({"INVALID_CROSS_REFERENCE_KEY", "FIELD_INTEGRITY_EXCEPTION"})


def _required(field: str | None, object_name: str | None) -> FixRule:
    if field == "OwnerId":
        return _owner()
    if field is not None and _parent_of(field) is not None:
        return _parent(field, object_name)
    if field is None:
        return FixRule(
            "FIX-REQUIRED",
            FixKind.MAPPING,
            "Mapping: fill the required field",
            "Mapping. A required field is blank; group by error code and field to see which, "
            "then map a column to it or fill it on Prepare.",
        )
    return FixRule(
        "FIX-REQUIRED",
        FixKind.MAPPING,
        f"Mapping: map {field}",
        f"Mapping. Map a column to {field}, or fill it on Prepare.",
    )


def _lookup(code: str, field: str | None, object_name: str | None) -> FixRule:
    if field == "OwnerId":
        return _owner()
    if code == "INVALID_CROSS_REFERENCE_KEY" or _is_lookup(field):
        return _parent(field, object_name)
    return FixRule(
        "FIX-FORMAT",
        FixKind.RECIPE,
        "Recipe step: fix the values",
        f"Recipe step. The values in {_on(field)} don't fit the field; fix them on Prepare.",
    )


def suggest(code: str, field: str | None, object_name: str | None = None) -> FixRule | None:
    """The fix rule for one group, or None when the table has no rule for ``code``."""
    if code == _REQUIRED:
        return _required(field, object_name)
    if code in _LOOKUP_CODES:
        return _lookup(code, field, object_name)
    found = _BY_CODE.get(_SAME_AS.get(code, code))
    if found is None:
        return None
    rule_id, kind, short, text = found
    return FixRule(rule_id, kind, short, text.replace("{field}", _on(field)))


def _parent(field: str | None, object_name: str | None) -> FixRule:
    parent = _parent_of(field) if field is not None else None
    child = object_name or "row"
    link = f"Link each {child} to its {parent}" if parent else "Link each row to its parent"
    fill = f"fill {field}" if field is not None else "fill the lookup"
    return FixRule(
        "FIX-PARENT",
        FixKind.PARENT,
        "Missing parent: Match parent by",
        f"Missing parent. {link} with Match parent by on Map, or {fill} before you retry.",
    )


def _owner() -> FixRule:
    return FixRule(
        "FIX-OWNER",
        FixKind.OWNER,
        "Owner: Match owner by",
        "Owner. Pick each row's owner with Match owner by on Map, or set the plan's default owner.",
    )


# Grouping.


def _keys(
    outcome: RowOutcome, errors: Iterable[tuple[str, tuple[str, ...]]], grouping: FailureGrouping
) -> list[tuple[str, str | None]]:
    if outcome is RowOutcome.UNPROCESSED:
        return [(UNPROCESSED_CODE, None)]
    keys: list[tuple[str, str | None]] = []
    for code, fields in errors:
        if grouping is FailureGrouping.CODE or not fields:
            keys.append((code, None))
        else:
            keys.extend((code, name) for name in fields)
    if not keys:
        keys.append((ROLLED_BACK_CODE if outcome is RowOutcome.ROLLED_BACK else NO_CODE, None))
    return list(dict.fromkeys(keys))


_FAILED: Final = frozenset({RowOutcome.FAILED, RowOutcome.ROLLED_BACK, RowOutcome.UNPROCESSED})


def group_failures(
    reconciliation: Reconciliation,
    *,
    grouping: FailureGrouping = FailureGrouping.CODE_AND_FIELD,
    object_name: str | None = None,
) -> tuple[int, tuple[FailureGroup, ...]]:
    """The number of failed rows and their groups, largest first. A row is in one group
    for each field of each of its errors; unprocessed rows form their own group. Only codes
    and field names are read, never Salesforce's message."""
    rows_of: dict[tuple[str, str | None], list[int]] = {}
    failed = 0
    for result in reconciliation.rows:
        if result.outcome not in _FAILED:
            continue
        failed += 1
        errors = ((error.code, error.fields) for error in result.errors)
        for key in _keys(result.outcome, errors, grouping):
            rows_of.setdefault(key, []).append(result.row)
    ordered = sorted(
        rows_of.items(),
        key=lambda item: (-len(item[1]), item[0][0], item[0][1] is None, item[0][1] or ""),
    )
    groups: list[FailureGroup] = []
    for (code, field), rows in ordered:
        rule = suggest(code, field, object_name)
        groups.append(
            FailureGroup.model_construct(
                code=code,
                field=field,
                rows=len(rows),
                share=len(rows) / failed,
                input_rows=tuple(sorted(rows)),
                rule_id=rule.id if rule else None,
                kind=rule.kind if rule else FixKind.NONE,
                short=rule.short if rule else "",
                suggestion=rule.text if rule else NO_RULE,
            )
        )
    return failed, tuple(groups)


def summarize(review: FailureReview, finished_at: object) -> FailureSummary:
    """The summary past-failure warnings keep for ``review``: codes, fields and counts,
    the largest groups first; never a value or a row number."""
    return FailureSummary.model_validate(
        {
            "job_id": review.job_id,
            "object": review.object,
            "operation": review.operation,
            "environment": review.environment[:120],
            "finished_at": finished_at,
            "failed": review.failed,
            "groups": [
                {"code": group.code, "field": group.field, "rows": group.rows}
                for group in review.groups[:SUMMARY_GROUPS]
            ],
        }
    )


def latest_for(
    summaries: Sequence[FailureSummary], object_name: str, operation: Operation
) -> FailureSummary | None:
    """The newest summary for an object (any case) and operation, or None."""
    found = [
        summary
        for summary in summaries
        if summary.object.lower() == object_name.lower() and summary.operation is operation
    ]
    return max(found, key=lambda summary: summary.finished_at, default=None)


def short_job(job_id: str) -> str:
    """A job ID's first six hex digits, as the review and the warning line show it."""
    return job_id.split("_", 1)[-1][:6]


def warning_text(summary: FailureSummary) -> str:
    """The past-failure warning line for a scenario object (board 32)."""
    where = f" into {summary.environment}" if summary.environment else ""
    day = f"{summary.finished_at:%b} {summary.finished_at.day}"
    parts = []
    for group in summary.groups[:2]:
        field = f" on {group.field}" if group.field else ""
        parts.append(f"{group.rows:,} rows fail {group.code}{field}")
    said = " and ".join(parts)
    return (
        f"the last {summary.object} {summary.operation.value}{where} ({day}, job "
        f"{short_job(summary.job_id)}) had {said}."
    )


# Rendering (ADV-11): codes, field names, counts, rule IDs and row numbers only.


def _cell(text: str, width: int) -> str:
    return text if len(text) <= width else f"{text[: width - 1]}…"


def render_review_text(review: FailureReview) -> str:
    joined = f" ({review.parts} parts joined)" if review.parts else ""
    lines = [
        f"{review.object} {review.operation.value}: {review.failed:,} failed rows in "
        f"{len(review.groups)} groups{joined}"
    ]
    for group in review.groups:
        lines.append(
            f"{group.rows:<6,} {group.percent:>3}%  {_cell(group.code, 24):<24} "
            f"{_cell(group.field or '-', 14):<14} {_cell(group.short or NO_RULE, 34):<34} "
            f"{group.rule_id or ''}".rstrip()
        )
    lines.append("Codes and field names only; no record value or Salesforce message is printed.")
    return "\n".join(lines) + "\n"


def render_review_markdown(review: FailureReview) -> str:
    lines = [
        f"# Why {review.failed:,} rows failed",
        "",
        f"Job {review.job_id}: {review.object} {review.operation.value}, "
        f"{len(review.groups)} groups. {review.rules_version}; no model used.",
        "",
        "| Error code | Field | Rows | Share | How to fix | Rule |",
        "|---|---|---:|---:|---|---|",
    ]
    for group in review.groups:
        lines.append(
            f"| {group.code} | {group.field or '-'} | {group.rows:,} | {group.percent}% | "
            f"{group.suggestion} | {group.rule_id or '-'} |"
        )
    lines += [
        "",
        "Codes, field names, counts and row numbers only; never a record value or "
        "Salesforce's message.",
    ]
    return "\n".join(lines) + "\n"


def review_json(review: FailureReview) -> dict[str, object]:
    """The review as JSON: groups with rule IDs and input row numbers (ADV-11)."""
    data = review.model_dump(mode="json")
    groups = data["groups"]
    assert isinstance(groups, list)  # noqa: S101 - model_dump of a tuple field
    for group, model in zip(groups, review.groups, strict=True):
        group["percent"] = model.percent
    return data


def render_review_json(review: FailureReview) -> str:
    return json.dumps(review_json(review), indent=2, ensure_ascii=False) + "\n"


__all__ = [
    "NO_CODE",
    "NO_RULE",
    "ROLLED_BACK_CODE",
    "RULES_VERSION",
    "SUMMARY_GROUPS",
    "UNPROCESSED_CODE",
    "FailureGroup",
    "FailureGrouping",
    "FailureReview",
    "FailureReviewNotEndedError",
    "FailureReviewNothingError",
    "FailureReviewPartError",
    "FailureSummary",
    "FailureSummaryStore",
    "FixKind",
    "FixRule",
    "SummaryGroup",
    "group_failures",
    "kind_words",
    "latest_for",
    "render_review_json",
    "render_review_markdown",
    "render_review_text",
    "review_json",
    "short_job",
    "suggest",
    "summarize",
    "warning_text",
]
