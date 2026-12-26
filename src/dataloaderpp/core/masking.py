"""Masking strategies, value by value (INT-140, SPEC §8.2, §8.3, AC-04).

Every strategy that makes a value from a value goes through the client's masking key
(``MaskKey.digest``): the same value, key, namespace, token domain and strategy version
always give the same output, and nobody without the key can tell which input made it.

Contact values are safe by construction (§8.3): emails go to ``example.invalid`` unless
the policy names a reserved domain or an approved sink; phone numbers use only the
555-0100 to 555-0199 range kept for fiction. Government identifiers are never made up:
they come only from a client-approved fixture set, and a run that needs more fixtures than
the set holds stops (``FixtureExhaustedError``) rather than inventing one.

Nothing here logs or keeps a value. Errors carry counts and names, never values.
"""

from __future__ import annotations

import base64
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import date, timedelta
from typing import Annotated, ClassVar, Final, Literal, Protocol

from pydantic import Field, StringConstraints, field_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.masking_keys import MaskKey
from dataloaderpp.core.models import _Contract
from dataloaderpp.core.privacy_policy import (
    CoverageReport,
    CoverageSource,
    FieldRule,
    Granularity,
    MaskingPolicy,
    PolicyClassification,
    PolicyMode,
    Setting,
    Slug,
    Strategy,
)

STRATEGY_VERSION: Final = "mask/1"
REDACTED: Final = "[REDACTED]"
DEFAULT_EMAIL_DOMAIN: Final = "example.invalid"
TOKEN_LENGTH: Final = 24
MAX_FIXTURES: Final = 100_000
#: Area codes in use across the US; the 555-01xx exchange makes the number fictional.
AREA_CODES: Final = (
    "201", "202", "212", "303", "312", "404", "415", "503",
    "512", "617", "646", "702", "713", "720", "801", "919",
)  # fmt: skip
#: Ages from 90 up share one band (HIPAA Safe Harbor).
TOP_AGE: Final = 90
MAX_AGE: Final = 150
#: Strategies that turn one value into another through the key.
KEYED: Final = frozenset(
    {
        Strategy.SYNTHETIC_FIRST_NAME,
        Strategy.SYNTHETIC_LAST_NAME,
        Strategy.SYNTHETIC_FULL_NAME,
        Strategy.SYNTHETIC_EMAIL,
        Strategy.SYNTHETIC_PHONE,
        Strategy.SYNTHETIC_STREET,
        Strategy.SYNTHETIC_CITY,
        Strategy.SYNTHETIC_POSTAL_CODE,
        Strategy.SYNTHETIC_USERNAME,
        Strategy.DETERMINISTIC_TOKEN,
    }
)
_DATE: Final = re.compile(r"^\d{4}-\d{2}-\d{2}")
_ZIP: Final = re.compile(r"^(\d{3})\d{2}(?:-\d{4})?$")
_ASCII_WORD: Final = re.compile(r"[^a-z0-9]+")

FixtureValue = Annotated[str, StringConstraints(min_length=1, max_length=255)]


class FixtureMissingError(DataLoaderError):
    code: ClassVar[str] = "privacy_fixture_missing"


class FixtureExhaustedError(DataLoaderError):
    code: ClassVar[str] = "privacy_fixture_exhausted"


class MaskRuleUnusableError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_rule_unusable"


class MaskPlanIncompleteError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_plan_incomplete"


class MaskIdentityMissingError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_identity_missing"


class MaskDomainExhaustedError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_domain_exhausted"


class MaskTruncationError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_truncation"


class MaskCollisionError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_collision"


class FixtureSet(_Contract):
    """Client-approved test values for one identifier subtype (§8.3).

    The values are the client's own non-assigned test values; the app never checks them
    against a register and never claims a range is unassigned.
    """

    set_id: Slug
    subtype: Setting
    approved: Literal[True]
    values: tuple[FixtureValue, ...] = Field(min_length=1, max_length=MAX_FIXTURES)

    @field_validator("values")
    @classmethod
    def _distinct(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(values)) != len(values):
            raise ValueError("Fixture values must not repeat.")
        return values


class NamePools(_Contract):
    """Made-up words that synthetic values pick from (built once by the fake rows engine)."""

    version: str = Field(min_length=1, max_length=80)
    first_names: tuple[str, ...] = Field(min_length=1)
    last_names: tuple[str, ...] = Field(min_length=1)
    streets: tuple[str, ...] = Field(min_length=1)
    cities: tuple[str, ...] = Field(min_length=1)
    postal_codes: tuple[str, ...] = Field(min_length=1)


