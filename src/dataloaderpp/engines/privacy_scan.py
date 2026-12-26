"""Sensitive field detection engine (INT-136, PRV-01, PRV-05, SPEC §8.1).

``scan_table`` reads every value of every column of a parsed table (a Parquet file whose
first column is the lineage column) in the workspace's DuckDB. Patterns run as RE2 regular
expressions inside DuckDB, which take time in proportion to the text read, so a custom
pattern can't make a scan hang. Each value is compared trimmed and must match whole.

Only counts and redacted shapes leave DuckDB: a shape is computed in SQL, so no record
value reaches Python.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

import duckdb

from dataloaderpp.core.privacy import (
    FREE_TEXT_LENGTH,
    FREE_TEXT_SHARE,
    MAX_SHAPE,
    Candidate,
    CustomRuleInvalidError,
    DetectionReport,
    Detector,
    FieldDetection,
    ObjectSensitivity,
    SensitiveCategory,
    confidence,
    name_matches,
)
from dataloaderpp.core.profiling import ProfileNotATableError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

#: Columns one query reads; each brings a count and a shape per value detector.
COLUMN_BATCH: Final = 10
_ORDER: Final = {category: index for index, category in enumerate(SensitiveCategory)}


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def check_patterns(con: duckdb.DuckDBPyConnection, rules: tuple[Detector, ...]) -> None:
    """Refuse a custom pattern that RE2 can't compile, before any value is read."""
    for rule in rules:
        if rule.custom and rule.pattern is not None:
            try:
                con.execute(f"SELECT regexp_full_match('', {_literal(rule.pattern)})").fetchall()
            except duckdb.Error as error:
                raise CustomRuleInvalidError(
                    f"the pattern of {rule.id.removeprefix('custom.')} is not a valid "
                    "regular expression (RE2 syntax)"
                ) from error


def _value_test(rule: Detector, value: str) -> str | None:
    if rule.pattern is not None:
        return f"regexp_full_match(trim({value}), {_literal(rule.pattern)})"
    if rule.values:
        listed = ", ".join(_literal(v) for v in rule.values)
        return f"lower(trim({value})) IN ({listed})"
    return None


def _shape(value: str) -> str:
    text = f"left(trim({value}), {MAX_SHAPE + 1})"
    for pattern, replacement in (
        (r"\p{N}", "9"),
        (r"\p{Lu}", "A"),
        (r"[\p{Ll}\p{Lt}\p{Lm}\p{Lo}]", "a"),
    ):
        text = f"regexp_replace({text}, {_literal(pattern)}, {_literal(replacement)}, 'g')"
    return (
        f"CASE WHEN length(trim({value})) > {MAX_SHAPE} "
        f"THEN left({text}, {MAX_SHAPE}) || '…' ELSE {text} END"
    )


def _columns(con: duckdb.DuckDBPyConnection, raw: str) -> tuple[str, ...]:
    described = con.execute(f"DESCRIBE SELECT * FROM {raw}").fetchall()  # noqa: S608 - quoted path
    names = tuple(str(row[0]) for row in described)
    if not names or names[0] != LINEAGE_COLUMN:
        raise ProfileNotATableError
    return names[1:]


def table_columns(con: duckdb.DuckDBPyConnection, table: Path) -> tuple[str, ...]:
    """The data columns of a parsed table, without the lineage column."""
    return _columns(con, f"read_parquet({_literal(str(table))})")


def _plan(name: str, rules: tuple[Detector, ...]) -> list[tuple[Detector, bool, str | None]]:
    """The detectors that apply to a column: (detector, name matched, value test)."""
    plan = []
    for rule in rules:
        named = bool(rule.aliases) and name_matches(name, rule.aliases)
        if rule.needs_name and not named:
            continue
        test = _value_test(rule, "v")
        if test is None and not named:
            continue
        plan.append((rule, named, test))
    return plan


