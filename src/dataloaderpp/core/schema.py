"""Salesforce schema contracts (INT-024, SPEC §9.2, VAL-06).

What describe and the UI API say about objects and fields, as frozen models. A flag that
Salesforce did not send is ``None`` (unknown), never ``False``: the app shows unknown
metadata as unknown (§9.2) and warns about it (VAL-06). Picklist values and custom object
names can name a client, so no error text or log line here quotes one.
"""

from __future__ import annotations

import base64
import binascii
import re
from datetime import datetime
from functools import total_ordering
from typing import Annotated, ClassVar, Final, Protocol, Self, runtime_checkable

from pydantic import AfterValidator, Field, StringConstraints

from dataloaderpp.core.bindings import UserId
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import _Contract
from dataloaderpp.core.registry import EnvironmentId

_VERSION = re.compile(r"^([1-9][0-9]{1,2})\.0$")
NAME_PATTERN: Final = r"^[A-Za-z][A-Za-z0-9_]{0,79}$"
RECORD_TYPE_ID_PATTERN: Final = r"^012[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?$"
ORG_ID_PATTERN: Final = r"^00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?$"

ApiName = Annotated[str, StringConstraints(pattern=NAME_PATTERN)]
RecordTypeId = Annotated[str, StringConstraints(pattern=RECORD_TYPE_ID_PATTERN)]
OrgId = Annotated[str, StringConstraints(pattern=ORG_ID_PATTERN)]
Text = Annotated[str, StringConstraints(max_length=1024)]

KNOWN_FIELD_TYPES: Final = frozenset(
    {
        "address",
        "anyType",
        "base64",
        "boolean",
        "combobox",
        "complexvalue",
        "currency",
        "date",
        "datetime",
        "double",
        "email",
        "encryptedstring",
        "id",
        "int",
        "json",
        "location",
        "long",
        "multipicklist",
        "percent",
        "phone",
        "picklist",
        "reference",
        "string",
        "textarea",
        "time",
        "url",
    }
)


class UnsupportedApiVersionError(DataLoaderError):
    code: ClassVar[str] = "api_version_unsupported"


class SchemaNameInvalidError(DataLoaderError):
    code: ClassVar[str] = "schema_name_invalid"


class SchemaObjectNotFoundError(DataLoaderError):
    code: ClassVar[str] = "schema_object_not_found"


class SchemaAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "schema_access_denied"


class SchemaFetchError(DataLoaderError):
    code: ClassVar[str] = "schema_fetch_failed"


class SchemaResponseInvalidError(DataLoaderError):
    code: ClassVar[str] = "schema_response_invalid"


class RecordTypeNotFoundError(DataLoaderError):
    code: ClassVar[str] = "record_type_not_found"


class FieldNotDependentError(DataLoaderError):
    code: ClassVar[str] = "field_not_dependent"


class SchemaNotCachedError(DataLoaderError):
    """Offline, and this metadata was never fetched (INT-031; worded by INT-078)."""

    code: ClassVar[str] = "schema_not_cached"

    def __init__(self) -> None:
        super().__init__(
            "This object's fields aren't saved on this computer yet. "
            "`dlpp schema pull` fetches them, read-only."
        )


@total_ordering
class ApiVersion:
    """A Salesforce REST API version such as ``62.0``, ordered by number."""

    __slots__ = ("major",)

    def __init__(self, text: str) -> None:
        match = _VERSION.fullmatch(text) if isinstance(text, str) else None
        if match is None:
            raise UnsupportedApiVersionError(
                "An API version must look like 62.0: a whole number from 10 to 999 and .0."
            )
        self.major = int(match.group(1))

    def __str__(self) -> str:
        return f"{self.major}.0"

    def __repr__(self) -> str:
        return f"ApiVersion('{self}')"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ApiVersion) and self.major == other.major

    def __lt__(self, other: Self) -> bool:
        return self.major < other.major

    def __hash__(self) -> int:
        return hash(self.major)


MIN_API_VERSION: Final = "60.0"
MAX_VALID_FOR_LENGTH: Final = 1024


def choose_api_version(available: list[str], pinned: str) -> str:
    """The highest available version at or below ``pinned`` and at or above the minimum."""
    ceiling = ApiVersion(pinned)
    floor = ApiVersion(MIN_API_VERSION)
    if ceiling < floor:
        raise UnsupportedApiVersionError(
            f"API version {ceiling} is older than the minimum supported version {floor}."
        )
    usable: list[ApiVersion] = []
    for text in available:
        try:
            version = ApiVersion(text)
        except UnsupportedApiVersionError:
            continue
        if not (version < floor or ceiling < version):
            usable.append(version)
    if not usable:
        raise UnsupportedApiVersionError(
            f"This org offers no API version between {floor} and {ceiling}."
        )
    return str(max(usable))


def _check_version(value: str) -> str:
    ApiVersion(value)
    return value


VersionText = Annotated[str, AfterValidator(_check_version)]


