"""Build translation tables from the source and target orgs and apply them to a workspace
table (INT-030, XREF-01 to XREF-04, XREF-09, DEC-12).

``build_table`` reads the source records behind a set of IDs, takes each one's stable key
(username, federation ID or email for users; DeveloperName for queues; object and
DeveloperName for record types; name or the standard flag for price books; product code for
products), finds the target records with that key and records the outcome. Overrides from
the user's file then map a key to a named target or exclude its rows. Every query is a
bounded batch through a ``ReferenceReader``; nothing is written to either org.

``translate`` swaps each source ID in the mapped reference columns for its target ID and
writes row diagnostics (lineage, field, check code) and the translated columns. A row whose
reference is missing, ambiguous or inactive blocks, unless the field is ``OwnerId`` and the
plan names a default owner (DEC-12). Reports and logs hold counts only (XREF-09).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Sequence
from collections.abc import Mapping as AbcMapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import polars as pl

from dataloaderpp.core.lookups import batches
from dataloaderpp.core.mapping import Mapping, Operation, Readiness, worst
from dataloaderpp.core.preflight import CheckCount
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.xref import (
    QUEUE_PREFIX,
    USER_KEY_FIELDS,
    USER_PREFIX,
    XREF_CHECKS,
    Condition,
    DefaultOwner,
    DefaultOwnerInvalidError,
    DefaultOwnerNotAllowedError,
    MatchMethod,
    OverrideAction,
    ReferenceQuery,
    ReferenceReader,
    ReferenceRecord,
    ReferenceType,
    TranslationTable,
    UserKey,
    UsernameRule,
    XrefAccessDeniedError,
    XrefEntry,
    XrefKind,
    XrefOverride,
    XrefOverrideInvalidError,
    XrefOverrides,
    XrefReport,
    XrefStatus,
    XrefTableError,
    overrides_sha256,
    same_key,
    status_counts,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

_LOG = logging.getLogger(__name__)
_ID: Final = re.compile(r"[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?")
_OWNER_FIELD: Final = "ownerid"
#: The key prefix of each reference type's records.
_PREFIXES: Final[dict[ReferenceType, str]] = {
    ReferenceType.USER: USER_PREFIX,
    ReferenceType.QUEUE: QUEUE_PREFIX,
    ReferenceType.RECORD_TYPE: "012",
    ReferenceType.PRICEBOOK: "01s",
    ReferenceType.PRODUCT: "01t",
}
_KIND_TYPES: Final[dict[XrefKind, tuple[ReferenceType, ...]]] = {
    XrefKind.OWNER: (ReferenceType.USER, ReferenceType.QUEUE),
    XrefKind.USER: (ReferenceType.USER,),
    XrefKind.RECORD_TYPE: (ReferenceType.RECORD_TYPE,),
    XrefKind.PRICEBOOK: (ReferenceType.PRICEBOOK,),
    XrefKind.PRODUCT: (ReferenceType.PRODUCT,),
}
_SINGLE_KINDS: Final[dict[str, XrefKind]] = {
    "RecordType": XrefKind.RECORD_TYPE,
    "Pricebook2": XrefKind.PRICEBOOK,
    "Product2": XrefKind.PRODUCT,
}
_USER_METHODS: Final[dict[UserKey, MatchMethod]] = {
    UserKey.USERNAME: MatchMethod.USERNAME,
    UserKey.FEDERATION_ID: MatchMethod.FEDERATION_ID,
    UserKey.EMAIL: MatchMethod.EMAIL,
}
_RANK: Final = {Readiness.BLOCKED: 0, Readiness.UNKNOWN: 1, Readiness.WARNING: 2}


# Which fields are translated


@dataclass(frozen=True, slots=True)
class XrefField:
    """A mapped column whose values are source record IDs of a translated type."""

    target: str
    source: str
    kind: XrefKind


def _kind(reference_to: Sequence[str]) -> XrefKind | None:
    refs = set(reference_to)
    if refs and refs <= {"User", "Group"}:
        return XrefKind.OWNER if "Group" in refs else XrefKind.USER
    if len(refs) == 1:
        return _SINGLE_KINDS.get(next(iter(refs)))
    return None


def translation_fields(mapping: Mapping, describe: ObjectDescribe) -> tuple[XrefField, ...]:
    """The mapped columns that hold users, queues, record types, price books or products.
    Lookups by key, constants and columns matched to users by email, username or federation
    ID (INT-118) are not translated here; a delete sends only IDs."""
    if mapping.operation is Operation.DELETE:
        return ()
    by_name = {info.name.lower(): info for info in describe.fields}
    found: list[XrefField] = []
    seen: set[str] = set()
    for entry in mapping.fields:
        info = by_name.get(entry.target.lower())
        if info is None or entry.source is None or entry.lookup is not None:
            continue
        if entry.match_user_by is not None:  # a user match table carries it (INT-118)
            continue
        kind = _kind(info.reference_to)
        if kind is None or info.name.lower() in seen:
            continue
        seen.add(info.name.lower())
        found.append(XrefField(target=info.name, source=entry.source, kind=kind))
    return tuple(found)


def _reference_type(kind: XrefKind, value: str) -> ReferenceType | None:
    """The reference type a source ID of ``kind`` belongs to, by its key prefix."""
    if not _ID.fullmatch(value):
        return None
    for reference_type in _KIND_TYPES[kind]:
        if value.startswith(_PREFIXES[reference_type]):
            return reference_type
    return None


# How each type is keyed


def _text(record: ReferenceRecord, name: str) -> str | None:
    value = record.get(name)
    return value.strip() or None if isinstance(value, str) else None


@dataclass(frozen=True, slots=True)
class _Spec:
    """How one reference type is read and matched."""

    object_name: str
    source_fields: tuple[str, ...]
    key_field: str
    target_fields: tuple[str, ...]
    method: MatchMethod
    condition: Condition | None = None
    composite: bool = False

    def key(self, record: ReferenceRecord) -> str | None:
        """The record's stable key."""
        if not self.composite:
            return _text(record, self.key_field)
        sobject, name = _text(record, "SobjectType"), _text(record, "DeveloperName")
        return f"{sobject}.{name}" if sobject and name else None

    def lookup_value(self, key: str) -> str | None:
        """The value sent in the target query for ``key``."""
        if not self.composite:
            return key
        _, dot, name = key.partition(".")
        return name if dot and name else None


