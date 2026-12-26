"""Privacy gate engine (INT-142, SPEC §8.6): check a masked table against its source.

``verify_masked`` reads the table a policy was applied to and the masked table, joins
them row by row on the lineage column and checks every outgoing field:

- execution: the masked table has exactly the fields the plan sends, every row, and no
  value that should have been masked was left empty;
- output shape: made-up values look the way their strategy makes them (pool words, the
  555-0100 to 555-0199 range, reserved email domains, tokens, approved fixtures, the
  coarser value a generalization or bucket gives);
- carry-over: a masked value equal to its source. Legitimate overlaps are allowed: a
  source email already at the reserved domain, a phone already in the fictional range,
  a fixture value already in the set, a common first name the pools also hold. A row that
  keeps two or more original name or address values blocks;
- uniqueness of unique fields, and one made-up value per member for fields that follow
  the identity key;
- kept fields that the detectors still find sensitive.

Only counts and field names come out; no value leaves this module.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.masking import (
    AREA_CODES,
    DEFAULT_EMAIL_DOMAIN,
    ENTITY_SCOPED,
    KEYED,
    REDACTED,
    TOKEN_LENGTH,
    FixtureSet,
    NamePools,
    bucket,
    canonical_key,
    fixture_for,
    generalize,
)
from dataloaderpp.core.privacy import CATEGORY_LABELS, FieldDetection, SensitiveCategory
from dataloaderpp.core.privacy_gate import GateCheck, GateFinding, GateSeverity
from dataloaderpp.core.privacy_policy import FieldRule, Granularity, Strategy
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN

_TEXT: Final = pl.String
_OUT: Final = "\x1fgate_out"
_KEY: Final = "\x1fgate_identity"
_DATE: Final = re.compile(r"^\d{4}-\d{2}-\d{2}")
_PHONE: Final = re.compile(r"^\((\d{3})\) 555-01\d{2}$")
_USERNAME: Final = re.compile(r"^[a-z0-9]+\.[a-z2-7]{8}$")
_TOKEN: Final = re.compile(rf"^[a-z2-7]{{{TOKEN_LENGTH}}}$")
_EMAIL_LOCAL: Final = re.compile(r"^[a-z0-9]+\.[a-z0-9]+\.[a-z2-7]{6}$")
#: Kept fields where any of these is found block; the rest go to review.
BLOCK_WHEN_KEPT: Final = frozenset(
    {
        SensitiveCategory.SSN,
        SensitiveCategory.TIN_EIN,
        SensitiveCategory.ITIN,
        SensitiveCategory.GOVERNMENT_ID,
        SensitiveCategory.FINANCIAL_ACCOUNT,
    }
)
#: Name and address strategies, and how much one carried-over value counts toward
#: identifying the row: two points in one row block.
_NAME_WEIGHT: Final = {
    Strategy.SYNTHETIC_FIRST_NAME: 1,
    Strategy.SYNTHETIC_LAST_NAME: 1,
    Strategy.SYNTHETIC_CITY: 1,
    Strategy.SYNTHETIC_POSTAL_CODE: 1,
    Strategy.SYNTHETIC_FULL_NAME: 2,
    Strategy.SYNTHETIC_STREET: 2,
}
_POOL: Final = {
    Strategy.SYNTHETIC_FIRST_NAME: "first_names",
    Strategy.SYNTHETIC_LAST_NAME: "last_names",
    Strategy.SYNTHETIC_STREET: "streets",
    Strategy.SYNTHETIC_CITY: "cities",
    Strategy.SYNTHETIC_POSTAL_CODE: "postal_codes",
}
#: Values that must come out whenever one went in.
_FILLS: Final = KEYED | {Strategy.REDACT, Strategy.APPROVED_TEST_FIXTURE}


def _finding(
    check: GateCheck, severity: GateSeverity, message: str, *, field: str | None, count: int = 0
) -> GateFinding:
    return GateFinding(check=check, severity=severity, field=field, count=count, message=message)


def _present(column: pl.Series) -> pl.Series:
    return column.is_not_null() & (column.str.strip_chars() != "")


def _full_name(pools: NamePools) -> Callable[[str], bool]:
    first, last = set(pools.first_names), set(pools.last_names)

    def ok(value: str) -> bool:
        return any(
            value[:i] in first and value[i + 1 :] in last
            for i, char in enumerate(value)
            if char == " "
        )

    return ok


def _email(rule: FieldRule) -> Callable[[str], bool]:
    domain = (rule.domain or DEFAULT_EMAIL_DOMAIN).lower()

    def ok(value: str) -> bool:
        local, at, host = value.rpartition("@")
        return bool(at) and host.lower() == domain and bool(_EMAIL_LOCAL.match(local))

    return ok


def _phone(value: str) -> bool:
    found = _PHONE.match(value)
    return found is not None and found.group(1) in AREA_CODES


def _shape_test(
    name: str, rule: FieldRule, pools: NamePools, fixtures: Mapping[str, FixtureSet]
) -> Callable[[str], bool] | None:
    """How a made-up value of this strategy must look; ``None`` when nothing to test."""
    strategy = rule.strategy
    pooled = _POOL.get(strategy)
    if pooled is not None:
        allowed = set(getattr(pools, pooled))
        return allowed.__contains__
    match strategy:
        case Strategy.SYNTHETIC_FULL_NAME:
            return _full_name(pools)
        case Strategy.SYNTHETIC_EMAIL:
            return _email(rule)
        case Strategy.SYNTHETIC_PHONE:
            return _phone
        case Strategy.SYNTHETIC_USERNAME:
            return lambda value: bool(_USERNAME.match(value))
        case Strategy.DETERMINISTIC_TOKEN:
            return lambda value: bool(_TOKEN.match(value))
        case Strategy.APPROVED_TEST_FIXTURE:
            return set(fixture_for(rule, fixtures, field=name).values).__contains__
        case Strategy.REDACT:
            text = rule.text or REDACTED
            return lambda value: value == text
        case Strategy.DATE_SHIFT:
            return lambda value: bool(_DATE.match(value))
    return None


def _overlap(
    name: str, rule: FieldRule, fixtures: Mapping[str, FixtureSet]
) -> Callable[[str], bool] | None:
    """Source values that were already safe, so an equal output is no carry-over."""
    match rule.strategy:
        case Strategy.SYNTHETIC_EMAIL:
            domain = "@" + (rule.domain or DEFAULT_EMAIL_DOMAIN).lower()
            return lambda value: value.strip().lower().endswith(domain)
        case Strategy.SYNTHETIC_PHONE:
            return lambda value: _phone(value.strip())
        case Strategy.APPROVED_TEST_FIXTURE:
            values = set(fixture_for(rule, fixtures, field=name).values)
            return lambda value: value.strip() in values
        case Strategy.REDACT:
            text = rule.text or REDACTED
            return lambda value: value.strip() == text
    return None


def _rows_where(column: pl.Series, mask: pl.Series, test: Callable[[str], bool]) -> pl.Series:
    """Rows in ``mask`` whose value fails ``test``, worked out once per distinct value."""
    values = column.filter(mask).unique().to_list()
    failing = [value for value in values if not test(value)]
    return mask & column.is_in(failing) if failing else pl.Series([False] * column.len())


def _recomputed(rule: FieldRule) -> Callable[[str], str | None] | None:
    if rule.strategy is Strategy.BUCKET and rule.bucket_size is not None:
        size = rule.bucket_size
        return lambda value: bucket(value, size)
    if (
        rule.strategy is Strategy.GENERALIZE
        and rule.granularity is not None
        and rule.granularity is not Granularity.STATE
    ):
        granularity = rule.granularity
        return lambda value: generalize(value, granularity)
    return None


class _Checker:
    def __init__(
        self,
        frame: pl.DataFrame,
        pools: NamePools,
        fixtures: Mapping[str, FixtureSet],
        identity: pl.Series | None,
    ) -> None:
        self.frame = frame
        self.pools = pools
        self.fixtures = fixtures
        self.identity = identity
        self.findings: list[GateFinding] = []
        self.name_points = pl.Series([0] * frame.height, dtype=pl.Int64)

    def add(
        self,
        check: GateCheck,
        severity: GateSeverity,
        message: str,
        *,
        field: str | None,
        count: int = 0,
    ) -> None:
        self.findings.append(_finding(check, severity, message, field=field, count=count))

    def field(self, name: str, rule: FieldRule) -> None:
        before = self.frame[name].cast(_TEXT)
        after = self.frame[name + _OUT].cast(_TEXT)
        had, out = _present(before), _present(after)
        strategy = rule.strategy
        if strategy is Strategy.NULL:
            self._count(GateCheck.OUTPUT_SHAPE, name, out, "value(s) left in a field set to empty")
            return
        if strategy in _FILLS:
            self._count(
                GateCheck.EXECUTION, name, had & ~out, "value(s) left empty that had a source value"
            )
        recompute = _recomputed(rule)
        if recompute is not None:
            self._generalized(name, rule, before, after, out, recompute)
            return
        test = _shape_test(name, rule, self.pools, self.fixtures)
        if test is not None:
            bad = _rows_where(after, out, test)
            self._count(
                GateCheck.OUTPUT_SHAPE, name, bad, f"value(s) that don't look like {strategy.value}"
            )
        self._carry_over(name, rule, before, after, had & out)
        if rule.unique:
            self._uniqueness(name, rule, before, after, out)
        if strategy in ENTITY_SCOPED and rule.scope == "entity" and self.identity is not None:
            self._consistency(name, self.identity, after, out)

    def _uniqueness(
        self, name: str, rule: FieldRule, before: pl.Series, after: pl.Series, out: pl.Series
    ) -> None:
        """One made-up value per member (or per source value): a value given to two
        different members or source values is a repeat."""
        entity = (
            rule.strategy in ENTITY_SCOPED and rule.scope == "entity" and self.identity is not None
        )
        frame = pl.DataFrame(
            {
                "before": before,
                "value": after,
                "key": self.identity if entity else pl.Series([None] * before.len(), dtype=_TEXT),
            }
        ).filter(out)
        by_value = pl.concat_str(pl.lit("v:"), pl.col("before").str.strip_chars())
        owner = (
            pl.when(pl.col("key").is_not_null())
            .then(pl.concat_str(pl.lit("k:"), pl.col("key")))
            .otherwise(by_value)
        )
        pairs = frame.select(owner.alias("owner"), "value").unique()
        counts = pairs.group_by("value").len()
        repeats = int((counts["len"] - 1).sum())
        if repeats:
            self.add(
                GateCheck.UNIQUENESS,
                GateSeverity.BLOCK,
                f"{repeats} repeated value(s) in a unique field",
                field=name,
                count=repeats,
            )

    def _count(self, check: GateCheck, name: str, rows: pl.Series, what: str) -> None:
        count = int(rows.sum())
        if count:
            self.add(check, GateSeverity.BLOCK, f"{count} {what}", field=name, count=count)

    def _generalized(
        self,
        name: str,
        rule: FieldRule,
        before: pl.Series,
        after: pl.Series,
        out: pl.Series,
        recompute: Callable[[str], str | None],
    ) -> None:
        sources = before.drop_nulls().unique().to_list()
        expected = before.replace_strict(
            sources, [recompute(v) for v in sources], default=None, return_dtype=_TEXT
        )
        wrong = out & (expected.is_null() | (after != expected)).fill_null(value=True)
        self._count(GateCheck.OUTPUT_SHAPE, name, wrong, "value(s) not coarsened as the rule says")
        if rule.granularity is Granularity.ZIP3:
            self.add(
                GateCheck.OUTPUT_SHAPE,
                GateSeverity.REVIEW,
                "ZIP3 keeps the first three digits of every ZIP code, including areas under "
                "20,000 people that HIPAA Safe Harbor would set to 000",
                field=name,
            )

    def _carry_over(
        self, name: str, rule: FieldRule, before: pl.Series, after: pl.Series, both: pl.Series
    ) -> None:
        same = both & (before.str.strip_chars() == after.str.strip_chars())
        if not bool(same.any()):
            return
        weight = _NAME_WEIGHT.get(rule.strategy)
        if weight is not None:
            self.name_points = self.name_points + same.cast(pl.Int64) * weight
            count = int(same.sum())
            self.add(
                GateCheck.CARRY_OVER,
                GateSeverity.INFO,
                f"{count} value(s) equal their source; the made-up pools share common words",
                field=name,
                count=count,
            )
            return
        overlap = _overlap(name, rule, self.fixtures)
        if overlap is not None:
            same = _rows_where(before, same, overlap)
        self._count(GateCheck.CARRY_OVER, name, same, "masked value(s) equal their source")

    def _consistency(
        self, name: str, identity: pl.Series, after: pl.Series, out: pl.Series
    ) -> None:
        keyed = pl.DataFrame({"key": identity, "value": after}).filter(out & identity.is_not_null())
        if keyed.is_empty():
            return
        split = int(
            keyed.group_by("key")
            .agg(pl.col("value").n_unique().alias("n"))
            .filter(pl.col("n") > 1)
            .height
        )
        if split:
            self.add(
                GateCheck.CONSISTENCY,
                GateSeverity.BLOCK,
                f"{split} member(s) got more than one made-up value",
                field=name,
                count=split,
            )

    def kept(self, name: str, rule: FieldRule, detection: FieldDetection | None) -> None:
        if rule.approved_free_text:
            self.add(
                GateCheck.KEPT_FIELDS,
                GateSeverity.REVIEW,
                "free text kept as it is with the policy's approval",
                field=name,
            )
        if detection is None:
            return
        found = [c for c in detection.candidates if c.level != "low"]
        if found:
            blocks = any(c.category in BLOCK_WHEN_KEPT for c in found)
            labels = ", ".join(sorted({CATEGORY_LABELS[c.category] for c in found}))
            count = max(c.match_count for c in found)
            self.add(
                GateCheck.KEPT_FIELDS,
                GateSeverity.BLOCK if blocks else GateSeverity.REVIEW,
                f"a kept field still looks like: {labels}",
                field=name,
                count=count,
            )
        if detection.org is not None and detection.org.marked:
            self.add(
                GateCheck.KEPT_FIELDS,
                GateSeverity.REVIEW,
                "Salesforce marks this kept field as sensitive",
                field=name,
            )


def _identity(frame: pl.DataFrame) -> pl.Series:
    """Each row's member, as the masking compared it (canonical key)."""
    raw = frame[_KEY]
    keys = raw.drop_nulls().unique().to_list()
    return raw.replace_strict(
        keys, [canonical_key(k) for k in keys], default=None, return_dtype=_TEXT
    )


