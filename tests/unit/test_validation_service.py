"""INT-031: one validation run merges value checks, lookups and translation; rows can be set
aside; clean and issue rows are kept as tables with a manifest (VAL-03 to VAL-07, XREF-03)."""

import io
import json
import logging
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.application.validation import ISSUES_COLUMN, TargetChecks
from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.lookups import LookupAccessDeniedError
from dataloaderpp.core.mapping import Mapping, Readiness
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.validation_runs import (
    CLEAN_STEP,
    EXCLUDED_BY_USER,
    ISSUES_STEP,
    LookupMode,
    ValidationNotATableError,
    ValidationNothingToKeepError,
)
from dataloaderpp.core.xref import (
    MatchMethod,
    ReferenceType,
    TranslationTable,
    XrefEntry,
    XrefStatus,
)
from tests.unit._workbench import ACCOUNT, SCHEMA, Workbench, upsert_mapping

PARENT = {
    "target": "ParentId",
    "source": "Parent Key",
    "lookup": {"object": "Account", "field": "Legacy_Key__c"},
}


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    try:
        yield b
    finally:
        b.close()


class Finder:
    """A target org that holds parents P-1 and P-2, and records every question."""

    def __init__(self, deny: bool = False) -> None:
        self.asked: list[tuple[str, str, list[str]]] = []
        self.deny = deny

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        self.asked.append((object_name, key_field, list(values)))
        if self.deny:
            raise LookupAccessDeniedError("no access")
        known = {"P-1": "001000000000001AAA", "P-2": "001000000000002AAA"}
        return [(value, known[value]) for value in values if value in known]


def _with_parent(**extra: Any) -> Any:
    fields = [
        {"target": "Legacy_Key__c", "source": "Legacy Key"},
        {"target": "Name", "source": "Company"},
        {"target": "Rating_Score__c", "source": "Score"},
        PARENT,
    ]
    return upsert_mapping(fields=fields, excluded_sources=["Tier", "Fax"], **extra)


def _run(bench: Workbench, mapping: Any = None, **kwargs: Any) -> Any:
    bench.mappings.save(bench.ws, mapping or upsert_mapping(), active_client=bench.cid)
    return bench.validation.run(
        bench.ws, bench.table.id, "account-upsert", ACCOUNT, active_client=bench.cid, **kwargs
    )


def _counts(run: Any) -> dict[tuple[str, str], int]:
    return {(c.code, c.field): c.rows for c in run.summary.counts}


def test_a_run_merges_the_value_checks(bench: Workbench) -> None:
    run = _run(bench)
    assert _counts(run) == {
        ("duplicate_key", "Legacy_Key__c"): 2,
        ("not_a_number", "Rating_Score__c"): 1,
        ("required_blank", "Name"): 1,
        ("too_long", "Name"): 1,
    }
    summary = run.summary
    assert (summary.rows, summary.rows_ready, summary.rows_blocked) == (6, 2, 4)
    assert summary.readiness is Readiness.BLOCKED
    assert (summary.mapping_id, summary.mapping_version) == ("account-upsert", 1)
    assert summary.lookups is LookupMode.OFFLINE


def test_offline_lookups_are_unknown_and_nothing_is_asked(bench: Workbench) -> None:
    run = _run(bench, _with_parent())
    assert _counts(run)[("lookup_unchecked", "ParentId")] == 4
    assert run.summary.rows_unknown == 2
    assert run.summary.rows_ready == 0


def test_signed_in_lookups_ask_the_target_once_per_value(bench: Workbench) -> None:
    finder = Finder()
    target = TargetChecks(finder=finder, parents={"Account": ACCOUNT})
    run = _run(bench, _with_parent(), target=target)
    assert run.summary.lookups is LookupMode.CHECKED
    assert _counts(run)[("lookup_not_found", "ParentId")] == 1
    assert run.rows_with("lookup_not_found", "ParentId") == [4]
    assert ("lookup_unchecked", "ParentId") not in _counts(run)
    assert [(o, f, sorted(v)) for o, f, v in finder.asked] == [
        ("Account", "Legacy_Key__c", ["P-1", "P-2", "P-9"])
    ]


