"""Field mappings (INT-026, VAL-01, VAL-02, §10).

A mapping file says, for one object and one operation, which source column or constant
fills each target field. It is data, not code (CLI-09): JSON read by the standard
library, unknown keys refused. Constants can be record values and column names can name
a client, so the file stays in the workspace; logs and errors carry codes, counts and the
mapping hash only.
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Annotated, Any, Final, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from dataloaderpp.core.errors import ContractError, DataLoaderError, FieldProblem, parse_contract
from dataloaderpp.core.models import Count, Sha256, _Contract
from dataloaderpp.core.profiling import InferredType
from dataloaderpp.core.recipes import JSON_SCHEMA_DRAFT, Slug, _no_constant, _no_duplicate_keys
from dataloaderpp.core.schema import ApiName, ObjectDescribe
from dataloaderpp.core.transforms import ColumnName

MAX_MAPPING_BYTES: Final = 1024 * 1024
MAX_ENTRIES: Final = 2000
MAX_CONSTANT_LENGTH: Final = 32_768
SCHEMA_VERSION: Final = 1


class Operation(StrEnum):
    INSERT = "insert"
    UPDATE = "update"
    UPSERT = "upsert"
    DELETE = "delete"


class Readiness(StrEnum):
    """§10 readiness states, from best to worst for ordering: see ``worst``."""

    PASS_LOCAL = "PASS_LOCAL"  # noqa: S105 - a readiness state, not a password
    WARNING = "WARNING"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"


_RANK: Final = {
    Readiness.PASS_LOCAL: 0,
    Readiness.WARNING: 1,
    Readiness.UNKNOWN: 2,
    Readiness.BLOCKED: 3,
}


def worst(states: list[Readiness]) -> Readiness:
    """Blocked beats unknown beats warning beats ready."""
    return max(states, key=_RANK.__getitem__, default=Readiness.PASS_LOCAL)


class _File(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Lookup(_File):
    """How a reference field's values find their parent (INT-028, VAL-04): each value is
    the parent's ``field`` on ``object`` and is resolved to a target record ID."""

    object: ApiName
    field: ApiName


#: How a column of people finds its target user (INT-118): by the user's email, username
#: or federation ID, matched against the target org's active users.
UserMatchKey = Literal["email", "username", "federation_id"]
#: The default owner for rows whose user doesn't match (DEC-12): ``user:<username>`` or
#: ``queue:<DeveloperName>``.
DefaultOwnerSpec = Annotated[str, Field(pattern=r"^(?:user|queue):\S{1,255}$")]
#: Keys left out of the canonical hash while unset, so mappings saved before INT-118 keep
#: their hash.
_UNSET_DROPPED: Final = ("match_user_by", "default_owner")


class FieldEntry(_File):
    """One target field, filled from a column or a constant. ``clear`` marks a blank as
    "set to null" (update and upsert only, LDS-03); otherwise a blank means no change.
    ``lookup`` says the values are a parent's key, not target record IDs.
    ``match_user_by`` says the values are users' emails, usernames or federation IDs, sent
    as the matched target user's ID (INT-118)."""

    target: ApiName
    source: ColumnName | None = None
    constant: str | None = Field(default=None, max_length=MAX_CONSTANT_LENGTH)
    clear: bool = False
    lookup: Lookup | None = None
    match_user_by: UserMatchKey | None = None

    @model_validator(mode="after")
    def _one_input(self) -> Self:
        if (self.source is None) == (self.constant is None):
            raise ValueError("give exactly one of source and constant")
        if self.match_user_by is not None and (self.source is None or self.lookup is not None):
            raise ValueError("match_user_by needs a source column and no lookup")
        return self


class Fingerprints(_File):
    source: Sha256 | None = None
    target: Sha256 | None = None


def _unique(names: list[str]) -> list[str]:
    if len(set(names)) != len(names):
        raise ValueError("names must be unique")
    return names


class Mapping(_File):
    """A mapping file (CLI-15)."""

    schema_version: Literal[1] = SCHEMA_VERSION
    mapping_id: Slug
    description: str | None = Field(default=None, max_length=2000)
    object: ApiName
    operation: Operation
    external_id_field: ApiName | None = None
    fields: Annotated[list[FieldEntry], Field(min_length=1, max_length=MAX_ENTRIES)]
    excluded_sources: Annotated[
        list[ColumnName],
        Field(default_factory=list, max_length=MAX_ENTRIES),
        AfterValidator(_unique),
    ]
    fingerprints: Fingerprints | None = None
    default_owner: DefaultOwnerSpec | None = None

    @model_validator(mode="after")
    def _upsert_key(self) -> Self:
        if self.operation is Operation.UPSERT and self.external_id_field is None:
            raise ValueError("upsert needs external_id_field")
        if self.operation is not Operation.UPSERT and self.external_id_field is not None:
            raise ValueError("external_id_field is for upsert only")
        return self


