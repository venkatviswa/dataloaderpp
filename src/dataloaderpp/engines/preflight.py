"""The value checks of a preflight (INT-027, VAL-03, VAL-05, VAL-07, LDS-10).

``run_preflight`` checks a workspace table against a mapping and the object's describe.
Each mapped value is read as text, the way the export writes it, and tested column at a
time with Polars; picklist and dependent picklist values are tested once per distinct
value. Only the row's lineage number, the field and a check code are kept: the
diagnostics file, the counts and the log never hold a value. The rows with no blocking
finding are written, unchanged and with their payload marks, as the ready table (VAL-07).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from collections.abc import Mapping as AbcMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.mapping import FieldEntry, Mapping, MappingReport, Operation, Readiness
from dataloaderpp.core.preflight import (
    ROW_CHECKS,
    CheckCount,
    PreflightOptions,
    PreflightReport,
    PreflightTableError,
    address_code_field,
    combined_readiness,
)
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import (
    FieldInfo,
    ObjectDescribe,
    RecordTypeInfo,
    RecordTypePicklists,
    SchemaObjectNotFoundError,
    dependent_values,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.emails import email_problem
from dataloaderpp.engines.load_values import as_text, check_time_zone, datetime_parts, parse_date
from dataloaderpp.engines.mapping import check_mapping
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY, payload_excluded

_LOG = logging.getLogger("dataloaderpp.preflight")

_LENGTH_TYPES: Final = frozenset(
    {
        "string",
        "textarea",
        "email",
        "phone",
        "url",
        "encryptedstring",
        "picklist",
        "multipicklist",
        "combobox",
    }
)
_DECIMAL_TYPES: Final = frozenset({"double", "currency", "percent"})
_WHOLE_TYPES: Final = frozenset({"int", "long"})
_PICKLIST_TYPES: Final = frozenset({"picklist", "multipicklist"})
_BOOLEAN_TEXT: Final = ["true", "false", "1", "0", "yes", "no"]

_NUMBER: Final = r"^[+-]?\d+(?:\.\d+)?$"
_ID: Final = r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$"

_RT: Final = "__dlpp_rt"
#: How a RecordTypeId lookup's key names a record type in the object's describe.
_RECORD_TYPE_KEYS: Final[dict[str, Callable[[RecordTypeInfo], str]]] = {
    "developername": lambda info: info.developer_name,
    "name": lambda info: info.name,
}
_RANK: Final = {Readiness.BLOCKED: 0, Readiness.UNKNOWN: 1, Readiness.WARNING: 2}


@dataclass(frozen=True)
class _RecordTypes:
    """A RecordTypeId column whose values aren't target IDs: the target record type (15
    characters) each value stands for, by its key. ``by_name`` keys are a lookup's names
    in lower case, the rest source record type IDs. ``flag_unknown`` blocks a value that
    stands for none; otherwise translation reports it."""

    targets: dict[str, str]
    by_name: bool
    flag_unknown: bool

    def target(self, column: str) -> pl.Expr:
        text = _trimmed(column)
        key = text.str.to_lowercase() if self.by_name else text.str.slice(0, 15)
        return key.replace_strict(self.targets, default=None, return_dtype=pl.String)


@dataclass(frozen=True)
class _Checked:
    """One mapped field and the work column that holds its values as text."""

    field: FieldInfo
    column: str
    clear: bool
    #: Values are users' emails, usernames or federation IDs that a user match table turns
    #: into user IDs (INT-118), or record types named by a lookup or translated from the
    #: source org, so the field's own value checks don't apply to them as they are.
    translated: bool = False
    record_types: _RecordTypes | None = None


def _blank(column: str) -> pl.Expr:
    return pl.col(column).is_null() | (pl.col(column).str.strip_chars() == "")


def _trimmed(column: str) -> pl.Expr:
    return pl.col(column).str.strip_chars()


def _number_checks(field: FieldInfo, column: str) -> list[tuple[str, pl.Expr]]:
    text = _trimmed(column)
    ok = text.str.contains(_NUMBER)
    digits = text.str.extract(r"^[+-]?(\d+)", 1).str.strip_chars_start("0").str.len_chars()
    checks: list[tuple[str, pl.Expr]] = [("not_a_number", ~ok)]
    if field.type in _WHOLE_TYPES:
        checks.append(("not_a_whole_number", ok & text.str.contains(r"\.", literal=False)))
        if field.precision:
            checks.append(("number_too_large", ok & (digits > field.precision)))
        return checks
    decimals = text.str.extract(r"\.(\d+)$", 1).str.strip_chars_end("0").str.len_chars()
    if field.precision:
        checks.append(("number_too_large", ok & (digits > field.precision - field.scale)))
    checks.append(("too_many_decimals", ok & (decimals.fill_null(0) > field.scale)))
    return checks


def _datetime_checks(column: str, zone: str | None) -> list[tuple[str, pl.Expr]]:
    parts = datetime_parts(pl.col(column), zone)
    return [
        ("bad_datetime", parts.bad),
        ("datetime_without_zone", parts.no_zone),
        ("datetime_ambiguous", parts.ambiguous),
        ("datetime_nonexistent", parts.nonexistent),
    ]


def _value_checks(
    field: FieldInfo, column: str, describe: ObjectDescribe, options: PreflightOptions
) -> list[tuple[str, pl.Expr]]:
    text = _trimmed(column)
    name = field.name.lower()
    checks: list[tuple[str, pl.Expr]] = []
    if name == "id":
        ok = text.str.contains(_ID)
        checks.append(("bad_id", ~ok))
        if describe.key_prefix:
            checks.append(("id_wrong_object", ok & ~text.str.starts_with(describe.key_prefix)))
        return checks
    if name == "recordtypeid":
        ok = text.str.contains(_ID) & text.str.slice(0, 15).is_in(_available(describe))
        return [("record_type_unavailable", ~ok)]
    if field.type in _LENGTH_TYPES and field.length:
        checks.append(("too_long", pl.col(column).str.len_chars() > field.length))
    if field.type in _DECIMAL_TYPES or field.type in _WHOLE_TYPES:
        checks += _number_checks(field, column)
    elif field.type == "date":
        checks.append(("bad_date", parse_date(text, options.date_order).is_null()))
    elif field.type == "datetime":
        checks += _datetime_checks(column, options.source_time_zone)
    elif field.type == "boolean":
        checks.append(("bad_boolean", ~text.str.to_lowercase().is_in(_BOOLEAN_TEXT)))
    elif field.type == "email":
        checks.append(("bad_email", email_problem(text).is_not_null()))
    return checks


def _available(describe: ObjectDescribe) -> list[str]:
    """The record types (15 characters) a row of this object can take."""
    return [rt.record_type_id[:15] for rt in describe.record_types if rt.active and rt.available]


def _record_types(
    entry: FieldEntry, describe: ObjectDescribe, record_type_ids: AbcMapping[str, str] | None
) -> _RecordTypes | None:
    """How a RecordTypeId entry's values find their target record type: by the lookup's
    key in the describe, or through the record type translation table. None when the
    values are target IDs already."""
    if entry.lookup is not None:
        key = _RECORD_TYPE_KEYS.get(entry.lookup.field.lower())
        targets = (
            {}
            if key is None
            else {key(info).lower(): info.record_type_id[:15] for info in describe.record_types}
        )
        return _RecordTypes(targets, by_name=True, flag_unknown=key is not None)
    if record_type_ids is not None and entry.source is not None:
        targets = {source[:15]: target[:15] for source, target in record_type_ids.items()}
        return _RecordTypes(targets, by_name=False, flag_unknown=False)
    return None


def _required(field: FieldInfo) -> bool:
    return (
        field.createable is True
        and field.nillable is False
        and field.defaulted_on_create is not True
        and field.type != "boolean"
    )


class _Run:
    def __init__(
        self,
        work: pl.DataFrame,
        mapping: Mapping,
        describe: ObjectDescribe,
        options: PreflightOptions,
    ) -> None:
        self.work = work
        self.mapping = mapping
        self.describe = describe
        self.options = options
        self.lineage: pl.DataType = work.schema[LINEAGE_COLUMN]
        self.found: list[pl.DataFrame] = []
        self.picklists = {
            item.record_type_id[:15]: item
            for item in options.record_types
            if item.object_name.lower() == describe.name.lower()
        }

    def flag(self, field: str, code: str, mask: pl.Expr) -> None:
        rows = self.work.filter(mask.fill_null(False)).select(
            pl.col(LINEAGE_COLUMN), pl.lit(field).alias("field"), pl.lit(code).alias("code")
        )
        if rows.height:
            self.found.append(rows)

    def keys(self, checked: dict[str, _Checked]) -> set[str]:
        operation = self.mapping.operation
        if operation is Operation.UPSERT and self.mapping.external_id_field is not None:
            return {self.mapping.external_id_field.lower()}
        if operation in (Operation.UPDATE, Operation.DELETE):
            return {"id"}
        return set()

    def check_record_types(self, item: _Checked, record_types: _RecordTypes) -> None:
        """A RecordTypeId value is checked by the target record type it stands for."""
        target = record_types.target(item.column)
        unavailable = ~target.fill_null("").is_in(_available(self.describe))
        if not record_types.flag_unknown:
            unavailable = unavailable & target.is_not_null()
        self.flag(item.field.name, "record_type_unavailable", ~_blank(item.column) & unavailable)

    def check_keys(self, item: _Checked) -> None:
        field = item.field
        self.flag(field.name, "key_blank", _blank(item.column))
        text = _trimmed(item.column)
        if field.name.lower() == "id":
            key = text.str.slice(0, 15)
        elif field.case_sensitive:
            key = text
        else:
            key = text.str.to_lowercase()
        repeated = (pl.len().over(key) > 1) & ~_blank(item.column)
        self.flag(field.name, "duplicate_key", repeated)

    def allowed(self, record_type: str, field: FieldInfo) -> set[str]:
        picklists = self.picklists.get(record_type)
        if picklists is not None and field.name in picklists.fields:
            return {option.value for option in picklists.fields[field.name].values}
        return {entry.value for entry in field.picklist_values if entry.active}

    def _distinct(self, columns: list[str]) -> list[tuple[str, ...]]:
        mask = pl.lit(True)
        for column in columns[1:]:
            mask = mask & ~_blank(column)
        frame = self.work.filter(mask).select(
            [pl.col(columns[0]).fill_null("")] + [pl.col(c) for c in columns[1:]]
        )
        return sorted(frame.unique().rows())

    def _flag_values(
        self,
        field: FieldInfo,
        columns: list[str],
        bad: list[tuple[str, ...]],
        code: str,
    ) -> None:
        if not bad:
            return
        keys = pl.DataFrame(bad, schema=columns, orient="row").with_columns(
            pl.lit(True).alias("__dlpp_bad")
        )
        joined = self.work.with_columns(pl.col(columns[0]).fill_null("")).join(
            keys, on=columns, how="left"
        )
        rows = joined.filter(pl.col("__dlpp_bad").fill_null(False)).select(
            pl.col(LINEAGE_COLUMN), pl.lit(field.name).alias("field"), pl.lit(code).alias("code")
        )
        if rows.height:
            self.found.append(rows)

    def check_picklist(self, item: _Checked) -> set[tuple[str, str]]:
        """Flags values not allowed; returns the (record type, value) pairs that passed."""
        field = item.field
        bad: list[tuple[str, ...]] = []
        passed: set[tuple[str, str]] = set()
        for record_type, value in self._distinct([_RT, item.column]):
            allowed = self.allowed(record_type, field)
            parts = value.split(";") if field.type == "multipicklist" else [value]
            if all(part in allowed for part in parts):
                passed.add((record_type, value))
            else:
                bad.append((record_type, value))
        code = "picklist_value_invalid" if field.restricted_picklist else "picklist_value_unlisted"
        self._flag_values(field, [_RT, item.column], bad, code)
        return passed

    def check_dependent(
        self, item: _Checked, controller: _Checked, passed: set[tuple[str, str]]
    ) -> None:
        field = item.field
        bad: list[tuple[str, ...]] = []
        for record_type, controlling, value in self._distinct(
            [_RT, controller.column, item.column]
        ):
            if (record_type, value) not in passed:
                continue
            picklists: RecordTypePicklists | None = self.picklists.get(record_type)
            allowed = set(dependent_values(self.describe, field.name, controlling, picklists))
            parts = value.split(";") if field.type == "multipicklist" else [value]
            if not all(part in allowed for part in parts):
                bad.append((record_type, controlling, value))
        code = (
            "dependent_value_invalid" if field.restricted_picklist else "dependent_value_unlisted"
        )
        self._flag_values(field, [_RT, controller.column, item.column], bad, code)

    def check_address_name(self, item: _Checked, code_field: FieldInfo) -> None:
        """With state and country picklists on, a name field takes a listed full name: a
        code there, or a value that is neither, blocks the row (INT-099)."""
        entries = [entry for entry in code_field.picklist_values if entry.active]
        codes = {entry.value.lower() for entry in entries}
        names = {entry.label.lower() for entry in entries}
        in_name: list[tuple[str, ...]] = []
        unlisted: list[tuple[str, ...]] = []
        for (value,) in self._distinct([item.column]):
            text = value.strip().lower()
            if not text or text in names:
                continue
            (in_name if text in codes else unlisted).append((value,))
        self._flag_values(item.field, [item.column], in_name, "address_code_in_name")
        self._flag_values(item.field, [item.column], unlisted, "address_name_unlisted")

    def check_country_code(self, item: _Checked, checked: dict[str, _Checked]) -> None:
        """A state code needs the country code beside it in the same row (INT-099)."""
        prefix = item.field.name[: -len("StateCode")]
        country = f"{prefix}CountryCode".lower()
        if not any(field.name.lower() == country for field in self.describe.fields):
            return
        missing = ~_blank(item.column)
        if country in checked:
            missing = missing & _blank(checked[country].column)
        self.flag(item.field.name, "state_code_needs_country", missing)

    def diagnostics(self) -> pl.DataFrame:
        schema: dict[str, pl.DataType] = {
            LINEAGE_COLUMN: self.lineage,
            "field": pl.String(),
            "code": pl.String(),
        }
        if not self.found:
            return pl.DataFrame(schema=schema)
        return pl.concat(self.found).unique().sort([LINEAGE_COLUMN, "field", "code"])


def _work_frame(
    frame: pl.DataFrame,
    mapping: Mapping,
    describe: ObjectDescribe,
    options: PreflightOptions,
    record_type_ids: AbcMapping[str, str] | None = None,
) -> tuple[pl.DataFrame, dict[str, _Checked]]:
    """The lineage column, one text column per checkable entry and the row's record type:
    the target record type a translated or looked-up value stands for, where known."""
    by_name = {field.name.lower(): field for field in describe.fields}
    columns: dict[str, pl.Series] = {LINEAGE_COLUMN: frame[LINEAGE_COLUMN]}
    checked: dict[str, _Checked] = {}
    for index, entry in enumerate(mapping.fields):
        name = entry.target.lower()
        field = by_name.get(name)
        if field is None or name in checked:
            continue
        if mapping.operation is Operation.DELETE and name != "id":
            continue
        column = f"__dlpp_v{index}"
        if entry.constant is not None:
            series = pl.Series(column, [entry.constant] * frame.height, dtype=pl.String)
        elif entry.source in frame.columns:
            series = as_text(frame[entry.source]).alias(column)
        else:
            continue
        columns[column] = series
        record_types = (
            _record_types(entry, describe, record_type_ids) if name == "recordtypeid" else None
        )
        checked[name] = _Checked(
            field=field,
            column=column,
            clear=entry.clear,
            translated=entry.match_user_by is not None or record_types is not None,
            record_types=record_types,
        )
    work = pl.DataFrame(columns)
    default = options.default_record_type[:15] if options.default_record_type else None
    record_type = checked.get("recordtypeid")
    rt_expr: pl.Expr = pl.lit(default, dtype=pl.String)
    if record_type is not None:
        value = (
            _trimmed(record_type.column).str.slice(0, 15)
            if record_type.record_types is None
            else record_type.record_types.target(record_type.column)
        )
        rt_expr = pl.when(_blank(record_type.column)).then(rt_expr).otherwise(value)
    return work.with_columns(rt_expr.fill_null("").alias(_RT)), checked


def _address_checks(run: _Run, checked: dict[str, _Checked]) -> None:
    """State and country picklists (INT-099): names, codes and the country beside a state."""
    for name, item in checked.items():
        code_field = address_code_field(run.describe, item.field.name)
        if code_field is not None and item.field.type not in _PICKLIST_TYPES:
            run.check_address_name(item, code_field)
        if name.endswith("statecode") and item.field.type in _PICKLIST_TYPES:
            run.check_country_code(item, checked)


def _own_checks(run: _Run, item: _Checked, blank: pl.Expr) -> None:
    """The field's own value checks; a translated or looked-up record type is checked by
    the target record type it stands for."""
    if not item.translated:
        for code, mask in _value_checks(item.field, item.column, run.describe, run.options):
            run.flag(item.field.name, code, ~blank & mask)
    if item.record_types is not None:
        run.check_record_types(item, item.record_types)


def _run_checks(run: _Run, checked: dict[str, _Checked]) -> None:
    keys = run.keys(checked)
    operation = run.mapping.operation
    passed: dict[str, set[tuple[str, str]]] = {}
    for name, item in checked.items():
        blank = _blank(item.column)
        if name in keys:
            run.check_keys(item)
        elif operation in (Operation.INSERT, Operation.UPSERT) and _required(item.field):
            run.flag(item.field.name, "required_blank", blank)
        _own_checks(run, item, blank)
        if item.field.type in _PICKLIST_TYPES:
            passed[name] = run.check_picklist(item)
    _address_checks(run, checked)
    for name, item in checked.items():
        field = item.field
        controller_name = (field.controller_name or "").lower()
        if not field.dependent_picklist or controller_name not in checked or name not in passed:
            continue
        try:
            run.check_dependent(item, checked[controller_name], passed[name])
        except SchemaObjectNotFoundError:
            continue


def _counts(diagnostics: pl.DataFrame) -> tuple[CheckCount, ...]:
    grouped = diagnostics.group_by(["code", "field"]).agg(pl.len().alias("rows")).rows()
    counts = [
        CheckCount(code=code, field=field, readiness=ROW_CHECKS[code], rows=rows)
        for code, field, rows in grouped
    ]
    return tuple(sorted(counts, key=lambda c: (_RANK[c.readiness], c.code, c.field)))


def _write_ready(frame: pl.DataFrame, blocked: pl.Series, marks: list[str], path: Path) -> None:
    rows = frame.filter(~pl.col(LINEAGE_COLUMN).is_in(blocked.implode()))
    present = [name for name in rows.columns if name in set(marks)]
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(present)} if present else None
    rows.write_parquet(path, metadata=metadata)


def run_preflight(
    table: Path,
    mapping: Mapping,
    describe: ObjectDescribe,
    options: PreflightOptions | None = None,
    *,
    diagnostics: Path,
    ready: Path,
    record_type_ids: AbcMapping[str, str] | None = None,
) -> PreflightReport:
    """Check ``table`` against ``mapping`` and ``describe``; write the row diagnostics to
    ``diagnostics`` and the rows with no blocking finding to ``ready``.
    ``record_type_ids`` are the source record type IDs a record type translation table
    gives a target ID, with that ID: given, a RecordTypeId column is read as source IDs and
    checked, and gives each row its record type, by the target ID."""
    options = options or PreflightOptions()
    if options.source_time_zone is not None:
        check_time_zone(options.source_time_zone)
    frame = pl.read_parquet(table)
    if not frame.columns or frame.columns[0] != LINEAGE_COLUMN:
        raise PreflightTableError
    marks = payload_excluded(table)
    columns = [name for name in frame.columns if name != LINEAGE_COLUMN]
    mapping_report: MappingReport = check_mapping(mapping, describe, columns)
    work, checked = _work_frame(frame, mapping, describe, options, record_type_ids)
    run = _Run(work, mapping, describe, options)
    if not any(f.code == "object_mismatch" for f in mapping_report.findings):
        _run_checks(run, checked)
    found = run.diagnostics()
    found.write_parquet(diagnostics)
    counts = _counts(found)
    blocking = [code for code, state in ROW_CHECKS.items() if state is Readiness.BLOCKED]
    blocked = found.filter(pl.col("code").is_in(blocking))[LINEAGE_COLUMN].unique()
    warned = found.filter(~pl.col(LINEAGE_COLUMN).is_in(blocked.implode()))[LINEAGE_COLUMN]
    _write_ready(frame, blocked, marks, ready)
    report = PreflightReport(
        readiness=combined_readiness(mapping_report, counts),
        mapping=mapping_report,
        rows=frame.height,
        rows_ready=frame.height - blocked.len(),
        rows_warning=warned.n_unique(),
        rows_blocked=blocked.len(),
        counts=counts,
    )
    log_event(
        _LOG,
        logging.INFO,
        "preflight.checked",
        operation=mapping.operation.value,
        readiness=report.readiness.value,
        rows=report.rows,
        rows_blocked=report.rows_blocked,
        rows_warning=report.rows_warning,
        checks=len(counts),
    )
    return report


__all__ = ["run_preflight"]