def _detect(
    name: str,
    plan: list[tuple[Detector, bool, str | None]],
    counts: list[Any],
) -> FieldDetection:
    non_blank, long_text = int(counts[0] or 0), int(counts[1] or 0)
    found: dict[SensitiveCategory, Candidate] = {}
    position = 2
    for rule, named, test in plan:
        matches, evidence = 0, None
        share: float | None = None
        if test is not None:
            matches, evidence = int(counts[position] or 0), counts[position + 1]
            position += 2
            share = matches / non_blank if non_blank else 0.0
        if rule.category is SensitiveCategory.FREE_TEXT and test is None:
            matches = long_text
        score = confidence(name_match=named, has_values=non_blank > 0, share=share)
        if score <= 0:
            continue
        candidate = Candidate(
            category=rule.category,
            detector_id=rule.id,
            detector_version="custom/1" if rule.custom else "1",
            confidence=score,
            name_match=named,
            match_count=matches,
            scanned_count=non_blank,
            evidence=(str(evidence),) if evidence else (),
        )
        held = found.get(rule.category)
        if held is None or candidate.confidence > held.confidence:
            found[rule.category] = candidate
    if (
        SensitiveCategory.FREE_TEXT not in found
        and non_blank
        and long_text / non_blank >= FREE_TEXT_SHARE
    ):
        found[SensitiveCategory.FREE_TEXT] = Candidate(
            category=SensitiveCategory.FREE_TEXT,
            detector_id="free_text.long_values",
            detector_version="1",
            confidence=0.6,
            name_match=False,
            match_count=long_text,
            scanned_count=non_blank,
        )
    ranked = sorted(found.values(), key=lambda c: (-c.confidence, _ORDER[c.category]))
    return FieldDetection(field_id=name, scanned_count=non_blank, candidates=tuple(ranked))


def scan_table(
    con: duckdb.DuckDBPyConnection,
    table: Path,
    rules: tuple[Detector, ...],
    *,
    custom_rules: tuple[str, ...] = (),
    sensitivity: ObjectSensitivity | None = None,
) -> DetectionReport:
    """Scan every value of the parsed table at ``table`` with ``rules``. With the org's
    ``sensitivity`` labels for the table's object, a column named like a field carries
    that field's label (INT-137)."""
    check_patterns(con, rules)
    raw = f"read_parquet({_literal(str(table))})"
    columns = _columns(con, raw)
    as_text = ", ".join(f"CAST({_ident(n)} AS VARCHAR) AS {_ident(n)}" for n in columns)
    base = f"(SELECT {as_text} FROM {raw})" if columns else raw  # noqa: S608 - quoted names and path
    rows = int(con.execute(f"SELECT count(*) FROM {raw}").fetchone()[0])  # type: ignore[index] # noqa: S608 - quoted path
    fields: list[FieldDetection] = []
    for start in range(0, len(columns), COLUMN_BATCH):
        batch = columns[start : start + COLUMN_BATCH]
        plans, selects = [], []
        for name in batch:
            value = _ident(name)
            filled = f"{value} IS NOT NULL AND trim({value}) <> ''"
            plan = _plan(name, rules)
            plans.append(plan)
            selects.append(f"count(*) FILTER (WHERE {filled})")
            selects.append(
                f"count(*) FILTER (WHERE {filled} AND length(trim({value})) >= "
                f"{FREE_TEXT_LENGTH} AND contains(trim({value}), ' '))"
            )
            for rule, _named, test in plan:
                if test is None:
                    continue
                where = f"{filled} AND {_value_test(rule, value)}"
                selects.append(f"count(*) FILTER (WHERE {where})")
                selects.append(f"min({_shape(value)}) FILTER (WHERE {where})")
        row = con.execute(f"SELECT {', '.join(selects)} FROM {base}").fetchone()  # noqa: S608 - quoted names and literals
        values = list(row or ())
        position = 0
        for name, plan in zip(batch, plans, strict=True):
            width = 2 + 2 * sum(1 for _r, _n, test in plan if test is not None)
            found = _detect(name, plan, values[position : position + width])
            org = sensitivity.for_field(name) if sensitivity is not None else None
            fields.append(found.model_copy(update={"org": org}) if org is not None else found)
            position += width
    return DetectionReport(rows=rows, fields=tuple(fields), custom_rules=custom_rules)