def _spec(reference_type: ReferenceType, user_key: UserKey) -> _Spec:
    if reference_type is ReferenceType.USER:
        name = USER_KEY_FIELDS[user_key]
        return _Spec("User", ("Id", name), name, ("Id", name, "IsActive"), _USER_METHODS[user_key])
    fields: tuple[str, ...]
    if reference_type is ReferenceType.QUEUE:
        fields = ("Id", "DeveloperName")
        return _Spec(
            "Group", fields, "DeveloperName", fields, MatchMethod.DEVELOPER_NAME, Condition.QUEUE
        )
    if reference_type is ReferenceType.RECORD_TYPE:
        fields = ("Id", "SobjectType", "DeveloperName")
        return _Spec(
            "RecordType", fields, "DeveloperName", fields, MatchMethod.RECORD_TYPE, composite=True
        )
    if reference_type is ReferenceType.PRICEBOOK:
        fields = ("Id", "Name", "IsStandard")
        return _Spec("Pricebook2", fields, "Name", fields, MatchMethod.NAME)
    fields = ("Id", "ProductCode")
    return _Spec("Product2", fields, "ProductCode", fields, MatchMethod.PRODUCT_CODE)


# Reading


class _Counted:
    """A reader that counts every query it is asked, refused ones too."""

    def __init__(self, reader: ReferenceReader) -> None:
        self.reader = reader
        self.queries = 0

    def read(self, query: ReferenceQuery) -> list[ReferenceRecord]:
        self.queries += 1
        return self.reader.read(query)