def test_a_denied_lookup_stays_unknown(bench: Workbench) -> None:
    target = TargetChecks(finder=Finder(deny=True), parents={"Account": ACCOUNT})
    run = _run(bench, _with_parent(), target=target)
    assert _counts(run)[("lookup_unchecked", "ParentId")] == 4


def test_owner_fields_go_to_translation_not_to_the_finder(bench: Workbench) -> None:
    finder = Finder()
    mapping = upsert_mapping(
        fields=[
            {"target": "Legacy_Key__c", "source": "Legacy Key"},
            {"target": "Name", "source": "Company"},
            {"target": "OwnerId", "source": "Parent Key"},
        ],
        excluded_sources=["Score", "Tier", "Fax"],
    )
    run = _run(bench, mapping, target=TargetChecks(finder=finder))
    assert finder.asked == []
    assert _counts(run)[("xref_wrong_type", "OwnerId")] == 4


def test_record_types_from_the_source_org_are_checked_after_translation(
    bench: Workbench,
) -> None:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    data["fields"].append(
        {
            "name": "RecordTypeId",
            "label": "Record Type ID",
            "type": "reference",
            "referenceTo": ["RecordType"],
            "length": 18,
            "createable": True,
            "updateable": True,
            "nillable": True,
        }
    )
    describe = parse_object_describe(json.dumps(data).encode())
    partner, legacy = "012Aa0000000SrPAAA", "012Aa0000000SrLAAA"
    source = bench.tmp / "record-types.csv"
    source.write_bytes(f"Company,Record Type\nNorthwind,{partner}\nContoso,{legacy}\n".encode())
    table = bench.imports.import_csv(bench.ws, source, CsvOptions(), active_client=bench.cid)
    mapping = Mapping.model_validate(
        {
            "mapping_id": "account-types",
            "object": "Account",
            "operation": "insert",
            "fields": [
                {"target": "Name", "source": "Company"},
                {"target": "RecordTypeId", "source": "Record Type"},
            ],
        }
    )
    bench.mappings.save(bench.ws, mapping, active_client=bench.cid)

    def entry(source_id: str, target_id: str | None, status: XrefStatus) -> XrefEntry:
        return XrefEntry(
            source_id=source_id,
            source_key="Account." + source_id[-6:],
            target_id=target_id,
            match_method=MatchMethod.RECORD_TYPE,
            status=status,
        )

    types = TranslationTable(
        reference_type=ReferenceType.RECORD_TYPE,
        source_binding_id="bind_" + "1" * 32,
        target_binding_id="bind_" + "2" * 32,
        target_org_id="00DDn0000000TgtAAA",
        entries=(
            entry(partner, "012Dn0000000SynAAA", XrefStatus.MATCHED),
            entry(legacy, None, XrefStatus.MISSING),
        ),
        built_at=datetime(2026, 12, 22, 9, 0, tzinfo=UTC),
    )
    run = bench.validation.run(
        bench.ws,
        table.table.id,
        "account-types",
        describe,
        active_client=bench.cid,
        target=TargetChecks(finder=Finder(), tables={ReferenceType.RECORD_TYPE: types}),
    )
    # The partner row translates to an available record type; the other isn't in the target
    # org, which translation says.
    assert _counts(run) == {("xref_missing", "RecordTypeId"): 1}
    assert run.rows_with("xref_missing", "RecordTypeId") == [2]


def test_an_older_version_can_be_validated(bench: Workbench) -> None:
    bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    bench.mappings.save(bench.ws, _with_parent(), active_client=bench.cid)
    run = bench.validation.run(
        bench.ws, bench.table.id, "account-upsert", ACCOUNT, active_client=bench.cid, version=1
    )
    assert run.summary.mapping_version == 1
    assert all(code != "lookup_unchecked" for code, _ in _counts(run))


def test_only_tables_can_be_validated(bench: Workbench) -> None:
    bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    with pytest.raises(ValidationNotATableError):
        bench.validation.run(
            bench.ws, "art_" + "0" * 32, "account-upsert", ACCOUNT, active_client=bench.cid
        )