class FieldMasked(_Contract):
    """What masking did to one outgoing field: counts only."""

    field: str
    strategy: Strategy
    values_in: int = Field(ge=0)
    #: Values the strategy couldn't read (a date that isn't a date), left empty.
    unreadable: int = Field(default=0, ge=0)
    #: Fixture values used from the set.
    fixtures_used: int | None = Field(default=None, ge=0)
    #: How a date shift picked its offset: per entity (identity key) or one per object.
    shift_scope: Literal["entity", "object"] | None = None
    #: Whether made-up values followed the identity key or the field's own value.
    scope: Literal["entity", "value"] | None = None
    #: Rows with a value but no identity key (draft mode falls back to the value).
    identity_missing: int = Field(default=0, ge=0)
    #: Unique values given out for the first time in this run (kept for later runs).
    allocated: int | None = Field(default=None, ge=0)


class MaskSummary(_Contract):
    policy_id: Slug
    policy_version: int = Field(ge=1)
    policy_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    mode: PolicyMode
    object_name: str
    strategy_version: str = STRATEGY_VERSION
    pools_version: str
    rows: int = Field(ge=0)
    fields: tuple[FieldMasked, ...]
    dropped: tuple[str, ...] = ()


# Picking -------------------------------------------------------------------------------


def pick(digest: bytes, size: int, *, part: int = 0) -> int:
    """An index below ``size`` from eight bytes of the digest (``part`` 0 to 3)."""
    start = part * 8
    return int.from_bytes(digest[start : start + 8], "big") % size


def token_text(digest: bytes, length: int = TOKEN_LENGTH) -> str:
    """A lower-case base32 token: 24 characters carry 120 bits."""
    return base64.b32encode(digest).decode("ascii").rstrip("=").lower()[:length]


