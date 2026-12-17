"""INT-099: state and country picklists in Validate and Auto-suggest.

Venkat's Dev Edition has state and country picklists on: BillingState takes only full
state names, the two-letter codes belong in BillingStateCode, and a state code needs a
country code beside it. The describe here is synthetic.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.mapping import Operation, Readiness, SourceColumn, Suggestion
from dataloaderpp.core.preflight import ROW_CHECKS
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.mapping import prefer_code_fields, suggest_mapping
from dataloaderpp.ui.validation_view import CHECK_WORDS
from tests.unit.test_preflight_engine import Run, _mapping, _src

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
US = "gA=="  # bit 0: the first country, US
CA = "QA=="  # bit 1: the second country, CA


def _text(name: str, label: str) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "type": "string",
        "length": 80,
        "createable": True,
        "updateable": True,
        "nillable": True,
    }


def _codes(name: str, label: str, values: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "type": "picklist",
        "length": 255,
        "restrictedPicklist": True,
        "createable": True,
        "updateable": True,
        "nillable": True,
        "picklistValues": values,
    } | extra


COUNTRIES = [
    {"value": "US", "label": "United States", "active": True},
    {"value": "CA", "label": "Canada", "active": True},
]
STATES = [
    {"value": "VA", "label": "Virginia", "active": True, "validFor": US},
    {"value": "WI", "label": "Wisconsin", "active": True, "validFor": US},
    {"value": "ON", "label": "Ontario", "active": True, "validFor": CA},
]


def _account(picklists: bool = True) -> ObjectDescribe:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    data["fields"] += [_text("BillingState", "Billing State/Province")]
    data["fields"] += [_text("BillingCountry", "Billing Country")]
    if picklists:
        data["fields"] += [
            _codes("BillingCountryCode", "Billing Country Code", COUNTRIES),
            _codes(
                "BillingStateCode",
                "Billing State/Province Code",
                STATES,
                dependentPicklist=True,
                controllerName="BillingCountryCode",
            ),
        ]
    return parse_object_describe(json.dumps(data).encode())


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def test_the_new_checks_block_and_have_words() -> None:
    for code in ("address_code_in_name", "address_name_unlisted", "state_code_needs_country"):
        assert ROW_CHECKS[code] is Readiness.BLOCKED
        assert code in CHECK_WORDS
    assert "Code field" in CHECK_WORDS["address_code_in_name"][1]
    assert "country code" in CHECK_WORDS["state_code_needs_country"][1]


def test_codes_sent_to_the_name_field_are_blocked(run: Run) -> None:
    data = {"Name": ["A", "B", "C"], "BillingState": ["VA", "Wisconsin", "wi"]}
    report = run(data, _mapping("insert", _src(*data)), _account())
    assert report.readiness is Readiness.BLOCKED
    assert run.found() == {
        (1, "BillingState", "address_code_in_name"),
        (3, "BillingState", "address_code_in_name"),
    }
    assert run.ready_rows() == [2]


def test_a_name_that_is_neither_listed_nor_a_code_is_blocked(run: Run) -> None:
    data = {"Name": ["A", "B", "C"], "BillingCountry": ["United States", "Atlantis", None]}
    run(data, _mapping("insert", _src(*data)), _account())
    assert run.found() == {(2, "BillingCountry", "address_name_unlisted")}


def test_with_picklists_off_codes_in_the_name_field_pass(run: Run) -> None:
    data = {"Name": ["A", "B"], "BillingState": ["VA", "WI"]}
    report = run(data, _mapping("insert", _src(*data)), _account(picklists=False))
    assert report.readiness is Readiness.PASS_LOCAL
    assert run.found() == set()


def test_a_state_code_needs_a_country_code(run: Run) -> None:
    data = {"Name": ["A", "B"], "BillingStateCode": ["VA", None]}
    run(data, _mapping("insert", _src(*data)), _account())
    assert run.found() == {(1, "BillingStateCode", "state_code_needs_country")}


def test_a_country_name_does_not_stand_in_for_the_code(run: Run) -> None:
    data = {"Name": ["A"], "BillingStateCode": ["VA"], "BillingCountry": ["United States"]}
    run(data, _mapping("insert", _src(*data)), _account())
    assert run.found() == {(1, "BillingStateCode", "state_code_needs_country")}


def test_a_blank_country_code_in_a_row_blocks_that_row(run: Run) -> None:
    data = {"Name": ["A", "B"], "BillingStateCode": ["VA", "WI"], "BillingCountryCode": ["US", ""]}
    run(data, _mapping("insert", _src(*data)), _account())
    assert run.found() == {(2, "BillingStateCode", "state_code_needs_country")}


def test_state_and_country_codes_together_pass(run: Run) -> None:
    data = {
        "Name": ["A", "B", "C"],
        "BillingStateCode": ["VA", "WI", "ON"],
        "BillingCountryCode": ["US", "US", "CA"],
    }
    report = run(data, _mapping("insert", _src(*data)), _account())
    assert report.readiness is Readiness.PASS_LOCAL
    assert run.found() == set()


def test_a_state_code_not_valid_for_the_country_is_blocked(run: Run) -> None:
    data = {"Name": ["A"], "BillingStateCode": ["ON"], "BillingCountryCode": ["US"]}
    run(data, _mapping("insert", _src(*data)), _account())
    assert run.found() == {(1, "BillingStateCode", "dependent_value_invalid")}


# --- Auto-suggest -------------------------------------------------------------------------


def _suggested(samples: dict[str, list[str]], describe: ObjectDescribe) -> dict[str, str]:
    columns = [SourceColumn(name=name) for name in samples]
    found = suggest_mapping(columns, describe, Operation.INSERT)
    return {s.source: s.target for s in prefer_code_fields(found, describe, samples)}


def test_code_like_values_suggest_the_code_field() -> None:
    picked = _suggested({"BillingState": ["VA", "WI", "", "VA"]}, _account())
    assert picked == {"BillingState": "BillingStateCode"}


def test_full_names_keep_the_name_field() -> None:
    picked = _suggested({"BillingState": ["Virginia", "Wisconsin", "VA"]}, _account())
    assert picked == {"BillingState": "BillingState"}


def test_without_picklists_the_name_field_stays() -> None:
    picked = _suggested({"BillingState": ["VA", "WI"]}, _account(picklists=False))
    assert picked == {"BillingState": "BillingState"}


def test_a_code_field_already_suggested_is_not_taken_twice() -> None:
    found = [
        Suggestion(source="State", target="BillingState", reason="similar", score=0.9),
        Suggestion(source="StateCode", target="BillingStateCode", reason="api_name", score=1.0),
    ]
    samples = {"State": ["VA"], "StateCode": ["VA"]}
    kept = prefer_code_fields(found, _account(), samples)
    assert [(s.source, s.target) for s in kept] == [
        ("State", "BillingState"),
        ("StateCode", "BillingStateCode"),
    ]


# --- the mapping service hands Auto-suggest a sample ---------------------------------------


def test_the_service_samples_each_column_as_text(tmp_path: Path) -> None:
    from tests.unit._workbench import Workbench

    bench = Workbench(tmp_path)
    try:
        samples = bench.mappings.samples(bench.ws, bench.table.id, active_client=bench.cid)
        short = bench.mappings.samples(bench.ws, bench.table.id, active_client=bench.cid, rows=2)
        columns = bench.mappings.columns(bench.ws, bench.table.id, active_client=bench.cid)
    finally:
        bench.close()
    assert tuple(samples) == columns
    assert all(isinstance(value, str) for values in samples.values() for value in values)
    assert all(len(values) <= 2 for values in short.values())


def test_the_service_moves_a_code_column_when_given_samples(tmp_path: Path) -> None:
    from dataloaderpp.application.mappings import MappingService

    columns = [SourceColumn(name="BillingState")]
    plain = MappingService.suggest(columns, _account(), Operation.INSERT)
    sampled = MappingService.suggest(
        columns, _account(), Operation.INSERT, {"BillingState": ("VA", "WI")}
    )
    assert [s.target for s in plain] == ["BillingState"]
    assert [s.target for s in sampled] == ["BillingStateCode"]
