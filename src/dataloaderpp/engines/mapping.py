"""Mapping suggestions and checks (INT-026, VAL-01, VAL-02, VAL-06).

``suggest_mapping`` proposes one target per column, never the same target twice, by exact
API name, then label, then a user alias, then type-aware name similarity, offering only
fields the operation can write. ``check_mapping`` lists every reason a mapping is not
ready and gives the overall §10 readiness. Neither reads a value: both work on column
names, profile types and describe. ``prefer_code_fields`` is the one step that looks at a
few sampled values, to move a column of state or country codes to the Code field when the
org has state and country picklists on (INT-099).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping as MappingType
from collections.abc import Sequence
from difflib import SequenceMatcher
from typing import Final

from dataloaderpp.core.mapping import (
    FieldEntry,
    Mapping,
    MappingFinding,
    MappingReport,
    Operation,
    Readiness,
    SourceColumn,
    Suggestion,
    SuggestionReason,
    source_fingerprint,
    target_fingerprint,
    worst,
)
from dataloaderpp.core.preflight import address_code_field
from dataloaderpp.core.profiling import InferredType
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import KNOWN_FIELD_TYPES, FieldInfo, ObjectDescribe

_LOG = logging.getLogger("dataloaderpp.mapping")

SIMILARITY_THRESHOLD: Final = 0.8

_TEXT_TYPES: Final = frozenset(
    {
        "string",
        "textarea",
        "picklist",
        "multipicklist",
        "combobox",
        "email",
        "phone",
        "url",
        "id",
        "reference",
        "encryptedstring",
    }
)
_FITS: Final[dict[InferredType, frozenset[str]]] = {
    InferredType.BOOLEAN: frozenset({"boolean"}),
    InferredType.INTEGER: frozenset({"double", "currency", "percent", "int", "long"}),
    InferredType.DECIMAL: frozenset({"double", "currency", "percent"}),
    InferredType.DATE: frozenset({"date", "datetime"}),
    InferredType.DATETIME: frozenset({"datetime"}),
    InferredType.TEXT: _TEXT_TYPES,
    InferredType.EMPTY: _TEXT_TYPES,
}
_REASON_RANK: Final[dict[SuggestionReason, int]] = {
    "api_name": 0,
    "label": 1,
    "alias": 2,
    "similar": 3,
}

READINESS: Final[dict[str, Readiness]] = {
    "object_mismatch": Readiness.BLOCKED,
    "target_unknown": Readiness.BLOCKED,
    "target_duplicate": Readiness.BLOCKED,
    "source_missing": Readiness.BLOCKED,
    "read_only_field": Readiness.BLOCKED,
    "required_missing": Readiness.BLOCKED,
    "id_missing": Readiness.BLOCKED,
    "external_id_invalid": Readiness.BLOCKED,
    "external_id_unmapped": Readiness.BLOCKED,
    "delete_extra_field": Readiness.BLOCKED,
    "constant_not_allowed": Readiness.BLOCKED,
    "clear_not_allowed": Readiness.BLOCKED,
    "stale_source": Readiness.BLOCKED,
    "stale_target": Readiness.BLOCKED,
    "lookup_not_reference": Readiness.BLOCKED,
    "parent_object_invalid": Readiness.BLOCKED,
    "access_unknown": Readiness.UNKNOWN,
    "type_unknown": Readiness.UNKNOWN,
    "unmapped_source": Readiness.WARNING,
    "polymorphic_lookup": Readiness.WARNING,
}

_SEPARATORS: Final = re.compile(r"[\s_]+")


def normalize(name: str) -> str:
    """A name with case, spaces, underscores and a trailing ``__c`` ignored."""
    text = name.strip().lower()
    text = text.removesuffix("__c")
    return _SEPARATORS.sub("", text)


def _is_id(name: str) -> bool:
    return name.lower() == "id"


def _writable(field: FieldInfo, operation: Operation) -> bool:
    """Whether describe says for certain that ``operation`` can fill ``field``."""
    if operation is Operation.DELETE:
        return _is_id(field.name)
    if operation is not Operation.INSERT and _is_id(field.name):
        return True
    if operation is Operation.INSERT:
        return field.createable is True
    if operation is Operation.UPDATE:
        return field.updateable is True
    return field.createable is True or field.updateable is True


def _fits(column: SourceColumn, field: FieldInfo) -> bool:
    if column.inferred_type is None or field.type not in KNOWN_FIELD_TYPES:
        return True
    return field.type in _FITS[column.inferred_type]


def _candidate(
    column: SourceColumn, field: FieldInfo, aliases: dict[str, str]
) -> tuple[SuggestionReason, float] | None:
    name = normalize(column.name)
    if not name or not _fits(column, field):
        return None
    if name == normalize(field.name):
        return "api_name", 1.0
    if name == normalize(field.label):
        return "label", 1.0
    if aliases.get(name) == field.name.lower():
        return "alias", 1.0
    score = max(
        SequenceMatcher(None, name, normalize(field.name)).ratio(),
        SequenceMatcher(None, name, normalize(field.label)).ratio(),
    )
    if score >= SIMILARITY_THRESHOLD:
        return "similar", round(score, 4)
    return None


def suggest_mapping(
    columns: Sequence[SourceColumn],
    describe: ObjectDescribe,
    operation: Operation,
    aliases: MappingType[str, str] | None = None,
) -> list[Suggestion]:
    """One suggested target per column at most, in column order. The best pairs are taken
    first (by reason, then score, then column and field order), so a target is never
    suggested twice and the result is the same on every run."""
    known = {normalize(key): value.lower() for key, value in (aliases or {}).items()}
    fields = [field for field in describe.fields if _writable(field, operation)]
    pairs: list[tuple[int, float, int, int, SuggestionReason]] = []
    for c_index, column in enumerate(columns):
        for f_index, field in enumerate(fields):
            found = _candidate(column, field, known)
            if found is not None:
                reason, score = found
                pairs.append((_REASON_RANK[reason], -score, c_index, f_index, reason))
    pairs.sort(key=lambda pair: pair[:4])
    used_columns: set[int] = set()
    used_fields: set[int] = set()
    chosen: list[tuple[int, Suggestion]] = []
    for _, negative, c_index, f_index, reason in pairs:
        if c_index in used_columns or f_index in used_fields:
            continue
        used_columns.add(c_index)
        used_fields.add(f_index)
        suggestion = Suggestion(
            source=columns[c_index].name,
            target=fields[f_index].name,
            reason=reason,
            score=-negative,
        )
        chosen.append((c_index, suggestion))
    chosen.sort(key=lambda item: item[0])
    log_event(
        _LOG,
        logging.INFO,
        "mapping.suggested",
        operation=operation.value,
        columns=len(columns),
        suggestions=len(chosen),
    )
    return [suggestion for _, suggestion in chosen]


def prefer_code_fields(
    found: Sequence[Suggestion],
    describe: ObjectDescribe,
    samples: MappingType[str, Sequence[str]],
) -> list[Suggestion]:
    """Move a suggestion from a state or country name field to its Code field when most
    of the column's sampled values are listed codes (INT-099). A Code field that another
    column already takes, or that can't be written, is left alone."""
    taken = {item.target.lower() for item in found}
    kept: list[Suggestion] = []
    for item in found:
        code = address_code_field(describe, item.target)
        values = [v.strip().lower() for v in samples.get(item.source, ()) if v and v.strip()]
        writable = code is not None and (code.createable is True or code.updateable is True)
        if code is not None and writable and values and code.name.lower() not in taken:
            codes = {entry.value.lower() for entry in code.picklist_values if entry.active}
            if sum(value in codes for value in values) * 2 > len(values):
                taken.add(code.name.lower())
                item = item.model_copy(update={"target": code.name})
        kept.append(item)
    return kept


