"""INT-029: Data Loader `.sdl` files to mapping files (VAL-09, AC-28). Every value is made up."""

import json
from typing import Any

import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.mapping import (
    MAX_ENTRIES,
    MAX_MAPPING_BYTES,
    FieldEntry,
    Lookup,
    MappingTooLargeError,
    Operation,
    parse_mapping,
)
from dataloaderpp.core.mapping_import import (
    Direction,
    ImportOptions,
    ImportProblem,
    MappingImport,
    MappingImportTooLargeError,
)
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.sdl_import import parse_sdl


def _field(name: str, kind: str, **extra: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "name": name,
        "label": name,
        "type": kind,
        "length": 18 if kind in ("reference", "id") else 80,
        "createable": kind != "id",
        "updateable": kind != "id",
        "nillable": True,
        "defaultedOnCreate": False,
        "externalId": False,
        "idLookup": kind == "id",
        "referenceTo": [],
        "caseSensitive": False,
    }
    raw.update(extra)
    return raw


CONTACT: ObjectDescribe = parse_object_describe(
    json.dumps(
        {
            "name": "Contact",
            "label": "Contact",
            "keyPrefix": "003",
            "fields": [
                _field("Id", "id"),
                _field("LastName", "string"),
                _field(
                    "AccountId", "reference", referenceTo=["Account"], relationshipName="Account"
                ),
                _field(
                    "OwnerId", "reference", referenceTo=["Group", "User"], relationshipName="Owner"
                ),
                _field("ReportsToId", "reference", referenceTo=["Contact"]),
            ],
            "recordTypeInfos": [],
            "childRelationships": [],
        }
    ).encode()
)

INSERT = ImportOptions(mapping_id="account-insert", object="Account", operation=Operation.INSERT)


def _import(text: str | bytes, options: ImportOptions = INSERT, **kwargs: Any) -> MappingImport:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return parse_sdl(data, options, **kwargs)


def _entries(result: MappingImport) -> list[FieldEntry]:
    assert result.mapping is not None
    return list(result.mapping.fields)


def _codes(result: MappingImport) -> list[tuple[str, int]]:
    return [(p.code, p.line) for p in result.problems]


# The import example from Salesforce's "Map Columns" page, with made-up values.
DL_INSERT = """\
Name=Name
NumEmployees=NumberOfEmployees
"Aerospace"=Industry
"California"=BillingState, ShippingState
"New"=Customer_Type__c
"""

DL_EXPORT = """\
#Mapping values
#Thu Dec 13 10:00:00 UTC 2026
Id=account_number
Name=name
Phone=phone
"""


def test_the_data_loader_import_sample() -> None:
    result = _import(DL_INSERT)
    assert result.problems == ()
    assert result.skipped_rows == 0
    assert _entries(result) == [
        FieldEntry(target="Name", source="Name"),
        FieldEntry(target="NumberOfEmployees", source="NumEmployees"),
        FieldEntry(target="Industry", constant="Aerospace"),
        FieldEntry(target="BillingState", constant="California"),
        FieldEntry(target="ShippingState", constant="California"),
        FieldEntry(target="Customer_Type__c", constant="New"),
    ]
    assert result.mapping is not None
    assert result.mapping.mapping_id == "account-insert"
    assert result.mapping.object == "Account"
    assert result.mapping.operation is Operation.INSERT


def test_the_export_direction_reads_the_reverse() -> None:
    options = INSERT.model_copy(update={"direction": Direction.EXPORT})
    result = _import(DL_EXPORT, options)
    assert result.problems == ()
    assert _entries(result) == [
        FieldEntry(target="Id", source="account_number"),
        FieldEntry(target="Name", source="name"),
        FieldEntry(target="Phone", source="phone"),
    ]


def test_the_result_is_a_valid_mapping_file() -> None:
    result = _import(DL_INSERT)
    assert result.mapping is not None
    again = parse_mapping(result.mapping.model_dump_json())
    assert again == result.mapping


def test_upsert_keeps_the_external_id_field() -> None:
    options = ImportOptions(
        mapping_id="a",
        object="Account",
        operation=Operation.UPSERT,
        external_id_field="Legacy_Key__c",
    )
    result = _import("Key=Legacy_Key__c\n", options)
    assert result.mapping is not None
    assert result.mapping.external_id_field == "Legacy_Key__c"


