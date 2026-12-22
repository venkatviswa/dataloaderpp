"""Cross-org reference translation tables (INT-030, XREF-01 to XREF-05, XREF-09, DEC-12).

Record IDs differ in every org, so a reference to an owner, queue, record type, price book
or product is translated by a stable key, never copied. A ``TranslationTable`` maps each
source ID to the target record with the same key and records how it matched; its
``version`` goes into the execution plan, so a changed table, a rebound target or a
metadata refresh stops the run. Ambiguous, missing and inactive references block their rows
unless an override names the target, excludes the rows, or (for owners) the plan names a
default owner. Nothing falls back to the user running the load.

The table holds source IDs and keys, so it is a restricted artifact. Reports, diagnostics,
errors and log lines hold counts, codes and positions only (XREF-09).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Final, Literal, Protocol, Self

from pydantic import (
    AwareDatetime,
    Field,
    PrivateAttr,
    ValidationError,
    computed_field,
    field_validator,
    model_validator,
)

from dataloaderpp.core.errors import (
    ContractError,
    DataLoaderError,
    FieldProblem,
    _problem,
    parse_contract,
)
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.core.models import Count, EntityId, OrgId, Sha256, _Contract
from dataloaderpp.core.preflight import CheckCount
from dataloaderpp.core.recipes import JSON_SCHEMA_DRAFT, _no_constant, _no_duplicate_keys

MAX_OVERRIDES_BYTES: Final = 1024 * 1024
MAX_OVERRIDES: Final = 10_000
MAX_TABLE_BYTES: Final = 64 * 1024 * 1024
MAX_KEY_LENGTH: Final = 255
#: The plan setting that names the default owner (DEC-12): ``user:<username>`` or
#: ``queue:<DeveloperName>``.
DEFAULT_OWNER_SETTING: Final = "xref.default_owner"

SalesforceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$")]
Key = Annotated[str, Field(min_length=1, max_length=MAX_KEY_LENGTH)]
Suffix = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,40}$")]
#: An object or field name in a reference query. The reader checks its shape before any
#: query is sent, so a bad name is a typed error there, not a contract error here.
QueryName = Annotated[str, Field(min_length=1, max_length=200)]

#: ID prefixes of the owner types (User and Group, which holds queues).
USER_PREFIX: Final = "005"
QUEUE_PREFIX: Final = "00G"


class ReferenceType(StrEnum):
    USER = "user"
    QUEUE = "queue"
    RECORD_TYPE = "record_type"
    PRICEBOOK = "pricebook"
    PRODUCT = "product"


class XrefKind(StrEnum):
    """What a mapped field refers to. An owner field takes users or queues, picked by the
    ID's prefix; a user field takes users only."""

    OWNER = "owner"
    USER = "user"
    RECORD_TYPE = "record_type"
    PRICEBOOK = "pricebook"
    PRODUCT = "product"


class UserKey(StrEnum):
    """Which user field is the stable key. Email is not unique; a shared one is ambiguous."""

    USERNAME = "username"
    FEDERATION_ID = "federation_id"
    EMAIL = "email"


USER_KEY_FIELDS: Final[dict[UserKey, str]] = {
    UserKey.USERNAME: "Username",
    UserKey.FEDERATION_ID: "FederationIdentifier",
    UserKey.EMAIL: "Email",
}


class XrefStatus(StrEnum):
    MATCHED = "matched"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"
    INACTIVE = "inactive"
    OVERRIDDEN = "overridden"


class MatchMethod(StrEnum):
    USERNAME = "username"
    FEDERATION_ID = "federation_id"
    EMAIL = "email"
    DEVELOPER_NAME = "developer_name"
    RECORD_TYPE = "record_type"
    NAME = "name"
    STANDARD = "standard"
    PRODUCT_CODE = "product_code"
    OVERRIDE = "override"
    NONE = "none"


class Condition(StrEnum):
    """The only fixed conditions a reference query may add; each is a SOQL literal."""

    QUEUE = "queue"
    STANDARD = "standard"


