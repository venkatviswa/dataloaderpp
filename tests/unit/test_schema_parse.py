"""INT-024: describe and UI API responses parse into schema contracts (§9.2)."""

import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.schema import (
    MAX_RESPONSE_BYTES,
    parse_global_describe,
    parse_object_describe,
    parse_picklist_values,
    parse_versions,
)
from dataloaderpp.core.schema import SchemaResponseInvalidError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
PARTNER = "012Dn0000000SynAAA"


def _load(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_versions() -> None:
    assert parse_versions(_load("versions.json")) == ["59.0", "60.0", "61.0", "62.0"]


def test_versions_skip_entries_without_a_version() -> None:
    body = json.dumps([{"version": "60.0"}, {"label": "x"}, {"version": 61}]).encode()
    assert parse_versions(body) == ["60.0"]


def test_global_describe() -> None:
    result = parse_global_describe(_load("global.json"))
    names = [o.name for o in result.objects]
    assert names == ["Account", "Case", "Synthetic_Widget__c", "AccountHistory"]
    widget = result.objects[2]
    assert widget.custom is True
    assert widget.deletable is False
    assert widget.key_prefix == "a01"
    history = result.objects[3]
    assert history.createable is False


def test_object_describe_fields() -> None:
    account = parse_object_describe(_load("account.json"))
    assert account.name == "Account"
    assert account.key_prefix == "001"
    assert [f.name for f in account.fields][:4] == ["Id", "Name", "OwnerId", "ParentId"]
    owner = account.field("OwnerId")
    assert owner.reference_to == ("User",)
    assert owner.type == "reference"
    key = account.field("Legacy_Key__c")
    assert key.external_id
    assert key.unique
    assert account.field("Account_Number__c").calculated
    assert account.field("Id").id_lookup


def test_default_values_are_json_text() -> None:
    account = parse_object_describe(_load("account.json"))
    assert account.field("Active__c").default_value == "false"
    assert account.field("Rating_Score__c").default_value == "1.5"
    assert account.field("Name").default_value is None


def test_picklist_entries() -> None:
    account = parse_object_describe(_load("account.json"))
    values = account.field("Type").picklist_values
    assert [(v.value, v.active, v.default) for v in values] == [
        ("Customer", True, True),
        ("Partner", True, False),
        ("Prospect", True, False),
        ("Former", False, False),
    ]
    sub = account.field("Sub_Type__c")
    assert sub.dependent_picklist
    assert sub.controller_name == "Type"
    assert sub.picklist_values[0].valid_for == "gA=="


def test_record_types_and_children() -> None:
    account = parse_object_describe(_load("account.json"))
    assert [(r.developer_name, r.active, r.master, r.default) for r in account.record_types] == [
        ("Master", True, True, True),
        ("Partner_Account", True, False, False),
        ("Old_Type", False, False, False),
    ]
    assert [(c.child_object, c.relationship_name) for c in account.child_relationships] == [
        ("Contact", "Contacts"),
        ("Case", "Cases"),
        ("AccountHistory", None),
    ]
    assert account.child_relationships[2].cascade_delete


def test_unknown_field_type_is_kept_as_is() -> None:
    account = parse_object_describe(_load("account.json"))
    assert account.field("Region_Code__c").type == "futuretype"


def test_unknown_keys_are_ignored() -> None:
    data = json.loads(_load("case.json"))
    data["brandNewKey"] = {"nested": True}
    data["fields"][0]["anotherNewKey"] = 7
    assert parse_object_describe(json.dumps(data).encode()).name == "Case"


def test_picklist_values_for_a_record_type() -> None:
    result = parse_picklist_values(_load("picklists-partner.json"), "Account", PARTNER)
    assert result.record_type_id == PARTNER
    kind = result.fields["Type"]
    assert kind.default == "Partner"
    assert [v.value for v in kind.values] == ["Partner", "Prospect"]
    sub = result.fields["Sub_Type__c"]
    assert sub.controller_values == ("Partner", "Prospect")
    assert [(v.value, v.valid_for) for v in sub.values] == [
        ("Reseller", (0,)),
        ("Lead", (1,)),
        ("Any", (0, 1)),
    ]
    assert sub.default is None


def test_controller_values_are_ordered_by_index() -> None:
    data = json.loads(_load("picklists-partner.json"))
    data["picklistFieldValues"]["Sub_Type__c"]["controllerValues"] = {"Prospect": 1, "Partner": 0}
    result = parse_picklist_values(json.dumps(data).encode(), "Account", PARTNER)
    assert result.fields["Sub_Type__c"].controller_values == ("Partner", "Prospect")


SECRET_VALUE = "ACME-CANARY-ACCOUNT-7731"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b"[1, 2",
        json.dumps({"fields": [SECRET_VALUE]}).encode(),
        json.dumps({"name": SECRET_VALUE, "label": "x", "fields": []}).encode(),
        json.dumps([SECRET_VALUE]).encode(),
        json.dumps({"name": "Account", "label": "A", "fields": [{"name": "X"}]}).encode(),
        b"\xff\xfe" + SECRET_VALUE.encode(),
    ],
)
def test_damaged_describe_is_refused_without_quoting(body: bytes) -> None:
    with pytest.raises(SchemaResponseInvalidError) as caught:
        parse_object_describe(body)
    assert SECRET_VALUE not in str(caught.value)
    assert caught.value.__cause__ is None or SECRET_VALUE not in str(caught.value.__cause__)


@pytest.mark.parametrize(
    "parser",
    [
        parse_versions,
        parse_global_describe,
        parse_object_describe,
        lambda body: parse_picklist_values(body, "Account", PARTNER),
    ],
)
def test_every_parser_refuses_damaged_json(parser: object) -> None:
    assert callable(parser)
    with pytest.raises(SchemaResponseInvalidError):
        parser(b'{"truncated": ')


def test_oversized_response_is_refused_before_parsing() -> None:
    body = b" " * (MAX_RESPONSE_BYTES + 1)
    with pytest.raises(SchemaResponseInvalidError, match="too large"):
        parse_object_describe(body)


def test_picklist_record_type_mismatch_is_refused() -> None:
    with pytest.raises(SchemaResponseInvalidError):
        parse_picklist_values(_load("picklists-partner.json"), "Account", "not-a-record-type")