class ObjectSummary(_Contract):
    name: ApiName
    label: Text
    custom: bool | None = None
    createable: bool | None = None
    updateable: bool | None = None
    deletable: bool | None = None
    queryable: bool | None = None
    key_prefix: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{3}$")


class GlobalDescribe(_Contract):
    objects: tuple[ObjectSummary, ...]


class PicklistEntry(_Contract):
    value: Text
    label: Text
    active: bool = True
    default: bool = False
    valid_for: str | None = None  # describe's base64 bitmap over the controller's values


class FieldInfo(_Contract):
    name: ApiName
    label: Text
    type: Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{1,40}$")]
    length: int = Field(default=0, ge=0)
    precision: int = Field(default=0, ge=0)
    scale: int = Field(default=0, ge=0)
    createable: bool | None = None
    updateable: bool | None = None
    nillable: bool | None = None
    defaulted_on_create: bool | None = None
    default_value: str | None = None  # JSON text
    external_id: bool = False
    unique: bool = False
    id_lookup: bool = False
    case_sensitive: bool = False
    calculated: bool = False
    auto_number: bool = False
    custom: bool = False
    reference_to: tuple[ApiName, ...] = ()
    relationship_name: ApiName | None = None
    controller_name: ApiName | None = None
    dependent_picklist: bool = False
    restricted_picklist: bool = False
    picklist_values: tuple[PicklistEntry, ...] = ()

    @property
    def polymorphic(self) -> bool:
        return len(self.reference_to) > 1


class RecordTypeInfo(_Contract):
    record_type_id: RecordTypeId
    developer_name: ApiName
    name: Text
    active: bool
    available: bool
    default: bool
    master: bool


class ChildRelationship(_Contract):
    child_object: ApiName
    field: ApiName
    relationship_name: ApiName | None = None
    cascade_delete: bool = False


class ObjectDescribe(_Contract):
    name: ApiName
    label: Text
    custom: bool | None = None
    createable: bool | None = None
    updateable: bool | None = None
    deletable: bool | None = None
    queryable: bool | None = None
    key_prefix: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{3}$")
    fields: tuple[FieldInfo, ...]
    record_types: tuple[RecordTypeInfo, ...] = ()
    child_relationships: tuple[ChildRelationship, ...] = ()

    def field(self, name: str) -> FieldInfo:
        wanted = name.lower()
        for item in self.fields:
            if item.name.lower() == wanted:
                return item
        raise SchemaObjectNotFoundError("That field is not on this object.")


class PicklistOption(_Contract):
    value: Text
    label: Text
    valid_for: tuple[int, ...] = ()


class PicklistSet(_Contract):
    """One field's values for one record type (UI API)."""

    controller_values: tuple[Text, ...] = ()  # in controller index order
    default: Text | None = None
    values: tuple[PicklistOption, ...] = ()


class RecordTypePicklists(_Contract):
    object_name: ApiName
    record_type_id: RecordTypeId
    fields: dict[ApiName, PicklistSet]


class SchemaKey(_Contract):
    """What a cache entry belongs to: the environment, its verified org and the version."""

    environment_id: EnvironmentId
    org_id: OrgId
    api_version: VersionText
    #: The signed-in user the cache was filled for (INT-032). When set, the service clears
    #: the environment's cache if the org, the user or the API version has changed.
    user_id: UserId | None = None

    def identity(self) -> str:
        """The stamp text kept beside the cache: IDs and the version only, no secret."""
        return f"{self.org_id}:{self.user_id}:{self.api_version}"


class SchemaWarning(_Contract):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]
    object_name: ApiName
    field_name: ApiName | None = None


def decode_valid_for(bitmap: str) -> frozenset[int]:
    """Controller indexes set in a describe ``validFor`` bitmap (most significant bit first)."""
    if len(bitmap) > MAX_VALID_FOR_LENGTH:
        raise SchemaResponseInvalidError("A dependent picklist bitmap is too long.")
    try:
        raw = base64.b64decode(bitmap, validate=True)
    except binascii.Error, ValueError:
        raise SchemaResponseInvalidError("A dependent picklist bitmap is damaged.") from None
    return frozenset(
        index for index in range(len(raw) * 8) if raw[index >> 3] & (0x80 >> (index & 7))
    )


_TRUE_TEXT: Final = frozenset({"true", "1", "yes"})
_FALSE_TEXT: Final = frozenset({"false", "0", "no"})


def _checkbox_index(value: str | bool) -> int | None:
    if isinstance(value, bool):
        return int(value)
    text = value.strip().lower()
    if text in _TRUE_TEXT:
        return 1
    if text in _FALSE_TEXT:
        return 0
    return None


