"""Lookup references checked against the target (INT-028, VAL-04, VAL-05, VAL-06).

``check_lookups`` reads each mapped reference value, as a target record ID or, when the
entry names a ``lookup``, as a parent's key. Each distinct value is asked for once,
in sorted, bounded batches through a ``RecordFinder``. Only the row's lineage number,
the field and a check code are written to the diagnostics; the resolved table holds the
lineage number and the target IDs found. Values never reach the report or the log.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from collections.abc import Mapping as AbcMapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.lookups import (
    KEY_FIELD_TYPES,
    LOOKUP_CHECKS,
    LookupAccessDeniedError,
    LookupReport,
    LookupTableError,
    RecordFinder,
    batches,
    lookup_readiness,
)
from dataloaderpp.core.mapping import FieldEntry, Mapping, Operation, Readiness
from dataloaderpp.core.preflight import CheckCount
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

_LOG = logging.getLogger("dataloaderpp.lookups")
_ID: Final = re.compile(r"[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?")
_RANK: Final = {Readiness.BLOCKED: 0, Readiness.UNKNOWN: 1, Readiness.WARNING: 2}
_SKIPPED: Final = frozenset({"id", "recordtypeid"})

# One outcome per distinct value: a check code, or the target ID it resolved to.
_Outcome = tuple[str | None, str | None]


@dataclass
class _Field:
    """One lookup field: its describe entry, its mapping entry and its trimmed values."""

    info: FieldInfo
    entry: FieldEntry
    values: pl.Series
    outcomes: dict[str, _Outcome] = field(default_factory=dict)


class _Asker:
    """Sends the batches and counts them."""

    def __init__(self, finder: RecordFinder) -> None:
        self.finder = finder
        self.queries = 0

    def ask(self, object_name: str, key_field: str, values: list[str]) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        for batch in batches(values):
            self.queries += 1
            found += self.finder.find(object_name, key_field, batch)
        return found


def _parent(parents: AbcMapping[str, ObjectDescribe], name: str) -> ObjectDescribe | None:
    by_name = {key.lower(): value for key, value in parents.items()}
    return by_name.get(name.lower())


def _set_all(item: _Field, values: list[str], code: str) -> None:
    for value in values:
        item.outcomes[value] = (code, None)


def _groups(values: list[str], key: Callable[[str], str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for value in values:
        groups.setdefault(key(value), []).append(value)
    return groups


def _resolve(item: _Field, groups: dict[str, list[str]], found: dict[str, set[str]]) -> None:
    for norm, members in groups.items():
        ids = found.get(norm, set())
        if not ids:
            outcome: _Outcome = ("lookup_not_found", None)
        elif len(ids) > 1:
            outcome = ("lookup_ambiguous", None)
        else:
            outcome = (None, next(iter(ids)))
        for value in members:
            item.outcomes[value] = outcome


def _ask_ids(item: _Field, object_name: str, values: list[str], asker: _Asker) -> None:
    groups = _groups(values, lambda value: value[:15])
    try:
        answer = asker.ask(object_name, "Id", sorted(min(group) for group in groups.values()))
    except LookupAccessDeniedError:
        _set_all(item, values, "lookup_unchecked")
        return
    found: dict[str, set[str]] = {}
    for _, record_id in answer:
        found.setdefault(record_id[:15], set()).add(record_id)
    _resolve(item, groups, found)


def _check_ids(
    item: _Field,
    objects: tuple[str, ...],
    values: list[str],
    parents: AbcMapping[str, ObjectDescribe],
    asker: _Asker,
) -> None:
    by_prefix: dict[str, str] = {}
    unknown = False
    for name in objects:
        parent = _parent(parents, name)
        if parent is None or parent.key_prefix is None:
            unknown = True
        else:
            by_prefix[parent.key_prefix] = parent.name
    per_object: dict[str, list[str]] = {}
    for value in values:
        if not _ID.fullmatch(value):
            item.outcomes[value] = ("lookup_bad_id", None)
        elif value[:3] in by_prefix:
            per_object.setdefault(by_prefix[value[:3]], []).append(value)
        else:
            item.outcomes[value] = ("lookup_unchecked" if unknown else "lookup_wrong_object", None)
    for name in sorted(per_object):
        _ask_ids(item, name, per_object[name], asker)


def _check_keys(
    item: _Field, parent: ObjectDescribe, key: FieldInfo, values: list[str], asker: _Asker
) -> None:
    def norm(value: str) -> str:
        return value if key.case_sensitive else value.lower()

    groups = _groups(values, norm)
    try:
        answer = asker.ask(parent.name, key.name, sorted(min(group) for group in groups.values()))
    except LookupAccessDeniedError:
        _set_all(item, values, "lookup_unchecked")
        return
    found: dict[str, set[str]] = {}
    for record_key, record_id in answer:
        found.setdefault(norm(record_key), set()).add(record_id)
    _resolve(item, groups, found)


def _valid_key(parent: ObjectDescribe, name: str) -> FieldInfo | None:
    key = next((f for f in parent.fields if f.name.lower() == name.lower()), None)
    if key is None or key.type not in KEY_FIELD_TYPES:
        return None
    return key if key.external_id or key.id_lookup else None


def _check_field(item: _Field, parents: AbcMapping[str, ObjectDescribe], asker: _Asker) -> None:
    blank = item.values.is_null() | (item.values == "")
    values = sorted(set(item.values.filter(~blank).to_list()))
    if not values:
        return
    lookup = item.entry.lookup
    info = item.info
    if lookup is None:
        _check_ids(item, info.reference_to, values, parents, asker)
        return
    if info.type != "reference":
        _set_all(item, values, "lookup_not_a_reference")
        return
    allowed = {name.lower(): name for name in info.reference_to}
    if lookup.object.lower() not in allowed:
        _set_all(item, values, "lookup_object_not_allowed")
        return
    parent = _parent(parents, lookup.object)
    if parent is None:
        _set_all(item, values, "lookup_unchecked")
        return
    if lookup.field.lower() == "id":
        _check_ids(item, (parent.name,), values, parents, asker)
        return
    key = _valid_key(parent, lookup.field)
    if key is None:
        _set_all(item, values, "lookup_key_invalid")
        return
    _check_keys(item, parent, key, values, asker)


def _lookup_fields(
    frame: pl.DataFrame,
    mapping: Mapping,
    describe: ObjectDescribe,
    skip_fields: frozenset[str] = frozenset(),
) -> list[_Field]:
    if mapping.operation is Operation.DELETE:
        return []
    by_name = {info.name.lower(): info for info in describe.fields}
    fields: list[_Field] = []
    seen: set[str] = set()
    for entry in mapping.fields:
        name = entry.target.lower()
        info = by_name.get(name)
        if info is None or name in seen or name in _SKIPPED or name in skip_fields:
            continue
        if info.type != "reference" and entry.lookup is None:
            continue
        if entry.constant is not None:
            raw = pl.Series(info.name, [entry.constant] * frame.height, dtype=pl.String)
        elif entry.source in frame.columns:
            raw = frame[entry.source].cast(pl.String, strict=False)
        else:
            continue
        seen.add(name)
        fields.append(_Field(info=info, entry=entry, values=raw.str.strip_chars().alias(info.name)))
    return fields


def _empty_diagnostics(lineage: pl.DataType) -> pl.DataFrame:
    schema: dict[str, pl.DataType] = {
        LINEAGE_COLUMN: lineage,
        "field": pl.String(),
        "code": pl.String(),
    }
    return pl.DataFrame(schema=schema)


def _row_columns(item: _Field) -> tuple[pl.Series, pl.Series]:
    codes = {value: outcome[0] for value, outcome in item.outcomes.items()}
    ids = {value: outcome[1] for value, outcome in item.outcomes.items()}
    values = item.values.fill_null("")
    code = values.replace_strict(codes, default=None, return_dtype=pl.String)
    record_id = values.replace_strict(ids, default=None, return_dtype=pl.String)
    return code.alias("code"), record_id.alias(item.info.name)


def _counts(diagnostics: pl.DataFrame) -> tuple[CheckCount, ...]:
    grouped = diagnostics.group_by(["code", "field"]).agg(pl.len().alias("rows")).rows()
    counts = [
        CheckCount(code=code, field=name, readiness=LOOKUP_CHECKS[code], rows=rows)
        for code, name, rows in grouped
    ]
    return tuple(sorted(counts, key=lambda c: (_RANK[c.readiness], c.code, c.field)))


def check_lookups(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    parents: AbcMapping[str, ObjectDescribe],
    finder: RecordFinder,
    *,
    diagnostics: Path,
    resolved: Path,
    skip_fields: frozenset[str] = frozenset(),
) -> LookupReport:
    """Check every lookup value of ``table`` against the target org; write the row
    diagnostics to ``diagnostics`` and the target IDs found to ``resolved``.
    ``skip_fields`` (lowercase field names) are left to translation tables (INT-030)."""
    frame = pl.read_parquet(table)
    if not frame.columns or frame.columns[0] != LINEAGE_COLUMN:
        raise LookupTableError
    lineage = frame[LINEAGE_COLUMN]
    asker = _Asker(finder)
    found = [_empty_diagnostics(lineage.dtype)]
    resolved_columns = [lineage]
    for item in _lookup_fields(frame, mapping, describe, skip_fields):
        _check_field(item, parents, asker)
        code, record_id = _row_columns(item)
        resolved_columns.append(record_id)
        rows = pl.DataFrame([lineage, code]).filter(pl.col("code").is_not_null())
        found.append(rows.select(LINEAGE_COLUMN, pl.lit(item.info.name).alias("field"), "code"))
    found_frame = pl.concat(found).sort([LINEAGE_COLUMN, "field", "code"])
    found_frame.write_parquet(diagnostics)
    pl.DataFrame(resolved_columns).write_parquet(resolved)
    counts = _counts(found_frame)
    blocking = [code for code, state in LOOKUP_CHECKS.items() if state is Readiness.BLOCKED]
    blocked = found_frame.filter(pl.col("code").is_in(blocking))[LINEAGE_COLUMN].unique()
    unchecked = found_frame.filter(~pl.col(LINEAGE_COLUMN).is_in(blocked.implode()))
    report = LookupReport(
        readiness=lookup_readiness(counts),
        rows=frame.height,
        rows_ready=frame.height - blocked.len() - unchecked[LINEAGE_COLUMN].n_unique(),
        rows_blocked=blocked.len(),
        rows_unchecked=unchecked[LINEAGE_COLUMN].n_unique(),
        fields=len(resolved_columns) - 1,
        queries=asker.queries,
        counts=counts,
    )
    log_event(
        _LOG,
        logging.INFO,
        "lookups.checked",
        operation=mapping.operation.value,
        readiness=report.readiness.value,
        rows=report.rows,
        rows_blocked=report.rows_blocked,
        rows_unchecked=report.rows_unchecked,
        fields=report.fields,
        queries=report.queries,
    )
    return report


__all__ = ["check_lookups"]