def _read_all(
    reader: _Counted,
    spec: _Spec,
    key_field: str,
    values: Iterable[str],
    fields: tuple[str, ...],
) -> list[ReferenceRecord]:
    found: list[ReferenceRecord] = []
    for batch in batches(sorted(set(values))):
        query = ReferenceQuery(
            object_name=spec.object_name,
            fields=fields,
            key_field=key_field,
            values=tuple(batch),
            condition=spec.condition,
        )
        found.extend(reader.read(query))
    return found


def _distinct_ids(source_ids: Iterable[str]) -> list[str]:
    """Each ID once, compared on its first 15 characters, the 18-character form kept."""
    chosen: dict[str, str] = {}
    for raw in source_ids:
        value = raw.strip()
        if not value:
            continue
        held = chosen.get(value[:15])
        if held is None or len(value) > len(held):
            chosen[value[:15]] = value
    return sorted(chosen.values())


def _index(
    spec: _Spec, records: Iterable[ReferenceRecord], folds: bool
) -> dict[str, list[ReferenceRecord]]:
    index: dict[str, list[ReferenceRecord]] = {}
    for record in records:
        key = spec.key(record)
        if key is not None:
            index.setdefault(key.lower() if folds else key, []).append(record)
    return index


def _outcome(
    candidates: Sequence[ReferenceRecord], method: MatchMethod, *, users: bool
) -> tuple[XrefStatus, str | None, MatchMethod]:
    if not candidates:
        return XrefStatus.MISSING, None, method
    if len(candidates) > 1:
        return XrefStatus.AMBIGUOUS, None, method
    target = candidates[0].get("Id")
    if not isinstance(target, str):
        return XrefStatus.MISSING, None, method
    if users and candidates[0].get("IsActive") is not True:
        return XrefStatus.INACTIVE, target, method
    return XrefStatus.MATCHED, target, method


@dataclass(slots=True)
class _Builder:
    reference_type: ReferenceType
    spec: _Spec
    source: _Counted
    target: _Counted
    username_rule: UsernameRule | None
    folds: bool = field(init=False)

    def __post_init__(self) -> None:
        self.folds = self.reference_type not in (ReferenceType.PRICEBOOK, ReferenceType.PRODUCT)

    def norm(self, key: str) -> str:
        return key.lower() if self.folds else key

    def target_key(self, source_key: str) -> str:
        rule = self.username_rule
        if rule is not None and self.spec.key_field == "Username":
            return rule.apply(source_key)
        return source_key

    def targets(self, keys: Iterable[str]) -> dict[str, list[ReferenceRecord]]:
        """Target records by normalized key, for the given target keys."""
        values = {value for key in keys if (value := self.spec.lookup_value(key))}
        if not values:
            return {}
        records = _read_all(
            self.target, self.spec, self.spec.key_field, values, self.spec.target_fields
        )
        return _index(self.spec, records, self.folds)

    def standard_pricebooks(self) -> list[ReferenceRecord]:
        query = ReferenceQuery(
            object_name=self.spec.object_name,
            fields=self.spec.target_fields,
            condition=Condition.STANDARD,
        )
        return [record for record in self.target.read(query) if record.get("IsStandard") is True]

    def entries(self, source_ids: Sequence[str]) -> list[XrefEntry]:
        if not source_ids:
            return []
        records = _read_all(self.source, self.spec, "Id", source_ids, self.spec.source_fields)
        by_prefix = {
            record_id[:15]: record
            for record in records
            if isinstance(record_id := record.get("Id"), str)
        }
        found = [(value, by_prefix.get(value[:15])) for value in source_ids]
        standard = [record for _, record in found if record and record.get("IsStandard") is True]
        keyed = [record for _, record in found if record and record not in standard]
        index = self.targets(
            self.target_key(key) for record in keyed if (key := self.spec.key(record))
        )
        standard_targets = self.standard_pricebooks() if standard else []
        users = self.reference_type is ReferenceType.USER
        result: list[XrefEntry] = []
        for value, record in found:
            if record is None:
                result.append(_missing(value, None))
                continue
            source_id = str(record["Id"])
            key = self.spec.key(record)
            if record in standard:
                status, target, method = _outcome(
                    standard_targets, MatchMethod.STANDARD, users=False
                )
            elif key is None:
                result.append(_missing(source_id, None))
                continue
            else:
                candidates = index.get(self.norm(self.target_key(key)), [])
                status, target, method = _outcome(candidates, self.spec.method, users=users)
            result.append(
                XrefEntry(
                    source_id=source_id,
                    source_key=key,
                    target_id=target,
                    match_method=method,
                    status=status,
                )
            )
        return result


