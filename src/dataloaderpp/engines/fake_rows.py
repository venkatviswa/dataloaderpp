"""Made-up rows for one object (INT-135): the only module that imports Faker.

Rows are made column by column. Each column, and each group of columns that must agree
(a row's person; each address prefix), draws from its own seed taken from the request's
seed and a fixed key, so the same request, describe and Faker version give the same rows,
and adding a field doesn't change the other columns. Nothing here reads the clock: dates
fall in a fixed window.

Values are safe by construction: emails end in ``@example.com`` and don't repeat, phone
numbers use the 555-0100 to 555-0199 range kept for fiction, and URLs use
``www.example.com``. Every value is text, as an imported CSV's would be.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from random import Random
from typing import TYPE_CHECKING, Final

import polars as pl

if TYPE_CHECKING:
    from faker import Faker

from dataloaderpp.core.fake_data import (
    FakeColumn,
    FakeKind,
    FakePlan,
    FakeRequest,
    FakeSkip,
    SkipReason,
    column_seed,
    is_required,
)
from dataloaderpp.core.masking import NamePools

STEP_VERSION: Final = "fake_rows/1"
EMAIL_DOMAIN: Final = "example.com"
URL_HOST: Final = "www.example.com"
#: Area codes in use across the US; the 555-01xx exchange makes the number fictional.
_AREA_CODES: Final = (
    "201", "202", "212", "303", "312", "404", "415", "503",
    "512", "617", "646", "702", "713", "720", "801", "919",
)  # fmt: skip
_COUNTRY: Final = {
    "en_US": ("US", "United States"),
    "en_GB": ("GB", "United Kingdom"),
    "en_CA": ("CA", "Canada"),
    "en_AU": ("AU", "Australia"),
    "en_IN": ("IN", "India"),
    "de_DE": ("DE", "Germany"),
    "fr_FR": ("FR", "France"),
    "es_ES": ("ES", "Spain"),
}
_FIRST_DAY: Final = date(2020, 1, 1)
_DAYS: Final = (date(2026, 12, 31) - _FIRST_DAY).days
_MAX_WHOLE: Final = 100_000


@dataclass(frozen=True, slots=True)
class FakeRows:
    frame: pl.DataFrame
    plan: FakePlan  # with any field the engine had to leave out moved to skipped
    faker_version: str


@dataclass(frozen=True, slots=True)
class _Address:
    street: str
    city: str
    state: str
    state_code: str | None
    postal_code: str
    country: str
    country_code: str | None


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "".join(ch for ch in folded.lower() if ch.isalnum())


def _cut(text: str, limit: int) -> str:
    return text[:limit].rstrip() if limit else text


class _Maker:
    def __init__(self, request: FakeRequest) -> None:
        self.request = request
        self.rows = request.rows
        # Imported here: Faker takes a moment to load, and every `dlpp` command imports
        # this module through the composition root.
        from faker import Faker

        self.faker = Faker(request.locale)

    def _seeded(self, key: str) -> Faker:
        self.faker.seed_instance(column_seed(self.request.seed, key))
        return self.faker

    # People ----------------------------------------------------------------------------

    def people(self) -> tuple[list[str], list[str], list[str]]:
        fk = self._seeded("person")
        firsts = [fk.first_name() for _ in range(self.rows)]
        fk = self._seeded("person/last")
        lasts = [fk.last_name() for _ in range(self.rows)]
        fk = self._seeded("company")
        companies = [fk.company() for _ in range(self.rows)]
        return firsts, lasts, companies

    # Addresses -------------------------------------------------------------------------

    def addresses(self, prefix: str, columns: list[FakeColumn]) -> list[_Address]:
        by_kind = {column.kind: column for column in columns}
        country_column = by_kind.get(FakeKind.COUNTRY_CODE)
        state_column = by_kind.get(FakeKind.STATE_CODE)
        code, name = _COUNTRY[self.request.locale]
        fk = self._seeded(f"address/{prefix}")
        found: list[_Address] = []
        for _ in range(self.rows):
            country_code = self._country_code(fk, country_column, code)
            state_code = self._state_code(fk, state_column, country_code)
            state = self._state(fk, state_code)
            found.append(
                _Address(
                    street=fk.street_address(),
                    city=fk.city(),
                    state=state,
                    state_code=state_code,
                    postal_code=self._postal(fk, state_code or state, country_code or code),
                    country=name,
                    country_code=country_code,
                )
            )
        return found

    @staticmethod
    def _country_code(fk: Faker, column: FakeColumn | None, code: str) -> str | None:
        if column is None:
            return code
        if not column.values:
            return code
        return code if code in column.values else fk.random.choice(column.values)

    @staticmethod
    def _state_code(fk: Faker, column: FakeColumn | None, country: str | None) -> str | None:
        if column is None:
            return None
        if column.controller is not None:
            options = column.allowed.get(country or "", ())
        else:
            options = column.values
        return fk.random.choice(options) if options else None

    def _state(self, fk: Faker, code: str | None) -> str:
        if code is not None:
            return code
        if self.request.locale == "en_US":
            return str(fk.state_abbr(include_territories=False))
        unit = getattr(fk, "administrative_unit", None)
        return str(unit()) if callable(unit) else ""

    def _postal(self, fk: Faker, state: str, country: str) -> str:
        if self.request.locale == "en_US" and country == "US":
            try:
                return str(fk.zipcode_in_state(state))
            except Exception:  # noqa: BLE001 - a state Faker doesn't know: any ZIP
                return str(fk.zipcode())
        return str(fk.postcode())

    # Single columns --------------------------------------------------------------------

    def column(self, column: FakeColumn, context: dict[str, list[str | None]]) -> list[str | None]:
        fk = self._seeded(f"field/{column.name.lower()}")
        if column.kind is FakeKind.PICKLIST:
            return self._picklist(column, fk.random, context)
        if column.kind in {FakeKind.DECIMAL, FakeKind.PERCENT}:
            return self._decimals(column, fk.random)
        one = self._one(column, fk)
        return [one() for _ in range(self.rows)]

    @staticmethod
    def _one(column: FakeColumn, fk: Faker) -> Callable[[], str | None]:
        """A maker of one value for the kinds that need nothing from the row."""
        rnd = fk.random
        limit = column.max_length
        values = column.values
        digits = column.field.precision or 9
        top = min(10 ** min(digits, 9) - 1, 10_000)
        start = datetime(2020, 1, 1, tzinfo=UTC)
        makers: dict[FakeKind, Callable[[], str | None]] = {
            FakeKind.JOB_TITLE: lambda: _cut(fk.job(), limit),
            FakeKind.RECORD_NAME: lambda: _cut(fk.catch_phrase(), limit),
            FakeKind.TEXT: lambda: _cut(" ".join(fk.words(rnd.randint(1, 3))).capitalize(), limit),
            FakeKind.TEXTAREA: lambda: _cut(fk.sentence(), limit),
            FakeKind.PHONE: lambda: _cut(
                f"({rnd.choice(_AREA_CODES)}) 555-01{rnd.randint(0, 99):02d}", limit
            ),
            FakeKind.BOOLEAN: lambda: rnd.choice(("true", "false")),
            FakeKind.INTEGER: lambda: str(rnd.randint(0, top)),
            FakeKind.DATE: lambda: (_FIRST_DAY + timedelta(days=rnd.randint(0, _DAYS))).isoformat(),
            FakeKind.DATETIME: lambda: (
                start + timedelta(seconds=rnd.randint(0, _DAYS * 86_400))
            ).strftime("%Y-%m-%dT%H:%M:%SZ"),
            FakeKind.TIME: lambda: (
                f"{rnd.randint(0, 23):02d}:{rnd.choice((0, 15, 30, 45)):02d}:00.000Z"
            ),
            FakeKind.MULTIPICKLIST: lambda: ";".join(
                sorted(rnd.sample(values, rnd.randint(1, min(3, len(values)))))
            ),
        }
        return makers[column.kind]

    def _decimals(self, column: FakeColumn, rnd: Random) -> list[str | None]:
        item = column.field
        scale = min(item.scale, 6)
        whole = (item.precision - item.scale) if item.precision else 9
        top = 0 if whole <= 0 else min(10**whole - 1, _MAX_WHOLE)
        if column.kind is FakeKind.PERCENT:
            top = min(top, 100)
        values: list[str | None] = []
        for _ in range(self.rows):
            number = rnd.randint(0, top)
            fraction = rnd.randint(0, 10**scale - 1) if scale else 0
            if column.kind is FakeKind.PERCENT and number == top and top == 100:
                fraction = 0
            values.append(f"{number}.{fraction:0{scale}d}" if scale else str(number))
        return values

    def _picklist(
        self, column: FakeColumn, rnd: Random, context: dict[str, list[str | None]]
    ) -> list[str | None]:
        if column.controller is None:
            return [rnd.choice(column.values) for _ in range(self.rows)]
        controlling = context[column.controller.lower()]
        values: list[str | None] = []
        for value in controlling:
            options = column.allowed.get(value or "", ())
            values.append(rnd.choice(options) if options else None)
        return values


def _emails(firsts: list[str], lasts: list[str], limit: int) -> list[str | None]:
    found: list[str | None] = []
    for index, (first, last) in enumerate(zip(firsts, lasts, strict=True)):
        tail = f".{index + 1}@{EMAIL_DOMAIN}"
        local = f"{_ascii(first) or 'person'}.{_ascii(last) or 'test'}"
        if limit:
            local = local[: max(limit - len(tail), 1)].rstrip(".")
        found.append(f"{local}{tail}")
    return found


def _unique(column: FakeColumn, rows: int, seed: int) -> list[str | None] | None:
    """Values that don't repeat; None when the field is too short to hold them."""
    width = len(str(rows))
    limit = column.max_length
    long_form = f"FAKE-{seed % 100_000:05d}-"
    if not limit or limit >= len(long_form) + width:
        return [f"{long_form}{index + 1:0{width}d}" for index in range(rows)]
    if limit >= width:
        return [f"{index + 1:0{limit}d}" for index in range(rows)]
    return None


