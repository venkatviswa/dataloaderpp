"""Parse describe and UI API responses into core schema models (INT-024, §9.2).

Unknown keys are ignored (Salesforce adds keys between versions); a missing access flag
stays unknown. Error texts never quote the response: names and picklist values in it can
name a client.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Final

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.schema import (
    RECORD_TYPE_ID_PATTERN,
    GlobalDescribe,
    ObjectDescribe,
    RecordTypePicklists,
    SchemaResponseInvalidError,
)

MAX_RESPONSE_BYTES: Final = 32 * 1024 * 1024
_RECORD_TYPE_ID: Final = re.compile(RECORD_TYPE_ID_PATTERN)

_OBJECT_KEYS: Final = {
    "name": "name",
    "label": "label",
    "custom": "custom",
    "createable": "createable",
    "updateable": "updateable",
    "deletable": "deletable",
    "queryable": "queryable",
    "keyPrefix": "key_prefix",
}
_FIELD_KEYS: Final = {
    "name": "name",
    "label": "label",
    "type": "type",
    "length": "length",
    "precision": "precision",
    "scale": "scale",
    "createable": "createable",
    "updateable": "updateable",
    "nillable": "nillable",
    "defaultedOnCreate": "defaulted_on_create",
    "externalId": "external_id",
    "unique": "unique",
    "idLookup": "id_lookup",
    "caseSensitive": "case_sensitive",
    "calculated": "calculated",
    "autoNumber": "auto_number",
    "custom": "custom",
    "relationshipName": "relationship_name",
    "controllerName": "controller_name",
    "dependentPicklist": "dependent_picklist",
    "restrictedPicklist": "restricted_picklist",
}
_RECORD_TYPE_KEYS: Final = {
    "recordTypeId": "record_type_id",
    "developerName": "developer_name",
    "name": "name",
    "active": "active",
    "available": "available",
    "defaultRecordTypeMapping": "default",
    "master": "master",
}
_CHILD_KEYS: Final = {
    "childSObject": "child_object",
    "field": "field",
    "relationshipName": "relationship_name",
    "cascadeDelete": "cascade_delete",
}


def _invalid(what: str) -> SchemaResponseInvalidError:
    return SchemaResponseInvalidError(f"Salesforce sent a {what} response this app cannot read.")


def _json(body: bytes, what: str) -> object:
    if len(body) > MAX_RESPONSE_BYTES:
        raise SchemaResponseInvalidError(
            f"Salesforce sent a {what} response that is too large ({len(body)} bytes)."
        )
    try:
        return json.loads(body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        raise _invalid(what) from None


def _mapping(value: object, what: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise _invalid(what)
    return value


def _sequence(value: object, what: str) -> list[object]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise _invalid(what)
    return value


def _pick(source: Mapping[str, object], keys: Mapping[str, str]) -> dict[str, object]:
    return {
        target: source[raw]
        for raw, target in keys.items()
        if raw in source and source[raw] is not None
    }


def _validated[M](model: type[M], data: object, what: str) -> M:
    try:
        return parse_contract(model, data)  # type: ignore[type-var]
    except ContractError:
        raise _invalid(what) from None


def parse_versions(body: bytes) -> list[str]:
    """The ``version`` texts of ``/services/data/``, in the order sent."""
    items = _sequence(_json(body, "versions"), "versions")
    return [
        item["version"]
        for item in items
        if isinstance(item, Mapping) and isinstance(item.get("version"), str)
    ]


def parse_global_describe(body: bytes) -> GlobalDescribe:
    data = _mapping(_json(body, "global describe"), "global describe")
    objects = [
        _pick(_mapping(item, "global describe"), _OBJECT_KEYS)
        for item in _sequence(data.get("sobjects"), "global describe")
    ]
    return _validated(GlobalDescribe, {"objects": objects}, "global describe")


def _field(raw: object) -> dict[str, object]:
    source = _mapping(raw, "describe")
    field = _pick(source, _FIELD_KEYS)
    if "defaultValue" in source and source["defaultValue"] is not None:
        field["default_value"] = json.dumps(source["defaultValue"], ensure_ascii=False)
    field["reference_to"] = [
        name for name in _sequence(source.get("referenceTo"), "describe") if isinstance(name, str)
    ]
    field["picklist_values"] = [
        {
            "value": entry.get("value"),
            "label": entry.get("label") if entry.get("label") is not None else entry.get("value"),
            "active": entry.get("active", True),
            "default": entry.get("defaultValue", False),
            "valid_for": entry.get("validFor"),
        }
        for entry in (
            _mapping(item, "describe")
            for item in _sequence(source.get("picklistValues"), "describe")
        )
    ]
    return field


def parse_object_describe(body: bytes) -> ObjectDescribe:
    data = _mapping(_json(body, "describe"), "describe")
    describe = _pick(data, _OBJECT_KEYS)
    describe["fields"] = [_field(item) for item in _sequence(data.get("fields"), "describe")]
    describe["record_types"] = [
        _pick(_mapping(item, "describe"), _RECORD_TYPE_KEYS)
        for item in _sequence(data.get("recordTypeInfos"), "describe")
    ]
    describe["child_relationships"] = [
        _pick(_mapping(item, "describe"), _CHILD_KEYS)
        for item in _sequence(data.get("childRelationships"), "describe")
    ]
    return _validated(ObjectDescribe, describe, "describe")


def _picklist_set(raw: object) -> dict[str, object]:
    source = _mapping(raw, "picklist")
    controllers = _mapping(source.get("controllerValues") or {}, "picklist")
    pairs: list[tuple[str, int]] = []
    for name, index in controllers.items():
        if not isinstance(index, int) or isinstance(index, bool):
            raise _invalid("picklist")
        pairs.append((name, index))
    ordered = sorted(pairs, key=lambda item: item[1])
    if [index for _, index in ordered] != list(range(len(ordered))):
        raise _invalid("picklist")
    default = source.get("defaultValue")
    values = [_mapping(item, "picklist") for item in _sequence(source.get("values"), "picklist")]
    return {
        "controller_values": [name for name, _ in ordered],
        "default": _mapping(default, "picklist").get("value") if default is not None else None,
        "values": [
            {
                "value": item.get("value"),
                "label": item.get("label") if item.get("label") is not None else item.get("value"),
                "valid_for": _sequence(item.get("validFor"), "picklist"),
            }
            for item in values
        ],
    }


def parse_picklist_values(
    body: bytes, object_name: str, record_type_id: str
) -> RecordTypePicklists:
    """UI API picklist values of one record type, by field."""
    if not _RECORD_TYPE_ID.fullmatch(record_type_id):
        raise _invalid("picklist")
    data = _mapping(_json(body, "picklist"), "picklist")
    fields = _mapping(data.get("picklistFieldValues"), "picklist")
    return _validated(
        RecordTypePicklists,
        {
            "object_name": object_name,
            "record_type_id": record_type_id,
            "fields": {name: _picklist_set(value) for name, value in fields.items()},
        },
        "picklist",
    )