def _missing(source_id: str, key: str | None) -> XrefEntry:
    return XrefEntry(
        source_id=source_id,
        source_key=key,
        target_id=None,
        match_method=MatchMethod.NONE,
        status=XrefStatus.MISSING,
    )


# Overrides (XREF-03)


def _apply_overrides(
    builder: _Builder, entries: list[XrefEntry], overrides: XrefOverrides
) -> list[XrefEntry]:
    kind = builder.reference_type
    by_key = {
        same_key(kind, entry.source_key): number
        for number, entry in enumerate(entries)
        if entry.source_key is not None
    }
    wanted: list[tuple[int, XrefOverride, int]] = [
        (position, item, by_key[same_key(kind, item.source_key)])
        for position, item in enumerate(overrides.overrides, start=1)
        if item.reference_type is kind and same_key(kind, item.source_key) in by_key
    ]
    maps = [item.target_key for _, item, _ in wanted if item.target_key is not None]
    index = builder.targets(maps)
    result = list(entries)
    for position, item, number in wanted:
        target = None
        if item.action is OverrideAction.MAP and item.target_key is not None:
            target = _override_target(builder, index, position, item.target_key)
        result[number] = result[number].model_copy(
            update={
                "status": XrefStatus.OVERRIDDEN,
                "target_id": target,
                "match_method": MatchMethod.OVERRIDE,
            }
        )
    return result


def _override_target(
    builder: _Builder, index: AbcMapping[str, list[ReferenceRecord]], position: int, key: str
) -> str:
    candidates = index.get(builder.norm(key.strip()), [])
    if len(candidates) != 1:
        reason = "no target record has that key" if not candidates else "more than one does"
        raise XrefOverrideInvalidError(position, reason)
    record = candidates[0]
    target = record.get("Id")
    if not isinstance(target, str):
        raise XrefOverrideInvalidError(position, "the target record has no ID")
    if builder.reference_type is ReferenceType.USER and record.get("IsActive") is not True:
        raise XrefOverrideInvalidError(position, "that target user is inactive")
    return target


# Building


@dataclass(frozen=True, slots=True)
class BuildResult:
    table: TranslationTable
    queries: int


@dataclass(frozen=True, slots=True)
class BuildOutcome:
    """One table per reference type the column values need. A type the org would not let
    the user read is ``unchecked``; its rows are reported as unknown, not blocked."""

    tables: dict[ReferenceType, TranslationTable]
    unchecked: frozenset[ReferenceType]
    queries: int


