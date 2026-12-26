"""The org's own sensitivity labels (INT-137, PRV-02). A fake SOQL reader and made-up
labels only; nothing reaches Salesforce."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator, Sequence
from pathlib import Path

import duckdb
import polars as pl
import pytest
from pydantic import ValidationError

from dataloaderpp.application.privacy import (
    SensitivityNotCachedError,
    SensitivityService,
    sensitivity_entry,
)
from dataloaderpp.connectors.salesforce.sensitivity import (
    SoqlSensitivitySource,
    sensitivity_query,
)
from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.privacy import (
    BUILT_IN,
    DetectionReport,
    FieldDetection,
    FieldSensitivity,
    ObjectSensitivity,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.schema import SchemaKey, SchemaNameInvalidError
from dataloaderpp.core.soql import SoqlPage, SoqlResponseInvalidError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.privacy_scan import scan_table

COLUMNS = ("QualifiedApiName", "SecurityClassification", "ComplianceGroup")


def _key() -> SchemaKey:
    return SchemaKey(environment_id="env_" + "c" * 32, org_id="00D" + "C" * 15, api_version="62.0")


class FakeReader:
    def __init__(
        self, *pages: Sequence[tuple[str | None, ...]], columns: tuple[str, ...] = COLUMNS
    ):
        self.pages_given = [
            SoqlPage(columns=columns, rows=tuple(p), total_size=sum(len(x) for x in pages))
            for p in pages
        ]
        self.calls: list[tuple[str, QueryOperation]] = []

    def count(self, soql: str, operation: QueryOperation) -> int:
        raise AssertionError("not used")

    def pages(self, soql: str, operation: QueryOperation) -> Iterator[SoqlPage]:
        self.calls.append((soql, operation))
        yield from self.pages_given


class MemoryCache:
    def __init__(self) -> None:
        self.entries: dict[tuple[SchemaKey, str], str] = {}

    def load(self, key: SchemaKey, entry: str) -> str | None:
        return self.entries.get((key, entry))

    def save(self, key: SchemaKey, entry: str, payload: str) -> None:
        self.entries[(key, entry)] = payload

    def clear(self, key: SchemaKey) -> int:
        return 0


class CountingSource:
    def __init__(self, labels: ObjectSensitivity) -> None:
        self.labels = labels
        self.calls = 0

    def sensitivity(self, object_name: str) -> ObjectSensitivity:
        self.calls += 1
        return self.labels


ACCOUNT = ObjectSensitivity(
    object_name="Account",
    fields=(
        FieldSensitivity(field="Name", level="Internal"),
        FieldSensitivity(field="Ref_Code__c", level="Restricted"),
        FieldSensitivity(field="Phone", compliance=("PII", "GDPR")),
        FieldSensitivity(field="Site"),
    ),
)


# --- contracts ---------------------------------------------------------------------------


def test_only_the_higher_levels_or_a_tag_mark_a_field() -> None:
    assert [f.field for f in ACCOUNT.marked()] == ["Ref_Code__c", "Phone"]
    assert not FieldSensitivity(field="A", level="Public").marked
    assert FieldSensitivity(field="A", level="MissionCritical").marked
    assert FieldSensitivity(field="A", level="Confidential").marked


def test_a_field_is_found_whatever_its_case() -> None:
    found = ACCOUNT.for_field(" ref_code__C ")
    assert found is not None
    assert found.level == "Restricted"
    assert ACCOUNT.for_field("Missing") is None


@pytest.mark.parametrize("bad", ["", "a" * 41, "PII;HIPAA", "<script>"])
def test_a_label_must_be_short_plain_text(bad: str) -> None:
    with pytest.raises(ValidationError):
        FieldSensitivity(field="Phone", level=bad)


def test_an_old_report_without_org_labels_still_reads() -> None:
    old = '{"rows": 1, "fields": [{"field_id": "Phone", "scanned_count": 1, "candidates": []}]}'
    report = DetectionReport.model_validate_json(old)
    assert report.fields[0].org is None
    assert report.flagged() == ()


def test_an_org_label_alone_flags_a_column() -> None:
    field = FieldDetection(field_id="Code", scanned_count=1, org=ACCOUNT.fields[1])
    assert field.flagged
    assert not FieldDetection(field_id="Name", scanned_count=1, org=ACCOUNT.fields[0]).flagged


# --- the query and the connector --------------------------------------------------------


def test_the_query_reads_field_definitions_of_one_object() -> None:
    assert sensitivity_query("Account") == (
        "SELECT QualifiedApiName, SecurityClassification, ComplianceGroup FROM "
        "FieldDefinition WHERE EntityDefinition.QualifiedApiName = 'Account'"
    )


@pytest.mark.parametrize("bad", ["Account' OR Id != '", "", "1Account", "Acc ount", "a" * 81])
def test_a_name_that_is_not_an_api_name_is_refused_before_any_query(bad: str) -> None:
    reader = FakeReader()
    with pytest.raises(SchemaNameInvalidError):
        SoqlSensitivitySource(reader).sensitivity(bad)
    assert reader.calls == []


def test_the_source_reads_levels_and_tags_over_pages() -> None:
    reader = FakeReader(
        [("Name", "Internal", None), ("Phone", None, "PII;GDPR;PII")],
        [("Ref_Code__c", "Restricted", ""), ("Odd__c", "<b>", "PII;bad-tag;HIPAA")],
    )
    labels = SoqlSensitivitySource(reader).sensitivity("Account")
    assert reader.calls == [(sensitivity_query("Account"), QueryOperation.QUERY)]
    assert [(f.field, f.level, f.compliance) for f in labels.fields] == [
        ("Name", "Internal", ()),
        ("Phone", None, ("PII", "GDPR")),
        ("Ref_Code__c", "Restricted", ()),
        ("Odd__c", None, ("PII", "HIPAA")),
    ]


def test_a_repeated_or_odd_field_name_is_left_out() -> None:
    reader = FakeReader(
        [("Phone", "Internal", None), ("phone", "Restricted", None), ("x y", None, None)]
    )
    labels = SoqlSensitivitySource(reader).sensitivity("Contact")
    assert [(f.field, f.level) for f in labels.fields] == [("Phone", "Internal")]


def test_an_answer_without_field_names_is_refused() -> None:
    reader = FakeReader([("Internal",)], columns=("SecurityClassification",))
    with pytest.raises(SoqlResponseInvalidError):
        SoqlSensitivitySource(reader).sensitivity("Account")


# --- the service --------------------------------------------------------------------------


def test_a_miss_reads_the_org_once_then_the_cache_answers() -> None:
    source, cache = CountingSource(ACCOUNT), MemoryCache()
    service = SensitivityService(source, cache, _key())
    assert service.sensitivity("Account") == ACCOUNT
    assert service.sensitivity("ACCOUNT") == ACCOUNT
    assert source.calls == 1
    assert (_key(), "sensitivity/account") in cache.entries
    service.sensitivity("Account", refresh=True)
    assert source.calls == 2


def test_offline_a_miss_is_refused_and_a_hit_is_served() -> None:
    cache = MemoryCache()
    with pytest.raises(SensitivityNotCachedError):
        SensitivityService(None, cache, _key()).sensitivity("Account")
    cache.save(_key(), sensitivity_entry("Account"), ACCOUNT.model_dump_json())
    assert SensitivityService(None, cache, _key()).sensitivity("Account") == ACCOUNT


def test_a_damaged_or_mismatched_entry_is_read_again() -> None:
    source, cache = CountingSource(ACCOUNT), MemoryCache()
    cache.save(_key(), "sensitivity/account", "{not json")
    service = SensitivityService(source, cache, _key())
    service.sensitivity("Account")
    other = ObjectSensitivity(object_name="Contact")
    cache.save(_key(), "sensitivity/account", other.model_dump_json())
    service.sensitivity("Account")
    assert source.calls == 2


def test_the_entry_name_refuses_a_bad_object_name() -> None:
    with pytest.raises(SchemaNameInvalidError):
        sensitivity_entry("../x")


def test_log_lines_hold_counts_not_names(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.privacy.sensitivity")
    configure_logging(stream, Redactor(), logger=logger)
    SensitivityService(CountingSource(ACCOUNT), MemoryCache(), _key(), logger=logger).sensitivity(
        "Account"
    )
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    fields = [e["fields"] for e in events if e.get("event") == "privacy.sensitivity"]
    assert fields == [{"cached": False, "fields": 4, "marked": 2}]
    for word in ("Account", "Ref_Code__c", "Restricted", "PII"):
        assert word not in stream.getvalue()


# --- fed into detection --------------------------------------------------------------------


def test_a_scan_carries_the_org_label_of_each_named_column(tmp_path: Path) -> None:
    path = tmp_path / "table.parquet"
    pl.DataFrame(
        {
            LINEAGE_COLUMN: [1, 2],
            "ref_code__c": ["K-1", "K-2"],
            "Name": ["Acme Ltd", "Globex"],
            "Unknown": ["x", "y"],
        }
    ).write_parquet(path)
    con = duckdb.connect()
    try:
        report = scan_table(con, path, BUILT_IN, sensitivity=ACCOUNT)
        plain = scan_table(con, path, BUILT_IN)
    finally:
        con.close()
    by_id = {f.field_id: f for f in report.fields}
    assert by_id["ref_code__c"].org == ACCOUNT.fields[1]
    assert by_id["ref_code__c"].candidates == ()
    assert by_id["Name"].org == ACCOUNT.fields[0]
    assert by_id["Unknown"].org is None
    assert "ref_code__c" in {f.field_id for f in report.flagged()}
    assert "ref_code__c" not in {f.field_id for f in plain.flagged()}
