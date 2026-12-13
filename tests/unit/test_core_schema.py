"""INT-024: schema contracts, API versions, dependent picklists and VAL-06 warnings."""

import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe, parse_picklist_values
from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.schema import (
    MIN_API_VERSION,
    ApiVersion,
    FieldInfo,
    FieldNotDependentError,
    ObjectDescribe,
    RecordTypePicklists,
    SchemaKey,
    SchemaObjectNotFoundError,
    SchemaResponseInvalidError,
    UnsupportedApiVersionError,
    choose_api_version,
    decode_valid_for,
    dependent_values,
    unknown_metadata,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
PARTNER = "012Dn0000000SynAAA"
ENV = "env_" + "a" * 32
ORG = "00D" + "A" * 15


@pytest.fixture(scope="module")
def account() -> ObjectDescribe:
    return parse_object_describe((FIXTURES / "account.json").read_bytes())


@pytest.fixture(scope="module")
def case() -> ObjectDescribe:
    return parse_object_describe((FIXTURES / "case.json").read_bytes())


@pytest.fixture(scope="module")
def partner_picklists() -> RecordTypePicklists:
    return parse_picklist_values(
        (FIXTURES / "picklists-partner.json").read_bytes(), "Account", PARTNER
    )


# --- API versions -------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["60.0", "62.0", "100.0"])
def test_api_version_accepts_major_dot_zero(text: str) -> None:
    assert str(ApiVersion(text)) == text


@pytest.mark.parametrize("text", ["62", "v62.0", "62.1", "6.0", "1000.0", "", " 62.0", "062.0"])
def test_api_version_refuses_other_shapes(text: str) -> None:
    with pytest.raises(UnsupportedApiVersionError):
        ApiVersion(text)


def test_api_versions_order_by_number() -> None:
    assert ApiVersion("99.0") < ApiVersion("100.0")
    assert ApiVersion("62.0") == ApiVersion("62.0")
    assert max(ApiVersion(v) for v in ("60.0", "62.0", "61.0")) == ApiVersion("62.0")


def test_minimum_is_60() -> None:
    assert MIN_API_VERSION == "60.0"


@pytest.mark.parametrize(
    ("available", "pinned", "expected"),
    [
        (["59.0", "60.0", "61.0", "62.0"], "62.0", "62.0"),
        (["59.0", "60.0", "61.0", "62.0"], "61.0", "61.0"),
        (["59.0", "60.0", "61.0"], "62.0", "61.0"),
        (["62.0", "60.0", "61.0"], "64.0", "62.0"),
        (["junk", "60.0", "61.0"], "62.0", "61.0"),
    ],
)
def test_choose_api_version_takes_highest_at_or_below_pinned(
    available: list[str], pinned: str, expected: str
) -> None:
    assert choose_api_version(available, pinned) == expected


@pytest.mark.parametrize(
    ("available", "pinned"),
    [(["58.0", "59.0"], "62.0"), (["59.0", "60.0"], "59.0"), ([], "62.0")],
)
def test_choose_api_version_refuses_below_minimum(available: list[str], pinned: str) -> None:
    with pytest.raises(UnsupportedApiVersionError):
        choose_api_version(available, pinned)


# --- contracts ----------------------------------------------------------------------------


def test_schema_key_checks_ids_and_version() -> None:
    key = SchemaKey(environment_id=ENV, org_id=ORG, api_version="62.0")
    assert key.api_version == "62.0"
    with pytest.raises(ValueError, match="validation"):
        SchemaKey(environment_id="Acme Prod", org_id=ORG, api_version="62.0")
    with pytest.raises(ValueError, match="validation"):
        SchemaKey(environment_id=ENV, org_id="005" + "A" * 15, api_version="62.0")
    with pytest.raises(UnsupportedApiVersionError):
        SchemaKey(environment_id=ENV, org_id=ORG, api_version="62")


def test_missing_access_flag_stays_unknown(account: ObjectDescribe) -> None:
    flag = account.field("Legacy_Flag__c")
    assert flag.createable is None
    assert flag.updateable is None
    assert flag.nillable is None
    assert account.field("Id").createable is False


def test_field_lookup_is_case_insensitive(account: ObjectDescribe) -> None:
    assert account.field("name").name == "Name"
    assert account.field("SUB_TYPE__C").name == "Sub_Type__c"


def test_unknown_field_error_does_not_name_it(account: ObjectDescribe) -> None:
    with pytest.raises(SchemaObjectNotFoundError) as caught:
        account.field("Secret_Client_Field__c")
    assert "Secret_Client_Field__c" not in str(caught.value)


def test_polymorphic_lookup(case: ObjectDescribe, account: ObjectDescribe) -> None:
    assert case.field("OwnerId").polymorphic
    assert case.field("OwnerId").reference_to == ("Group", "User")
    assert not account.field("OwnerId").polymorphic


def test_field_info_refuses_extra_keys() -> None:
    with pytest.raises(ValueError, match="validation"):
        FieldInfo.model_validate({"name": "A", "label": "A", "type": "string", "surprise": 1})


# --- dependent picklists ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bitmap", "expected"),
    [
        ("gA==", {0}),
        ("QA==", {1}),
        ("IA==", {2}),
        ("4A==", {0, 1, 2}),
        ("8A==", {0, 1, 2, 3}),
        ("AIA=", {8}),
        ("AAE=", {15}),
        ("", set()),
    ],
)
def test_decode_valid_for_reads_most_significant_bit_first(bitmap: str, expected: set[int]) -> None:
    assert decode_valid_for(bitmap) == frozenset(expected)