def _urls(companies: list[str], limit: int) -> list[str | None]:
    return [
        _cut(f"https://{URL_HOST}/{_ascii(company)[:40] or 'home'}", limit) for company in companies
    ]


def make_rows(plan: FakePlan, request: FakeRequest) -> FakeRows:
    """``request.rows`` rows of text for ``plan``'s columns, in the plan's order."""
    maker = _Maker(request)
    firsts, lasts, companies = maker.people()
    groups: dict[str, list[FakeColumn]] = {}
    for column in plan.columns:
        if column.address is not None:
            groups.setdefault(column.address, []).append(column)
    addresses = {prefix: maker.addresses(prefix, columns) for prefix, columns in groups.items()}
    context: dict[str, list[str | None]] = {}
    extra: list[FakeSkip] = []
    pending = list(plan.columns)
    # Controllers first, so a dependent picklist can read its controller's values.
    pending.sort(key=lambda column: column.controller is not None)
    for column in pending:
        values = _values(column, maker, request, firsts, lasts, companies, addresses, context)
        if values is None:
            extra.append(
                FakeSkip(column.name, SkipReason.TOO_SHORT_FOR_UNIQUE, is_required(column.field))
            )
            continue
        context[column.name.lower()] = values
    final = plan.with_skips(tuple(extra))
    frame = pl.DataFrame(
        {column.name: context[column.name.lower()] for column in final.columns},
        schema={column.name: pl.String for column in final.columns},
    )
    from faker import VERSION

    return FakeRows(frame=frame, plan=final, faker_version=str(VERSION))