CONDITION_SOQL: Final[dict[Condition, str]] = {
    Condition.QUEUE: "Type = 'Queue'",
    Condition.STANDARD: "IsStandard = true",
}


# Table


class _Checked(_Contract):
    """A contract whose ``model_validate`` raises ``ContractError``, never a Pydantic error
    that could carry input values."""

    @classmethod
    def model_validate(cls, obj: Any, *args: Any, **kwargs: Any) -> Self:
        try:
            return super().model_validate(obj, *args, **kwargs)
        except ValidationError as error:
            problems = tuple(
                _problem(dict(item))
                for item in error.errors(include_input=False, include_url=False)
            )
            raise ContractError(cls.__name__, problems) from None


class UsernameRule(_Checked):
    """Sandbox usernames: a source username ending in ``source_suffix`` (any case) loses
    it, then ``target_suffix`` is added."""

    source_suffix: Suffix | None = None
    target_suffix: Suffix | None = None

    def apply(self, username: str) -> str:
        name = username
        if self.source_suffix and name.lower().endswith(self.source_suffix.lower()):
            name = name[: -len(self.source_suffix)]
        return name + (self.target_suffix or "")


_NEEDS_TARGET: Final = frozenset({XrefStatus.MATCHED, XrefStatus.INACTIVE})
_NO_TARGET: Final = frozenset({XrefStatus.MISSING, XrefStatus.AMBIGUOUS})


class XrefEntry(_Contract):
    """One source ID, its key, the target ID it translates to and how. An overridden entry
    without a target means its rows are excluded."""

    source_id: SalesforceId
    source_key: Key | None = None
    target_id: SalesforceId | None = None
    match_method: MatchMethod
    status: XrefStatus

    def fits(self) -> bool:
        """Whether the target agrees with the status: matched and inactive entries have
        one, missing and ambiguous ones have none, and an overridden one may have either
        (none means its rows are excluded)."""
        if self.status in _NEEDS_TARGET:
            return self.target_id is not None
        return not (self.status in _NO_TARGET and self.target_id is not None)


class TranslationTable(_Checked):
    """A versioned translation table for one source binding, target binding and reference
    type (XREF-01). ``target_schema`` fingerprints the target metadata it was built
    against; a refresh that changes it makes the table stale (XREF-05)."""

    reference_type: ReferenceType
    source_binding_id: EntityId
    target_binding_id: EntityId
    target_org_id: OrgId
    target_schema: Sha256 | None = None
    user_key: UserKey | None = None
    username_rule: UsernameRule | None = None
    overrides_sha256: Sha256 | None = None
    entries: tuple[XrefEntry, ...] = ()
    built_at: AwareDatetime

    @field_validator("entries", mode="after")
    @classmethod
    def _sorted_unique(cls, entries: tuple[XrefEntry, ...]) -> tuple[XrefEntry, ...]:
        if not all(entry.fits() for entry in entries):
            raise ValueError("an entry's target does not fit its status")
        ordered = tuple(sorted(entries, key=lambda entry: entry.source_id))
        prefixes = [entry.source_id[:15] for entry in ordered]
        if len(set(prefixes)) != len(prefixes):
            raise ValueError("each source ID appears once")
        return ordered

    @computed_field  # type: ignore[prop-decorator]
    @property
    def version(self) -> str:
        """``xref-`` and 16 hex digits of the table's canonical JSON, without build time."""
        bound = self.model_dump(mode="json", exclude={"built_at", "version"})
        return "xref-" + _sha256(bound)[:16]

    def entry(self, source_id: str) -> XrefEntry | None:
        """The entry for ``source_id``, compared on its first 15 characters."""
        wanted = source_id[:15]
        for entry in self.entries:
            if entry.source_id[:15] == wanted:
                return entry
        return None


def _sha256(value: object) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _strict_json(raw: bytes, model: str) -> Any:
    try:
        return json.loads(
            raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys, parse_constant=_no_constant
        )
    except ValueError, UnicodeDecodeError:
        raise ContractError(model, (FieldProblem(loc=(), type="json_invalid"),)) from None


