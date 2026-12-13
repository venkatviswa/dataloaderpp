"""INT-026: mapping suggestions and the mapping check against describe."""

import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.mapping import (
    Fingerprints,
    Mapping,
    Operation,
    Readiness,
    SourceColumn,
    source_fingerprint,
    target_fingerprint,
)
from dataloaderpp.core.profiling import InferredType
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.engines.mapping import check_mapping, suggest_mapping

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"


@pytest.fixture(scope="module")
def account() -> ObjectDescribe:
    return parse_object_describe((SCHEMA / "account.json").read_bytes())


@pytest.fixture(scope="module")
def case() -> ObjectDescribe:
    return parse_object_describe((SCHEMA / "case.json").read_bytes())


def _cols(*names: str, kind: InferredType | None = None) -> list[SourceColumn]:
    return [SourceColumn(name=name, inferred_type=kind) for name in names]


def _pairs(suggestions: list[Any]) -> list[tuple[str, str, str]]:
    return [(s.source, s.target, s.reason) for s in suggestions]


# --- suggestions --------------------------------------------------------------------------


def test_exact_api_name_ignores_case_spaces_and_suffix(account: ObjectDescribe) -> None:
    result = suggest_mapping(
        _cols("name", "Legacy Key", "SUB_TYPE", "annualrevenue"), account, Operation.INSERT
    )
    assert _pairs(result) == [
        ("name", "Name", "api_name"),
        ("Legacy Key", "Legacy_Key__c", "api_name"),
        ("SUB_TYPE", "Sub_Type__c", "api_name"),
        ("annualrevenue", "AnnualRevenue", "api_name"),
    ]
    assert all(s.score == 1.0 for s in result)


def test_label_match() -> None:
    describe = ObjectDescribe(
        name="Synthetic_Widget__c",
        label="Synthetic Widget",
        createable=True,
        updateable=True,
        fields=(
            FieldInfo(
                name="Wdg_Clr__c",
                label="Widget Colour",
                type="string",
                createable=True,
                updateable=True,
            ),
        ),
    )
    result = suggest_mapping(_cols("widget colour"), describe, Operation.INSERT)
    assert _pairs(result) == [("widget colour", "Wdg_Clr__c", "label")]


def test_alias_match(account: ObjectDescribe) -> None:
    result = suggest_mapping(
        _cols("Company", "Score"), account, Operation.INSERT, aliases={"company": "Name"}
    )
    assert _pairs(result) == [("Company", "Name", "alias")]


def test_alias_to_a_field_the_operation_cannot_write_is_ignored(account: ObjectDescribe) -> None:
    result = suggest_mapping(
        _cols("Acct Num"), account, Operation.INSERT, aliases={"Acct Num": "Account_Number__c"}
    )
    assert result == []


def test_similar_name_with_a_fitting_type(account: ObjectDescribe) -> None:
    result = suggest_mapping(
        _cols("Annual Revenue USD", kind=InferredType.DECIMAL), account, Operation.INSERT
    )
    assert _pairs(result) == [("Annual Revenue USD", "AnnualRevenue", "similar")]
    assert 0.8 <= result[0].score < 1.0


def test_similar_name_with_the_wrong_type_is_not_suggested(account: ObjectDescribe) -> None:
    assert (
        suggest_mapping(
            _cols("Annual Revenue USD", kind=InferredType.DATE), account, Operation.INSERT
        )
        == []
    )


@pytest.mark.parametrize(
    ("kind", "field", "fits"),
    [
        (InferredType.BOOLEAN, "Active", True),
        (InferredType.TEXT, "Active", False),
        (InferredType.INTEGER, "Rating Score", True),
        (InferredType.DECIMAL, "Rating Score", True),
        (InferredType.DATE, "Rating Score", False),
        (InferredType.TEXT, "Name", True),
        (InferredType.EMPTY, "Name", True),
        (None, "Active", True),
    ],
)
def test_type_fit_on_exact_names(
    account: ObjectDescribe, kind: InferredType | None, field: str, fits: bool
) -> None:
    result = suggest_mapping(_cols(field, kind=kind), account, Operation.INSERT)
    assert bool(result) is fits


def test_far_names_are_not_suggested(account: ObjectDescribe) -> None:
    assert suggest_mapping(_cols("Shoe Size", "Zzz"), account, Operation.INSERT) == []


def test_no_target_twice_and_best_wins(account: ObjectDescribe) -> None:
    result = suggest_mapping(
        _cols("Company Name", "Name", "name "),
        account,
        Operation.INSERT,
        aliases={"Company Name": "Name"},
    )
    assert _pairs(result) == [("Name", "Name", "api_name")]


def test_read_only_and_unknown_access_fields_are_never_offered(account: ObjectDescribe) -> None:
    result = suggest_mapping(
        _cols("Account Number", "Legacy Flag", "Id"), account, Operation.INSERT
    )
    assert result == []


def test_update_offers_id(account: ObjectDescribe) -> None:
    result = suggest_mapping(_cols("Id", "Name"), account, Operation.UPDATE)
    assert _pairs(result) == [("Id", "Id", "api_name"), ("Name", "Name", "api_name")]