def _build(
    reference_type: ReferenceType,
    source_ids: Iterable[str],
    source: _Counted,
    target: _Counted,
    *,
    source_binding_id: str,
    target_binding_id: str,
    target_org_id: str,
    built_at: datetime,
    target_schema: str | None,
    user_key: UserKey,
    username_rule: UsernameRule | None,
    overrides: XrefOverrides | None,
) -> TranslationTable:
    users = reference_type is ReferenceType.USER
    builder = _Builder(
        reference_type, _spec(reference_type, user_key), source, target, username_rule
    )
    entries = builder.entries(_distinct_ids(source_ids))
    if overrides is not None:
        entries = _apply_overrides(builder, entries, overrides)
    return TranslationTable(
        reference_type=reference_type,
        source_binding_id=source_binding_id,
        target_binding_id=target_binding_id,
        target_org_id=target_org_id,
        target_schema=target_schema,
        user_key=user_key if users else None,
        username_rule=username_rule if users else None,
        overrides_sha256=overrides_sha256(overrides) if overrides is not None else None,
        entries=tuple(entries),
        built_at=built_at,
    )


def build_table(
    reference_type: ReferenceType,
    source_ids: Iterable[str],
    source: ReferenceReader,
    target: ReferenceReader,
    *,
    source_binding_id: str,
    target_binding_id: str,
    target_org_id: str,
    built_at: datetime,
    target_schema: str | None = None,
    user_key: UserKey = UserKey.USERNAME,
    username_rule: UsernameRule | None = None,
    overrides: XrefOverrides | None = None,
) -> BuildResult:
    """The translation table for ``source_ids`` of one reference type (XREF-01, XREF-02)."""
    counted_source, counted_target = _Counted(source), _Counted(target)
    table = _build(
        reference_type,
        source_ids,
        counted_source,
        counted_target,
        source_binding_id=source_binding_id,
        target_binding_id=target_binding_id,
        target_org_id=target_org_id,
        built_at=built_at,
        target_schema=target_schema,
        user_key=user_key,
        username_rule=username_rule,
        overrides=overrides,
    )
    return BuildResult(table=table, queries=counted_source.queries + counted_target.queries)


def _read_table(path: Path) -> pl.DataFrame:
    frame = pl.read_parquet(path)
    if not frame.columns or frame.columns[0] != LINEAGE_COLUMN:
        raise XrefTableError
    return frame


def _column(frame: pl.DataFrame, name: str) -> pl.Series:
    return frame[name].cast(pl.String, strict=False).str.strip_chars()


def _wanted_ids(frame: pl.DataFrame, fields: Sequence[XrefField]) -> dict[ReferenceType, set[str]]:
    wanted: dict[ReferenceType, set[str]] = {}
    for item in fields:
        if item.source not in frame.columns:
            continue
        for value in _column(frame, item.source).drop_nulls().unique().to_list():
            reference_type = _reference_type(item.kind, value) if value else None
            if reference_type is not None:
                wanted.setdefault(reference_type, set()).add(value)
    return wanted


def build_for_table(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    source: ReferenceReader,
    target: ReferenceReader,
    *,
    user_key: UserKey = UserKey.USERNAME,
    username_rule: UsernameRule | None = None,
    overrides: XrefOverrides | None = None,
    **context: Any,
) -> BuildOutcome:
    """The translation tables that ``table``'s mapped reference columns need. Owner values
    go to the user or the queue table by their ID prefix; anything else is not asked."""
    frame = _read_table(table)
    wanted = _wanted_ids(frame, translation_fields(mapping, describe))
    counted_source, counted_target = _Counted(source), _Counted(target)
    tables: dict[ReferenceType, TranslationTable] = {}
    unchecked: set[ReferenceType] = set()
    for reference_type in ReferenceType:
        if reference_type not in wanted:
            continue
        try:
            tables[reference_type] = _build(
                reference_type,
                wanted[reference_type],
                counted_source,
                counted_target,
                user_key=user_key,
                username_rule=username_rule,
                overrides=overrides,
                target_schema=context.get("target_schema"),
                source_binding_id=context["source_binding_id"],
                target_binding_id=context["target_binding_id"],
                target_org_id=context["target_org_id"],
                built_at=context["built_at"],
            )
        except XrefAccessDeniedError:
            unchecked.add(reference_type)
    queries = counted_source.queries + counted_target.queries
    log_event(
        _LOG,
        logging.INFO,
        "xref.built",
        tables=len(tables),
        unchecked=len(unchecked),
        entries=sum(len(item.entries) for item in tables.values()),
        queries=queries,
    )
    return BuildOutcome(tables=tables, unchecked=frozenset(unchecked), queries=queries)