def table_bytes(table: TranslationTable) -> bytes:
    """The table's canonical JSON, as kept in the workspace."""
    data = table.model_dump(mode="json", exclude={"version"})
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def parse_table(raw: bytes) -> TranslationTable:
    """A table from the bytes ``table_bytes`` wrote."""
    if len(raw) > MAX_TABLE_BYTES:
        raise XrefTableError
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError, UnicodeDecodeError:
        raise XrefTableError from None
    if not isinstance(data, dict):
        raise XrefTableError
    return parse_contract(TranslationTable, data)


def translation_version(tables: Iterable[TranslationTable]) -> str | None:
    """One version for every table a plan uses, or None when it uses none."""
    versions = sorted(table.version for table in tables)
    if not versions:
        return None
    return "xref-" + _sha256(versions)[:16]


def require_current(
    tables: Iterable[TranslationTable], *, target_binding_id: str, target_schema: str | None
) -> None:
    """Raise ``TranslationStaleError`` when the target was rebound or its metadata
    refreshed since a table was built (XREF-05)."""
    for table in tables:
        if table.target_binding_id != target_binding_id or table.target_schema != target_schema:
            raise TranslationStaleError


# Overrides file (CLI-15)


class OverrideAction(StrEnum):
    MAP = "map"
    EXCLUDE = "exclude"


def _folds(reference_type: ReferenceType) -> bool:
    """Whether keys of this type compare ignoring case."""
    return reference_type not in (ReferenceType.PRICEBOOK, ReferenceType.PRODUCT)


def same_key(reference_type: ReferenceType, key: str) -> str:
    """``key`` as it is compared for ``reference_type``."""
    text = key.strip()
    return text.lower() if _folds(reference_type) else text


class XrefOverride(_Contract):
    """Map one source key to a named target key, or exclude its rows."""

    reference_type: ReferenceType
    source_key: Key
    action: OverrideAction = OverrideAction.MAP
    target_key: Key | None = None

    @model_validator(mode="after")
    def _target_fits_action(self) -> Self:
        if self.action is OverrideAction.MAP and self.target_key is None:
            raise ValueError("map needs target_key")
        if self.action is OverrideAction.EXCLUDE and self.target_key is not None:
            raise ValueError("exclude takes no target_key")
        return self


class XrefOverrides(_Checked):
    """The overrides file a user edits by hand. Keys only, never record IDs."""

    version: Literal[1] = 1
    overrides: tuple[XrefOverride, ...] = Field(default=(), max_length=MAX_OVERRIDES)

    @field_validator("overrides", mode="after")
    @classmethod
    def _one_per_key(cls, overrides: tuple[XrefOverride, ...]) -> tuple[XrefOverride, ...]:
        keys = [
            (item.reference_type, same_key(item.reference_type, item.source_key))
            for item in overrides
        ]
        if len(set(keys)) != len(keys):
            raise ValueError("one override per source key")
        return overrides


def parse_overrides(text: str | bytes) -> XrefOverrides:
    """An overrides file from its text. Only JSON is read; anything over
    ``MAX_OVERRIDES_BYTES``, any repeated key and any non-finite number is refused."""
    raw = text.encode("utf-8") if isinstance(text, str) else text
    if len(raw) > MAX_OVERRIDES_BYTES:
        raise XrefOverridesTooLargeError
    data = _strict_json(raw, "XrefOverrides")
    if not isinstance(data, dict):
        raise ContractError("XrefOverrides", (FieldProblem(loc=(), type="json_invalid"),))
    return parse_contract(XrefOverrides, data)


def overrides_sha256(overrides: XrefOverrides) -> str:
    """A hash of the overrides' canonical JSON (keys sorted, defaults spelled out)."""
    return _sha256(overrides.model_dump(mode="json"))


def overrides_json_schema() -> dict[str, Any]:
    """The published JSON Schema of an overrides file (CLI-15)."""
    return {"$schema": JSON_SCHEMA_DRAFT, **XrefOverrides.model_json_schema()}


# Default owner (DEC-12)

_OWNER_TYPES: Final = {"user": ReferenceType.USER, "queue": ReferenceType.QUEUE}


