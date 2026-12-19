"""How a lookup finds its parent (INT-116, XREF-07, VAL-04, ADV-03).

A lookup column holds either the parent's record IDs or a key the parent already has: an
External ID field, or another field Salesforce can find one record by (idLookup). The
choices come from the parent's cached describe; nothing here reads the org.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from dataloaderpp.core.mapping import Lookup
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe, external_id_fields
from dataloaderpp.engines.mapping import normalize

RECORD_ID: Final = "Id"
_RECORD_ID_TEXT: Final = re.compile(r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$")


@dataclass(frozen=True, slots=True)
class ParentKey:
    """One way to find a parent: Record ID, or one of the parent's key fields."""

    object: str
    field: str
    label: str
    kind: str  # "id", "external_id" or "id_lookup"
    unique: bool = False
    advised: bool = False

    @property
    def is_record_id(self) -> bool:
        return self.field.lower() == RECORD_ID.lower()


def advised_key(parent: ObjectDescribe) -> str | None:
    """The key Load Advisor links to ``parent`` by: its first External ID field, or None."""
    found = external_id_fields(parent)
    return found[0].name if found else None


def parent_key_choices(parent: ObjectDescribe) -> tuple[ParentKey, ...]:
    """Record ID first, then the External ID fields, then the other fields Salesforce can
    find one record by. The External ID Load Advisor would pick is marked ``advised``."""
    advised = (advised_key(parent) or "").lower()
    choices = [ParentKey(parent.name, RECORD_ID, "Record ID", "id", unique=True)]
    seen = {RECORD_ID.lower()}
    for item in external_id_fields(parent):
        seen.add(item.name.lower())
        choices.append(
            ParentKey(
                parent.name,
                item.name,
                item.label,
                "external_id",
                unique=item.unique,
                advised=item.name.lower() == advised,
            )
        )
    lookups = sorted(
        (f for f in parent.fields if f.id_lookup and f.name.lower() not in seen),
        key=lambda item: item.name.lower(),
    )
    choices.extend(
        ParentKey(parent.name, item.name, item.label, "id_lookup", unique=item.unique)
        for item in lookups
    )
    return tuple(choices)


def parent_objects(field: FieldInfo) -> tuple[str, ...]:
    """The objects a lookup can point at, as describe lists them."""
    return tuple(field.reference_to)


def reference_header(field: FieldInfo, lookup: Lookup) -> str:
    """The Bulk 2.0 column header for a lookup by a parent's key: ``Relationship.Key``, or
    ``ObjectType:Relationship.Key`` when the field can point at more than one object."""
    relationship = field.relationship_name or field.name
    head = f"{relationship}.{lookup.field}"
    return f"{lookup.object}:{head}" if field.polymorphic else head


def looks_like_record_ids(values: Iterable[str]) -> bool | None:
    """True when every non-blank value looks like a 15 or 18 character record ID, False
    when one does not, None when there is nothing to look at."""
    seen = False
    for value in values:
        text = value.strip()
        if not text:
            continue
        seen = True
        if not _RECORD_ID_TEXT.match(text):
            return False
    return True if seen else None


def suggest_parent_key(
    column: str, field: FieldInfo, parents: Mapping[str, ObjectDescribe]
) -> Lookup | None:
    """A parent key for ``column`` filling the lookup ``field``, or None. Only a lookup to
    one object whose describe has exactly one External ID field is suggested, and only when
    the column's name matches that field, the relationship or the parent object. A column
    named like an ID ("Account Id") is left to Record ID."""
    if field.type != "reference" or field.polymorphic or not field.reference_to:
        return None
    parent = parents.get(field.reference_to[0].lower())
    if parent is None:
        return None
    keys = external_id_fields(parent)
    if len(keys) != 1:
        return None
    name = normalize(column)
    if not name or name.endswith("id"):
        return None
    key = keys[0]
    stems = {normalize(parent.name), normalize(field.relationship_name or "")} - {""}
    if name in {normalize(key.name), normalize(key.label)} or any(
        name.startswith(stem) for stem in stems
    ):
        return Lookup(object=parent.name, field=key.name)
    return None


__all__ = [
    "RECORD_ID",
    "ParentKey",
    "advised_key",
    "external_id_fields",
    "looks_like_record_ids",
    "parent_key_choices",
    "parent_objects",
    "reference_header",
    "suggest_parent_key",
]