# Default owner (DEC-12)


def resolve_default_owner(owner: DefaultOwner, target: ReferenceReader) -> str:
    """The target ID of the plan's default owner: one active user with that username, or
    one queue with that DeveloperName."""
    users = owner.reference_type is ReferenceType.USER
    key_field = "Username" if users else "DeveloperName"
    query = ReferenceQuery(
        object_name="User" if users else "Group",
        fields=("Id", key_field, "IsActive") if users else ("Id", key_field),
        key_field=key_field,
        values=(owner.key,),
        condition=None if users else Condition.QUEUE,
    )
    wanted = owner.key.lower()
    found = [
        record
        for record in target.read(query)
        if (_text(record, key_field) or "").lower() == wanted
    ]
    if len(found) != 1 or not isinstance(record_id := found[0].get("Id"), str):
        what = "user" if users else "queue"
        raise DefaultOwnerInvalidError(f"the target org has no single {what} with that name")
    if users and found[0].get("IsActive") is not True:
        raise DefaultOwnerInvalidError("that target user is inactive")
    return record_id


# Translating


_BLOCKING: Final = frozenset(
    code for code, state in XREF_CHECKS.items() if state is Readiness.BLOCKED
)
_Outcome = tuple[str | None, str | None]


@dataclass(frozen=True, slots=True)
class _Lookup:
    entries: dict[ReferenceType, dict[str, XrefEntry]]
    default_owner_id: str | None

    def outcome(self, item: XrefField, value: str) -> _Outcome:
        """The check code and target ID for one source value."""
        if not value:
            return None, None
        reference_type = _reference_type(item.kind, value)
        if reference_type is None:
            return "xref_wrong_type", None
        table = self.entries.get(reference_type)
        if table is None:
            return "xref_unchecked", None
        entry = table.get(value[:15])
        if entry is None:
            return "xref_not_in_table", None
        if entry.status in (XrefStatus.MATCHED, XrefStatus.OVERRIDDEN):
            return (None, entry.target_id) if entry.target_id else ("xref_excluded", None)
        if self.default_owner_id and item.target.lower() == _OWNER_FIELD:
            return "xref_default_owner", self.default_owner_id
        return f"xref_{entry.status.value}", None


def translated_ids(table: TranslationTable) -> dict[str, str]:
    """Each source ID (15 characters) that ``table`` gives a target ID, with that target
    ID: the matched and overridden entries, as ``translate`` sends them."""
    return {
        entry.source_id[:15]: entry.target_id
        for entry in table.entries
        if entry.status in (XrefStatus.MATCHED, XrefStatus.OVERRIDDEN) and entry.target_id
    }


def _check_default_owner(
    default_owner_id: str | None, fields: Sequence[XrefField], describe: ObjectDescribe
) -> None:
    if not default_owner_id or not default_owner_id.startswith(QUEUE_PREFIX):
        return
    for item in fields:
        owner = item.target.lower() == _OWNER_FIELD
        if owner and "Group" not in describe.field(item.target).reference_to:
            raise DefaultOwnerNotAllowedError


def _field_columns(
    item: XrefField, values: pl.Series, lookup: _Lookup
) -> tuple[pl.Series, pl.Series]:
    outcomes = {
        value: lookup.outcome(item, value) for value in values.drop_nulls().unique().to_list()
    }
    filled = values.fill_null("")
    outcomes.setdefault("", (None, None))
    codes = {value: outcome[0] for value, outcome in outcomes.items()}
    ids = {value: outcome[1] for value, outcome in outcomes.items()}
    code = filled.replace_strict(codes, default=None, return_dtype=pl.String)
    record_id = filled.replace_strict(ids, default=None, return_dtype=pl.String)
    return code.alias("code"), record_id.alias(item.target)