class DefaultOwner(_Checked):
    """The plan's default owner: a target user by username, or a queue by DeveloperName."""

    reference_type: Literal[ReferenceType.USER, ReferenceType.QUEUE]
    key: Annotated[str, Field(min_length=1, max_length=MAX_KEY_LENGTH, pattern=r"^\S+$")]


def parse_default_owner(value: str) -> DefaultOwner:
    """The default owner from its plan setting, ``user:<username>`` or
    ``queue:<DeveloperName>``."""
    kind, colon, key = value.partition(":")
    if not colon or kind not in _OWNER_TYPES:
        raise ContractError("DefaultOwner", (FieldProblem(loc=("reference_type",), type="enum"),))
    return parse_contract(DefaultOwner, {"reference_type": _OWNER_TYPES[kind], "key": key})


def default_owner_from_settings(settings: Iterable[tuple[str, str]]) -> DefaultOwner | None:
    """The default owner a plan's settings name, or None when they name none."""
    value = dict(settings).get(DEFAULT_OWNER_SETTING, "")
    return parse_default_owner(value) if value else None


# Reading the orgs


class ReferenceQuery(_Contract):
    """One bounded, read-only reference query: ``fields`` of ``object_name`` where
    ``key_field`` is one of ``values``, and the fixed ``condition`` if any. A query with no
    key field must have a condition, so no query reads a whole object."""

    object_name: QueryName
    fields: tuple[QueryName, ...] = Field(min_length=1)
    key_field: QueryName | None = None
    values: tuple[str, ...] = ()
    condition: Condition | None = None


#: A record as a reader returns it: the asked fields, each text, a flag or empty.
ReferenceRecord = dict[str, str | bool | None]


class ReferenceReader(Protocol):
    """Answers reference queries against one org. One call is one bounded batch; raises
    ``XrefAccessDeniedError`` when the org will not let the user read that object."""

    def read(self, query: ReferenceQuery) -> list[ReferenceRecord]: ...


# Checks and the report

XREF_CHECKS: Final[dict[str, Readiness]] = {
    "xref_missing": Readiness.BLOCKED,
    "xref_ambiguous": Readiness.BLOCKED,
    "xref_inactive": Readiness.BLOCKED,
    "xref_not_in_table": Readiness.BLOCKED,
    "xref_wrong_type": Readiness.BLOCKED,
    "xref_unchecked": Readiness.UNKNOWN,
    "xref_excluded": Readiness.WARNING,
    "xref_default_owner": Readiness.WARNING,
}


class XrefStatusCount(_Contract):
    reference_type: ReferenceType
    status: XrefStatus
    entries: Count


class XrefReport(_Contract):
    """Rows by state, counts by check and field, and table entries by reference type and
    status (XREF-09). Excluded rows are not loaded and are counted apart; rows that took
    the default owner are counted too."""

    readiness: Readiness
    rows: Count = 0
    rows_ready: Count = 0
    rows_blocked: Count = 0
    rows_unchecked: Count = 0
    rows_excluded: Count = 0
    rows_defaulted: Count = 0
    fields: Count = 0
    counts: tuple[CheckCount, ...] = ()
    statuses: tuple[XrefStatusCount, ...] = ()


# Errors. Messages hold no ID, key or value.


class XrefAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "xref_access_denied"


class XrefQueryError(DataLoaderError):
    code: ClassVar[str] = "xref_query_failed"


class XrefResponseInvalidError(DataLoaderError):
    code: ClassVar[str] = "xref_response_invalid"


class XrefNameInvalidError(DataLoaderError):
    code: ClassVar[str] = "xref_name_invalid"


class XrefTableError(DataLoaderError):
    code: ClassVar[str] = "xref_not_a_table"

    def __init__(self) -> None:
        super().__init__(
            "That is not a translation table or a workspace table (no lineage column first)."
        )


class XrefOutExistsError(DataLoaderError):
    """`dlpp xref build --out` names a folder that is already there (INT-032)."""

    code: ClassVar[str] = "xref_out_exists"

    def __init__(self) -> None:
        super().__init__("The output folder already exists; nothing was written.")


