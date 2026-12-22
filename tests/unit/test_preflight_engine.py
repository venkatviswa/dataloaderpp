"""INT-027: value checks on a synthetic Account table (VAL-03, VAL-05, VAL-07, LDS-10)."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe, parse_picklist_values
from dataloaderpp.core.load_settings import TimeZoneUnknownError
from dataloaderpp.core.mapping import Mapping, Readiness
from dataloaderpp.core.preflight import PreflightOptions, PreflightReport, PreflightTableError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.preflight import run_preflight
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY

SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"
SYN = "012Dn0000000SynAAA"
MASTER = "012000000000000AAA"
OLD = "012Dn0000000OldAAA"

EXTRA_FIELDS: list[dict[str, Any]] = [
    {
        "name": "RecordTypeId",
        "label": "Record Type ID",
        "type": "reference",
        "referenceTo": ["RecordType"],
        "length": 18,
        "createable": True,
        "updateable": True,
        "nillable": True,
    },
    {
        "name": "Close_Date__c",
        "label": "Close Date",
        "type": "date",
        "createable": True,
        "updateable": True,
        "nillable": True,
    },
    {
        "name": "Seen_At__c",
        "label": "Seen At",
        "type": "datetime",
        "createable": True,
        "updateable": True,
        "nillable": True,
    },
    {
        "name": "Seats__c",
        "label": "Seats",
        "type": "int",
        "precision": 9,
        "createable": True,
        "updateable": True,
        "nillable": True,
    },
    {
        "name": "Code__c",
        "label": "Code",
        "type": "string",
        "length": 10,
        "externalId": True,
        "caseSensitive": True,
        "createable": True,
        "updateable": True,
        "nillable": True,
    },
    {
        "name": "Colours__c",
        "label": "Colours",
        "type": "multipicklist",
        "length": 4099,
        "restrictedPicklist": True,
        "createable": True,
        "updateable": True,
        "nillable": True,
        "picklistValues": [
            {"value": "Red", "label": "Red", "active": True},
            {"value": "Blue", "label": "Blue", "active": True},
            {"value": "Old", "label": "Old", "active": False},
        ],
    },
]


def _describe(**changes: dict[str, Any]) -> ObjectDescribe:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    data["fields"] += json.loads(json.dumps(EXTRA_FIELDS))
    for field in data["fields"]:
        field.update(changes.get(field["name"], {}))
    return parse_object_describe(json.dumps(data).encode())


ACCOUNT = _describe()


def _partner() -> PreflightOptions:
    picklists = parse_picklist_values(
        (SCHEMA / "picklists-partner.json").read_bytes(), "Account", SYN
    )
    return PreflightOptions(record_types=(picklists,))


def _table(tmp_path: Path, data: dict[str, Any], marks: list[str] | None = None) -> Path:
    rows = len(next(iter(data.values())))
    frame = pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **data})
    path = tmp_path / "table.parquet"
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(marks)} if marks else None
    frame.write_parquet(path, metadata=metadata)
    return path


def _mapping(operation: str, fields: list[dict[str, Any]], **extra: Any) -> Mapping:
    return Mapping.model_validate(
        {"mapping_id": "m", "object": "Account", "operation": operation, "fields": fields} | extra
    )


def _src(*pairs: str) -> list[dict[str, Any]]:
    """Entries filling each target from a column of the same name."""
    return [{"target": name, "source": name} for name in pairs]


class Run:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.diagnostics = tmp_path / "diagnostics.parquet"
        self.ready = tmp_path / "ready.parquet"

    def __call__(
        self,
        data: dict[str, Any],
        mapping: Mapping,
        describe: ObjectDescribe = ACCOUNT,
        options: PreflightOptions | None = None,
        marks: list[str] | None = None,
    ) -> PreflightReport:
        table = _table(self.tmp, data, marks)
        return run_preflight(
            table, mapping, describe, options, diagnostics=self.diagnostics, ready=self.ready
        )

    def found(self) -> set[tuple[int, str, str]]:
        frame = pl.read_parquet(self.diagnostics)
        return {(row[LINEAGE_COLUMN], row["field"], row["code"]) for row in frame.to_dicts()}

    def ready_rows(self) -> list[int]:
        return pl.read_parquet(self.ready)[LINEAGE_COLUMN].to_list()


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def _codes(report: PreflightReport) -> dict[tuple[str, str], int]:
    return {(c.code, c.field): c.rows for c in report.counts}


# --- a clean table ------------------------------------------------------------------------


def test_clean_insert_passes(run: Run) -> None:
    data = {
        "Name": ["Acme", "Globex"],
        "Type": ["Customer", "Partner"],
        "Active__c": ["true", "false"],
        "AnnualRevenue": ["1000", "-25"],
        "Rating_Score__c": ["123.45", "0.5"],
        "Legacy_Key__c": ["K-1", "K-2"],
        "Close_Date__c": ["2026-02-28", "2024-02-29"],
        "Seen_At__c": ["2026-02-28T10:00:00Z", "2026-02-28T10:00:00.123+05:30"],
        "Seats__c": ["3", "+12"],
        "Colours__c": ["Red;Blue", "Red"],
    }
    report = run(data, _mapping("insert", _src(*data)))
    assert report.readiness is Readiness.PASS_LOCAL
    assert report.counts == ()
    assert (report.rows, report.rows_ready, report.rows_warning, report.rows_blocked) == (
        2,
        2,
        0,
        0,
    )
    assert run.found() == set()
    assert pl.read_parquet(run.diagnostics).columns == [LINEAGE_COLUMN, "field", "code"]
    assert run.ready_rows() == [1, 2]
    assert pl.read_parquet(run.ready).columns == [LINEAGE_COLUMN, *data]


# --- blanks and keys ----------------------------------------------------------------------


def test_required_blank_on_insert_only(run: Run) -> None:
    data = {"Name": ["", "   ", None, "Acme"]}
    report = run(data, _mapping("insert", _src("Name")))
    assert run.found() == {
        (1, "Name", "required_blank"),
        (2, "Name", "required_blank"),
        (3, "Name", "required_blank"),
    }
    assert report.readiness is Readiness.BLOCKED
    assert (report.rows_ready, report.rows_blocked) == (1, 3)
    assert run.ready_rows() == [4]
    update = {"Id": ["001000000000001AAA"], "Name": [""]}
    assert run(update, _mapping("update", _src("Id", "Name"))).counts == ()


def test_blanks_are_never_value_checked(run: Run) -> None:
    data = {"Name": ["A"], "Close_Date__c": [" "], "Active__c": [None], "AnnualRevenue": [""]}
    assert run(data, _mapping("insert", _src(*data))).counts == ()


def test_clear_intent_blank_is_fine(run: Run) -> None:
    data = {"Id": ["001000000000001AAA"], "Type": [""]}
    fields = [{"target": "Id", "source": "Id"}, {"target": "Type", "source": "Type", "clear": True}]
    assert run(data, _mapping("update", fields)).readiness is Readiness.PASS_LOCAL


def test_key_blank(run: Run) -> None:
    run({"Id": ["", "001000000000001AAA"]}, _mapping("delete", _src("Id")))
    assert run.found() == {(1, "Id", "key_blank")}
    data = {"Legacy_Key__c": [None, "K"], "Name": ["A", "B"]}
    run(data, _mapping("upsert", _src(*data), external_id_field="Legacy_Key__c"))
    assert run.found() == {(1, "Legacy_Key__c", "key_blank")}


def test_duplicate_ids_compare_the_first_15_characters(run: Run) -> None:
    ids = ["001000000000001AAA", "001000000000001", "001000000000002AAA"]
    report = run({"Id": ids}, _mapping("delete", _src("Id")))
    assert run.found() == {(1, "Id", "duplicate_key"), (2, "Id", "duplicate_key")}
    assert _codes(report) == {("duplicate_key", "Id"): 2}


def test_duplicate_upsert_keys_ignore_case_unless_case_sensitive(run: Run) -> None:
    data = {"Legacy_Key__c": ["k1", "K1", "k2"], "Name": ["A", "B", "C"]}
    run(data, _mapping("upsert", _src(*data), external_id_field="Legacy_Key__c"))
    assert run.found() == {
        (1, "Legacy_Key__c", "duplicate_key"),
        (2, "Legacy_Key__c", "duplicate_key"),
    }
    data = {"Code__c": ["k1", "K1"], "Name": ["A", "B"]}
    assert run(data, _mapping("upsert", _src(*data), external_id_field="Code__c")).counts == ()


def test_duplicate_blank_keys_are_only_blank(run: Run) -> None:
    run({"Id": ["", ""]}, _mapping("delete", _src("Id")))
    assert run.found() == {(1, "Id", "key_blank"), (2, "Id", "key_blank")}


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("xyz", "bad_id"),
        ("001000000000001A", "bad_id"),
        ("001-00000000001", "bad_id"),
        ("003000000000001AAA", "id_wrong_object"),
        ("001000000000001", None),
        (" 001000000000001AAA ", None),
    ],
)
def test_id_format_and_prefix(run: Run, value: str, code: str | None) -> None:
    run({"Id": [value]}, _mapping("delete", _src("Id")))
    assert run.found() == ({(1, "Id", code)} if code else set())


# --- text, numbers, dates, checkboxes -----------------------------------------------------


def test_too_long_is_never_cut(run: Run) -> None:
    data = {"Name": ["A", "B", "C"], "Legacy_Key__c": ["x" * 40, "x" * 41, "  " + "x" * 39]}
    report = run(data, _mapping("insert", _src(*data)))
    assert run.found() == {(2, "Legacy_Key__c", "too_long"), (3, "Legacy_Key__c", "too_long")}
    ready = pl.read_parquet(run.ready)
    assert ready["Legacy_Key__c"].to_list() == ["x" * 40]
    assert report.readiness is Readiness.BLOCKED


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("AnnualRevenue", "12.5", "too_many_decimals"),
        ("AnnualRevenue", "abc", "not_a_number"),
        ("AnnualRevenue", "1,000", "not_a_number"),
        ("AnnualRevenue", "1e5", "not_a_number"),
        ("AnnualRevenue", ".5", "not_a_number"),
        ("AnnualRevenue", " 42 ", None),
        ("AnnualRevenue", "1" * 18, None),
        ("AnnualRevenue", "1" * 19, "number_too_large"),
        ("Rating_Score__c", "999.99", None),
        ("Rating_Score__c", "0001.5", None),
        ("Rating_Score__c", "1234.5", "number_too_large"),
        ("Rating_Score__c", "1.234", "too_many_decimals"),
        ("Seats__c", "3.0", "not_a_whole_number"),
        ("Seats__c", "-3", None),
        ("Seats__c", "1234567890", "number_too_large"),
    ],
)
def test_numbers(run: Run, field: str, value: str, code: str | None) -> None:
    run({"Name": ["A"], field: [value]}, _mapping("insert", _src("Name", field)))
    assert run.found() == ({(1, field, code)} if code else set())


def test_too_many_decimals_is_a_warning_row(run: Run) -> None:
    report = run(
        {"Name": ["A"], "Rating_Score__c": ["1.234"]},
        _mapping("insert", _src("Name", "Rating_Score__c")),
    )
    assert report.readiness is Readiness.WARNING
    assert (report.rows_ready, report.rows_warning, report.rows_blocked) == (1, 1, 0)
    assert run.ready_rows() == [1]


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("Close_Date__c", "2026-02-30", "bad_date"),
        ("Close_Date__c", "28/02/2026", "bad_date"),
        ("Close_Date__c", "2026-2-8", "bad_date"),
        ("Close_Date__c", " 2026-02-28 ", None),
        ("Seen_At__c", "2026-02-28T10:00:00", "datetime_without_zone"),
        ("Seen_At__c", "2026-02-28T10:00:00.5", "datetime_without_zone"),
        ("Seen_At__c", "2026-02-28 10:00:00Z", "bad_datetime"),
        ("Seen_At__c", "2026-13-01T00:00:00Z", "bad_datetime"),
        ("Seen_At__c", "2026-02-28T25:00:00Z", "bad_datetime"),
        ("Seen_At__c", "yesterday", "bad_datetime"),
        ("Seen_At__c", "2026-02-28T10:00:00-0800", None),
        ("Seen_At__c", "2026-02-28T10:00Z", None),
    ],
)
def test_dates_and_datetimes(run: Run, field: str, value: str, code: str | None) -> None:
    run({"Name": ["A"], field: [value]}, _mapping("insert", _src("Name", field)))
    assert run.found() == ({(1, field, code)} if code else set())


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("TRUE", True),
        ("no", True),
        ("1", True),
        (" yes ", True),
        ("False", True),
        ("0", True),
        ("maybe", False),
        ("2", False),
        ("y", False),
    ],
)
def test_booleans(run: Run, value: str, ok: bool) -> None:
    run({"Name": ["A"], "Active__c": [value]}, _mapping("insert", _src("Name", "Active__c")))
    assert run.found() == (set() if ok else {(1, "Active__c", "bad_boolean")})


# --- picklists and record types -----------------------------------------------------------


def test_unrestricted_picklist_values_warn(run: Run) -> None:
    data = {"Name": ["A", "B", "C"], "Type": ["Customer", "Former", "Vendor"]}
    report = run(data, _mapping("insert", _src(*data)))
    assert run.found() == {
        (2, "Type", "picklist_value_unlisted"),
        (3, "Type", "picklist_value_unlisted"),
    }
    assert report.readiness is Readiness.WARNING


def test_restricted_picklist_values_block(run: Run) -> None:
    restricted = _describe(Type={"restrictedPicklist": True})
    data = {"Name": ["A", "B"], "Type": ["Customer", "customer"]}
    run(data, _mapping("insert", _src(*data)), describe=restricted)
    assert run.found() == {(2, "Type", "picklist_value_invalid")}


def test_multi_select_checks_each_part(run: Run) -> None:
    data = {"Name": ["A", "B", "C"], "Colours__c": ["Red;Blue", "Red;Old", "Blue;Green"]}
    run(data, _mapping("insert", _src(*data)))
    assert run.found() == {
        (2, "Colours__c", "picklist_value_invalid"),
        (3, "Colours__c", "picklist_value_invalid"),
    }


def test_record_type_values_win_for_rows_of_that_record_type(run: Run) -> None:
    data = {
        "Name": ["A", "B", "C", "D"],
        "RecordTypeId": [SYN, SYN[:15], MASTER, ""],
        "Type": ["Customer", "Partner", "Customer", "Customer"],
    }
    run(data, _mapping("insert", _src(*data)), options=_partner())
    assert run.found() == {(1, "Type", "picklist_value_unlisted")}


def test_default_record_type_applies_to_rows_without_one(run: Run) -> None:
    options = _partner().model_copy(update={"default_record_type": SYN})
    data = {"Name": ["A", "B"], "Type": ["Customer", "Prospect"]}
    run(data, _mapping("insert", _src(*data)), options=options)
    assert run.found() == {(1, "Type", "picklist_value_unlisted")}


def test_record_type_ids_must_be_available(run: Run) -> None:
    data = {
        "Name": ["A", "B", "C", "D", "E"],
        "RecordTypeId": [SYN, OLD, "012XXXXXXXXXXXXAAA", "nope", None],
    }
    report = run(data, _mapping("insert", _src(*data)))
    assert run.found() == {
        (2, "RecordTypeId", "record_type_unavailable"),
        (3, "RecordTypeId", "record_type_unavailable"),
        (4, "RecordTypeId", "record_type_unavailable"),
    }
    assert report.rows_blocked == 3


#: Made-up record type IDs of a source org, which a record type translation table turns
#: into the target's IDs.
SRC_PARTNER, SRC_OLD, SRC_UNKNOWN = "012Aa0000000SrPAAA", "012Aa0000000SrOAAA", "012Aa0000000SrUAAA"


def test_translated_record_types_are_checked_by_their_target_id(run: Run) -> None:
    data = {
        "Name": ["A", "B", "C", "D"],
        "RecordTypeId": [SRC_PARTNER, SRC_OLD, SRC_UNKNOWN, ""],
        "Type": ["Customer", "Customer", "Customer", "Customer"],
    }
    table = _table(run.tmp, data)
    report = run_preflight(
        table,
        _mapping("insert", _src(*data)),
        ACCOUNT,
        _partner(),
        diagnostics=run.diagnostics,
        ready=run.ready,
        record_type_ids={SRC_PARTNER[:15]: SYN, SRC_OLD: OLD},
    )
    # Row 1 is a partner account in the target, so its Type follows that record type; row
    # 2's target record type isn't available; row 3 isn't in the table, which translation
    # reports, so it isn't blocked here.
    assert run.found() == {
        (1, "Type", "picklist_value_unlisted"),
        (2, "RecordTypeId", "record_type_unavailable"),
    }
    assert report.rows_blocked == 1


def test_record_type_by_developer_name_is_checked_by_the_record_type_it_names(run: Run) -> None:
    fields = [
        {"target": "Name", "source": "Name"},
        {
            "target": "RecordTypeId",
            "source": "Record Type",
            "lookup": {"object": "RecordType", "field": "DeveloperName"},
        },
        {"target": "Type", "source": "Type"},
    ]
    data = {
        "Name": ["A", "B", "C", "D"],
        "Record Type": ["partner_account", "Old_Type", "No_Such_Type", "Master"],
        "Type": ["Customer", "Customer", "Customer", "Customer"],
    }
    run(data, _mapping("insert", fields), options=_partner())
    assert run.found() == {
        (1, "Type", "picklist_value_unlisted"),
        (2, "RecordTypeId", "record_type_unavailable"),
        (3, "RecordTypeId", "record_type_unavailable"),
    }


def test_dependent_picklists_from_describe(run: Run) -> None:
    data = {
        "Name": ["A", "B", "C", "D"],
        "Type": ["Customer", "Customer", "Partner", ""],
        "Sub_Type__c": ["Direct", "Lead", "Any", "Lead"],
    }
    run(data, _mapping("insert", _src(*data)))
    assert run.found() == {(2, "Sub_Type__c", "dependent_value_unlisted")}


def test_dependent_picklist_with_a_checkbox_controller_and_restriction(run: Run) -> None:
    restricted = _describe(Tier__c={"restrictedPicklist": True})
    data = {
        "Name": ["A", "B", "C"],
        "Active__c": ["yes", "0", "1"],
        "Tier__c": ["Gold", "Gold", "None"],
    }
    run(data, _mapping("insert", _src(*data)), describe=restricted)
    assert run.found() == {
        (2, "Tier__c", "dependent_value_invalid"),
        (3, "Tier__c", "dependent_value_invalid"),
    }


def test_dependent_values_for_a_record_type(run: Run) -> None:
    data = {
        "Name": ["A", "B"],
        "RecordTypeId": [SYN, SYN],
        "Type": ["Partner", "Prospect"],
        "Sub_Type__c": ["Reseller", "Reseller"],
    }
    run(data, _mapping("insert", _src(*data)), options=_partner())
    assert run.found() == {(2, "Sub_Type__c", "dependent_value_unlisted")}


def test_dependent_with_controller_unmapped_is_not_checked(run: Run) -> None:
    data = {"Name": ["A"], "Sub_Type__c": ["Lead"]}
    assert run(data, _mapping("insert", _src(*data))).counts == ()


# --- constants, typed columns, files ------------------------------------------------------


def test_constants_are_checked_for_every_row(run: Run) -> None:
    restricted = _describe(Type={"restrictedPicklist": True})
    fields = [
        {"target": "Name", "source": "Name"},
        {"target": "Type", "constant": "Vendor"},
        {"target": "Legacy_Key__c", "constant": "x" * 41},
    ]
    report = run({"Name": ["A", "B", "C"]}, _mapping("insert", fields), describe=restricted)
    assert _codes(report) == {
        ("picklist_value_invalid", "Type"): 3,
        ("too_long", "Legacy_Key__c"): 3,
    }
    assert report.rows_blocked == 3
    assert run.ready_rows() == []
    assert pl.read_parquet(run.ready).columns == [LINEAGE_COLUMN, "Name"]


def test_typed_columns_are_read_as_the_export_writes_them(run: Run) -> None:
    data = {
        "Name": ["A", "B"],
        "AnnualRevenue": pl.Series([10, 20], dtype=pl.Int64),
        "Rating_Score__c": pl.Series([1.5, 2.25], dtype=pl.Float64),
        "Close_Date__c": pl.Series([dt.date(2026, 2, 28), None], dtype=pl.Date),
        "Seen_At__c": pl.Series(
            [dt.datetime(2026, 2, 28, 10, tzinfo=dt.UTC), None], dtype=pl.Datetime("us", "UTC")
        ),
        "Active__c": pl.Series([True, False], dtype=pl.Boolean),
    }
    assert run(data, _mapping("insert", _src(*data))).counts == ()
    naive = {
        "Name": ["A"],
        "Seen_At__c": pl.Series([dt.datetime(2026, 2, 28, 10)], dtype=pl.Datetime("us")),  # noqa: DTZ001 - a naive value on purpose,
    }
    run(naive, _mapping("insert", _src("Name", "Seen_At__c")))
    assert run.found() == {(1, "Seen_At__c", "datetime_without_zone")}


def test_ready_rows_keep_lineage_columns_and_marks(run: Run) -> None:
    data = {"Name": ["A", "", "C"], "Notes": ["n1", "n2", "n3"]}
    run(data, _mapping("insert", _src("Name"), excluded_sources=["Notes"]), marks=["Notes"])
    ready = pl.read_parquet(run.ready)
    assert ready.columns == [LINEAGE_COLUMN, "Name", "Notes"]
    assert ready[LINEAGE_COLUMN].to_list() == [1, 3]
    metadata = pl.read_parquet_metadata(run.ready)
    assert json.loads(metadata[PAYLOAD_EXCLUDED_KEY]) == ["Notes"]


def test_counts_are_sorted_worst_first(run: Run) -> None:
    data = {"Name": ["", "B"], "Rating_Score__c": ["1.234", "x"], "Type": ["Vendor", "Customer"]}
    report = run(data, _mapping("insert", _src(*data)))
    assert [(c.code, c.field, c.rows) for c in report.counts] == [
        ("not_a_number", "Rating_Score__c", 1),
        ("required_blank", "Name", 1),
        ("picklist_value_unlisted", "Type", 1),
        ("too_many_decimals", "Rating_Score__c", 1),
    ]
    assert (report.rows_ready, report.rows_warning, report.rows_blocked) == (0, 0, 2)


def test_diagnostics_are_sorted_and_repeatable(run: Run) -> None:
    data = {"Name": ["", "B", ""], "Legacy_Key__c": ["x" * 41, "x" * 41, "ok"]}
    mapping = _mapping("insert", _src(*data))
    first = run(data, mapping)
    frame = pl.read_parquet(run.diagnostics)
    assert frame.rows() == [
        (1, "Legacy_Key__c", "too_long"),
        (1, "Name", "required_blank"),
        (2, "Legacy_Key__c", "too_long"),
        (3, "Name", "required_blank"),
    ]
    assert run(data, mapping) == first
    assert pl.read_parquet(run.diagnostics).equals(frame)


def test_mapping_findings_are_part_of_the_report(run: Run) -> None:
    data = {"Name": ["A"], "Extra": ["x"]}
    report = run(
        data, _mapping("insert", [*_src("Name"), {"target": "Legacy_Key__c", "source": "Missing"}])
    )
    assert {f.code for f in report.mapping.findings} == {"source_missing", "unmapped_source"}
    assert report.readiness is Readiness.BLOCKED
    assert report.counts == ()
    assert report.rows_ready == 1


def test_object_mismatch_skips_value_checks(run: Run) -> None:
    mapping = Mapping.model_validate(
        {"mapping_id": "m", "object": "Case", "operation": "insert", "fields": _src("Name")}
    )
    report = run({"Name": [""]}, mapping)
    assert {f.code for f in report.mapping.findings} == {"object_mismatch"}
    assert report.counts == ()
    assert report.readiness is Readiness.BLOCKED


def test_a_file_without_lineage_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "plain.parquet"
    pl.DataFrame({"Name": ["A"]}).write_parquet(path)
    with pytest.raises(PreflightTableError):
        run_preflight(
            path,
            _mapping("insert", _src("Name")),
            ACCOUNT,
            diagnostics=tmp_path / "d.parquet",
            ready=tmp_path / "r.parquet",
        )


def test_source_time_zone_reads_times_without_a_zone(run: Run) -> None:
    """INT-034, LDS-04: a local time that happens never or twice is flagged."""
    data = {
        "Name": ["A", "B", "C", "D"],
        "Seen_At__c": [
            "2026-07-01T12:00:00",
            "2026-03-08T02:30:00",
            "2026-11-01T01:30:00",
            "2026-07-01T12:00:00Z",
        ],
    }
    options = PreflightOptions(source_time_zone="America/New_York")
    report = run(data, _mapping("insert", _src("Name", "Seen_At__c")), options=options)
    assert run.found() == {
        (2, "Seen_At__c", "datetime_nonexistent"),
        (3, "Seen_At__c", "datetime_ambiguous"),
    }
    assert report.rows_blocked == 2
    assert run.ready_rows() == [1, 4]


def test_day_first_dates_pass_only_when_asked(run: Run) -> None:
    """INT-034, LDS-04: the date order applies to date fields."""
    data = {"Name": ["A", "B", "C"], "Close_Date__c": ["31/12/2026", "2026-01-05", "13/13/2026"]}
    mapping = _mapping("insert", _src("Name", "Close_Date__c"))
    run(data, mapping, options=PreflightOptions(date_order="dmy"))
    assert run.found() == {(3, "Close_Date__c", "bad_date")}
    run(data, mapping)
    assert run.found() == {(1, "Close_Date__c", "bad_date"), (3, "Close_Date__c", "bad_date")}


def test_unknown_source_time_zone_is_refused(run: Run) -> None:
    options = PreflightOptions(source_time_zone="Mars/Base")
    with pytest.raises(TimeZoneUnknownError):
        run({"Name": ["A"]}, _mapping("insert", _src("Name")), options=options)