def _counts(diagnostics: pl.DataFrame) -> tuple[CheckCount, ...]:
    grouped = diagnostics.group_by(["code", "field"]).agg(pl.len().alias("rows")).rows()
    counts = [
        CheckCount(code=code, field=name, readiness=XREF_CHECKS[code], rows=rows)
        for code, name, rows in grouped
    ]
    return tuple(sorted(counts, key=lambda c: (_RANK[c.readiness], c.code, c.field)))


def _rows(found: pl.DataFrame, codes: Callable[[str], bool]) -> set[Any]:
    chosen = [code for code in XREF_CHECKS if codes(code)]
    return set(found.filter(pl.col("code").is_in(chosen))[LINEAGE_COLUMN].to_list())


def translate(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    tables: AbcMapping[ReferenceType, TranslationTable],
    *,
    default_owner_id: str | None,
    diagnostics: Path,
    translated: Path,
) -> XrefReport:
    """Translate ``table``'s reference columns with ``tables``; write the row diagnostics
    to ``diagnostics`` and the target IDs to ``translated`` (XREF-04)."""
    frame = _read_table(table)
    fields = [
        item for item in translation_fields(mapping, describe) if item.source in frame.columns
    ]
    _check_default_owner(default_owner_id, fields, describe)
    lookup = _Lookup(
        entries={
            kind: {entry.source_id[:15]: entry for entry in item.entries}
            for kind, item in tables.items()
        },
        default_owner_id=default_owner_id,
    )
    lineage = frame[LINEAGE_COLUMN]
    found = [
        pl.DataFrame(
            schema={LINEAGE_COLUMN: lineage.dtype, "field": pl.String(), "code": pl.String()}
        )
    ]
    columns = [lineage]
    for item in fields:
        code, record_id = _field_columns(item, _column(frame, item.source), lookup)
        columns.append(record_id)
        rows = pl.DataFrame([lineage, code]).filter(pl.col("code").is_not_null())
        found.append(rows.select(LINEAGE_COLUMN, pl.lit(item.target).alias("field"), "code"))
    found_frame = pl.concat(found).sort([LINEAGE_COLUMN, "field", "code"])
    found_frame.write_parquet(diagnostics)
    pl.DataFrame(columns).write_parquet(translated)
    report = _report(frame.height, len(fields), found_frame, tables)
    log_event(
        _LOG,
        logging.INFO,
        "xref.translated",
        readiness=report.readiness.value,
        rows=report.rows,
        rows_blocked=report.rows_blocked,
        rows_unchecked=report.rows_unchecked,
        rows_excluded=report.rows_excluded,
        rows_defaulted=report.rows_defaulted,
        fields=report.fields,
    )
    return report


def _report(
    height: int,
    fields: int,
    found: pl.DataFrame,
    tables: AbcMapping[ReferenceType, TranslationTable],
) -> XrefReport:
    counts = _counts(found)
    blocked = _rows(found, lambda code: code in _BLOCKING)
    unchecked = _rows(found, lambda code: code == "xref_unchecked") - blocked
    excluded = _rows(found, lambda code: code == "xref_excluded") - blocked - unchecked
    defaulted = _rows(found, lambda code: code == "xref_default_owner")
    return XrefReport(
        readiness=worst([count.readiness for count in counts]),
        rows=height,
        rows_ready=height - len(blocked) - len(unchecked) - len(excluded),
        rows_blocked=len(blocked),
        rows_unchecked=len(unchecked),
        rows_excluded=len(excluded),
        rows_defaulted=len(defaulted),
        fields=fields,
        counts=counts,
        statuses=status_counts(list(tables.values())),
    )


__all__ = [
    "BuildOutcome",
    "BuildResult",
    "XrefField",
    "build_for_table",
    "build_table",
    "resolve_default_owner",
    "translate",
    "translated_ids",
    "translation_fields",
]