def ascii_word(text: str) -> str:
    """Letters and digits only, accents removed, for an email or user name."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return _ASCII_WORD.sub("", plain.lower()) or "user"


def phone(digest: bytes) -> str:
    """A fictional US number: ``(AAA) 555-01NN``."""
    area = AREA_CODES[pick(digest, len(AREA_CODES))]
    return f"({area}) 555-01{pick(digest, 100, part=1):02d}"


def email(digest: bytes, pools: NamePools, domain: str | None) -> str:
    first = ascii_word(pools.first_names[pick(digest, len(pools.first_names))])
    last = ascii_word(pools.last_names[pick(digest, len(pools.last_names), part=1)])
    return f"{first}.{last}.{token_text(digest[16:], 6)}@{domain or DEFAULT_EMAIL_DOMAIN}"


#: Keyed strategies that pick one word from a pool.
_POOLED: Final = {
    Strategy.SYNTHETIC_FIRST_NAME: "first_names",
    Strategy.SYNTHETIC_LAST_NAME: "last_names",
    Strategy.SYNTHETIC_STREET: "streets",
    Strategy.SYNTHETIC_CITY: "cities",
    Strategy.SYNTHETIC_POSTAL_CODE: "postal_codes",
}


def synthetic(strategy: Strategy, digest: bytes, pools: NamePools, rule: FieldRule) -> str:
    """The made-up value for one keyed strategy."""
    pooled = _POOLED.get(strategy)
    if pooled is not None:
        words: tuple[str, ...] = getattr(pools, pooled)
        return words[pick(digest, len(words))]
    match strategy:
        case Strategy.SYNTHETIC_FULL_NAME:
            first = pools.first_names[pick(digest, len(pools.first_names))]
            return f"{first} {pools.last_names[pick(digest, len(pools.last_names), part=1)]}"
        case Strategy.SYNTHETIC_EMAIL:
            return email(digest, pools, rule.domain)
        case Strategy.SYNTHETIC_PHONE:
            return phone(digest)
        case Strategy.SYNTHETIC_USERNAME:
            first = ascii_word(pools.first_names[pick(digest, len(pools.first_names))])
            return f"{first}.{token_text(digest[8:], 8)}"
        case Strategy.DETERMINISTIC_TOKEN:
            return token_text(digest)
    raise MaskRuleUnusableError(f"{strategy} doesn't make a value from a value")


def digest_domain(rule: FieldRule) -> str:
    """The token domain the key mixes in: the rule's own, or the strategy's name, so the
    same value gets the same made-up value in every field with that strategy."""
    return rule.token_domain or rule.strategy.value


def keyed_values(
    rule: FieldRule, values: Iterable[str], key: MaskKey, pools: NamePools
) -> dict[str, str]:
    domain = digest_domain(rule)
    return {
        value: synthetic(rule.strategy, key.digest(domain, STRATEGY_VERSION, value), pools, rule)
        for value in values
    }


# Fixtures ------------------------------------------------------------------------------


def allocate_fixtures(
    values: Iterable[str], fixture: FixtureSet, key: MaskKey, *, field: str
) -> dict[str, str]:
    """Give each distinct value its own fixture value, in key order (so the order of the
    rows doesn't decide who gets which). Stops when the set runs out (AC-04)."""
    distinct = sorted(set(values), key=lambda v: key.digest(fixture.set_id, STRATEGY_VERSION, v))
    if len(distinct) > len(fixture.values):
        raise FixtureExhaustedError(
            f"{field} has {len(distinct)} distinct values but fixture set "
            f"{fixture.set_id} holds {len(fixture.values)}"
        )
    return dict(zip(distinct, fixture.values, strict=False))


def fixture_for(rule: FieldRule, fixtures: Mapping[str, FixtureSet], *, field: str) -> FixtureSet:
    found = fixtures.get(rule.fixture_set or "")
    if found is None:
        raise FixtureMissingError(f"{field} needs fixture set {rule.fixture_set}")
    return found


# Dates, generalization and buckets -----------------------------------------------------


def shift_offset(digest: bytes, low: int, high: int) -> int:
    """A day offset in ``low``..``high`` that is never zero."""
    choices = [day for day in range(low, high + 1) if day != 0]
    return choices[pick(digest, len(choices))]


def shift_date(text: str, days: int) -> str | None:
    """Move the date at the start of ``text`` (``YYYY-MM-DD``, maybe followed by a time)
    by ``days``, keeping the rest as it is; ``None`` when it isn't such a date."""
    if not _DATE.match(text):
        return None
    try:
        day = date.fromisoformat(text[:10])
    except ValueError:
        return None
    try:
        moved = day + timedelta(days=days)
    except OverflowError:
        return None
    return moved.isoformat() + text[10:]


def generalize(text: str, granularity: Granularity) -> str | None:
    """A coarser value; ``None`` when ``text`` doesn't fit the granularity. ``STATE`` is
    handled with the table, since it takes the address's own state field."""
    value = text.strip()
    match granularity:
        case Granularity.YEAR | Granularity.MONTH:
            if not _DATE.match(value):
                return None
            try:
                date.fromisoformat(value[:10])
            except ValueError:
                return None
            return value[:4] if granularity is Granularity.YEAR else value[:7]
        case Granularity.AGE_BAND_5 | Granularity.AGE_BAND_10:
            return _age_band(value, 5 if granularity is Granularity.AGE_BAND_5 else 10)
        case Granularity.ZIP3:
            found = _ZIP.match(value)
            return found.group(1) if found else None
        case Granularity.STATE:
            return None


def _age_band(value: str, width: int) -> str | None:
    try:
        age = float(value)
    except ValueError:
        return None
    if not math.isfinite(age) or age < 0 or age > MAX_AGE:
        return None
    if age >= TOP_AGE:
        return f"{TOP_AGE}+"
    low = int(age) // width * width
    return f"{low}-{low + width - 1}"


def bucket(text: str, size: float) -> str | None:
    """The lower edge of ``text``'s bucket of width ``size``; ``None`` when not a number."""
    try:
        number = float(text.strip())
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    low = math.floor(number / size) * size
    if float(low).is_integer() and float(size).is_integer():
        return str(int(low))
    return repr(round(low, 10))


#: Address field endings and the state fields beside them (Salesforce compound addresses).
_ADDRESS_ENDINGS: Final = ("Street", "City", "PostalCode", "Country", "CountryCode")


def state_field(field: str, columns: Sequence[str]) -> str | None:
    """The state field of the address ``field`` belongs to (``BillingCity`` gives
    ``BillingStateCode`` or ``BillingState``), when the table has one."""
    for ending in _ADDRESS_ENDINGS:
        if field.endswith(ending):
            prefix = field.removesuffix(ending)
            for candidate in (f"{prefix}StateCode", f"{prefix}State"):
                if candidate in columns:
                    return candidate
    return None


# The plan --------------------------------------------------------------------------------


def mask_plan(policy: MaskingPolicy, report: CoverageReport) -> tuple[tuple[str, FieldRule], ...]:
    """One rule per outgoing field, from a coverage report that passed: the policy's own
    rule, or the rule the policy's defaults gave (free text, unknown fields dropped)."""
    rules = policy.rules_for(report.object_name)
    plan: list[tuple[str, FieldRule]] = []
    missing = 0
    for covered in report.fields:
        found = rules.rule_for(covered.field) if rules is not None else None
        if covered.source is CoverageSource.POLICY and found is not None:
            plan.append((covered.field, found[1]))
        elif covered.strategy is not None:
            classification = covered.classification or PolicyClassification.NON_SENSITIVE
            plan.append(
                (
                    covered.field,
                    FieldRule(classification=classification, strategy=covered.strategy),
                )
            )
        else:
            missing += 1
    if missing:
        raise MaskPlanIncompleteError(
            f"{missing} outgoing field(s) have no strategy; classify them in the policy"
        )
    return tuple(plan)


# The same person across objects (INT-141, §8.4) -----------------------------------------

#: Rounds of collision handling before a unique field's domain counts as used up.
MAX_ALLOCATION_ROUNDS: Final = 64
#: Strategies whose made-up values may follow the person rather than the value.
ENTITY_SCOPED: Final = KEYED - {Strategy.DETERMINISTIC_TOKEN}


def canonical_key(text: str | None) -> str | None:
    """An identity key as compared across objects: Unicode NFC, outer spaces removed;
    case and leading zeros kept, since they can tell two keys apart (§8.4 step 1)."""
    if text is None:
        return None
    key = unicodedata.normalize("NFC", text).strip()
    return key or None


def entity_input(key_text: str) -> str:
    """What the key mixes in for a person, kept apart from any field value."""
    return f"entity:{key_text}"


class AllocationStore(Protocol):
    """Kept unique allocations for one client and namespace (§8.4 step 5). Inputs are
    keyed digests (never values); outputs are made-up values."""

    def lookup(self, domain: str, inputs: Sequence[str]) -> dict[str, str]: ...
    def taken(self, domain: str, outputs: Sequence[str]) -> set[str]: ...
    def save(self, domain: str, pairs: Sequence[tuple[str, str]]) -> None: ...


class MemoryAllocations:
    """An allocation store for one run, when no kept store is given."""

    def __init__(self) -> None:
        self._by_input: dict[tuple[str, str], str] = {}

    def lookup(self, domain: str, inputs: Sequence[str]) -> dict[str, str]:
        return {i: self._by_input[(domain, i)] for i in inputs if (domain, i) in self._by_input}

    def taken(self, domain: str, outputs: Sequence[str]) -> set[str]:
        used = {out for (d, _), out in self._by_input.items() if d == domain}
        return used & set(outputs)

    def save(self, domain: str, pairs: Sequence[tuple[str, str]]) -> None:
        for mac, out in pairs:
            self._by_input[(domain, mac)] = out


def allocate_unique(
    rule: FieldRule,
    inputs: Iterable[str],
    key: MaskKey,
    pools: NamePools,
    store: AllocationStore,
    *,
    field: str,
) -> tuple[dict[str, str], int]:
    """A distinct made-up value per distinct input, kept in ``store`` so later runs give
    the same one. A collision moves the input to its next candidate (``#1``, ``#2``...);
    inputs are handled in key order, so the rows' order doesn't decide who gets what.
    Returns the mapping and how many values were given out for the first time."""
    domain = digest_domain(rule)
    macs = {
        value: key.digest(domain, STRATEGY_VERSION, f"alloc:{value}").hex() for value in set(inputs)
    }
    kept = store.lookup(domain, list(macs.values()))
    result = {value: kept[mac] for value, mac in macs.items() if mac in kept}
    used = set(result.values())
    pending = sorted((v for v in macs if v not in result), key=lambda v: macs[v])
    fresh: list[tuple[str, str]] = []
    for attempt in range(MAX_ALLOCATION_ROUNDS):
        if not pending:
            break
        candidates = {
            v: synthetic(
                rule.strategy,
                key.digest(domain, STRATEGY_VERSION, v if attempt == 0 else f"{v}#{attempt}"),
                pools,
                rule,
            )
            for v in pending
        }
        taken = store.taken(domain, list(set(candidates.values())))
        retry: list[str] = []
        for value in pending:
            made = candidates[value]
            if made in used or made in taken:
                retry.append(value)
                continue
            used.add(made)
            result[value] = made
            fresh.append((macs[value], made))
        pending = retry
    if pending:
        raise MaskDomainExhaustedError(
            f"{field} needs {len(macs)} distinct values but {rule.strategy} ran out after "
            f"{len(macs) - len(pending)}; use a wider strategy or a token"
        )
    store.save(domain, fresh)
    return result, len(fresh)


class AllocationFiles(Protocol):
    """Where kept allocations live: one store per client, split by namespace."""

    def open(self, client_id: str, namespace: str) -> AbstractContextManager[AllocationStore]: ...