def verify_masked(
    source: Path,
    masked: Path,
    plan: Sequence[tuple[str, FieldRule]],
    pools: NamePools,
    fixtures: Mapping[str, FixtureSet],
    *,
    identity_column: str | None,
    kept: Mapping[str, FieldDetection],
) -> tuple[int, tuple[GateFinding, ...]]:
    """Check ``masked`` against ``source``; return the masked row count and the findings."""
    before = pl.read_parquet(source)
    after = pl.read_parquet(masked)
    findings: list[GateFinding] = []
    expected = [name for name, rule in plan if rule.strategy is not Strategy.DROP]
    actual = [c for c in after.columns if c != LINEAGE_COLUMN]
    for name in sorted(set(expected) - set(actual)):
        findings.append(
            _finding(
                GateCheck.EXECUTION, GateSeverity.BLOCK, "an outgoing field is missing", field=name
            )
        )
    for name in sorted(set(actual) - set(expected)):
        findings.append(
            _finding(
                GateCheck.EXECUTION,
                GateSeverity.BLOCK,
                "a field the plan drops or doesn't name is in the masked table",
                field=name,
            )
        )
    if LINEAGE_COLUMN not in after.columns or LINEAGE_COLUMN not in before.columns:
        findings.append(
            _finding(
                GateCheck.EXECUTION,
                GateSeverity.BLOCK,
                "the rows can't be matched to the source (no lineage column)",
                field=None,
            )
        )
        return after.height, tuple(findings)
    if after.height != before.height or not before[LINEAGE_COLUMN].sort().equals(
        after[LINEAGE_COLUMN].sort()
    ):
        findings.append(
            _finding(
                GateCheck.EXECUTION,
                GateSeverity.BLOCK,
                f"the masked table has {after.height} row(s), the source {before.height}",
                field=None,
                count=abs(after.height - before.height),
            )
        )
        return after.height, tuple(findings)
    shared = [name for name in expected if name in actual and name in before.columns]
    identity = (
        [pl.col(identity_column).cast(_TEXT).alias(_KEY)]
        if identity_column is not None and identity_column in before.columns
        else []
    )
    frame = before.select([LINEAGE_COLUMN, *shared, *identity]).join(
        after.select([LINEAGE_COLUMN, *shared]), on=LINEAGE_COLUMN, how="inner", suffix=_OUT
    )
    checker = _Checker(frame, pools, fixtures, _identity(frame) if identity else None)
    rules = dict(plan)
    for name in shared:
        rule = rules[name]
        if rule.strategy is Strategy.KEEP:
            checker.kept(name, rule, kept.get(name))
        else:
            checker.field(name, rule)
    rows = int((checker.name_points >= 2).sum())
    if rows:
        checker.add(
            GateCheck.CARRY_OVER,
            GateSeverity.BLOCK,
            f"{rows} row(s) keep two or more original name or address values",
            field=None,
            count=rows,
        )
    return after.height, (*findings, *checker.findings)


def rows_outside(child: Path, parent: Path) -> int | None:
    """How many rows of the ``child`` table are not, unchanged, rows of ``parent``
    (INT-143); None when the two don't have the same columns. Rows are compared on every
    column, lineage included, with empty values equal to each other."""
    columns = pl.read_parquet_schema(child)
    if set(columns) != set(pl.read_parquet_schema(parent)):
        return None
    names = list(columns)
    outside = (
        pl.scan_parquet(child)
        .select(names)
        .join(pl.scan_parquet(parent).select(names), on=names, how="anti", nulls_equal=True)
        .select(pl.len())
        .collect()
    )
    return int(outside.item())
