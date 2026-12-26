"""Masking engine (INT-140): apply a field plan to a parsed table.

``mask_table`` reads a table (a Parquet file whose first column is the lineage column),
applies one strategy per outgoing field and writes the masked table to ``target`` with the
table's payload marks. A value-to-value strategy is worked out once per distinct value and
applied with a lookup, so a field with many repeats costs little. Every rule is checked
before anything is written: a missing fixture set, a set that runs out or a state field
that isn't there stops the run with nothing written.

Nothing here logs a value; the summary holds counts only.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.masking import (
    ENTITY_SCOPED,
    KEYED,
    REDACTED,
    STRATEGY_VERSION,
    AllocationStore,
    FieldMasked,
    FixtureSet,
    MaskCollisionError,
    MaskIdentityMissingError,
    MaskPlanIncompleteError,
    MaskRuleUnusableError,
    MaskTruncationError,
    MemoryAllocations,
    NamePools,
    allocate_fixtures,
    allocate_unique,
    bucket,
    canonical_key,
    entity_input,
    fixture_for,
    generalize,
    keyed_values,
    shift_date,
    shift_offset,
    state_field,
)
from dataloaderpp.core.masking_keys import MaskKey
from dataloaderpp.core.privacy_policy import FieldRule, Granularity, Strategy
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY, payload_excluded

_SHIFT_DOMAIN: Final = "date_shift"
_TEXT: Final = pl.String


def _distinct(column: pl.Series) -> list[str]:
    """The distinct values worth masking: not missing and not blank."""
    values = column.cast(_TEXT).drop_nulls().unique().to_list()
    return [value for value in values if value.strip()]


def _lookup(name: str, mapping: dict[str, str | None]) -> pl.Expr:
    """Replace each value through ``mapping``; anything not in it (missing or blank)
    stays as it was, since there is nothing in it to hide."""
    source = pl.col(name).cast(_TEXT)
    if not mapping:
        return source
    keys = list(mapping)
    return (
        pl.when(source.is_in(keys))
        .then(source.replace_strict(keys, list(mapping.values()), default=None, return_dtype=_TEXT))
        .otherwise(source)
        .alias(name)
    )


def check_plan(columns: Sequence[str], plan: Sequence[tuple[str, FieldRule]]) -> None:
    """Every outgoing column has exactly one rule, and every rule names a column."""
    outgoing = [c for c in columns if c != LINEAGE_COLUMN]
    named = [name for name, _ in plan]
    missing = [c for c in outgoing if c not in named]
    extra = [n for n in named if n not in outgoing]
    if missing or extra or len(set(named)) != len(named):
        raise MaskPlanIncompleteError(
            f"{len(missing)} outgoing field(s) have no strategy and {len(extra)} rule(s) name "
            "fields the table doesn't have"
        )


class _Masker:
    def __init__(
        self,
        frame: pl.DataFrame,
        key: MaskKey,
        pools: NamePools,
        fixtures: Mapping[str, FixtureSet],
        *,
        identity_column: str | None,
        object_name: str,
        strict: bool,
        allocations: AllocationStore,
    ) -> None:
        self.frame = frame
        self.key = key
        self.pools = pools
        self.fixtures = fixtures
        self.identity = identity_column if identity_column in frame.columns else None
        self.object_name = object_name
        self.strict = strict
        self.allocations = allocations

    def apply(self, name: str, rule: FieldRule) -> tuple[pl.Expr | None, FieldMasked]:
        column = self.frame[name]
        present = _distinct(column)
        values_in = int(
            column.cast(_TEXT).drop_nulls().str.strip_chars().str.len_chars().gt(0).sum()
        )
        strategy = rule.strategy
        stats = FieldMasked(field=name, strategy=strategy, values_in=values_in)
        if strategy in _CONSTANT:
            return _constant(name, rule, present), stats
        if strategy in KEYED:
            return self._keyed(name, rule, present, stats)
        match strategy:
            case Strategy.APPROVED_TEST_FIXTURE:
                fixture = fixture_for(rule, self.fixtures, field=name)
                mapping = allocate_fixtures(present, fixture, self.key, field=name)
                used = stats.model_copy(update={"fixtures_used": len(mapping)})
                return _lookup(name, dict(mapping)), used
            case Strategy.DATE_SHIFT:
                return self._shift(name, rule, stats)
            case Strategy.GENERALIZE if rule.granularity is Granularity.STATE:
                return self._state(name), stats
            case Strategy.GENERALIZE:
                granularity = rule.granularity or Granularity.YEAR
                mapped = {v: generalize(v, granularity) for v in present}
                return _unreadable(name, mapped, stats)
            case Strategy.BUCKET:
                size = rule.bucket_size or 1.0
                return _unreadable(name, {v: bucket(v, size) for v in present}, stats)
        raise MaskRuleUnusableError(f"{strategy} isn't a masking strategy this version runs")

    def _map(
        self, rule: FieldRule, inputs: list[str], field: str
    ) -> tuple[dict[str, str], int | None]:
        if rule.unique:
            return allocate_unique(
                rule, inputs, self.key, self.pools, self.allocations, field=field
            )
        mapping = keyed_values(rule, inputs, self.key, self.pools)
        if rule.strategy is Strategy.DETERMINISTIC_TOKEN and len(set(mapping.values())) < len(
            mapping
        ):
            raise MaskCollisionError(f"two values of {field} got the same token")
        return mapping, None

    def _keyed(
        self, name: str, rule: FieldRule, present: list[str], stats: FieldMasked
    ) -> tuple[pl.Expr, FieldMasked]:
        """A made-up value per value, or per person when the object names an identity key
        (§8.4): the same member gets the same made-up name in every object, and two
        members with the same name stay apart."""
        entity = (
            self.identity is not None and rule.scope == "entity" and rule.strategy in ENTITY_SCOPED
        )
        if not entity or self.identity is None:
            mapping, allocated = self._map(rule, present, name)
            done = stats.model_copy(update={"scope": "value", "allocated": allocated})
            return _lookup(name, dict(mapping)), done
        pairs = self.frame.select(
            pl.col(self.identity).cast(_TEXT).alias("e"), pl.col(name).cast(_TEXT).alias("v")
        ).filter(pl.col("v").is_not_null() & (pl.col("v").str.strip_chars() != ""))
        canon = {raw: canonical_key(raw) for raw in pairs["e"].unique().to_list()}
        orphans = pairs.filter(
            pl.col("e").is_null() | pl.col("e").is_in([r for r, c in canon.items() if c is None])
        )
        if orphans.height and self.strict:
            raise MaskIdentityMissingError(
                f"{orphans.height} row(s) have a value in {name} but no {self.identity}"
            )
        inputs = sorted({entity_input(c) for c in canon.values() if c is not None})
        mapping, allocated = self._map(rule, inputs, name)
        by_raw = {
            raw: mapping[entity_input(c)] for raw, c in canon.items() if raw is not None and c
        }
        fallback, _ = (
            self._map(rule, _distinct(orphans["v"]), name) if orphans.height else ({}, None)
        )
        source = pl.col(name).cast(_TEXT)
        ident = pl.col(self.identity).cast(_TEXT)
        blank = source.is_null() | (source.str.strip_chars() == "")
        keys = list(by_raw)
        followed = (
            ident.replace_strict(keys, list(by_raw.values()), default=None, return_dtype=_TEXT)
            if keys
            else pl.lit(None, dtype=_TEXT)
        )
        own = _lookup(name, dict(fallback)) if fallback else pl.lit(None, dtype=_TEXT)
        expr = (
            pl.when(blank)
            .then(source)
            .when(ident.is_in(keys) if keys else pl.lit(value=False))
            .then(followed)
            .otherwise(own)
            .alias(name)
        )
        done = stats.model_copy(
            update={"scope": "entity", "allocated": allocated, "identity_missing": orphans.height}
        )
        return expr, done

    def _state(self, name: str) -> pl.Expr:
        sibling = state_field(name, self.frame.columns)
        if sibling is None:
            raise MaskRuleUnusableError(
                f"{name} is generalized to its state, but the table has no state field "
                "for that address"
            )
        source = pl.col(name).cast(_TEXT)
        blank = source.is_null() | (source.str.strip_chars() == "")
        return pl.when(blank).then(source).otherwise(pl.col(sibling).cast(_TEXT)).alias(name)

    def _shift(self, name: str, rule: FieldRule, stats: FieldMasked) -> tuple[pl.Expr, FieldMasked]:
        low, high = rule.offset_days_min or 0, rule.offset_days_max or 0
        domain = rule.token_domain or _SHIFT_DOMAIN
        whole = shift_offset(
            self.key.digest(domain, STRATEGY_VERSION, f"object:{self.object_name}"), low, high
        )
        if self.identity is None:
            mapped = {v: shift_date(v, whole) for v in _distinct(self.frame[name])}
            expr, done = _unreadable(name, mapped, stats)
            return expr, done.model_copy(update={"shift_scope": "object"})
        pairs = (
            self.frame.select(
                pl.col(self.identity).cast(_TEXT).alias("e"), pl.col(name).cast(_TEXT).alias("v")
            )
            .drop_nulls("v")
            .unique()
        )
        offsets: dict[str | None, int] = {}
        shifted: dict[tuple[str | None, str], str | None] = {}
        for entity, value in pairs.iter_rows():
            if not value.strip():
                continue
            if entity not in offsets:
                offsets[entity] = (
                    whole
                    if entity is None or not entity.strip()
                    else shift_offset(
                        self.key.digest(domain, STRATEGY_VERSION, f"entity:{entity}"), low, high
                    )
                )
            moved = shift_date(value, offsets[entity])
            shifted[(entity, value)] = moved
        lookup = pl.DataFrame(
            {
                "e": [e for e, _ in shifted],
                "v": [v for _, v in shifted],
                "m": list(shifted.values()),
            },
            schema={"e": _TEXT, "v": _TEXT, "m": _TEXT},
        )
        joined = self.frame.select(
            pl.col(self.identity).cast(_TEXT).alias("e"), pl.col(name).cast(_TEXT).alias("v")
        ).join(lookup, on=["e", "v"], how="left", nulls_equal=True, maintain_order="left")
        source = joined["v"]
        masked = joined["m"]
        blank = source.is_null() | (source.str.strip_chars() == "")
        result = pl.select(pl.when(blank).then(source).otherwise(masked)).to_series()
        unreadable = int((~blank & masked.is_null()).sum())
        done = stats.model_copy(update={"unreadable": unreadable, "shift_scope": "entity"})
        return pl.lit(result.alias(name)), done


_CONSTANT: Final = frozenset({Strategy.KEEP, Strategy.DROP, Strategy.NULL, Strategy.REDACT})


def _constant(name: str, rule: FieldRule, present: list[str]) -> pl.Expr | None:
    """Keep, drop (``None``), empty, or replace every value with the same text."""
    match rule.strategy:
        case Strategy.KEEP:
            return pl.col(name)
        case Strategy.NULL:
            return pl.lit(None, dtype=_TEXT).alias(name)
        case Strategy.REDACT:
            return _lookup(name, dict.fromkeys(present, rule.text or REDACTED))
    return None


def _unreadable(
    name: str, mapped: dict[str, str | None], stats: FieldMasked
) -> tuple[pl.Expr, FieldMasked]:
    """A lookup whose misses become empty; ``mask_table`` counts the rows left empty."""
    return _lookup(name, mapped), stats


def mask_table(
    source: Path,
    target: Path,
    plan: Sequence[tuple[str, FieldRule]],
    key: MaskKey,
    pools: NamePools,
    fixtures: Mapping[str, FixtureSet],
    *,
    identity_column: str | None,
    object_name: str,
    strict: bool = True,
    allocations: AllocationStore | None = None,
    lengths: Mapping[str, int] | None = None,
) -> tuple[int, tuple[FieldMasked, ...], tuple[str, ...]]:
    """Mask the table at ``source`` into ``target``; return the row count, what each field
    went through and the dropped fields. ``lengths`` are the target fields' lengths: a
    made-up value longer than its field stops the run rather than being cut."""
    target.unlink(missing_ok=True)
    frame = pl.read_parquet(source)
    check_plan(frame.columns, plan)
    masker = _Masker(
        frame,
        key,
        pools,
        fixtures,
        identity_column=identity_column,
        object_name=object_name,
        strict=strict,
        allocations=allocations if allocations is not None else MemoryAllocations(),
    )
    exprs: list[pl.Expr] = [pl.col(LINEAGE_COLUMN)] if LINEAGE_COLUMN in frame.columns else []
    fields: list[FieldMasked] = []
    dropped: list[str] = []
    for name, rule in plan:
        expr, stats = masker.apply(name, rule)
        fields.append(stats)
        if expr is None:
            dropped.append(name)
        else:
            exprs.append(expr)
    masked = frame.select(exprs)
    _check_lengths(masked, plan, lengths or {})
    fields = [_count_unreadable(frame, masked, stats) for stats in fields]
    marks = set(payload_excluded(source))
    present = [name for name in masked.columns if name in marks]
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(present)} if present else None
    masked.write_parquet(target, metadata=metadata)
    return masked.height, tuple(fields), tuple(dropped)


_COUNTS_UNREADABLE: Final = frozenset({Strategy.GENERALIZE, Strategy.BUCKET})


def _count_unreadable(frame: pl.DataFrame, masked: pl.DataFrame, stats: FieldMasked) -> FieldMasked:
    """Rows that had a value and came out empty, for the strategies that read values."""
    reads = stats.strategy in _COUNTS_UNREADABLE or (
        stats.strategy is Strategy.DATE_SHIFT and stats.shift_scope == "object"
    )
    if not reads or stats.field not in masked.columns:
        return stats
    before = frame[stats.field].cast(_TEXT)
    after = masked[stats.field].cast(_TEXT)
    had = before.is_not_null() & (before.str.strip_chars() != "")
    return stats.model_copy(update={"unreadable": int((had & after.is_null()).sum())})


def _check_lengths(
    masked: pl.DataFrame, plan: Sequence[tuple[str, FieldRule]], lengths: Mapping[str, int]
) -> None:
    """Stop when a masked value is longer than its target field (§8.4 step 5)."""
    over: list[str] = []
    for name, rule in plan:
        limit = lengths.get(name.lower(), 0)
        if rule.strategy is Strategy.KEEP or limit <= 0 or name not in masked.columns:
            continue
        longest = masked[name].cast(_TEXT).str.len_chars().max()
        if isinstance(longest, int) and longest > limit:
            over.append(name)
    if over:
        raise MaskTruncationError(
            f"masked values would be cut in {len(over)} field(s): {', '.join(over)}"
        )