class XrefOverridesTooLargeError(DataLoaderError):
    code: ClassVar[str] = "xref_overrides_too_large"

    def __init__(self) -> None:
        super().__init__(f"An overrides file can be at most {MAX_OVERRIDES_BYTES} bytes.")


class XrefOverrideInvalidError(DataLoaderError):
    code: ClassVar[str] = "xref_override_invalid"

    def __init__(self, position: int, reason: str) -> None:
        super().__init__(f"Override {position} cannot be used: {reason}.")


class TranslationStaleError(DataLoaderError):
    code: ClassVar[str] = "translation_stale"

    def __init__(self) -> None:
        super().__init__(
            "The target was rebound or its metadata refreshed since the translation table was "
            "built. Build the table again and make a new plan."
        )


class DefaultOwnerInvalidError(DataLoaderError):
    code: ClassVar[str] = "default_owner_invalid"

    def __init__(self, reason: str) -> None:
        super().__init__(f"The plan's default owner cannot be used: {reason}.")


class DefaultOwnerNotAllowedError(DataLoaderError):
    code: ClassVar[str] = "default_owner_not_allowed"

    def __init__(self) -> None:
        super().__init__(
            "The plan's default owner is a queue, but this object's owner field takes users only."
        )


# Users matched by a key in the file (INT-118)

#: The file's key kinds, as the mapping names them, to the user key they match on.
USER_MATCH_KEYS: Final[dict[str, UserKey]] = {
    "email": UserKey.EMAIL,
    "username": UserKey.USERNAME,
    "federation_id": UserKey.FEDERATION_ID,
}


def user_match_key(value: str) -> str:
    """How a file's value is compared with a user's key: spaces trimmed, case ignored."""
    return value.strip().lower()


class UserMatchEntry(_Contract):
    """One distinct key from the file, the target user it matched and how. Inactive and
    matched entries carry the user; missing and ambiguous ones carry none."""

    key: Key
    target_id: SalesforceId | None = None
    status: Literal[
        XrefStatus.MATCHED, XrefStatus.AMBIGUOUS, XrefStatus.MISSING, XrefStatus.INACTIVE
    ]

    @model_validator(mode="after")
    def _target_fits(self) -> Self:
        needs = self.status in (XrefStatus.MATCHED, XrefStatus.INACTIVE)
        if needs != (self.target_id is not None):
            raise ValueError("an entry's target does not fit its status")
        return self


class UserMatchTable(_Checked):
    """A column of users' emails, usernames or federation IDs matched to the target org's
    users (INT-118, XREF-01, DEC-12). It holds the file's keys, so it is a restricted
    artifact kept in the workspace; reports and logs hold counts only. Its ``version`` goes
    into the plan, so a rebuilt table or another default owner needs a new plan."""

    field: QueryName
    source_column: Annotated[str, Field(min_length=1, max_length=255)]
    user_key: UserKey
    target_org_id: OrgId
    default_owner: Annotated[str, Field(pattern=r"^(?:user|queue):\S{1,255}$")] | None = None
    default_owner_id: SalesforceId | None = None
    entries: tuple[UserMatchEntry, ...] = ()
    built_at: AwareDatetime

    @field_validator("entries", mode="after")
    @classmethod
    def _sorted_keys(cls, entries: tuple[UserMatchEntry, ...]) -> tuple[UserMatchEntry, ...]:
        ordered = tuple(sorted(entries, key=lambda entry: entry.key))
        keys = [entry.key for entry in ordered]
        if len(set(keys)) != len(keys):
            raise ValueError("each key appears once")
        return ordered

    @model_validator(mode="after")
    def _default_owner_pair(self) -> Self:
        if (self.default_owner is None) != (self.default_owner_id is None):
            raise ValueError("a default owner comes with its target ID")
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def version(self) -> str:
        """``users-`` and 16 hex digits of the table's canonical JSON, without build time."""
        bound = self.model_dump(mode="json", exclude={"built_at", "version"})
        return "users-" + _sha256(bound)[:16]

    _index: dict[str, UserMatchEntry] = PrivateAttr(default_factory=dict)

    def model_post_init(self, context: Any, /) -> None:
        self._index = {entry.key: entry for entry in self.entries}

    def _by_key(self) -> dict[str, UserMatchEntry]:
        return self._index

    def outcome(self, value: str | None) -> tuple[str | None, str | None]:
        """The check code (None when it matched) and the target ID for one file value. The
        default owner takes only an owner field's unmatched values, as in translation."""
        key = user_match_key(value or "")
        if not key:
            return None, None
        found = self._by_key().get(key)
        if found is None:
            return "xref_not_in_table", None
        if found.status is XrefStatus.MATCHED:
            return None, found.target_id
        if self.default_owner_id is not None and self.field.lower() == "ownerid":
            return "xref_default_owner", self.default_owner_id
        return f"xref_{found.status.value}", None