def dependent_values(
    describe: ObjectDescribe,
    field_name: str,
    controlling_value: str | bool,
    picklists: RecordTypePicklists | None = None,
) -> tuple[str, ...]:
    """Active values of a dependent picklist allowed for one controlling value.

    With ``picklists`` (UI API, one record type) the record type's values and indexes
    are used; otherwise describe's bitmaps over the controller's picklist values, or over
    ``False`` and ``True`` for a checkbox controller.
    """
    dependent = describe.field(field_name)
    if not dependent.dependent_picklist or dependent.controller_name is None:
        raise FieldNotDependentError("That field is not a dependent picklist.")
    controller = describe.field(dependent.controller_name)
    record_type_set = None if picklists is None else picklists.fields.get(dependent.name)
    if record_type_set is not None and record_type_set.controller_values:
        text = str(controlling_value).lower() if isinstance(controlling_value, bool) else None
        options = record_type_set.controller_values
        index = next(
            (
                i
                for i, option in enumerate(options)
                if option == controlling_value or (text is not None and option.lower() == text)
            ),
            None,
        )
        if index is None:
            return ()
        return tuple(v.value for v in record_type_set.values if index in v.valid_for)
    if controller.type == "boolean":
        index = _checkbox_index(controlling_value)
    else:
        index = next(
            (
                i
                for i, entry in enumerate(controller.picklist_values)
                if entry.value == controlling_value
            ),
            None,
        )
    if index is None:
        return ()
    return tuple(
        entry.value
        for entry in dependent.picklist_values
        if entry.active
        and entry.valid_for is not None
        and index in decode_valid_for(entry.valid_for)
    )


def external_id_fields(describe: ObjectDescribe) -> list[FieldInfo]:
    """An object's External ID fields, unique ones first, then by name. Load Advisor links
    a parent by the first one (ADV-03), and Map marks the same one "Advisor suggests"
    (INT-116), so both read this order."""
    found = [item for item in describe.fields if item.external_id]
    return sorted(found, key=lambda item: (not item.unique, item.name.lower()))


def unknown_metadata(describe: ObjectDescribe) -> list[SchemaWarning]:
    """VAL-06 warnings: unknown access, unknown field types and polymorphic lookups."""
    warnings: list[SchemaWarning] = []
    if describe.createable is None and describe.updateable is None:
        warnings.append(SchemaWarning(code="object_access_unknown", object_name=describe.name))
    for item in describe.fields:
        if item.createable is None or item.updateable is None:
            warnings.append(
                SchemaWarning(
                    code="access_unknown", object_name=describe.name, field_name=item.name
                )
            )
        if item.type not in KNOWN_FIELD_TYPES:
            warnings.append(
                SchemaWarning(code="type_unknown", object_name=describe.name, field_name=item.name)
            )
        if item.polymorphic:
            warnings.append(
                SchemaWarning(
                    code="polymorphic_lookup", object_name=describe.name, field_name=item.name
                )
            )
    return warnings


class SchemaSource(Protocol):
    """Where describe and UI API answers come from (the connector, INT-024)."""

    def global_describe(self) -> GlobalDescribe: ...

    def object_describe(self, object_name: str) -> ObjectDescribe: ...

    def record_type_picklists(
        self, object_name: str, record_type_id: str
    ) -> RecordTypePicklists: ...


class SchemaCache(Protocol):
    """JSON text per entry, by key. The service validates what it reads back."""

    def load(self, key: SchemaKey, entry: str) -> str | None: ...

    def save(self, key: SchemaKey, entry: str, payload: str) -> None: ...

    def clear(self, key: SchemaKey) -> int: ...


@runtime_checkable
class ConditionalSchemaSource(Protocol):
    """A source that can ask "changed since?" and get None for "not modified" (INT-032)."""

    def object_describe_since(self, object_name: str, since: datetime) -> ObjectDescribe | None: ...


@runtime_checkable
class TimedSchemaCache(Protocol):
    """A cache that knows when each entry was last checked and whose identity it holds."""

    def checked_at(self, key: SchemaKey, entry: str) -> datetime | None: ...

    def touch(self, key: SchemaKey, entry: str, when: datetime) -> None: ...

    def stamp(self, environment_id: str) -> str | None: ...

    def restamp(self, environment_id: str, text: str) -> int: ...


__all__ = [
    "KNOWN_FIELD_TYPES",
    "MAX_VALID_FOR_LENGTH",
    "MIN_API_VERSION",
    "ApiVersion",
    "ChildRelationship",
    "ConditionalSchemaSource",
    "FieldInfo",
    "FieldNotDependentError",
    "GlobalDescribe",
    "ObjectDescribe",
    "ObjectSummary",
    "PicklistEntry",
    "PicklistOption",
    "PicklistSet",
    "RecordTypeInfo",
    "RecordTypeNotFoundError",
    "RecordTypePicklists",
    "SchemaAccessDeniedError",
    "SchemaCache",
    "SchemaFetchError",
    "SchemaKey",
    "SchemaNameInvalidError",
    "SchemaObjectNotFoundError",
    "SchemaResponseInvalidError",
    "SchemaSource",
    "SchemaWarning",
    "TimedSchemaCache",
    "UnsupportedApiVersionError",
    "choose_api_version",
    "decode_valid_for",
    "dependent_values",
    "external_id_fields",
    "unknown_metadata",
]
