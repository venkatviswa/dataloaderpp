"""Which fields of one object get made-up values, and what kind (INT-135, SPEC §2, §9.2).

A plan reads only an object's describe: no library, no org and no row. The engine
(``engines/fake_rows.py``) turns the plan into rows. A field is filled when Salesforce
lets a person set it on create and the app can make a value Salesforce accepts; every
other field is listed with its reason, and a required one among them is a finding,
because a load of the rows would fail on it.

Field and object names can name a client, so no error text here quotes one.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar, Final

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe, dependent_values

MIN_ROWS: Final = 1
MAX_ROWS: Final = 50_000
MAX_SEED: Final = 2**31 - 1
#: Locales the engine has addresses for, and the country each one makes.
LOCALES: Final = ("en_US", "en_GB", "en_CA", "en_AU", "en_IN", "de_DE", "fr_FR", "es_ES")
DEFAULT_LOCALE: Final = "en_US"
#: Standard address prefixes (Account, Contact, Lead and most standard objects).
ADDRESS_PREFIXES: Final = ("", "Billing", "Shipping", "Mailing", "Other")
#: Fake text stays short in long text areas, so a row stays readable.
MAX_TEXTAREA: Final = 255


class FakeDataRequestError(DataLoaderError):
    code: ClassVar[str] = "fake_data_request_invalid"


class FakeDataNothingToFillError(DataLoaderError):
    code: ClassVar[str] = "fake_data_nothing_to_fill"

    def __init__(self) -> None:
        super().__init__("This object has no field the app can fill with made-up values.")


class FakeKind(StrEnum):
    """What kind of value a column gets."""

    FIRST_NAME = "first_name"
    LAST_NAME = "last_name"
    COMPANY = "company"
    RECORD_NAME = "record_name"
    JOB_TITLE = "job_title"
    EMAIL = "email"
    PHONE = "phone"
    URL = "url"
    STREET = "street"
    CITY = "city"
    STATE = "state"
    STATE_CODE = "state_code"
    POSTAL_CODE = "postal_code"
    COUNTRY = "country"
    COUNTRY_CODE = "country_code"
    PICKLIST = "picklist"
    MULTIPICKLIST = "multipicklist"
    BOOLEAN = "boolean"
    INTEGER = "integer"
    DECIMAL = "decimal"
    PERCENT = "percent"
    DATE = "date"
    DATETIME = "datetime"
    TIME = "time"
    TEXT = "text"
    TEXTAREA = "textarea"
    UNIQUE_TEXT = "unique_text"


class SkipReason(StrEnum):
    """Why a field gets no value."""

    NOT_CREATEABLE = "not_createable"
    ACCESS_UNKNOWN = "access_unknown"
    FORMULA = "formula"
    AUTO_NUMBER = "auto_number"
    LOOKUP = "lookup"
    UNSUPPORTED_TYPE = "unsupported_type"
    GEOLOCATION = "geolocation"
    NO_PICKLIST_VALUES = "no_picklist_values"
    CONTROLLER_NOT_FILLED = "controller_not_filled"
    FILLED_BY_CODE = "filled_by_code"
    OPTIONAL = "optional"
    TOO_SHORT_FOR_UNIQUE = "too_short_for_unique"


#: Plain words for each reason, for the command line and the app.
SKIP_TEXT: Final = {
    SkipReason.NOT_CREATEABLE: "Salesforce doesn't let a person set it on create",
    SkipReason.ACCESS_UNKNOWN: "the saved describe doesn't say whether it can be set",
    SkipReason.FORMULA: "a formula field",
    SkipReason.AUTO_NUMBER: "an auto number",
    SkipReason.LOOKUP: "a lookup; parent records come with sandbox seeding in 0.8.0",
    SkipReason.UNSUPPORTED_TYPE: "a field type the app doesn't make values for",
    SkipReason.GEOLOCATION: "a map coordinate",
    SkipReason.NO_PICKLIST_VALUES: "a picklist with no active values",
    SkipReason.CONTROLLER_NOT_FILLED: "a dependent picklist whose controlling field gets no value",
    SkipReason.FILLED_BY_CODE: "the state or country code field carries it",
    SkipReason.OPTIONAL: "optional, and only required fields were asked for",
    SkipReason.TOO_SHORT_FOR_UNIQUE: "a unique field too short for this many rows",
}

_UNSUPPORTED: Final = frozenset(
    {"id", "base64", "address", "location", "complexvalue", "anyType", "json", "encryptedstring"}
)
_ADDRESS_PARTS: Final = {
    "street": FakeKind.STREET,
    "city": FakeKind.CITY,
    "state": FakeKind.STATE,
    "statecode": FakeKind.STATE_CODE,
    "postalcode": FakeKind.POSTAL_CODE,
    "country": FakeKind.COUNTRY,
    "countrycode": FakeKind.COUNTRY_CODE,
}
_GEO_PARTS: Final = frozenset({"latitude", "longitude", "geocodeaccuracy"})
_SIMPLE: Final = {
    "boolean": FakeKind.BOOLEAN,
    "int": FakeKind.INTEGER,
    "long": FakeKind.INTEGER,
    "double": FakeKind.DECIMAL,
    "currency": FakeKind.DECIMAL,
    "percent": FakeKind.PERCENT,
    "date": FakeKind.DATE,
    "datetime": FakeKind.DATETIME,
    "time": FakeKind.TIME,
    "email": FakeKind.EMAIL,
    "phone": FakeKind.PHONE,
    "url": FakeKind.URL,
    "textarea": FakeKind.TEXTAREA,
    "multipicklist": FakeKind.MULTIPICKLIST,
}
_SUPPORTED: Final = frozenset({*_SIMPLE, "string", "picklist", "combobox"})
_CODE_TWIN: Final = {FakeKind.STATE: "StateCode", FakeKind.COUNTRY: "CountryCode"}
_SPLIT: Final = re.compile(r"[^a-z0-9]")


@dataclass(frozen=True, slots=True)
class FakeColumn:
    """One field that gets values."""

    field: FieldInfo
    kind: FakeKind
    #: The address prefix the field belongs to (``""`` for Street, City and so on).
    address: str | None = None
    #: The active picklist values to choose from.
    values: tuple[str, ...] = ()
    #: For a dependent picklist or a state code: the controlling field and, for each of its
    #: values, the values allowed with it.
    controller: str | None = None
    allowed: dict[str, tuple[str, ...]] = dataclasses.field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.field.name

    @property
    def max_length(self) -> int:
        """The longest value the field takes; 0 when describe gives no length."""
        if self.kind is FakeKind.TEXTAREA:
            return min(self.field.length, MAX_TEXTAREA) if self.field.length else MAX_TEXTAREA
        return self.field.length


@dataclass(frozen=True, slots=True)
class FakeSkip:
    """One field that gets no value, and why."""

    field: str
    reason: SkipReason
    required: bool


@dataclass(frozen=True, slots=True)
class FakePlan:
    object_name: str
    columns: tuple[FakeColumn, ...]
    skipped: tuple[FakeSkip, ...]

    @property
    def required_missing(self) -> tuple[FakeSkip, ...]:
        """Required fields that get no value: a load of these rows would fail on them."""
        return tuple(item for item in self.skipped if item.required)

    def with_skips(self, extra: tuple[FakeSkip, ...]) -> FakePlan:
        """The plan with fields the engine had to leave out moved to the skipped list."""
        dropped = {item.field for item in extra}
        return FakePlan(
            object_name=self.object_name,
            columns=tuple(column for column in self.columns if column.name not in dropped),
            skipped=self.skipped + extra,
        )


@dataclass(frozen=True, slots=True)
class FakeRequest:
    """How many rows, from which seed, in which locale."""

    rows: int
    seed: int
    locale: str = DEFAULT_LOCALE
    required_only: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.rows, bool) or not isinstance(self.rows, int):
            raise FakeDataRequestError("The number of rows must be a whole number.")
        if not MIN_ROWS <= self.rows <= MAX_ROWS:
            raise FakeDataRequestError(f"Ask for {MIN_ROWS} to {MAX_ROWS:,} rows.")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise FakeDataRequestError("The seed must be a whole number.")
        if not 0 <= self.seed <= MAX_SEED:
            raise FakeDataRequestError(f"The seed must be from 0 to {MAX_SEED}.")
        if self.locale not in LOCALES:
            raise FakeDataRequestError(f"The locale must be one of {', '.join(LOCALES)}.")


def column_seed(seed: int, key: str) -> int:
    """A column's own seed from the request's seed and a key such as the field name, so
    adding a field doesn't change the others. SHA-256, not ``hash()``, which changes
    between runs."""
    digest = hashlib.sha256(f"{seed}:{key}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def is_required(item: FieldInfo) -> bool:
    """A field a create must give a value: not nillable and with no default. A checkbox is
    never nillable but always defaults to false, so it never counts."""
    return (
        item.nillable is False
        and item.defaulted_on_create is not True
        and item.type != "boolean"
        and item.createable is True
    )


def _base(name: str) -> str:
    text = name.lower().removesuffix("__c")
    return _SPLIT.sub("", text)


def _address_part(item: FieldInfo) -> tuple[str, str] | None:
    """(prefix, part) for a standard address component such as BillingStateCode."""
    if item.custom:
        return None
    lower = item.name.lower()
    for prefix in ADDRESS_PREFIXES:
        if not lower.startswith(prefix.lower()):
            continue
        part = lower[len(prefix) :]
        if part in _ADDRESS_PARTS or part in _GEO_PARTS:
            return prefix, part
    return None


def _active(item: FieldInfo) -> tuple[str, ...]:
    return tuple(entry.value for entry in item.picklist_values if entry.active)


def _string_kind(describe: ObjectDescribe, item: FieldInfo) -> FakeKind:
    if item.unique or item.external_id:
        return FakeKind.UNIQUE_TEXT
    base = _base(item.name)
    if base.endswith("firstname"):
        return FakeKind.FIRST_NAME
    if base.endswith("lastname"):
        return FakeKind.LAST_NAME
    if base in {"company", "companyname", "accountname"}:
        return FakeKind.COMPANY
    if base == "name" and not item.custom:
        return FakeKind.COMPANY if describe.name.lower() == "account" else FakeKind.RECORD_NAME
    if base in {"title", "jobtitle"}:
        return FakeKind.JOB_TITLE
    if base in {"website", "web", "homepage"}:
        return FakeKind.URL
    return FakeKind.TEXT


def _why_not(item: FieldInfo) -> SkipReason | None:
    if item.createable is None:
        return SkipReason.ACCESS_UNKNOWN
    if item.createable is False:
        return SkipReason.NOT_CREATEABLE
    if item.calculated:
        return SkipReason.FORMULA
    if item.auto_number:
        return SkipReason.AUTO_NUMBER
    if item.type == "reference":
        return SkipReason.LOOKUP
    if item.type in _UNSUPPORTED or item.type not in _SUPPORTED:
        return SkipReason.UNSUPPORTED_TYPE
    return None


def _kind(describe: ObjectDescribe, item: FieldInfo) -> FakeKind | SkipReason:
    if item.type in {"picklist", "combobox"}:
        if _active(item):
            return FakeKind.PICKLIST
        return SkipReason.NO_PICKLIST_VALUES if item.type == "picklist" else FakeKind.TEXT
    if item.type == "multipicklist" and not _active(item):
        return SkipReason.NO_PICKLIST_VALUES
    if item.type == "string":
        return _string_kind(describe, item)
    return _SIMPLE[item.type]


def _allowed(
    describe: ObjectDescribe, item: FieldInfo, controller_name: str
) -> dict[str, tuple[str, ...]]:
    """For a dependent picklist: each controlling value and the values allowed with it."""
    controller = describe.field(controller_name)
    if controller.type == "boolean":
        options: list[str] = ["true", "false"]
    else:
        options = list(_active(controller))
    found: dict[str, tuple[str, ...]] = {}
    for option in options:
        values = dependent_values(describe, item.name, option)
        if values:
            found[option] = values
    return found


def _first_pass(
    describe: ObjectDescribe, *, required_only: bool
) -> tuple[dict[str, FakeColumn], list[FakeSkip]]:
    """Each field's kind, or why it gets no value, before fields that depend on others."""
    picked: dict[str, FakeColumn] = {}
    skipped: list[FakeSkip] = []
    for item in describe.fields:
        found = _column_or_reason(describe, item, required_only=required_only)
        if isinstance(found, SkipReason):
            skipped.append(FakeSkip(item.name, found, is_required(item)))
        else:
            picked[item.name.lower()] = found
    return picked, skipped