def user_match_bytes(table: UserMatchTable) -> bytes:
    """The table as its file holds it: canonical JSON, no computed version."""
    data = table.model_dump(mode="json", exclude={"version"})
    return json.dumps(data, sort_keys=True, ensure_ascii=False, indent=1).encode("utf-8")


def parse_user_match(raw: bytes) -> UserMatchTable:
    """A user match table from its file; anything over ``MAX_TABLE_BYTES`` is refused."""
    if len(raw) > MAX_TABLE_BYTES:
        raise XrefTableError
    data = _strict_json(raw, "UserMatchTable")
    if not isinstance(data, dict):
        raise XrefTableError
    data.pop("version", None)
    return UserMatchTable.model_validate(data)


def user_match_version(tables: Iterable[UserMatchTable]) -> str | None:
    """The one version a plan freezes for its user match tables: the table's own version
    for one, a hash of the sorted versions for several, None for none."""
    versions = sorted(table.version for table in tables)
    if not versions:
        return None
    if len(versions) == 1:
        return versions[0]
    return "users-" + _sha256(versions)[:16]


def status_counts(tables: Sequence[TranslationTable]) -> tuple[XrefStatusCount, ...]:
    """Entries by reference type and status, sorted, zeros left out."""
    counted: dict[tuple[ReferenceType, XrefStatus], int] = {}
    for table in tables:
        for entry in table.entries:
            pair = (table.reference_type, entry.status)
            counted[pair] = counted.get(pair, 0) + 1
    return tuple(
        XrefStatusCount(reference_type=kind, status=status, entries=entries)
        for (kind, status), entries in sorted(counted.items())
    )


__all__ = [
    "CONDITION_SOQL",
    "DEFAULT_OWNER_SETTING",
    "MAX_KEY_LENGTH",
    "MAX_OVERRIDES",
    "MAX_OVERRIDES_BYTES",
    "MAX_TABLE_BYTES",
    "QUEUE_PREFIX",
    "USER_KEY_FIELDS",
    "USER_MATCH_KEYS",
    "USER_PREFIX",
    "XREF_CHECKS",
    "Condition",
    "DefaultOwner",
    "DefaultOwnerInvalidError",
    "DefaultOwnerNotAllowedError",
    "MatchMethod",
    "OverrideAction",
    "ReferenceQuery",
    "ReferenceReader",
    "ReferenceRecord",
    "ReferenceType",
    "TranslationStaleError",
    "TranslationTable",
    "UserKey",
    "UserMatchEntry",
    "UserMatchTable",
    "UsernameRule",
    "XrefAccessDeniedError",
    "XrefEntry",
    "XrefKind",
    "XrefNameInvalidError",
    "XrefOutExistsError",
    "XrefOverride",
    "XrefOverrideInvalidError",
    "XrefOverrides",
    "XrefOverridesTooLargeError",
    "XrefQueryError",
    "XrefReport",
    "XrefResponseInvalidError",
    "XrefStatus",
    "XrefStatusCount",
    "XrefTableError",
    "default_owner_from_settings",
    "overrides_json_schema",
    "overrides_sha256",
    "parse_default_owner",
    "parse_overrides",
    "parse_table",
    "parse_user_match",
    "require_current",
    "same_key",
    "status_counts",
    "table_bytes",
    "translation_version",
    "user_match_bytes",
    "user_match_key",
    "user_match_version",
]