@pytest.mark.parametrize(
    ("line", "entry"),
    [
        ("Account\\ Name=Name", FieldEntry(target="Name", source="Account Name")),
        (
            '"Food\\ &\\ Beverage"=Industry',
            FieldEntry(target="Industry", constant="Food & Beverage"),
        ),
        ("Rate\\:Pct=Rate__c", FieldEntry(target="Rate__c", source="Rate:Pct")),
        ("A\\=B=Name", FieldEntry(target="Name", source="A=B")),
        ("Back\\\\slash=Name", FieldEntry(target="Name", source="Back\\slash")),
        ("Tab\\tCol=Name", FieldEntry(target="Name", source="Tab\tCol")),
        ("Caf\\u00e9=Name", FieldEntry(target="Name", source="Café")),
        ("Name:Name", FieldEntry(target="Name", source="Name")),
        ("   Name = Name   ", FieldEntry(target="Name", source="Name")),
        ('"Mixed Case 1"=Industry', FieldEntry(target="Industry", constant="Mixed Case 1")),
        ('"  padded  "=Industry', FieldEntry(target="Industry", constant="  padded  ")),
        ('"10:30"=Start__c', FieldEntry(target="Start__c", constant="10:30")),
        ('"a=b"=Code__c', FieldEntry(target="Code__c", constant="a=b")),
        ('"say \\"hi\\""=Note__c', FieldEntry(target="Note__c", constant='say "hi"')),
        ("A:B=Name", FieldEntry(target="Name", source="A:B")),
    ],
)
def test_escapes_separators_and_constants(line: str, entry: FieldEntry) -> None:
    result = _import(line + "\n")
    assert result.problems == ()
    assert _entries(result) == [entry]


def test_comments_blank_lines_and_line_endings() -> None:
    text = "# one\r\n! two\r\n\r\n   \nName=Name\rPhone=Phone\n"
    result = _import(text)
    assert result.problems == ()
    assert [e.target for e in _entries(result)] == ["Name", "Phone"]


def test_a_byte_order_mark_is_dropped() -> None:
    result = _import(b"\xef\xbb\xbfName=Name\n")
    assert _entries(result) == [FieldEntry(target="Name", source="Name")]


def test_latin_1_when_not_utf_8() -> None:
    result = _import("Café=Name\n".encode("latin-1"))
    assert _entries(result) == [FieldEntry(target="Name", source="Café")]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("NoSeparator", "line_invalid"),
        ("=Name", "line_invalid"),
        ("Name=", "line_invalid"),
        ("Name=  ", "line_invalid"),
        ("Bad\\qEscape=Name", "line_invalid"),
        ("Bad\\u12=Name", "line_invalid"),
        ("Continued=Na\\", "line_invalid"),
        ("Account Name=Name", "line_invalid"),
        ('"closed"Industry', "line_invalid"),
        ('"bad\\q"=Industry', "line_invalid"),
        ('"unclosed=Industry', "line_invalid"),
        ("Name=Not A Name", "name_invalid"),
        ("Name=Name, ", "name_invalid"),
        ("Name=1Bad", "name_invalid"),
        ("Phone=Phone, Fax", "columns_to_many_fields"),
        ('"---"=Industry', "constant_invalid"),
        ('""=Industry', "constant_invalid"),
        ("__dlpp_row=Name", "entry_invalid"),
        ("C" * 256 + "=Name", "entry_invalid"),
    ],
)
def test_problem_lines_are_left_out(text: str, code: str) -> None:
    result = _import(f"Name=Name\n{text}\n")
    assert _codes(result) == [(code, 2)]
    assert _entries(result) == [FieldEntry(target="Name", source="Name")]


def test_a_constant_over_the_limit_is_an_entry_problem() -> None:
    result = _import('"' + "x" * 32_769 + '"=Industry\nName=Name\n')
    assert _codes(result) == [("entry_invalid", 1)]


def test_constants_are_not_for_delete() -> None:
    options = ImportOptions(mapping_id="a", object="Account", operation=Operation.DELETE)
    result = _import('Id=Id\n"x"=Name\n', options)
    assert _codes(result) == [("constant_not_allowed", 2)]
    assert _entries(result) == [FieldEntry(target="Id", source="Id")]


def test_export_direction_has_no_constants() -> None:
    options = INSERT.model_copy(update={"direction": Direction.EXPORT})
    result = _import('Name=name\n"Aerospace"=Industry\n', options)
    assert _codes(result) == [("name_invalid", 2)]


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("Name=", "line_invalid"),
        ("Name=a b", "line_invalid"),
        ("Account Name=col", "line_invalid"),
        ("1Bad=col", "name_invalid"),
        ("Not.Valid=col", "relationship_unresolved"),
    ],
)
def test_export_direction_problems(line: str, code: str) -> None:
    options = INSERT.model_copy(update={"direction": Direction.EXPORT})
    result = _import(f"Name=name\n{line}\n", options)
    assert _codes(result) == [(code, 2)]


def test_export_direction_takes_one_column_per_field() -> None:
    options = INSERT.model_copy(update={"direction": Direction.EXPORT})
    result = _import("Name=name\nPhone=phone, fax\n", options)
    assert _codes(result) == [("columns_to_many_fields", 2)]