def test_excluding_rows_updates_the_counts_and_can_be_undone(bench: Workbench) -> None:
    run = _run(bench)
    fewer = bench.validation.exclude(run, [4, 5, 99])
    assert fewer.excluded == frozenset({4, 5})
    assert (fewer.summary.rows_blocked, fewer.summary.rows_excluded) == (2, 2)
    assert ("duplicate_key", "Legacy_Key__c") not in _counts(fewer)
    back = bench.validation.include(fewer, [4])
    assert back.excluded == frozenset({5})
    assert _counts(back)[("duplicate_key", "Legacy_Key__c")] == 1
    assert run.excluded == frozenset()


def test_issue_rows_show_the_key_and_the_value(bench: Workbench) -> None:
    run = _run(bench)
    rows = bench.validation.issue_rows(run, "too_long", "Name", active_client=bench.cid)
    assert rows.columns == ["__dlpp_row", "Legacy Key", "Company"]
    assert rows.rows()[0][:2] == (3, "NW-003")
    assert len(rows.rows()[0][2]) > 255


def test_keep_clean_leaves_out_blocked_and_excluded_rows(bench: Workbench) -> None:
    run = bench.validation.exclude(_run(bench), [6])
    kept = bench.validation.keep_clean(run, active_client=bench.cid)
    assert kept.table.step_version == CLEAN_STEP
    assert kept.table.parent_id == bench.table.id
    assert bench.read(kept.table.id)["Legacy Key"].to_list() == ["NW-001", "NW-002"]
    manifest = kept.manifest
    assert (manifest.rows, manifest.rows_left_out) == (2, 4)
    assert {item.reason: item.lineage for item in manifest.left_out} == {
        "duplicate_key": (4, 5),
        "too_long": (3,),
        EXCLUDED_BY_USER: (6,),
    }
    assert bench.validation.manifest(bench.ws, kept.table.id, active_client=bench.cid) == manifest


def test_keep_issues_names_each_rows_checks(bench: Workbench) -> None:
    kept = bench.validation.keep_issues(_run(bench), active_client=bench.cid)
    assert kept.table.step_version == ISSUES_STEP
    frame = bench.read(kept.table.id)
    assert frame["__dlpp_row"].to_list() == [3, 4, 5, 6]
    assert frame[ISSUES_COLUMN].to_list()[3] == (
        "Name: required_blank; Rating_Score__c: not_a_number"
    )


def test_kept_tables_export(bench: Workbench, tmp_path: Path) -> None:
    kept = bench.validation.keep_clean(_run(bench), active_client=bench.cid)
    out = tmp_path / "clean.csv"
    done = bench.exports.export(
        bench.ws, kept.table.id, str(out), ExportFormat.CSV, active_client=bench.cid
    )
    assert done.manifest.rows == 2
    assert out.read_text(encoding="utf-8").splitlines()[0].startswith("Legacy Key")


def test_nothing_to_keep_is_refused(bench: Workbench) -> None:
    clean = bench.validation.keep_clean(_run(bench), active_client=bench.cid).table
    again = bench.validation.run(
        bench.ws, clean.id, "account-upsert", ACCOUNT, active_client=bench.cid
    )
    assert again.summary.rows_blocked == 0
    with pytest.raises(ValidationNothingToKeepError):
        bench.validation.keep_issues(again, active_client=bench.cid)


def test_an_archived_workspace_refuses_to_keep(bench: Workbench) -> None:
    run = _run(bench)
    bench.workspaces.archive(bench.ws, active_client=bench.cid)
    with pytest.raises(RegistryArchivedError):
        bench.validation.keep_clean(run, active_client=bench.cid)


def test_the_log_has_no_values_columns_or_fields(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("tests.validation.redaction")
    configure_logging(stream, Redactor(), logger=logger)
    bench = Workbench(tmp_path, logger=logger)
    try:
        run = _run(bench)
        bench.validation.keep_clean(run, active_client=bench.cid)
    finally:
        bench.close()
    text = stream.getvalue()
    events = [json.loads(line)["event"] for line in text.splitlines()]
    assert "validation.checked" in events
    assert "validation.kept" in events
    for secret in (
        "NW-00",
        "Northwind",
        "Legacy Key",
        "Company",
        "Rating_Score__c",
        "account-upsert",
    ):
        assert secret not in text