def test_delete_offers_id_only(account: ObjectDescribe) -> None:
    result = suggest_mapping(_cols("Name", "Id"), account, Operation.DELETE)
    assert _pairs(result) == [("Id", "Id", "api_name")]


def test_suggestions_are_deterministic(account: ObjectDescribe) -> None:
    columns = _cols("Parent", "Owner", "Revenue", "Type", "Tier", "Region Code")
    first = suggest_mapping(columns, account, Operation.INSERT)
    assert all(first == suggest_mapping(columns, account, Operation.INSERT) for _ in range(5))


# --- checks -------------------------------------------------------------------------------


def _mapping(operation: str, fields: list[dict[str, Any]], **extra: Any) -> Mapping:
    data: dict[str, Any] = {
        "mapping_id": "m",
        "object": extra.pop("object", "Account"),
        "operation": operation,
        "fields": fields,
    }
    return Mapping.model_validate(data | extra)


def _codes(report: Any) -> set[tuple[str, str | None]]:
    return {(f.code, f.target or f.source) for f in report.findings}


def test_ready_insert(account: ObjectDescribe) -> None:
    mapping = _mapping(
        "insert",
        [{"target": "Name", "source": "Company"}, {"target": "Type", "constant": "Prospect"}],
    )
    report = check_mapping(mapping, account, ["Company"])
    assert report.readiness is Readiness.PASS_LOCAL
    assert report.findings == ()
    assert (report.mapped, report.unmapped, report.excluded) == (1, 0, 0)


def test_object_mismatch(account: ObjectDescribe) -> None:
    report = check_mapping(
        _mapping("insert", [{"target": "Name", "source": "A"}], object="Case"), account, ["A"]
    )
    assert _codes(report) == {("object_mismatch", None)}
    assert report.readiness is Readiness.BLOCKED


@pytest.mark.parametrize(
    ("operation", "fields", "columns", "expected", "extra"),
    [
        (
            "insert",
            [{"target": "Name", "source": "A"}, {"target": "Nope__c", "source": "B"}],
            ["A", "B"],
            ("target_unknown", "Nope__c"),
            {},
        ),
        (
            "insert",
            [{"target": "Name", "source": "A"}, {"target": "name", "source": "B"}],
            ["A", "B"],
            ("target_duplicate", "name"),
            {},
        ),
        ("insert", [{"target": "Name", "source": "Missing"}], [], ("source_missing", "Name"), {}),
        (
            "insert",
            [{"target": "Name", "source": "A"}, {"target": "Account_Number__c", "source": "B"}],
            ["A", "B"],
            ("read_only_field", "Account_Number__c"),
            {},
        ),
        (
            "update",
            [{"target": "Id", "source": "A"}, {"target": "Account_Number__c", "source": "B"}],
            ["A", "B"],
            ("read_only_field", "Account_Number__c"),
            {},
        ),
        ("insert", [{"target": "Type", "source": "A"}], ["A"], ("required_missing", "Name"), {}),
        (
            "upsert",
            [{"target": "Legacy_Key__c", "source": "A"}],
            ["A"],
            ("required_missing", "Name"),
            {"external_id_field": "Legacy_Key__c"},
        ),
        ("update", [{"target": "Name", "source": "A"}], ["A"], ("id_missing", None), {}),
        ("delete", [{"target": "Name", "source": "A"}], ["A"], ("id_missing", None), {}),
        (
            "upsert",
            [{"target": "Name", "source": "A"}, {"target": "Type", "source": "B"}],
            ["A", "B"],
            ("external_id_invalid", "Type"),
            {"external_id_field": "Type"},
        ),
        (
            "upsert",
            [{"target": "Name", "source": "A"}],
            ["A"],
            ("external_id_invalid", "Nope__c"),
            {"external_id_field": "Nope__c"},
        ),
        (
            "upsert",
            [{"target": "Name", "source": "A"}],
            ["A"],
            ("external_id_unmapped", "Legacy_Key__c"),
            {"external_id_field": "Legacy_Key__c"},
        ),
        (
            "delete",
            [{"target": "Id", "source": "A"}, {"target": "Name", "source": "B"}],
            ["A", "B"],
            ("delete_extra_field", "Name"),
            {},
        ),
        (
            "delete",
            [{"target": "Id", "constant": "001000000000000AAA"}],
            [],
            ("constant_not_allowed", "Id"),
            {},
        ),
        (
            "update",
            [{"target": "Id", "constant": "001000000000000AAA"}, {"target": "Name", "source": "A"}],
            ["A"],
            ("constant_not_allowed", "Id"),
            {},
        ),
        (
            "upsert",
            [{"target": "Legacy_Key__c", "constant": "K"}, {"target": "Name", "source": "A"}],
            ["A"],
            ("constant_not_allowed", "Legacy_Key__c"),
            {"external_id_field": "Legacy_Key__c"},
        ),
        (
            "insert",
            [{"target": "Name", "source": "A"}, {"target": "Type", "source": "B", "clear": True}],
            ["A", "B"],
            ("clear_not_allowed", "Type"),
            {},
        ),
        (
            "update",
            [{"target": "Id", "source": "I"}, {"target": "Name", "source": "A", "clear": True}],
            ["I", "A"],
            ("clear_not_allowed", "Name"),
            {},
        ),
    ],
)
def test_blocking_findings(
    account: ObjectDescribe,
    operation: str,
    fields: list[dict[str, Any]],
    columns: list[str],
    expected: tuple[str, str | None],
    extra: dict[str, Any],
) -> None:
    report = check_mapping(_mapping(operation, fields, **extra), account, columns)
    assert expected in _codes(report)
    assert report.readiness is Readiness.BLOCKED
    blocked = [f for f in report.findings if f.code == expected[0]]
    assert all(f.readiness is Readiness.BLOCKED for f in blocked)