@pytest.mark.parametrize("bitmap", ["@@@", "gA=", "g" * 5000])
def test_decode_valid_for_refuses_damaged_bitmaps(bitmap: str) -> None:
    with pytest.raises(SchemaResponseInvalidError) as caught:
        decode_valid_for(bitmap)
    assert bitmap not in str(caught.value)


@pytest.mark.parametrize(
    ("controlling", "expected"),
    [
        ("Customer", ("Direct", "Any")),
        ("Partner", ("Reseller", "Any")),
        ("Prospect", ("Lead", "Any")),
        ("Former", ()),
        ("No Such Value", ()),
    ],
)
def test_dependent_values_from_describe(
    account: ObjectDescribe, controlling: str, expected: tuple[str, ...]
) -> None:
    assert dependent_values(account, "Sub_Type__c", controlling) == expected


def test_inactive_dependent_values_are_left_out(account: ObjectDescribe) -> None:
    for controlling in ("Customer", "Partner", "Prospect", "Former"):
        assert "Retired" not in dependent_values(account, "Sub_Type__c", controlling)


def test_checkbox_controller_uses_false_then_true(account: ObjectDescribe) -> None:
    assert dependent_values(account, "Tier__c", True) == ("Gold",)
    assert dependent_values(account, "Tier__c", False) == ("None",)


def test_checkbox_controller_reads_text_booleans(account: ObjectDescribe) -> None:
    assert dependent_values(account, "Tier__c", "true") == ("Gold",)
    assert dependent_values(account, "Tier__c", "FALSE") == ("None",)


@pytest.mark.parametrize(
    ("controlling", "expected"),
    [("Partner", ("Reseller", "Any")), ("Prospect", ("Lead", "Any")), ("Customer", ())],
)
def test_dependent_values_for_a_record_type(
    account: ObjectDescribe,
    partner_picklists: RecordTypePicklists,
    controlling: str,
    expected: tuple[str, ...],
) -> None:
    assert dependent_values(account, "Sub_Type__c", controlling, partner_picklists) == expected


def test_record_type_without_the_field_falls_back_to_describe(account: ObjectDescribe) -> None:
    empty = RecordTypePicklists(object_name="Account", record_type_id=PARTNER, fields={})
    assert dependent_values(account, "Sub_Type__c", "Customer", empty) == ("Direct", "Any")


def test_non_dependent_field_is_refused(account: ObjectDescribe) -> None:
    with pytest.raises(FieldNotDependentError):
        dependent_values(account, "Type", "Customer")


# --- VAL-06 -------------------------------------------------------------------------------


def test_unknown_metadata_warnings(account: ObjectDescribe, case: ObjectDescribe) -> None:
    found = {(w.code, w.field_name) for w in unknown_metadata(account)}
    assert found == {("access_unknown", "Legacy_Flag__c"), ("type_unknown", "Region_Code__c")}
    assert {(w.code, w.field_name) for w in unknown_metadata(case)} == {
        ("polymorphic_lookup", "OwnerId")
    }


def test_unknown_object_access_is_warned() -> None:
    describe = ObjectDescribe(
        name="Synthetic_Widget__c",
        label="Synthetic Widget",
        fields=(FieldInfo(name="Id", label="Id", type="id", createable=False, updateable=False),),
    )
    warnings = unknown_metadata(describe)
    assert [(w.code, w.field_name) for w in warnings] == [("object_access_unknown", None)]


def test_warnings_are_plain_contracts(account: ObjectDescribe) -> None:
    text = json.dumps([w.model_dump() for w in unknown_metadata(account)])
    assert "Customer" not in text


def test_contract_error_on_bad_record_type_id() -> None:
    with pytest.raises((ContractError, ValueError)):
        RecordTypePicklists(object_name="Account", record_type_id="001" + "A" * 15, fields={})


def test_api_version_repr_and_hash() -> None:
    assert repr(ApiVersion("62.0")) == "ApiVersion('62.0')"
    assert len({ApiVersion("62.0"), ApiVersion("62.0"), ApiVersion("61.0")}) == 2


def test_checkbox_controller_with_other_text_gives_nothing(account: ObjectDescribe) -> None:
    assert dependent_values(account, "Tier__c", "maybe") == ()
