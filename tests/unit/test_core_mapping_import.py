"""INT-029: contracts for mapping import (VAL-09, VAL-10)."""

import json

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.mapping import Operation
from dataloaderpp.core.mapping_import import (
    IMPORT_PROBLEM_CODES,
    MAX_HEADER_MAP_BYTES,
    TEMPLATE_HEADERS,
    Direction,
    HeaderMap,
    ImportOptions,
    ImportProblem,
    MappingHeadersMissingError,
    MappingImportTooLargeError,
    default_mapping_id,
    parse_header_map,
)


def test_template_headers_are_the_spec_ones() -> None:
    assert TEMPLATE_HEADERS == (
        "Source Column",
        "Target Object",
        "Target Field",
        "Transform",
        "Constant",
        "Lookup/Translation Key",
        "Notes",
    )


def test_problem_codes() -> None:
    assert (
        frozenset(
            {
                "line_invalid",
                "name_invalid",
                "columns_to_many_fields",
                "relationship_unresolved",
                "constant_invalid",
                "constant_not_allowed",
                "entry_invalid",
                "source_and_constant",
                "no_source",
                "no_target",
                "transform_not_imported",
                "lookup_key_invalid",
            }
        )
        == IMPORT_PROBLEM_CODES
    )


def test_a_problem_holds_a_code_and_a_line_only() -> None:
    problem = ImportProblem(code="line_invalid", line=3)
    assert problem.model_dump() == {"code": "line_invalid", "line": 3}
    with pytest.raises(ContractError):
        parse_contract(ImportProblem, {"code": "made_up", "line": 1})
    with pytest.raises(ContractError):
        parse_contract(ImportProblem, {"code": "line_invalid", "line": 0})


def test_options_follow_the_upsert_key_rule() -> None:
    upsert = ImportOptions(
        mapping_id="account-upsert",
        object="Account",
        operation=Operation.UPSERT,
        external_id_field="Legacy_Key__c",
    )
    assert upsert.direction is Direction.IMPORT
    with pytest.raises(ContractError):
        parse_contract(
            ImportOptions, {"mapping_id": "a", "object": "Account", "operation": "upsert"}
        )
    with pytest.raises(ContractError):
        parse_contract(
            ImportOptions,
            {
                "mapping_id": "a",
                "object": "Account",
                "operation": "insert",
                "external_id_field": "Legacy_Key__c",
            },
        )
    with pytest.raises(ContractError):
        parse_contract(
            ImportOptions, {"mapping_id": "Not A Slug", "object": "Account", "operation": "insert"}
        )


@pytest.mark.parametrize(
    ("object_name", "operation", "expected"),
    [
        ("Account", Operation.INSERT, "account-insert"),
        ("Custom_Obj__c", Operation.UPSERT, "custom-obj--c-upsert"),
        ("A" * 80, Operation.DELETE, "a" * 57 + "-delete"),
    ],
)
def test_default_mapping_id(object_name: str, operation: Operation, expected: str) -> None:
    assert default_mapping_id(object_name, operation) == expected


def test_header_map_parses_and_names_template_headers() -> None:
    headers = parse_header_map(
        json.dumps({"source_column": "CSV Header", "target_field": "SF Field"})
    )
    assert headers == HeaderMap(source_column="CSV Header", target_field="SF Field")
    assert headers.names() == {"source_column": "CSV Header", "target_field": "SF Field"}


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        json.dumps({"made_up": "x"}),
        json.dumps({"source_column": "A", "target_field": "a "}),  # same header twice
        json.dumps({"source_column": ""}),
        '{"source_column": "A", "source_column": "B"}',
    ],
)
def test_header_map_refuses(text: str) -> None:
    with pytest.raises(ContractError):
        parse_header_map(text)


def test_header_map_size_cap() -> None:
    with pytest.raises(ContractError):
        parse_header_map(b"{" + b" " * MAX_HEADER_MAP_BYTES + b"}")


def test_errors_have_codes_and_quote_nothing() -> None:
    assert MappingHeadersMissingError().code == "mapping_headers_missing"
    assert MappingImportTooLargeError().code == "mapping_import_too_large"
    assert "2000" in MappingImportTooLargeError().message