class MappingTooLargeError(DataLoaderError):
    code = "mapping_too_large"

    def __init__(self) -> None:
        super().__init__(f"A mapping file can be at most {MAX_MAPPING_BYTES} bytes.")


class SourceColumn(_Contract):
    """A column of the source file, with the type profiling saw when there is a profile."""

    name: ColumnName
    inferred_type: InferredType | None = None


SuggestionReason = Literal["api_name", "label", "alias", "similar"]


class Suggestion(_Contract):
    source: ColumnName
    target: ApiName
    reason: SuggestionReason
    score: float = Field(ge=0.0, le=1.0)


class MappingFinding(_Contract):
    code: Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]
    readiness: Readiness
    target: ApiName | None = None
    source: ColumnName | None = None


class MappingReport(_Contract):
    readiness: Readiness
    findings: tuple[MappingFinding, ...] = ()
    mapped: Count = 0
    unmapped: Count = 0
    excluded: Count = 0


def _not_json() -> ContractError:
    return ContractError("Mapping", (FieldProblem(loc=(), type="json_invalid"),))


def parse_mapping(text: str | bytes) -> Mapping:
    """A mapping from the text of its file. Only JSON is read; anything over
    ``MAX_MAPPING_BYTES``, any repeated key and any non-finite number is refused."""
    raw = text.encode("utf-8") if isinstance(text, str) else text
    if len(raw) > MAX_MAPPING_BYTES:
        raise MappingTooLargeError
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_no_constant,
        )
    except ValueError, UnicodeDecodeError:
        raise _not_json() from None
    if not isinstance(data, dict):
        raise _not_json()
    return parse_contract(Mapping, data)


def mapping_file_text(mapping: Mapping) -> str:
    """The text of the mapping's file: JSON, two-space indents, unset keys left out, as
    ``dlpp mapping import`` writes it and ``parse_mapping`` reads it back (INT-117)."""
    return json.dumps(mapping.model_dump(mode="json", exclude_none=True), indent=2) + "\n"


def _sha256(value: object) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def mapping_sha256(mapping: Mapping) -> str:
    """A hash of the mapping's canonical JSON (keys sorted, defaults spelled out; INT-118's
    keys left out while unset)."""
    data = mapping.model_dump(mode="json")
    for holder in (data, *data["fields"]):
        for key in _UNSET_DROPPED:
            if key in holder and holder[key] is None:
                del holder[key]
    return _sha256(data)


def source_fingerprint(columns: list[str]) -> str:
    """A hash of the file's column names, ignoring their order."""
    return _sha256(sorted(columns))


def target_fingerprint(describe: ObjectDescribe) -> str:
    """A hash of what the object's describe says about each field that a mapping relies on.
    Labels and picklist values are left out: they change without breaking a mapping."""
    fields: list[dict[str, object]] = [
        {
            "name": item.name.lower(),
            "type": item.type,
            "length": item.length,
            "precision": item.precision,
            "scale": item.scale,
            "createable": item.createable,
            "updateable": item.updateable,
            "nillable": item.nillable,
            "defaulted_on_create": item.defaulted_on_create,
            "external_id": item.external_id,
            "id_lookup": item.id_lookup,
            "calculated": item.calculated,
            "auto_number": item.auto_number,
            "reference_to": sorted(item.reference_to),
        }
        for item in sorted(describe.fields, key=lambda field: field.name.lower())
    ]
    return _sha256({"object": describe.name.lower(), "fields": fields})


def mapping_json_schema() -> dict[str, Any]:
    """The published JSON Schema of a mapping file (CLI-15)."""
    return {"$schema": JSON_SCHEMA_DRAFT, **Mapping.model_json_schema()}


__all__ = [
    "MAX_CONSTANT_LENGTH",
    "MAX_ENTRIES",
    "MAX_MAPPING_BYTES",
    "DefaultOwnerSpec",
    "FieldEntry",
    "Fingerprints",
    "Lookup",
    "Mapping",
    "MappingFinding",
    "MappingReport",
    "MappingTooLargeError",
    "Operation",
    "Readiness",
    "SourceColumn",
    "Suggestion",
    "SuggestionReason",
    "UserMatchKey",
    "mapping_file_text",
    "mapping_json_schema",
    "mapping_sha256",
    "parse_mapping",
    "source_fingerprint",
    "target_fingerprint",
    "worst",
]