def _values(
    column: FakeColumn,
    maker: _Maker,
    request: FakeRequest,
    firsts: list[str],
    lasts: list[str],
    companies: list[str],
    addresses: dict[str, list[_Address]],
    context: dict[str, list[str | None]],
) -> list[str | None] | None:
    limit = column.max_length
    if column.address is not None:
        return _address_values(column, addresses[column.address], limit)
    match column.kind:
        case FakeKind.FIRST_NAME:
            return [_cut(name, limit) for name in firsts]
        case FakeKind.LAST_NAME:
            return [_cut(name, limit) for name in lasts]
        case FakeKind.COMPANY:
            return [_cut(name, limit) for name in companies]
        case FakeKind.EMAIL:
            return _emails(firsts, lasts, limit)
        case FakeKind.URL:
            return _urls(companies, limit)
        case FakeKind.UNIQUE_TEXT:
            return _unique(column, request.rows, request.seed)
        case _:
            return maker.column(column, context)


def _address_values(column: FakeColumn, rows: list[_Address], limit: int) -> list[str | None]:
    match column.kind:
        case FakeKind.STREET:
            return [_cut(row.street, limit) for row in rows]
        case FakeKind.CITY:
            return [_cut(row.city, limit) for row in rows]
        case FakeKind.STATE:
            return [_cut(row.state, limit) or None for row in rows]
        case FakeKind.STATE_CODE:
            return [row.state_code for row in rows]
        case FakeKind.POSTAL_CODE:
            return [_cut(row.postal_code, limit) for row in rows]
        case FakeKind.COUNTRY:
            return [_cut(row.country, limit) for row in rows]
        case _:
            return [row.country_code for row in rows]


#: How many words each masking pool draws (INT-140); repeats are dropped.
POOL_SIZE: Final = 4000
_POOL_SEED: Final = 140


def name_pools(locale: str = "en_US", size: int = POOL_SIZE) -> NamePools:
    """Made-up names, streets, cities and postal codes that masking picks from (INT-140).

    The pools come from a fixed seed, so they are the same on every computer with the same
    Faker version; that version is part of the result, so a changed pool can be told apart.
    """
    from importlib.metadata import version

    from faker import Faker

    if locale not in _COUNTRY:
        msg = f"unsupported locale {locale}"
        raise ValueError(msg)
    fk = Faker(locale)

    def pool(key: str, make: Callable[[], object]) -> tuple[str, ...]:
        fk.seed_instance(column_seed(_POOL_SEED, key))
        return tuple(dict.fromkeys(str(make()) for _ in range(size)))

    return NamePools(
        version=f"faker-{version('faker')}/{locale}/{size}",
        first_names=pool("first", fk.first_name),
        last_names=pool("last", fk.last_name),
        streets=pool("street", fk.street_address),
        cities=pool("city", fk.city),
        postal_codes=pool("postal", fk.postcode),
    )
