"""Collections JSON and Bulk 2.0 CSV serializers (INT-034, LDS-01 to 05, 08, 10).

The golden files in tests/fixtures/serialization were written by hand from the
documented formats before the serializers existed; the tests compare bytes exactly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.load_settings import (
    LoadSettings,
    PayloadColumnExcludedError,
    RowTooLargeForJobError,
    SerializationMappingError,
    SerializationTableError,
    SerializationValueError,
    TimeZoneUnknownError,
)
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.serialization import bulk_parts, collections_batches
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
GOLDEN = FIXTURES / "serialization"

EXTRA_FIELDS: list[dict[str, Any]] = [
    {"name": "Close_Date__c", "label": "Close Date", "type": "date"},
    {"name": "Seen_At__c", "label": "Seen At", "type": "datetime"},
    {"name": "Seats__c", "label": "Seats", "type": "int", "precision": 9},
    {"name": "Code__c", "label": "Code", "type": "string", "length": 10, "externalId": True},
]


def _describe(name: str) -> ObjectDescribe:
    data = json.loads((FIXTURES / "schema" / f"{name}.json").read_bytes())
    if name == "account":
        for extra in EXTRA_FIELDS:
            data["fields"].append(
                extra | {"createable": True, "updateable": True, "nillable": True}
            )
    return parse_object_describe(json.dumps(data).encode())


ACCOUNT = _describe("account")
CASE = _describe("case")


def _table(tmp_path: Path, data: dict[str, list[Any]], marks: list[str] | None = None) -> Path:
    rows = len(next(iter(data.values())))
    frame = pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **data})
    path = tmp_path / "ready.parquet"
    metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(marks)} if marks else None
    frame.write_parquet(path, metadata=metadata)
    return path


def _mapping(operation: str, fields: list[dict[str, Any]], **extra: Any) -> Mapping:
    return Mapping.model_validate(
        {"mapping_id": "m", "object": "Account", "operation": operation, "fields": fields} | extra
    )


def _settings(**values: Any) -> LoadSettings:
    return parse_contract(LoadSettings, values)


def _golden(name: str) -> bytes:
    return (GOLDEN / name).read_bytes()


INSERT_MAPPING = _mapping(
    "insert",
    [
        {"target": "Name", "source": "Name"},
        {"target": "Active__c", "source": "Active"},
        {"target": "AnnualRevenue", "source": "Revenue"},
        {"target": "Close_Date__c", "source": "Close"},
        {"target": "Seen_At__c", "source": "Seen"},
        {"target": "Seats__c", "source": "Seats"},
        {
            "target": "ParentId",
            "source": "ParentKey",
            "lookup": {"object": "Account", "field": "Code__c"},
        },
        {"target": "Type", "constant": "Customer"},
    ],
)
INSERT_DATA: dict[str, list[Any]] = {
    "Name": ["Acme", 'Bé "quoted"', "Zed"],
    "Active": ["Yes", "0", "true"],
    "Revenue": ["+001200", "-5", ""],
    "Close": ["31/12/2026", "2026-01-05", ""],
    "Seen": ["2026-07-01T12:00:00", "2026-01-15T09:30:00Z", None],
    "Seats": ["007", "", "12"],
    "ParentKey": ["P-1", "", "P-2"],
}


def test_golden_collections_insert(tmp_path: Path) -> None:
    settings = _settings(
        date_order="dmy", source_time_zone="Europe/London", collections_batch_size=2
    )
    table = _table(tmp_path, INSERT_DATA)
    batches = collections_batches(table, INSERT_MAPPING, ACCOUNT, settings)
    assert [b.lineage for b in batches] == [(1, 2), (3,)]
    assert batches[0].body == _golden("collections-insert-1.json")
    assert batches[1].body == _golden("collections-insert-2.json")
    assert all(b.ids == () for b in batches)


UPDATE_MAPPING = _mapping(
    "update",
    [
        {"target": "Id", "source": "Id"},
        {"target": "Name", "source": "Name"},
        {"target": "Seats__c", "source": "Seats", "clear": True},
        {"target": "Close_Date__c", "source": "Close", "clear": True},
        {"target": "Code__c", "source": "Code"},
    ],
)
UPDATE_DATA: dict[str, list[Any]] = {
    "Id": ["001000000000001AAA", "001000000000002AAA"],
    "Name": ["", "New"],
    "Seats": ["", "3"],
    "Close": ["2026-02-01", " "],
    "Code": ["", "X1"],
}


def test_golden_collections_update_with_clears(tmp_path: Path) -> None:
    table = _table(tmp_path, UPDATE_DATA)
    settings = _settings(insert_nulls=True, all_or_none=True)
    (batch,) = collections_batches(table, UPDATE_MAPPING, ACCOUNT, settings)
    assert batch.body == _golden("collections-update-clear.json")


def test_clear_needs_insert_nulls(tmp_path: Path) -> None:
    table = _table(tmp_path, UPDATE_DATA)
    (batch,) = collections_batches(table, UPDATE_MAPPING, ACCOUNT, LoadSettings())
    assert batch.body is not None
    records = json.loads(batch.body)["records"]
    assert "Seats__c" not in records[0]
    assert "Close_Date__c" not in records[1]
    assert b"null" not in batch.body


def test_insert_never_clears(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert",
        [
            {"target": "Name", "source": "Name"},
            {"target": "Seats__c", "source": "Seats", "clear": True},
        ],
    )
    table = _table(tmp_path, {"Name": ["A"], "Seats": [""]})
    settings = _settings(insert_nulls=True)
    (batch,) = collections_batches(table, mapping, ACCOUNT, settings)
    assert batch.body is not None
    assert "Seats__c" not in json.loads(batch.body)["records"][0]
    (part,) = bulk_parts(table, mapping, ACCOUNT, settings)
    assert part.data == b"Name,Seats__c\nA,\n"


UPSERT_MAPPING = _mapping(
    "upsert",
    [
        {"target": "Code__c", "source": "Code"},
        {"target": "Name", "source": "Name"},
        {
            "target": "ParentId",
            "source": "Parent",
            "lookup": {"object": "Account", "field": "Code__c"},
        },
        {"target": "Seen_At__c", "source": "Seen", "clear": True},
        {"target": "Active__c", "source": "Active"},
    ],
    external_id_field="Code__c",
)


def test_golden_bulk_upsert_with_reference_and_clear(tmp_path: Path) -> None:
    table = _table(
        tmp_path,
        {
            "Code": ["A-1", "A-2"],
            "Name": ["Acme, Inc.", "Line\nbreak"],
            "Parent": ["P-1", ""],
            "Seen": ["2026-07-01T12:00:00+02:00", ""],
            "Active": ["1", "no"],
        },
    )
    (part,) = bulk_parts(table, UPSERT_MAPPING, ACCOUNT, _settings(insert_nulls=True))
    assert part.data == _golden("bulk-upsert.csv")
    assert part.lineage == (1, 2)


def test_golden_bulk_pipe_and_crlf(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert",
        [
            {"target": "Name", "source": "Name"},
            {"target": "Rating_Score__c", "source": "Score"},
            {"target": "Close_Date__c", "source": "Close"},
        ],
    )
    table = _table(
        tmp_path,
        {"Name": ["Pipe|Name", "Plain"], "Score": ["0.25", ""], "Close": ["12/31/2026", ""]},
    )
    settings = _settings(column_delimiter="PIPE", line_ending="CRLF", date_order="mdy")
    (part,) = bulk_parts(table, mapping, ACCOUNT, settings)
    assert part.data == _golden("bulk-insert-pipe-crlf.csv")


def test_golden_bulk_delete_and_collections_delete(tmp_path: Path) -> None:
    mapping = _mapping(
        "delete", [{"target": "Id", "source": "Id"}, {"target": "Name", "source": "Name"}]
    )
    table = _table(
        tmp_path, {"Id": [" 001000000000001AAA", "001000000000002AAA"], "Name": ["x", "y"]}
    )
    (part,) = bulk_parts(table, mapping, ACCOUNT, LoadSettings())
    assert part.data == _golden("bulk-delete.csv")
    (batch,) = collections_batches(table, mapping, ACCOUNT, LoadSettings())
    assert batch.body is None
    assert batch.ids == ("001000000000001AAA", "001000000000002AAA")
    assert batch.lineage == (1, 2)


def test_output_is_deterministic(tmp_path: Path) -> None:
    settings = _settings(date_order="dmy", source_time_zone="Europe/London")
    table = _table(tmp_path, INSERT_DATA)
    first = collections_batches(table, INSERT_MAPPING, ACCOUNT, settings)
    assert collections_batches(table, INSERT_MAPPING, ACCOUNT, settings) == first
    assert bulk_parts(table, INSERT_MAPPING, ACCOUNT, settings) == bulk_parts(
        table, INSERT_MAPPING, ACCOUNT, settings
    )


NAME_ONLY = _mapping("insert", [{"target": "Name", "source": "Name"}])


def test_collections_split_at_the_batch_size(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": [f"n{i}" for i in range(450)]})
    batches = collections_batches(table, NAME_ONLY, ACCOUNT, LoadSettings())
    assert [len(b.lineage) for b in batches] == [200, 200, 50]
    assert batches[2].lineage[0] == 401


def test_bulk_split_by_records(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["a", "b", "c", "d", "e"]})
    parts = bulk_parts(table, NAME_ONLY, ACCOUNT, _settings(bulk_records_per_job=2))
    assert [p.lineage for p in parts] == [(1, 2), (3, 4), (5,)]
    assert all(p.data.startswith(b"Name\n") for p in parts)


def test_bulk_split_by_bytes(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["aaaa"] * 12})
    parts = bulk_parts(table, NAME_ONLY, ACCOUNT, _settings(bulk_bytes_per_job=64))
    assert [len(p.lineage) for p in parts] == [11, 1]
    assert all(len(p.data) <= 64 for p in parts)


def test_a_row_bigger_than_a_job_is_refused(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["x" * 100]})
    with pytest.raises(RowTooLargeForJobError):
        bulk_parts(table, NAME_ONLY, ACCOUNT, _settings(bulk_bytes_per_job=64))


def test_too_long_is_refused_never_cut(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert", [{"target": "Name", "source": "Name"}, {"target": "Code__c", "source": "Code"}]
    )
    table = _table(tmp_path, {"Name": ["A", "B"], "Code": ["SECRET-VAL1", "ok"]})
    for build in (collections_batches, bulk_parts):
        with pytest.raises(SerializationValueError) as error:
            build(table, mapping, ACCOUNT, LoadSettings())
        assert [(p.field, p.check, p.rows) for p in error.value.problems] == [
            ("Code__c", "too_long", 1)
        ]
        assert "SECRET" not in error.value.message


@pytest.mark.parametrize(
    ("target", "value", "check"),
    [
        ("Seats__c", "seven", "not_a_number"),
        ("Active__c", "maybe", "bad_boolean"),
        ("Close_Date__c", "31/12/2026", "bad_date"),
        ("Seen_At__c", "2026-07-01T12:00:00", "datetime_without_zone"),
        ("Seen_At__c", "not a time", "bad_datetime"),
    ],
)
def test_values_that_do_not_convert_are_refused(
    tmp_path: Path, target: str, value: str, check: str
) -> None:
    mapping = _mapping(
        "insert", [{"target": "Name", "source": "Name"}, {"target": target, "source": "V"}]
    )
    table = _table(tmp_path, {"Name": ["A"], "V": [value]})
    with pytest.raises(SerializationValueError) as error:
        bulk_parts(table, mapping, ACCOUNT, LoadSettings())
    assert [(p.field, p.check, p.rows) for p in error.value.problems] == [(target, check, 1)]
    assert value not in error.value.message


def test_daylight_saving_times_are_refused(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert", [{"target": "Name", "source": "Name"}, {"target": "Seen_At__c", "source": "Seen"}]
    )
    table = _table(
        tmp_path, {"Name": ["A", "B"], "Seen": ["2026-03-08T02:30:00", "2026-11-01T01:30:00"]}
    )
    settings = _settings(source_time_zone="America/New_York")
    with pytest.raises(SerializationValueError) as error:
        collections_batches(table, mapping, ACCOUNT, settings)
    found = {(p.check, p.rows) for p in error.value.problems}
    assert found == {("datetime_nonexistent", 1), ("datetime_ambiguous", 1)}


def test_unknown_time_zone_is_refused(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["A"]})
    with pytest.raises(TimeZoneUnknownError):
        bulk_parts(table, NAME_ONLY, ACCOUNT, _settings(source_time_zone="Mars/Base"))


def test_columns_kept_out_of_the_payload_are_refused(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["A"]}, marks=["Name"])
    with pytest.raises(PayloadColumnExcludedError):
        collections_batches(table, NAME_ONLY, ACCOUNT, LoadSettings())


def test_polymorphic_parent_key_works_on_both_adapters(tmp_path: Path) -> None:
    mapping = Mapping.model_validate(
        {
            "mapping_id": "m",
            "object": "Case",
            "operation": "insert",
            "fields": [
                {"target": "Subject", "source": "Subject"},
                {
                    "target": "OwnerId",
                    "source": "Owner",
                    "lookup": {"object": "User", "field": "Username"},
                },
            ],
        }
    )
    table = _table(tmp_path, {"Subject": ["Hi"], "Owner": ["u@example.invalid"]})
    (batch,) = collections_batches(table, mapping, CASE, LoadSettings())
    assert batch.body is not None
    record = json.loads(batch.body)["records"][0]
    assert record["Owner"] == {"attributes": {"type": "User"}, "Username": "u@example.invalid"}
    (part,) = bulk_parts(table, mapping, CASE, LoadSettings())
    assert part.data.decode().splitlines()[0] == "Subject,User:Owner.Username"  # INT-116


def test_a_parent_id_lookup_is_sent_as_the_id(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert",
        [
            {"target": "Name", "source": "Name"},
            {"target": "ParentId", "source": "P", "lookup": {"object": "Account", "field": "Id"}},
        ],
    )
    table = _table(tmp_path, {"Name": ["A"], "P": ["001000000000009AAA"]})
    (part,) = bulk_parts(table, mapping, ACCOUNT, LoadSettings())
    assert part.data == b"Name,ParentId\nA,001000000000009AAA\n"


def test_mapping_problems_are_refused(tmp_path: Path) -> None:
    table = _table(tmp_path, {"Name": ["A"]})
    unknown = _mapping("insert", [{"target": "Nope__c", "source": "Name"}])
    missing = _mapping("insert", [{"target": "Name", "source": "Gone"}])
    no_id = _mapping("delete", [{"target": "Name", "source": "Name"}])
    for mapping in (unknown, missing, no_id):
        with pytest.raises(SerializationMappingError):
            bulk_parts(table, mapping, ACCOUNT, LoadSettings())


def test_a_table_without_lineage_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.parquet"
    pl.DataFrame({"Name": ["A"]}).write_parquet(path)
    with pytest.raises(SerializationTableError):
        collections_batches(path, NAME_ONLY, ACCOUNT, LoadSettings())


def test_typed_columns_are_read_as_text(tmp_path: Path) -> None:
    mapping = _mapping(
        "insert",
        [
            {"target": "Name", "source": "Name"},
            {"target": "Seats__c", "source": "Seats"},
            {"target": "Active__c", "source": "Active"},
        ],
    )
    table = _table(tmp_path, {"Name": ["A"], "Seats": [3], "Active": [True]})
    (part,) = bulk_parts(table, mapping, ACCOUNT, LoadSettings())
    assert part.data == b"Name,Seats__c,Active__c\nA,3,true\n"


def test_a_text_value_that_bulk_reads_as_null_is_refused(tmp_path: Path) -> None:
    """A real ``#N/A`` in the data would clear the field on Bulk 2.0 (LDS-03)."""
    table = _table(tmp_path, {"Name": ["#N/A"]})
    with pytest.raises(SerializationValueError) as error:
        bulk_parts(table, NAME_ONLY, ACCOUNT, LoadSettings())
    assert [(p.field, p.check) for p in error.value.problems] == [("Name", "looks_like_null")]
    (batch,) = collections_batches(table, NAME_ONLY, ACCOUNT, LoadSettings())
    assert batch.body is not None
    assert json.loads(batch.body)["records"][0]["Name"] == "#N/A"


def test_a_blank_key_is_refused(tmp_path: Path) -> None:
    mapping = _mapping(
        "update", [{"target": "Id", "source": "Id"}, {"target": "Name", "source": "Name"}]
    )
    table = _table(tmp_path, {"Id": ["", "001000000000002AAA"], "Name": ["a", "b"]})
    with pytest.raises(SerializationValueError) as error:
        collections_batches(table, mapping, ACCOUNT, LoadSettings())
    assert [(p.field, p.check, p.rows) for p in error.value.problems] == [("Id", "key_blank", 1)]


def test_a_parent_key_lookup_cannot_be_marked_to_clear(tmp_path: Path) -> None:
    mapping = _mapping(
        "update",
        [
            {"target": "Id", "source": "Id"},
            {
                "target": "ParentId",
                "source": "P",
                "clear": True,
                "lookup": {"object": "Account", "field": "Code__c"},
            },
        ],
    )
    table = _table(tmp_path, {"Id": ["001000000000002AAA"], "P": [""]})
    with pytest.raises(SerializationMappingError):
        collections_batches(table, mapping, ACCOUNT, _settings(insert_nulls=True))
