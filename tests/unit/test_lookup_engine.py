"""INT-028: lookup references on a synthetic Contact table with a fake finder (VAL-04, VAL-05)."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.lookups import (
    MAX_BATCH_CHARS,
    MAX_BATCH_VALUES,
    LookupAccessDeniedError,
    LookupQueryError,
    LookupReport,
    LookupTableError,
)
from dataloaderpp.core.mapping import Mapping, Readiness
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.lookups import check_lookups

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"

ACC1 = "001Dn0000000Ac1AAA"
ACC2 = "001Dn0000000Ac2AAA"
ACC_GONE = "001Dn0000000GonAAA"
CASE1 = "500Dn0000000Cs1AAA"
USER1 = "005Dn0000000Us1AAA"
CONTACT1 = "003Dn0000000Ct1AAA"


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


def _object(name: str, prefix: str, fields: list[dict[str, Any]]) -> ObjectDescribe:
    data = {
        "name": name,
        "label": name,
        "keyPrefix": prefix,
        "custom": False,
        "createable": True,
        "updateable": True,
        "queryable": True,
        "fields": [_field("Id", "id"), *fields],
        "recordTypeInfos": [],
        "childRelationships": [],
    }
    return parse_object_describe(json.dumps(data).encode())


CONTACT = _object(
    "Contact",
    "003",
    [
        _field("LastName", "string", nillable=False),
        _field("Email", "email"),
        _field("AccountId", "reference", referenceTo=["Account"], relationshipName="Account"),
        _field("OwnerId", "reference", referenceTo=["User"], relationshipName="Owner"),
        _field("Related__c", "reference", referenceTo=["Account", "Case"]),
        _field("RecordTypeId", "reference", referenceTo=["RecordType"]),
    ],
)


def _account(**changes: dict[str, Any]) -> ObjectDescribe:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    data["fields"] += [
        _field("Code__c", "string", externalId=True, idLookup=True, caseSensitive=True),
        _field("Num_Key__c", "double", externalId=True, idLookup=True),
    ]
    for field in data["fields"]:
        field.update(changes.get(field["name"], {}))
    return parse_object_describe(json.dumps(data).encode())


ACCOUNT = _account()
CASE = parse_object_describe((SCHEMA / "case.json").read_bytes())
USER = _object("User", "005", [_field("Username", "string", idLookup=True, unique=True)])
PARENTS = {"Account": ACCOUNT, "Case": CASE, "User": USER}


class FakeFinder:
    """Answers like SOQL: keys match ignoring case, IDs on their first 15 characters."""

    def __init__(
        self,
        records: dict[tuple[str, str], list[tuple[str, str]]] | None = None,
        denied: frozenset[str] = frozenset(),
    ) -> None:
        self.records = records or {}
        self.denied = denied
        self.calls: list[tuple[str, str, list[str]]] = []

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        self.calls.append((object_name, key_field, list(values)))
        if object_name in self.denied:
            raise LookupAccessDeniedError("refused")
        found: list[tuple[str, str]] = []
        for key, record_id in self.records.get((object_name, key_field), []):
            for value in values:
                same = key[:15] == value[:15] if key_field == "Id" else key.lower() == value.lower()
                if same:
                    found.append((key, record_id))
                    break
        return found


def _ids(*ids: str) -> list[tuple[str, str]]:
    return [(record_id, record_id) for record_id in ids]


RECORDS: dict[tuple[str, str], list[tuple[str, str]]] = {
    ("Account", "Id"): _ids(ACC1, ACC2),
    ("Case", "Id"): _ids(CASE1),
    ("User", "Id"): _ids(USER1),
    ("Account", "Legacy_Key__c"): [("K-1", ACC1), ("K-2", ACC2), ("dup", ACC1), ("DUP", ACC2)],
    ("Account", "Code__c"): [("AB", ACC1), ("ab", ACC2)],
}


def _mapping(fields: list[dict[str, Any]], operation: str = "insert") -> Mapping:
    return Mapping.model_validate(
        {"mapping_id": "m", "object": "Contact", "operation": operation, "fields": fields}
    )


def _src(*names: str, **lookups: tuple[str, str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for name in names:
        entry: dict[str, Any] = {"target": name, "source": name}
        if name in lookups:
            entry["lookup"] = {"object": lookups[name][0], "field": lookups[name][1]}
        entries.append(entry)
    return entries


class Run:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.diagnostics = tmp_path / "diagnostics.parquet"
        self.resolved = tmp_path / "resolved.parquet"
        self.finder = FakeFinder(RECORDS)

    def __call__(
        self,
        data: dict[str, Any],
        mapping: Mapping,
        parents: dict[str, ObjectDescribe] | None = None,
        finder: FakeFinder | None = None,
    ) -> LookupReport:
        rows = len(next(iter(data.values())))
        table = self.tmp / "table.parquet"
        pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **data}).write_parquet(table)
        if finder is not None:
            self.finder = finder
        return check_lookups(
            table,
            mapping,
            CONTACT,
            PARENTS if parents is None else parents,
            self.finder,
            diagnostics=self.diagnostics,
            resolved=self.resolved,
        )

    def found(self) -> set[tuple[int, str, str]]:
        frame = pl.read_parquet(self.diagnostics)
        return {(row[LINEAGE_COLUMN], row["field"], row["code"]) for row in frame.to_dicts()}

    def resolved_ids(self, field: str) -> list[str | None]:
        return pl.read_parquet(self.resolved)[field].to_list()


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def _codes(report: LookupReport) -> dict[tuple[str, str], int]:
    return {(c.code, c.field): c.rows for c in report.counts}


# --- record IDs ---------------------------------------------------------------------------


def test_ids_resolve_and_pass(run: Run) -> None:
    data = {"LastName": ["A", "B", "C"], "AccountId": [ACC1, ACC2[:15], f"  {ACC1} "]}
    report = run(data, _mapping(_src(*data)))
    assert run.found() == set()
    assert run.resolved_ids("AccountId") == [ACC1, ACC2, ACC1]
    assert report.readiness is Readiness.PASS_LOCAL
    assert (report.rows, report.rows_ready, report.rows_blocked) == (3, 3, 0)
    assert (report.fields, report.queries) == (1, 1)
    assert run.finder.calls == [("Account", "Id", [ACC1, ACC2[:15]])]


def test_bad_ids_are_not_queried(run: Run) -> None:
    data = {"LastName": ["A", "B", "C"], "AccountId": ["nope", "001short", "001Dn0000000Ac1AA!"]}
    report = run(data, _mapping(_src(*data)))
    assert run.found() == {(n, "AccountId", "lookup_bad_id") for n in (1, 2, 3)}
    assert run.finder.calls == []
    assert report.queries == 0
    assert run.resolved_ids("AccountId") == [None, None, None]


def test_id_of_another_object(run: Run) -> None:
    data = {"LastName": ["A", "B"], "AccountId": [CONTACT1, ACC1]}
    run(data, _mapping(_src(*data)))
    assert run.found() == {(1, "AccountId", "lookup_wrong_object")}


def test_id_not_found(run: Run) -> None:
    data = {"LastName": ["A", "B"], "AccountId": [ACC_GONE, ACC1]}
    report = run(data, _mapping(_src(*data)))
    assert run.found() == {(1, "AccountId", "lookup_not_found")}
    assert run.resolved_ids("AccountId") == [None, ACC1]
    assert report.readiness is Readiness.BLOCKED
    assert (report.rows_ready, report.rows_blocked) == (1, 1)


def test_id_case_matters(run: Run) -> None:
    data = {"LastName": ["A"], "AccountId": [ACC1.lower()[:3] + ACC1[3:].swapcase()]}
    run(data, _mapping(_src(*data)))
    assert run.found() == {(1, "AccountId", "lookup_not_found")}


def test_polymorphic_ids_pick_their_object_by_prefix(run: Run) -> None:
    data = {"LastName": ["A", "B", "C"], "Related__c": [ACC1, CASE1, CONTACT1]}
    run(data, _mapping(_src(*data)))
    assert run.found() == {(3, "Related__c", "lookup_wrong_object")}
    assert run.resolved_ids("Related__c") == [ACC1, CASE1, None]
    assert sorted(call[0] for call in run.finder.calls) == ["Account", "Case"]


# --- keys ---------------------------------------------------------------------------------


def test_keys_resolve_ignoring_case_once_per_distinct_value(run: Run) -> None:
    data = {"LastName": ["A", "B", "C", "D"], "AccountId": ["K-1", "k-1", " K-2 ", "K-1"]}
    report = run(data, _mapping(_src(*data, AccountId=("Account", "Legacy_Key__c"))))
    assert run.found() == set()
    assert run.resolved_ids("AccountId") == [ACC1, ACC1, ACC2, ACC1]
    assert run.finder.calls == [("Account", "Legacy_Key__c", ["K-1", "K-2"])]
    assert report.queries == 1


def test_key_not_found(run: Run) -> None:
    data = {"LastName": ["A", "B"], "AccountId": ["K-9", "K-1"]}
    run(data, _mapping(_src(*data, AccountId=("Account", "Legacy_Key__c"))))
    assert run.found() == {(1, "AccountId", "lookup_not_found")}


def test_ambiguous_key_blocks_every_row_using_it(run: Run) -> None:
    data = {"LastName": ["A", "B", "C"], "AccountId": ["dup", "Dup", "K-2"]}
    report = run(data, _mapping(_src(*data, AccountId=("Account", "Legacy_Key__c"))))
    assert run.found() == {
        (1, "AccountId", "lookup_ambiguous"),
        (2, "AccountId", "lookup_ambiguous"),
    }
    assert run.resolved_ids("AccountId") == [None, None, ACC2]
    assert _codes(report) == {("lookup_ambiguous", "AccountId"): 2}


def test_case_sensitive_key_tells_values_apart(run: Run) -> None:
    data = {"LastName": ["A", "B", "C"], "AccountId": ["AB", "ab", "Ab"]}
    run(data, _mapping(_src(*data, AccountId=("Account", "Code__c"))))
    assert run.found() == {(3, "AccountId", "lookup_not_found")}
    assert run.resolved_ids("AccountId") == [ACC1, ACC2, None]
    assert run.finder.calls == [("Account", "Code__c", ["AB", "Ab", "ab"])]


def test_polymorphic_field_with_a_key(run: Run) -> None:
    data = {"LastName": ["A"], "Related__c": ["K-2"]}
    run(data, _mapping(_src(*data, Related__c=("Account", "Legacy_Key__c"))))
    assert run.found() == set()
    assert run.resolved_ids("Related__c") == [ACC2]


# --- set-up problems ----------------------------------------------------------------------


def test_lookup_on_a_field_that_is_not_a_reference(run: Run) -> None:
    data = {"LastName": ["A", "B"], "Email": ["x", ""]}
    run(data, _mapping(_src(*data, Email=("Account", "Legacy_Key__c"))))
    assert run.found() == {(1, "Email", "lookup_not_a_reference")}
    assert run.finder.calls == []


def test_lookup_object_not_a_parent(run: Run) -> None:
    data = {"LastName": ["A"], "AccountId": ["K-1"]}
    run(data, _mapping(_src(*data, AccountId=("Case", "CaseNumber"))))
    assert run.found() == {(1, "AccountId", "lookup_object_not_allowed")}


@pytest.mark.parametrize("key", ["Account_Number__c", "Missing__c", "Num_Key__c"])
def test_lookup_key_must_be_a_text_external_id(run: Run, key: str) -> None:
    data = {"LastName": ["A"], "AccountId": ["K-1"]}
    run(data, _mapping(_src(*data, AccountId=("Account", key))))
    assert run.found() == {(1, "AccountId", "lookup_key_invalid")}
    assert run.finder.calls == []


def test_lookup_key_may_be_the_parent_id(run: Run) -> None:
    data = {"LastName": ["A"], "AccountId": [ACC2]}
    run(data, _mapping(_src(*data, AccountId=("Account", "Id"))))
    assert run.found() == set()
    assert run.resolved_ids("AccountId") == [ACC2]


# --- unchecked ----------------------------------------------------------------------------


def test_missing_parent_describe_leaves_rows_unchecked(run: Run) -> None:
    data = {"LastName": ["A", "B"], "OwnerId": [USER1, ""], "AccountId": [ACC1, ACC_GONE]}
    report = run(data, _mapping(_src(*data)), parents={"Account": ACCOUNT})
    assert run.found() == {(1, "OwnerId", "lookup_unchecked"), (2, "AccountId", "lookup_not_found")}
    assert report.readiness is Readiness.BLOCKED
    assert (report.rows_ready, report.rows_blocked, report.rows_unchecked) == (0, 1, 1)


def test_refused_query_leaves_that_field_unchecked_and_runs_the_rest(run: Run) -> None:
    data = {"LastName": ["A", "B"], "AccountId": [ACC1, ACC2], "OwnerId": [USER1, USER1]}
    finder = FakeFinder(RECORDS, denied=frozenset({"Account"}))
    report = run(data, _mapping(_src(*data)), finder=finder)
    assert run.found() == {
        (1, "AccountId", "lookup_unchecked"),
        (2, "AccountId", "lookup_unchecked"),
    }
    assert run.resolved_ids("OwnerId") == [USER1, USER1]
    assert report.readiness is Readiness.UNKNOWN
    assert (report.rows_ready, report.rows_unchecked) == (0, 2)


def test_other_query_failures_stop_the_check(run: Run) -> None:
    class Broken(FakeFinder):
        def find(
            self, object_name: str, key_field: str, values: Sequence[str]
        ) -> list[tuple[str, str]]:
            raise LookupQueryError("down")

    with pytest.raises(LookupQueryError):
        run(
            {"LastName": ["A"], "AccountId": [ACC1]},
            _mapping(_src("LastName", "AccountId")),
            finder=Broken(),
        )


# --- what is and is not checked -----------------------------------------------------------


def test_blanks_are_never_checked(run: Run) -> None:
    data = {"Id": [CONTACT1] * 3, "LastName": ["A", "B", "C"], "AccountId": [None, "", "   "]}
    entries = _src(*data)
    entries[2]["clear"] = True
    report = run(data, _mapping(entries, operation="update"))
    assert run.found() == set()
    assert run.finder.calls == []
    assert report.rows_ready == 3
    assert run.resolved_ids("AccountId") == [None, None, None]


def test_constants_are_checked_for_every_row(run: Run) -> None:
    data = {"LastName": ["A", "B", "C"]}
    report = run(
        data,
        _mapping(
            [
                *_src("LastName"),
                {
                    "target": "AccountId",
                    "constant": "K-2",
                    "lookup": {"object": "Account", "field": "Legacy_Key__c"},
                },
            ]
        ),
    )
    assert run.resolved_ids("AccountId") == [ACC2, ACC2, ACC2]
    assert len(run.finder.calls) == 1
    assert report.rows_ready == 3
    run(data, _mapping([*_src("LastName"), {"target": "AccountId", "constant": ACC_GONE}]))
    assert run.found() == {(n, "AccountId", "lookup_not_found") for n in (1, 2, 3)}


def test_record_type_and_other_fields_are_left_alone(run: Run) -> None:
    data = {"LastName": ["A"], "RecordTypeId": ["nope"], "Email": ["x@example.invalid"]}
    report = run(data, _mapping(_src(*data)))
    assert run.found() == set()
    assert report.fields == 0
    assert pl.read_parquet(run.resolved).columns == [LINEAGE_COLUMN]


def test_unknown_targets_and_missing_columns_are_left_to_the_mapping_check(run: Run) -> None:
    data = {"LastName": ["A"]}
    entries = [
        *_src("LastName"),
        {"target": "AccountId", "source": "Missing"},
        {"target": "Nope__c", "source": "LastName"},
    ]
    report = run(data, _mapping(entries))
    assert report.fields == 0
    assert run.found() == set()


def test_delete_checks_no_lookups(run: Run) -> None:
    data = {"Id": [CONTACT1], "AccountId": ["nope"]}
    report = run(data, _mapping(_src(*data), operation="delete"))
    assert report.fields == 0
    assert run.found() == set()


# --- batches ------------------------------------------------------------------------------


def test_queries_are_bounded_batches_in_sorted_order(run: Run) -> None:
    ids = [f"001Dn{n:010d}AAA" for n in range(450)]
    data = {"LastName": ["A"] * 450, "AccountId": list(reversed(ids))}
    finder = FakeFinder({("Account", "Id"): _ids(*ids)})
    report = run(data, _mapping(_src(*data)), finder=finder)
    sizes = [len(call[2]) for call in finder.calls]
    assert sizes == [MAX_BATCH_VALUES, MAX_BATCH_VALUES, 50]
    assert [v for call in finder.calls for v in call[2]] == sorted(ids)
    assert report.queries == 3
    assert run.found() == set()


def test_long_keys_respect_the_character_limit(run: Run) -> None:
    keys = [f"{n:03d}" + "k" * 37 for n in range(300)]
    data = {"LastName": ["A"] * 300, "AccountId": keys}
    finder = FakeFinder({("Account", "Legacy_Key__c"): [(k, ACC1) for k in keys]})
    run(data, _mapping(_src(*data, AccountId=("Account", "Legacy_Key__c"))), finder=finder)
    for call in finder.calls:
        assert len(call[2]) <= MAX_BATCH_VALUES
        assert sum(len(v) for v in call[2]) <= MAX_BATCH_CHARS


# --- files and report ---------------------------------------------------------------------


def test_report_counts_sorted_worst_first(run: Run) -> None:
    data = {
        "LastName": ["A", "B", "C", "D"],
        "AccountId": ["nope", ACC_GONE, ACC1, ACC1],
        "OwnerId": [USER1, USER1, USER1, ""],
    }
    report = run(data, _mapping(_src(*data)), parents={"Account": ACCOUNT})
    assert [(c.code, c.field, c.readiness, c.rows) for c in report.counts] == [
        ("lookup_bad_id", "AccountId", Readiness.BLOCKED, 1),
        ("lookup_not_found", "AccountId", Readiness.BLOCKED, 1),
        ("lookup_unchecked", "OwnerId", Readiness.UNKNOWN, 3),
    ]
    assert (report.rows_ready, report.rows_blocked, report.rows_unchecked) == (1, 2, 1)


def test_diagnostics_are_sorted_typed_and_repeatable(run: Run) -> None:
    data = {
        "LastName": ["A", "B"],
        "Related__c": ["nope", CONTACT1],
        "AccountId": ["nope", ACC_GONE],
    }
    run(data, _mapping(_src(*data)))
    first = pl.read_parquet(run.diagnostics)
    assert first.columns == [LINEAGE_COLUMN, "field", "code"]
    assert first.rows() == sorted(first.rows())
    run(data, _mapping(_src(*data)))
    assert pl.read_parquet(run.diagnostics).equals(first)


def test_empty_diagnostics_file_is_written(run: Run) -> None:
    run({"LastName": ["A"], "AccountId": [ACC1]}, _mapping(_src("LastName", "AccountId")))
    frame = pl.read_parquet(run.diagnostics)
    assert frame.height == 0
    assert frame.columns == [LINEAGE_COLUMN, "field", "code"]


def test_resolved_table_has_lineage_and_one_column_per_lookup(run: Run) -> None:
    data = {"LastName": ["A", "B"], "AccountId": [ACC1, ""], "OwnerId": [USER1, USER1]}
    run(data, _mapping(_src(*data)))
    frame = pl.read_parquet(run.resolved)
    assert frame.columns == [LINEAGE_COLUMN, "AccountId", "OwnerId"]
    assert frame[LINEAGE_COLUMN].to_list() == [1, 2]
    assert frame["AccountId"].to_list() == [ACC1, None]


def test_a_file_without_lineage_is_refused(run: Run, tmp_path: Path) -> None:
    table = tmp_path / "plain.parquet"
    pl.DataFrame({"AccountId": [ACC1]}).write_parquet(table)
    with pytest.raises(LookupTableError):
        check_lookups(
            table,
            _mapping(_src("AccountId")),
            CONTACT,
            PARENTS,
            FakeFinder(),
            diagnostics=tmp_path / "d.parquet",
            resolved=tmp_path / "r.parquet",
        )


def test_keyed_lookup_without_the_parent_describe_is_unchecked(run: Run) -> None:
    data = {"LastName": ["A"], "AccountId": ["K-1"]}
    run(data, _mapping(_src(*data, AccountId=("Account", "Legacy_Key__c"))), parents={})
    assert run.found() == {(1, "AccountId", "lookup_unchecked")}
    assert run.finder.calls == []


def test_refused_keyed_query_leaves_rows_unchecked(run: Run) -> None:
    data = {"LastName": ["A", "B"], "AccountId": ["K-1", ""]}
    finder = FakeFinder(RECORDS, denied=frozenset({"Account"}))
    report = run(data, _mapping(_src(*data, AccountId=("Account", "Legacy_Key__c"))), finder=finder)
    assert run.found() == {(1, "AccountId", "lookup_unchecked")}
    assert (report.rows_ready, report.rows_unchecked) == (1, 1)


def test_translated_fields_can_be_skipped(tmp_path: Path) -> None:
    """INT-030: a field the translation tables handle is not also checked as a target ID."""
    table = tmp_path / "table.parquet"
    pl.DataFrame(
        {
            LINEAGE_COLUMN: [1],
            "LastName": ["A"],
            "OwnerId": ["005Dn0000000SrcAAA"],
            "AccountId": [ACC1],
        }
    ).write_parquet(table)
    finder = FakeFinder(RECORDS)
    report = check_lookups(
        table,
        _mapping(_src("LastName", "OwnerId", "AccountId")),
        CONTACT,
        PARENTS,
        finder,
        diagnostics=tmp_path / "d.parquet",
        resolved=tmp_path / "r.parquet",
        skip_fields=frozenset({"ownerid"}),
    )
    assert report.readiness is Readiness.PASS_LOCAL
    assert report.fields == 1
    assert [call[0] for call in finder.calls] == ["Account"]
    assert pl.read_parquet(tmp_path / "r.parquet").columns == [LINEAGE_COLUMN, "AccountId"]
