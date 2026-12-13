"""INT-026: the mapping file contract, its hash and the source and target fingerprints."""

import json
from pathlib import Path

import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.mapping import (
    MAX_MAPPING_BYTES,
    Mapping,
    MappingTooLargeError,
    Operation,
    Readiness,
    mapping_json_schema,
    mapping_sha256,
    parse_mapping,
    source_fingerprint,
    target_fingerprint,
    worst,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _file(name: str) -> bytes:
    return (FIXTURES / "mapping" / name).read_bytes()


def _data(name: str) -> dict[str, object]:
    data = json.loads(_file(name))
    assert isinstance(data, dict)
    return data


def _problems(data: object) -> set[str]:
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    with pytest.raises(ContractError) as caught:
        parse_mapping(raw)
    return {problem.type for problem in caught.value.problems}


def test_parse_insert_mapping() -> None:
    mapping = parse_mapping(_file("account-insert.json"))
    assert mapping.object == "Account"
    assert mapping.operation is Operation.INSERT
    assert [entry.target for entry in mapping.fields] == [
        "Name",
        "Type",
        "Legacy_Key__c",
        "AnnualRevenue",
    ]
    assert mapping.fields[1].constant == "Prospect"
    assert mapping.fields[1].source is None
    assert mapping.excluded_sources == ["Internal Notes"]


def test_parse_upsert_mapping() -> None:
    mapping = parse_mapping(_file("account-upsert.json"))
    assert mapping.external_id_field == "Legacy_Key__c"
    assert mapping.fields[2].clear


def test_parse_accepts_text() -> None:
    assert parse_mapping(_file("account-insert.json").decode()).mapping_id == "account-insert"


def test_bad_file_lists_problems_by_kind() -> None:
    kinds = _problems(_file("bad-mapping.json"))
    assert {"string_pattern_mismatch", "enum", "extra_forbidden", "value_error"} <= kinds


@pytest.mark.parametrize(
    "change",
    [
        {"operation": "upsert"},
        {"external_id_field": "Legacy_Key__c"},
        {"fields": []},
        {"fields": [{"target": "Name"}]},
        {"fields": [{"target": "Name", "source": "A", "constant": "B"}]},
        {"fields": [{"target": "Name", "constant": 5}]},
        {"fields": [{"target": "Bad Name", "source": "A"}]},
        {"excluded_sources": ["A", "A"]},
        {"schema_version": 2},
        {"fingerprints": {"source": "not-a-hash"}},
    ],
)
def test_contract_refusals(change: dict[str, object]) -> None:
    data = _data("account-insert.json") | change
    with pytest.raises(ContractError):
        parse_mapping(json.dumps(data).encode())


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"not json",
        b"[]",
        b'{"mapping_id": "a", "mapping_id": "b"}',
        b'{"schema_version": NaN}',
        b"\xff\xfe",
    ],
)
def test_not_a_mapping_file(raw: bytes) -> None:
    assert _problems(raw) == {"json_invalid"}


def test_repeated_keys_are_refused() -> None:
    raw = _file("account-insert.json").replace(
        b'"object": "Account",', b'"object": "Account", "object": "Case",'
    )
    assert _problems(raw) == {"json_invalid"}


def test_oversized_file_is_refused() -> None:
    with pytest.raises(MappingTooLargeError):
        parse_mapping(b" " * (MAX_MAPPING_BYTES + 1))


def test_hash_ignores_key_order_and_spacing() -> None:
    first = parse_mapping(_file("account-insert.json"))
    data = _data("account-insert.json")
    reordered = json.dumps(dict(reversed(list(data.items()))), indent=None).encode()
    assert mapping_sha256(parse_mapping(reordered)) == mapping_sha256(first)
    changed = parse_mapping(json.dumps(data | {"mapping_id": "other"}).encode())
    assert mapping_sha256(changed) != mapping_sha256(first)
    assert len(mapping_sha256(first)) == 64


def test_source_fingerprint_ignores_order() -> None:
    assert source_fingerprint(["A", "B"]) == source_fingerprint(["B", "A"])
    assert source_fingerprint(["A", "B"]) != source_fingerprint(["A", "B", "C"])
    assert source_fingerprint(["A"]) != source_fingerprint(["a"])


def test_target_fingerprint_changes_with_field_flags() -> None:
    body = (FIXTURES / "schema" / "account.json").read_bytes()
    describe = parse_object_describe(body)
    same = parse_object_describe(body)
    assert target_fingerprint(describe) == target_fingerprint(same)
    data = json.loads(body)
    data["fields"][1]["updateable"] = False
    changed = parse_object_describe(json.dumps(data).encode())
    assert target_fingerprint(changed) != target_fingerprint(describe)
    data = json.loads(body)
    data["fields"][1]["length"] = 80
    assert target_fingerprint(
        parse_object_describe(json.dumps(data).encode())
    ) != target_fingerprint(describe)


def test_target_fingerprint_ignores_labels() -> None:
    body = (FIXTURES / "schema" / "account.json").read_bytes()
    data = json.loads(body)
    data["fields"][1]["label"] = "Account Name"
    assert target_fingerprint(
        parse_object_describe(json.dumps(data).encode())
    ) == target_fingerprint(parse_object_describe(body))


def test_worst_readiness() -> None:
    assert worst([]) is Readiness.PASS_LOCAL
    assert worst([Readiness.WARNING, Readiness.PASS_LOCAL]) is Readiness.WARNING
    assert worst([Readiness.WARNING, Readiness.UNKNOWN]) is Readiness.UNKNOWN
    assert worst([Readiness.UNKNOWN, Readiness.BLOCKED, Readiness.WARNING]) is Readiness.BLOCKED


def test_json_schema_is_draft_2020_and_closed() -> None:
    schema = mapping_json_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) >= {"mapping_id", "object", "operation", "fields"}


def test_mapping_is_frozen() -> None:
    mapping = parse_mapping(_file("account-insert.json"))
    with pytest.raises(ValueError, match="frozen"):
        mapping.object = "Case"  # type: ignore[misc]
    assert isinstance(mapping, Mapping)


def test_lookup_entry_parses() -> None:
    data = _data("account-insert.json")
    data["fields"].append(
        {
            "target": "ParentId",
            "source": "Parent Key",
            "lookup": {"object": "Account", "field": "Legacy_Key__c"},
        }
    )
    mapping = parse_mapping(json.dumps(data).encode())
    lookup = mapping.fields[-1].lookup
    assert lookup is not None
    assert (lookup.object, lookup.field) == ("Account", "Legacy_Key__c")
    assert mapping.fields[0].lookup is None


@pytest.mark.parametrize(
    "lookup",
    [
        {"object": "Account"},
        {"field": "Legacy_Key__c"},
        {"object": "Account", "field": "X", "extra": 1},
        {"object": "Bad Name", "field": "X"},
        "Account.Legacy_Key__c",
    ],
)
def test_lookup_entry_refusals(lookup: object) -> None:
    data = _data("account-insert.json")
    data["fields"].append({"target": "ParentId", "source": "Parent Key", "lookup": lookup})
    with pytest.raises(ContractError):
        parse_mapping(json.dumps(data).encode())