CONTACT_INSERT = ImportOptions(mapping_id="c", object="Contact", operation=Operation.INSERT)


def test_relationship_targets_become_lookups() -> None:
    text = "AcctKey=Account:Legacy_Key__c\nOwnerName=User:Owner.Username\nLast=LastName\n"
    result = _import(text, CONTACT_INSERT, describe=CONTACT)
    assert result.problems == ()
    assert _entries(result) == [
        FieldEntry(
            target="AccountId",
            source="AcctKey",
            lookup=Lookup(object="Account", field="Legacy_Key__c"),
        ),
        FieldEntry(
            target="OwnerId", source="OwnerName", lookup=Lookup(object="User", field="Username")
        ),
        FieldEntry(target="LastName", source="Last"),
    ]


def test_relationship_names_match_without_case() -> None:
    result = _import("K=account:Legacy_Key__c\n", CONTACT_INSERT, describe=CONTACT)
    assert _entries(result)[0].target == "AccountId"


def test_a_constant_can_fill_a_relationship_target() -> None:
    result = _import('"K-1"=Account:Legacy_Key__c\n', CONTACT_INSERT, describe=CONTACT)
    assert _entries(result) == [
        FieldEntry(
            target="AccountId",
            constant="K-1",
            lookup=Lookup(object="Account", field="Legacy_Key__c"),
        )
    ]


@pytest.mark.parametrize(
    "line", ["Account:Legacy_Key__c=acct_key", "Account\\:Legacy_Key__c=acct_key"]
)
def test_export_direction_reads_relationship_targets_on_the_left(line: str) -> None:
    options = CONTACT_INSERT.model_copy(update={"direction": Direction.EXPORT})
    result = _import(line + "\n", options, describe=CONTACT)
    assert _entries(result) == [
        FieldEntry(
            target="AccountId",
            source="acct_key",
            lookup=Lookup(object="Account", field="Legacy_Key__c"),
        )
    ]


@pytest.mark.parametrize(
    ("target", "describe"),
    [
        ("Account:Legacy_Key__c", None),  # no describe to resolve it
        ("Nope:Legacy_Key__c", CONTACT),  # no such relationship
        ("Owner:Username", CONTACT),  # polymorphic without its object
        ("Account:Owner.Username", CONTACT),  # Owner cannot point to Account
        ("User:Account.Username", CONTACT),  # Account cannot point to User
        ("Account.Legacy_Key__c", CONTACT),  # not Data Loader's syntax
        ("a:b:c", CONTACT),
    ],
)
def test_unresolved_relationships_are_reported(
    target: str, describe: ObjectDescribe | None
) -> None:
    result = _import(f"Last=LastName\nK={target}\n", CONTACT_INSERT, describe=describe)
    assert _codes(result) == [("relationship_unresolved", 2)]


def test_a_bad_name_in_a_relationship_is_a_name_problem() -> None:
    result = _import("K=Account:Bad Name\nLast=LastName\n", CONTACT_INSERT, describe=CONTACT)
    assert _codes(result) == [("name_invalid", 1)]


def test_unknown_fields_are_kept_for_the_mapping_check() -> None:
    result = _import("X=Not_On_Contact__c\n", CONTACT_INSERT, describe=CONTACT)
    assert _entries(result) == [FieldEntry(target="Not_On_Contact__c", source="X")]


def test_problems_come_in_line_order() -> None:
    result = _import("Bad\nName=Name\n=x\nA=B, C\n")
    assert _codes(result) == [
        ("line_invalid", 1),
        ("line_invalid", 3),
        ("columns_to_many_fields", 4),
    ]


def test_nothing_importable_gives_no_mapping() -> None:
    result = _import("# only comments\nBad line\n")
    assert result.mapping is None
    assert _codes(result) == [("line_invalid", 2)]


def test_an_empty_file_gives_no_mapping_and_no_problem() -> None:
    result = _import(b"")
    assert result.mapping is None
    assert result.problems == ()


def test_size_cap() -> None:
    with pytest.raises(MappingTooLargeError):
        _import(b"#" * (MAX_MAPPING_BYTES + 1))


def test_entry_cap() -> None:
    lines = "".join(f"C{i}=F{i}__c\n" for i in range(MAX_ENTRIES + 1))
    with pytest.raises(MappingImportTooLargeError):
        _import(lines)


def test_the_same_file_gives_the_same_result() -> None:
    assert _import(DL_INSERT) == _import(DL_INSERT)


def test_problem_type() -> None:
    result = _import("Bad\n")
    assert result.problems == (ImportProblem(code="line_invalid", line=1),)