def _column_or_reason(
    describe: ObjectDescribe, item: FieldInfo, *, required_only: bool
) -> FakeColumn | SkipReason:
    reason = _why_not(item)
    if reason is not None:
        return reason
    if required_only and not is_required(item):
        return SkipReason.OPTIONAL
    part = _address_part(item)
    if part is not None and part[1] in _GEO_PARTS:
        return SkipReason.GEOLOCATION
    if part is not None and item.type in {"string", "textarea", "picklist"}:
        values = _active(item) if item.type == "picklist" else ()
        if item.type == "picklist" and not values:
            return SkipReason.NO_PICKLIST_VALUES
        return FakeColumn(item, _ADDRESS_PARTS[part[1]], address=part[0], values=values)
    kind = _kind(describe, item)
    if isinstance(kind, SkipReason):
        return kind
    return FakeColumn(item, kind, values=_active(item))


def _drop_code_twins(picked: dict[str, FakeColumn], skipped: list[FakeSkip]) -> None:
    """A state or country code field carries the address; its text twin would only
    disagree with it, so the twin is left out."""
    for key, column in list(picked.items()):
        if column.address is None or column.kind not in _CODE_TWIN:
            continue
        if f"{column.address}{_CODE_TWIN[column.kind]}".lower() in picked:
            del picked[key]
            skipped.append(
                FakeSkip(column.name, SkipReason.FILLED_BY_CODE, is_required(column.field))
            )