class _Findings:
    def __init__(self) -> None:
        self.items: list[MappingFinding] = []

    def add(self, code: str, target: str | None = None, source: str | None = None) -> None:
        self.items.append(
            MappingFinding(code=code, readiness=READINESS[code], target=target, source=source)
        )

    def sorted(self) -> tuple[MappingFinding, ...]:
        rank = {Readiness.BLOCKED: 0, Readiness.UNKNOWN: 1, Readiness.WARNING: 2}
        return tuple(
            sorted(
                self.items,
                key=lambda f: (rank.get(f.readiness, 3), f.code, f.target or "", f.source or ""),
            )
        )


def _access(field: FieldInfo, operation: Operation) -> str | None:
    """``read_only_field``, ``access_unknown`` or ``None`` when the field can be written."""
    flags: tuple[bool | None, ...]
    if operation is Operation.INSERT:
        flags = (field.createable,)
    elif operation is Operation.UPDATE:
        flags = (field.updateable,)
    else:
        flags = (field.createable, field.updateable)
    if True in flags:
        return None
    if None in flags:
        return "access_unknown"
    return "read_only_field"


def _key_names(mapping: Mapping) -> set[str]:
    if mapping.operation is Operation.UPSERT and mapping.external_id_field is not None:
        return {mapping.external_id_field.lower()}
    if mapping.operation in (Operation.UPDATE, Operation.DELETE):
        return {"id"}
    return set()