def test_upsert_by_id_is_allowed(account: ObjectDescribe) -> None:
    mapping = _mapping(
        "upsert",
        [{"target": "Id", "source": "I"}, {"target": "Name", "source": "A"}],
        external_id_field="Id",
    )
    assert check_mapping(mapping, account, ["I", "A"]).readiness is Readiness.PASS_LOCAL


def test_clear_on_update_of_a_nillable_field_is_fine(account: ObjectDescribe) -> None:
    mapping = _mapping(
        "update",
        [{"target": "Id", "source": "I"}, {"target": "Type", "source": "T", "clear": True}],
    )
    assert check_mapping(mapping, account, ["I", "T"]).readiness is Readiness.PASS_LOCAL


def test_booleans_and_defaulted_fields_are_not_required(account: ObjectDescribe) -> None:
    report = check_mapping(_mapping("insert", [{"target": "Name", "source": "A"}]), account, ["A"])
    assert not [f for f in report.findings if f.code == "required_missing"]


def test_case_owner_is_required_and_polymorphic(case: ObjectDescribe) -> None:
    report = check_mapping(
        _mapping("insert", [{"target": "Subject", "source": "S"}], object="Case"), case, ["S"]
    )
    assert ("required_missing", "OwnerId") in _codes(report)
    mapped = _mapping(
        "insert",
        [{"target": "Subject", "source": "S"}, {"target": "OwnerId", "source": "O"}],
        object="Case",
    )
    report = check_mapping(mapped, case, ["S", "O"])
    assert _codes(report) == {("polymorphic_lookup", "OwnerId")}
    assert report.readiness is Readiness.WARNING


def test_unknown_access_and_type(account: ObjectDescribe) -> None:
    mapping = _mapping(
        "insert",
        [
            {"target": "Name", "source": "A"},
            {"target": "Legacy_Flag__c", "source": "F"},
            {"target": "Region_Code__c", "source": "R"},
        ],
    )
    report = check_mapping(mapping, account, ["A", "F", "R"])
    assert _codes(report) == {
        ("access_unknown", "Legacy_Flag__c"),
        ("type_unknown", "Region_Code__c"),
    }
    assert report.readiness is Readiness.UNKNOWN


def test_unmapped_and_excluded_columns(account: ObjectDescribe) -> None:
    mapping = _mapping("insert", [{"target": "Name", "source": "A"}], excluded_sources=["Notes"])
    report = check_mapping(mapping, account, ["A", "Notes", "Extra"])
    assert _codes(report) == {("unmapped_source", "Extra")}
    assert report.readiness is Readiness.WARNING
    assert (report.mapped, report.unmapped, report.excluded) == (1, 1, 1)


def test_stale_fingerprints(account: ObjectDescribe) -> None:
    good = Fingerprints(source=source_fingerprint(["A"]), target=target_fingerprint(account))
    mapping = _mapping(
        "insert", [{"target": "Name", "source": "A"}], fingerprints=good.model_dump()
    )
    assert check_mapping(mapping, account, ["A"]).readiness is Readiness.PASS_LOCAL
    report = check_mapping(mapping, account, ["A", "B"])
    assert ("stale_source", None) in _codes(report)
    data = json.loads((SCHEMA / "account.json").read_bytes())
    data["fields"][1]["length"] = 80
    changed = parse_object_describe(json.dumps(data).encode())
    assert ("stale_target", None) in _codes(check_mapping(mapping, changed, ["A"]))


def test_blocked_beats_unknown_and_warning(account: ObjectDescribe) -> None:
    mapping = _mapping(
        "insert",
        [{"target": "Legacy_Flag__c", "source": "F"}],
    )
    report = check_mapping(mapping, account, ["F", "Extra"])
    states = {f.readiness for f in report.findings}
    assert states == {Readiness.BLOCKED, Readiness.UNKNOWN, Readiness.WARNING}
    assert report.readiness is Readiness.BLOCKED


def test_findings_are_in_a_stable_order(account: ObjectDescribe) -> None:
    mapping = _mapping(
        "insert", [{"target": "Nope__c", "source": "X"}, {"target": "Type", "source": "B"}]
    )
    first = check_mapping(mapping, account, ["B", "C"])
    assert first == check_mapping(mapping, account, ["B", "C"])