def _link_dependents(
    describe: ObjectDescribe, picked: dict[str, FakeColumn], skipped: list[FakeSkip]
) -> None:
    """Dependent picklists (state codes included) take their controller's allowed values;
    one whose controller gets no value is left out, which may leave out others in turn."""
    changed = True
    while changed:
        changed = False
        for key, column in list(picked.items()):
            item = column.field
            controller = item.controller_name
            if not item.dependent_picklist or controller is None or column.controller:
                continue
            if controller.lower() not in picked:
                del picked[key]
                skipped.append(
                    FakeSkip(item.name, SkipReason.CONTROLLER_NOT_FILLED, is_required(item))
                )
                changed = True
                continue
            picked[key] = dataclasses.replace(
                column,
                controller=describe.field(controller).name,
                allowed=_allowed(describe, item, controller),
            )


def plan_fake_fields(describe: ObjectDescribe, *, required_only: bool = False) -> FakePlan:
    """Which of ``describe``'s fields get made-up values, and which don't and why."""
    picked, skipped = _first_pass(describe, required_only=required_only)
    _drop_code_twins(picked, skipped)
    _link_dependents(describe, picked, skipped)
    order = {item.name.lower(): index for index, item in enumerate(describe.fields)}
    columns = tuple(sorted(picked.values(), key=lambda column: order[column.name.lower()]))
    if not columns:
        raise FakeDataNothingToFillError
    skipped.sort(key=lambda item: order[item.field.lower()])
    return FakePlan(object_name=describe.name, columns=columns, skipped=tuple(skipped))