def _check_field(
    entry: FieldEntry, field: FieldInfo, operation: Operation, *, is_key: bool, findings: _Findings
) -> None:
    if entry.constant is not None and is_key:
        findings.add("constant_not_allowed", target=field.name)
    if entry.clear and (
        operation in (Operation.INSERT, Operation.DELETE) or field.nillable is not True
    ):
        findings.add("clear_not_allowed", target=field.name)
    if not is_key:
        access = _access(field, operation)
        if access is not None:
            findings.add(access, target=field.name)
    if field.type not in KNOWN_FIELD_TYPES:
        findings.add("type_unknown", target=field.name)
    lookup = entry.lookup
    if lookup is not None and field.type != "reference":
        findings.add("lookup_not_reference", target=field.name)
    elif lookup is not None and lookup.object.lower() not in {
        name.lower() for name in field.reference_to
    }:
        findings.add("parent_object_invalid", target=field.name)
    elif field.polymorphic and lookup is None:
        # INT-116: a key with its parent object picked says which object it points at.
        findings.add("polymorphic_lookup", target=field.name)


def _check_entries(
    mapping: Mapping, describe: ObjectDescribe, columns: set[str], findings: _Findings
) -> set[str]:
    by_name = {field.name.lower(): field for field in describe.fields}
    keys = _key_names(mapping)
    operation = mapping.operation
    seen: set[str] = set()
    for entry in mapping.fields:
        name = entry.target.lower()
        if name in seen:
            findings.add("target_duplicate", target=entry.target)
            continue
        seen.add(name)
        if entry.source is not None and entry.source not in columns:
            findings.add("source_missing", target=entry.target, source=entry.source)
        field = by_name.get(name)
        if field is None:
            findings.add("target_unknown", target=entry.target)
            continue
        if operation is Operation.DELETE and not _is_id(name):
            findings.add("delete_extra_field", target=field.name)
            continue
        _check_field(entry, field, operation, is_key=name in keys, findings=findings)
    return seen


def _check_object_rules(
    mapping: Mapping, describe: ObjectDescribe, seen: set[str], findings: _Findings
) -> None:
    operation = mapping.operation
    if operation in (Operation.INSERT, Operation.UPSERT):
        for field in describe.fields:
            required = (
                field.createable is True
                and field.nillable is False
                and field.defaulted_on_create is not True
                and field.type != "boolean"
            )
            if required and field.name.lower() not in seen:
                findings.add("required_missing", target=field.name)
    if operation in (Operation.UPDATE, Operation.DELETE) and "id" not in seen:
        findings.add("id_missing")
    key = mapping.external_id_field
    if operation is Operation.UPSERT and key is not None:
        key_field = next((f for f in describe.fields if f.name.lower() == key.lower()), None)
        if key_field is None or not (key_field.external_id or _is_id(key_field.name)):
            findings.add("external_id_invalid", target=key)
        elif key.lower() not in seen:
            findings.add("external_id_unmapped", target=key_field.name)


def check_mapping(
    mapping: Mapping, describe: ObjectDescribe, columns: Sequence[str]
) -> MappingReport:
    """Every reason ``mapping`` is not ready for ``describe`` and the file's ``columns``,
    with the worst readiness among them (VAL-01, VAL-02, VAL-06)."""
    findings = _Findings()
    if mapping.object.lower() != describe.name.lower():
        findings.add("object_mismatch")
        report = MappingReport(readiness=Readiness.BLOCKED, findings=findings.sorted())
        _log(mapping, report)
        return report
    seen = _check_entries(mapping, describe, set(columns), findings)
    _check_object_rules(mapping, describe, seen, findings)

    sources = {entry.source for entry in mapping.fields if entry.source is not None}
    excluded_names = set(mapping.excluded_sources)
    mapped = unmapped = excluded = 0
    for column in columns:
        if column in sources:
            mapped += 1
        elif column in excluded_names:
            excluded += 1
        else:
            unmapped += 1
            findings.add("unmapped_source", source=column)

    prints = mapping.fingerprints
    if prints is not None:
        if prints.source is not None and prints.source != source_fingerprint(list(columns)):
            findings.add("stale_source")
        if prints.target is not None and prints.target != target_fingerprint(describe):
            findings.add("stale_target")

    ordered = findings.sorted()
    report = MappingReport(
        readiness=worst([finding.readiness for finding in ordered]),
        findings=ordered,
        mapped=mapped,
        unmapped=unmapped,
        excluded=excluded,
    )
    _log(mapping, report)
    return report


def _log(mapping: Mapping, report: MappingReport) -> None:
    log_event(
        _LOG,
        logging.INFO,
        "mapping.checked",
        operation=mapping.operation.value,
        readiness=report.readiness.value,
        findings=len(report.findings),
        mapped=report.mapped,
        unmapped=report.unmapped,
        excluded=report.excluded,
    )


__all__ = [
    "READINESS",
    "SIMILARITY_THRESHOLD",
    "check_mapping",
    "normalize",
    "prefer_code_fields",
    "suggest_mapping",
]
