"""INT-030: translation tables built from fake source and target readers, then applied to
a synthetic table (XREF-01 to XREF-04, XREF-09, DEC-12). Every record here is made up."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.lookups import MAX_BATCH_VALUES
from dataloaderpp.core.mapping import Mapping, Operation, Readiness
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.xref import (
    Condition,
    DefaultOwnerInvalidError,
    DefaultOwnerNotAllowedError,
    MatchMethod,
    ReferenceQuery,
    ReferenceType,
    TranslationTable,
    UserKey,
    UsernameRule,
    XrefAccessDeniedError,
    XrefKind,
    XrefOverrideInvalidError,
    XrefReport,
    XrefStatus,
    XrefTableError,
    overrides_sha256,
    parse_default_owner,
    parse_overrides,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.xref import (
    build_for_table,
    build_table,
    resolve_default_owner,
    translate,
    translated_ids,
    translation_fields,
)

NOW = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)
CONTEXT: dict[str, Any] = {
    "source_binding_id": "bind_" + "1" * 32,
    "target_binding_id": "bind_" + "2" * 32,
    "target_org_id": "00DDn0000000TgtAAA",
    "built_at": NOW,
}


def _id(prefix: str, tag: str) -> str:
    return f"{prefix}Dn0000000{tag}AAA"


S_JANE, S_BOB, S_PAT, S_ANN, S_GONE = (_id("005", t) for t in ("SJa", "SBo", "SPa", "SAn", "SGo"))
T_JANE, T_BOB, T_KIM, T_ANN1, T_ANN2 = (_id("005", t) for t in ("TJa", "TBo", "TKi", "TA1", "TA2"))
S_Q1, S_Q2, T_Q1 = _id("00G", "SQ1"), _id("00G", "SQ2"), _id("00G", "TQ1")
S_RT1, S_RT2, S_RT3 = (_id("012", t) for t in ("SR1", "SR2", "SR3"))
T_RT1, T_RT2 = _id("012", "TR1"), _id("012", "TR2")
S_PB1, S_PB2, T_PB1, T_PB2 = (_id("01s", t) for t in ("SP1", "SP2", "TP1", "TP2"))
S_P1, S_P2, T_P1, T_P2, T_P3 = (_id("01t", t) for t in ("SX1", "SX2", "TX1", "TX2", "TX3"))
ACCOUNT_ID = _id("001", "Ac1")


def _user(rid: str, username: str, email: str, active: bool = True) -> dict[str, Any]:
    return {
        "Id": rid,
        "Username": username,
        "Email": email,
        "FederationIdentifier": None,
        "IsActive": active,
    }


SOURCE: dict[str, list[dict[str, Any]]] = {
    "User": [
        _user(S_JANE, "jane@acme.example", "jane@acme.example"),
        _user(S_BOB, "bob@acme.example", "bob@acme.example"),
        _user(S_PAT, "pat@acme.example", "pat@acme.example"),
        _user(S_ANN, "ann@acme.example", "ann@acme.example"),
    ],
    "Group": [
        {"Id": S_Q1, "DeveloperName": "Support_Tier1", "Type": "Queue"},
        {"Id": S_Q2, "DeveloperName": "Old_Queue", "Type": "Queue"},
    ],
    "RecordType": [
        {"Id": S_RT1, "SobjectType": "Work__c", "DeveloperName": "Partner"},
        {"Id": S_RT2, "SobjectType": "Work__c", "DeveloperName": "Legacy"},
        {"Id": S_RT3, "SobjectType": "Work__c", "DeveloperName": "Direct"},
    ],
    "Pricebook2": [
        {"Id": S_PB1, "Name": "Standard Price Book", "IsStandard": True},
        {"Id": S_PB2, "Name": "2026 List", "IsStandard": False},
    ],
    "Product2": [
        {"Id": S_P1, "ProductCode": "W-1"},
        {"Id": S_P2, "ProductCode": "DUP"},
    ],
}

TARGET: dict[str, list[dict[str, Any]]] = {
    "User": [
        _user(T_JANE, "jane@acme.example.uat", "jane@acme.example"),
        _user(T_BOB, "bob@acme.example.uat", "bob@acme.example", active=False),
        _user(T_KIM, "kim@acme.uat", "kim@acme.example"),
        _user(T_ANN1, "ann@acme.example.uat", "ann@acme.example"),
        _user(T_ANN2, "ann.two@acme.example.uat", "ann@acme.example"),
    ],
    "Group": [
        {"Id": T_Q1, "DeveloperName": "support_tier1", "Type": "Queue"},
        {"Id": _id("00G", "TGr"), "DeveloperName": "Old_Queue", "Type": "Regular"},
    ],
    "RecordType": [
        {"Id": T_RT1, "SobjectType": "Work__c", "DeveloperName": "Partner"},
        {"Id": T_RT2, "SobjectType": "Other__c", "DeveloperName": "Direct"},
    ],
    "Pricebook2": [
        {"Id": T_PB1, "Name": "Standard", "IsStandard": True},
        {"Id": T_PB2, "Name": "2026 List", "IsStandard": False},
    ],
    "Product2": [
        {"Id": T_P1, "ProductCode": "W-1"},
        {"Id": T_P2, "ProductCode": "DUP"},
        {"Id": T_P3, "ProductCode": "DUP"},
    ],
}


class FakeReader:
    """Answers like SOQL: IDs match on 15 characters, text ignoring case."""

    def __init__(
        self, records: dict[str, list[dict[str, Any]]], denied: frozenset[str] = frozenset()
    ) -> None:
        self.records = records
        self.denied = denied
        self.queries: list[ReferenceQuery] = []

    def read(self, query: ReferenceQuery) -> list[dict[str, str | bool | None]]:
        self.queries.append(query)
        if query.object_name in self.denied:
            raise XrefAccessDeniedError("refused")
        assert len(query.values) <= MAX_BATCH_VALUES
        assert "Id" in query.fields
        found = []
        for record in self.records.get(query.object_name, []):
            if query.condition is Condition.QUEUE and record.get("Type") != "Queue":
                continue
            if query.condition is Condition.STANDARD and record.get("IsStandard") is not True:
                continue
            if query.key_field is not None:
                held = record.get(query.key_field)
                if not isinstance(held, str):
                    continue
                if query.key_field == "Id":
                    hit = any(held[:15] == value[:15] for value in query.values)
                else:
                    hit = any(held.lower() == value.lower() for value in query.values)
                if not hit:
                    continue
            found.append({name: record.get(name) for name in query.fields})
        return found


def _build(
    reference_type: ReferenceType,
    ids: list[str],
    *,
    source: FakeReader | None = None,
    target: FakeReader | None = None,
    **extra: Any,
) -> tuple[TranslationTable, int]:
    result = build_table(
        reference_type,
        ids,
        source or FakeReader(SOURCE),
        target or FakeReader(TARGET),
        **CONTEXT,
        **extra,
    )
    return result.table, result.queries


def _status(table: TranslationTable) -> dict[str, tuple[XrefStatus, str | None]]:
    return {entry.source_id: (entry.status, entry.target_id) for entry in table.entries}


UAT = UsernameRule(target_suffix=".uat")


# Building


def test_users_match_by_username_with_the_suffix_rule() -> None:
    target = FakeReader(TARGET)
    table, queries = _build(
        ReferenceType.USER, [S_JANE, S_BOB, S_PAT, S_GONE], target=target, username_rule=UAT
    )
    assert _status(table) == {
        S_JANE: (XrefStatus.MATCHED, T_JANE),
        S_BOB: (XrefStatus.INACTIVE, T_BOB),
        S_PAT: (XrefStatus.MISSING, None),
        S_GONE: (XrefStatus.MISSING, None),
    }
    by_id = {entry.source_id: entry for entry in table.entries}
    assert by_id[S_JANE].match_method is MatchMethod.USERNAME
    assert by_id[S_GONE].source_key is None
    assert by_id[S_GONE].match_method is MatchMethod.NONE
    assert queries == 2
    assert target.queries[0].key_field == "Username"
    assert list(target.queries[0].values) == sorted(target.queries[0].values)
    assert "IsActive" in target.queries[0].fields
    assert table.username_rule == UAT


def test_without_the_suffix_rule_nobody_matches() -> None:
    table, _ = _build(ReferenceType.USER, [S_JANE])
    assert _status(table) == {S_JANE: (XrefStatus.MISSING, None)}


def test_email_is_not_unique_so_a_shared_email_is_ambiguous() -> None:
    table, _ = _build(ReferenceType.USER, [S_ANN, S_JANE], user_key=UserKey.EMAIL)
    assert _status(table) == {
        S_ANN: (XrefStatus.AMBIGUOUS, None),
        S_JANE: (XrefStatus.MATCHED, T_JANE),
    }
    assert table.entries[0].match_method is MatchMethod.EMAIL


def test_queues_match_by_developer_name_among_queues_only() -> None:
    source, target = FakeReader(SOURCE), FakeReader(TARGET)
    table, _ = _build(ReferenceType.QUEUE, [S_Q1, S_Q2], source=source, target=target)
    assert _status(table) == {S_Q1: (XrefStatus.MATCHED, T_Q1), S_Q2: (XrefStatus.MISSING, None)}
    assert {query.condition for query in source.queries + target.queries} == {Condition.QUEUE}


def test_record_types_match_by_object_and_developer_name() -> None:
    table, _ = _build(ReferenceType.RECORD_TYPE, [S_RT1, S_RT2, S_RT3])
    assert _status(table) == {
        S_RT1: (XrefStatus.MATCHED, T_RT1),
        S_RT2: (XrefStatus.MISSING, None),
        S_RT3: (XrefStatus.MISSING, None),
    }
    assert {entry.source_key for entry in table.entries} == {
        "Work__c.Partner",
        "Work__c.Legacy",
        "Work__c.Direct",
    }


def test_translated_ids_give_each_matched_source_id_its_target() -> None:
    table, _ = _build(ReferenceType.RECORD_TYPE, [S_RT1, S_RT2, S_RT3])
    assert translated_ids(table) == {S_RT1[:15]: T_RT1}


def test_the_standard_price_book_matches_by_flag_others_by_name() -> None:
    table, queries = _build(ReferenceType.PRICEBOOK, [S_PB1, S_PB2])
    assert _status(table) == {
        S_PB1: (XrefStatus.MATCHED, T_PB1),
        S_PB2: (XrefStatus.MATCHED, T_PB2),
    }
    methods = {entry.source_id: entry.match_method for entry in table.entries}
    assert methods == {S_PB1: MatchMethod.STANDARD, S_PB2: MatchMethod.NAME}
    assert queries == 3


def test_a_product_code_held_twice_is_ambiguous() -> None:
    table, _ = _build(ReferenceType.PRODUCT, [S_P1, S_P2])
    assert _status(table) == {
        S_P1: (XrefStatus.MATCHED, T_P1),
        S_P2: (XrefStatus.AMBIGUOUS, None),
    }


def test_values_are_sent_once_sorted_and_in_bounded_batches() -> None:
    many = [_id("005", f"{n:03d}") for n in range(450)]
    source = FakeReader(SOURCE)
    _, queries = _build(ReferenceType.USER, [*many, *many], source=source)
    sizes = [len(query.values) for query in source.queries]
    assert sizes == [200, 200, 50]
    sent = [value for query in source.queries for value in query.values]
    assert sent == sorted(set(many))
    assert queries == 3  # no source record found, so no target query


def test_nothing_to_translate_sends_nothing() -> None:
    source, target = FakeReader(SOURCE), FakeReader(TARGET)
    table, queries = _build(ReferenceType.USER, [], source=source, target=target)
    assert table.entries == ()
    assert queries == 0


# Overrides (XREF-03)

OVERRIDES = parse_overrides(
    json.dumps(
        {
            "version": 1,
            "overrides": [
                {
                    "reference_type": "user",
                    "source_key": "PAT@acme.example",
                    "target_key": "kim@acme.uat",
                },
                {"reference_type": "user", "source_key": "bob@acme.example", "action": "exclude"},
                {
                    "reference_type": "user",
                    "source_key": "nobody@acme.example",
                    "action": "exclude",
                },
                {"reference_type": "queue", "source_key": "Old_Queue", "target_key": "x"},
            ],
        }
    )
)


def test_overrides_map_or_exclude_by_source_key() -> None:
    table, _ = _build(
        ReferenceType.USER, [S_JANE, S_BOB, S_PAT], username_rule=UAT, overrides=OVERRIDES
    )
    assert _status(table) == {
        S_JANE: (XrefStatus.MATCHED, T_JANE),
        S_BOB: (XrefStatus.OVERRIDDEN, None),
        S_PAT: (XrefStatus.OVERRIDDEN, T_KIM),
    }
    assert {entry.match_method for entry in table.entries if entry.source_id != S_JANE} == {
        MatchMethod.OVERRIDE
    }
    assert table.overrides_sha256 == overrides_sha256(OVERRIDES)


@pytest.mark.parametrize(
    "target_key",
    ["nobody@acme.uat", "bob@acme.example.uat"],
    ids=["not found", "inactive"],
)
def test_an_override_must_name_one_active_target_user(target_key: str) -> None:
    overrides = parse_overrides(
        json.dumps(
            {
                "version": 1,
                "overrides": [
                    {
                        "reference_type": "user",
                        "source_key": "pat@acme.example",
                        "action": "exclude",
                    },
                    {
                        "reference_type": "user",
                        "source_key": "jane@acme.example",
                        "target_key": target_key,
                    },
                ],
            }
        )
    )
    with pytest.raises(XrefOverrideInvalidError) as caught:
        _build(ReferenceType.USER, [S_JANE, S_PAT], overrides=overrides)
    assert "2" in str(caught.value)
    assert target_key not in str(caught.value)


# Building from a table's columns


WORK = parse_object_describe(
    json.dumps(
        {
            "name": "Work__c",
            "label": "Work",
            "keyPrefix": "a01",
            "custom": True,
            "createable": True,
            "updateable": True,
            "queryable": True,
            "fields": [
                {"name": name, "label": name, "type": kind, "referenceTo": refs, "length": 18}
                | {"createable": True, "updateable": True, "nillable": True}
                for name, kind, refs in [
                    ("Id", "id", []),
                    ("Name", "string", []),
                    ("OwnerId", "reference", ["Group", "User"]),
                    ("Reviewer__c", "reference", ["User"]),
                    ("RecordTypeId", "reference", ["RecordType"]),
                    ("Pricebook__c", "reference", ["Pricebook2"]),
                    ("Product__c", "reference", ["Product2"]),
                    ("Account__c", "reference", ["Account"]),
                    ("Parent__c", "reference", ["Account"]),
                    ("Approver__c", "reference", ["User"]),
                ]
            ],
            "recordTypeInfos": [],
            "childRelationships": [],
        }
    ).encode()
)

MAPPING = Mapping.model_validate(
    {
        "mapping_id": "work",
        "object": "Work__c",
        "operation": "insert",
        "fields": [
            {"source": "Name", "target": "Name"},
            {"source": "Owner", "target": "OwnerId"},
            {"source": "Reviewer", "target": "Reviewer__c"},
            {"source": "RT", "target": "RecordTypeId"},
            {"source": "Book", "target": "Pricebook__c"},
            {"source": "Product", "target": "Product__c"},
            {"source": "Account", "target": "Account__c"},
            {
                "source": "ParentKey",
                "target": "Parent__c",
                "lookup": {"object": "Account", "field": "Legacy_Key__c"},
            },
            {"target": "Approver__c", "constant": T_KIM},
        ],
    }
)


def test_translation_fields_pick_owner_user_and_configuration_references() -> None:
    fields = {item.target: (item.source, item.kind) for item in translation_fields(MAPPING, WORK)}
    assert fields == {
        "OwnerId": ("Owner", XrefKind.OWNER),
        "Reviewer__c": ("Reviewer", XrefKind.USER),
        "RecordTypeId": ("RT", XrefKind.RECORD_TYPE),
        "Pricebook__c": ("Book", XrefKind.PRICEBOOK),
        "Product__c": ("Product", XrefKind.PRODUCT),
    }
    delete = MAPPING.model_copy(update={"operation": Operation.DELETE})
    assert translation_fields(delete, WORK) == ()


ROWS: dict[str, list[str | None]] = {
    "Name": ["a", "b", "c", "d", "e", "f", "g", "h"],
    "Owner": [S_JANE, S_Q1, S_PAT, S_BOB, S_JANE[:15], S_ANN, " ", ACCOUNT_ID],
    "Reviewer": [S_JANE, S_PAT, None, S_JANE, S_JANE, S_JANE, S_JANE, S_JANE],
    "RT": [S_RT1, S_RT1, S_RT1, S_RT2, S_RT1, S_RT1, S_RT1, S_RT1],
    "Book": [S_PB1, S_PB2, S_PB1, S_PB1, S_PB1, S_PB1, S_PB1, S_PB1],
    "Product": [S_P1, S_P1, S_P1, S_P1, S_P1, S_P2, S_P1, S_P1],
    "Account": [ACCOUNT_ID] * 8,
    "ParentKey": ["K-1"] * 8,
}


@pytest.fixture
def work_table(tmp_path: Path) -> Path:
    path = tmp_path / "work.parquet"
    rows = len(ROWS["Name"])
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **ROWS}).write_parquet(path)
    return path


def test_build_for_table_splits_owners_by_prefix(work_table: Path) -> None:
    source = FakeReader(SOURCE, denied=frozenset({"Product2"}))
    target = FakeReader(TARGET)
    outcome = build_for_table(
        work_table,
        MAPPING,
        WORK,
        source,
        target,
        user_key=UserKey.EMAIL,
        **CONTEXT,
    )
    assert set(outcome.tables) == {
        ReferenceType.USER,
        ReferenceType.QUEUE,
        ReferenceType.RECORD_TYPE,
        ReferenceType.PRICEBOOK,
    }
    assert outcome.unchecked == frozenset({ReferenceType.PRODUCT})
    users = {entry.source_id for entry in outcome.tables[ReferenceType.USER].entries}
    assert users == {S_JANE, S_PAT, S_BOB, S_ANN}
    queues = {entry.source_id for entry in outcome.tables[ReferenceType.QUEUE].entries}
    assert queues == {S_Q1}
    asked = [value for query in source.queries for value in query.values]
    assert ACCOUNT_ID not in asked
    assert outcome.queries == len(source.queries) + len(target.queries) == 10


def test_build_for_table_refuses_a_file_that_is_not_a_table(tmp_path: Path) -> None:
    path = tmp_path / "plain.parquet"
    pl.DataFrame({"Owner": [S_JANE]}).write_parquet(path)
    with pytest.raises(XrefTableError):
        build_for_table(path, MAPPING, WORK, FakeReader(SOURCE), FakeReader(TARGET), **CONTEXT)


# Default owner (DEC-12)


def test_default_owner_resolves_to_an_active_user_or_a_queue() -> None:
    target = FakeReader(TARGET)
    assert resolve_default_owner(parse_default_owner("user:KIM@acme.uat"), target) == T_KIM
    assert resolve_default_owner(parse_default_owner("queue:Support_Tier1"), target) == T_Q1


@pytest.mark.parametrize(
    "setting",
    ["user:bob@acme.example.uat", "user:nobody@acme.uat", "queue:Old_Queue"],
    ids=["inactive", "not found", "not a queue"],
)
def test_default_owner_must_be_one_active_user_or_an_existing_queue(setting: str) -> None:
    with pytest.raises(DefaultOwnerInvalidError) as caught:
        resolve_default_owner(parse_default_owner(setting), FakeReader(TARGET))
    assert setting.split(":", 1)[1] not in str(caught.value)


# Translating


class Applied:
    def __init__(self, tmp_path: Path, table: Path) -> None:
        self.table = table
        self.diagnostics = tmp_path / "diagnostics.parquet"
        self.translated = tmp_path / "translated.parquet"
        outcome = build_for_table(
            table,
            MAPPING,
            WORK,
            FakeReader(SOURCE),
            FakeReader(TARGET),
            user_key=UserKey.EMAIL,
            **CONTEXT,
        )
        self.tables = outcome.tables

    def __call__(
        self,
        default_owner_id: str | None = None,
        tables: dict[ReferenceType, TranslationTable] | None = None,
        describe: ObjectDescribe = WORK,
    ) -> XrefReport:
        return translate(
            self.table,
            MAPPING,
            describe,
            self.tables if tables is None else tables,
            default_owner_id=default_owner_id,
            diagnostics=self.diagnostics,
            translated=self.translated,
        )

    def found(self) -> set[tuple[int, str, str]]:
        frame = pl.read_parquet(self.diagnostics)
        assert frame.columns == [LINEAGE_COLUMN, "field", "code"]
        return {(row[LINEAGE_COLUMN], row["field"], row["code"]) for row in frame.to_dicts()}

    def ids(self, field: str) -> list[str | None]:
        return pl.read_parquet(self.translated)[field].to_list()


@pytest.fixture
def applied(tmp_path: Path, work_table: Path) -> Applied:
    return Applied(tmp_path, work_table)


def test_rows_that_cannot_be_translated_block(applied: Applied) -> None:
    report = applied()
    assert applied.found() == {
        (3, "OwnerId", "xref_missing"),
        (4, "OwnerId", "xref_inactive"),
        (6, "OwnerId", "xref_ambiguous"),
        (8, "OwnerId", "xref_wrong_type"),
        (2, "Reviewer__c", "xref_missing"),
        (4, "RecordTypeId", "xref_missing"),
        (6, "Product__c", "xref_ambiguous"),
    }
    assert applied.ids("OwnerId") == [T_JANE, T_Q1, None, None, T_JANE, None, None, None]
    assert applied.ids("RecordTypeId")[0] == T_RT1
    assert applied.ids("Pricebook__c")[:2] == [T_PB1, T_PB2]
    translated = pl.read_parquet(applied.translated)
    assert translated.columns == [
        LINEAGE_COLUMN,
        "OwnerId",
        "Reviewer__c",
        "RecordTypeId",
        "Pricebook__c",
        "Product__c",
    ]
    assert report.readiness is Readiness.BLOCKED
    assert (report.rows, report.rows_blocked, report.rows_ready) == (8, 5, 3)
    assert report.rows_defaulted == 0
    assert report.fields == 5


def test_the_default_owner_covers_owners_only(applied: Applied) -> None:
    report = applied(default_owner_id=T_KIM)
    found = applied.found()
    assert {(3, "OwnerId", "xref_default_owner"), (4, "OwnerId", "xref_default_owner")} <= found
    assert (6, "OwnerId", "xref_default_owner") in found
    assert (8, "OwnerId", "xref_wrong_type") in found
    assert (2, "Reviewer__c", "xref_missing") in found
    assert (4, "RecordTypeId", "xref_missing") in found
    assert applied.ids("OwnerId")[2:4] == [T_KIM, T_KIM]
    assert report.rows_defaulted == 3
    assert report.rows_blocked == 4  # rows 2, 4, 6 and 8 still block on other fields


def test_a_queue_cannot_be_the_default_owner_of_a_user_only_field(applied: Applied) -> None:
    user_only = WORK.model_copy(
        update={
            "fields": tuple(
                item.model_copy(update={"reference_to": ("User",)})
                if item.name == "OwnerId"
                else item
                for item in WORK.fields
            )
        }
    )
    with pytest.raises(DefaultOwnerNotAllowedError):
        applied(default_owner_id=T_Q1, describe=user_only)


def test_excluded_rows_are_counted_apart(applied: Applied, work_table: Path) -> None:
    users = applied.tables[ReferenceType.USER]
    excluded = users.model_copy(
        update={
            "entries": tuple(
                entry.model_copy(
                    update={
                        "status": XrefStatus.OVERRIDDEN,
                        "target_id": None,
                        "match_method": MatchMethod.OVERRIDE,
                    }
                )
                if entry.source_id == S_PAT
                else entry
                for entry in users.entries
            )
        }
    )
    report = applied(tables={**applied.tables, ReferenceType.USER: excluded})
    found = applied.found()
    assert {(3, "OwnerId", "xref_excluded"), (2, "Reviewer__c", "xref_excluded")} <= found
    assert report.rows_excluded == 2
    assert report.rows_blocked == 3


def test_a_field_without_its_table_is_unchecked_and_a_new_id_is_not_in_the_table(
    applied: Applied,
) -> None:
    tables = dict(applied.tables)
    del tables[ReferenceType.PRODUCT]
    users = tables[ReferenceType.USER]
    tables[ReferenceType.USER] = users.model_copy(
        update={"entries": tuple(e for e in users.entries if e.source_id != S_JANE)}
    )
    report = applied(tables=tables)
    found = applied.found()
    assert (1, "Product__c", "xref_unchecked") in found
    assert (1, "OwnerId", "xref_not_in_table") in found
    assert (1, "Reviewer__c", "xref_not_in_table") in found
    assert report.rows_ready == 0


def test_report_counts_entries_by_reference_type_and_status(applied: Applied) -> None:
    report = applied()
    statuses = {(c.reference_type, c.status): c.entries for c in report.statuses}
    assert statuses[(ReferenceType.USER, XrefStatus.MATCHED)] == 1
    assert statuses[(ReferenceType.USER, XrefStatus.MISSING)] == 1
    assert statuses[(ReferenceType.USER, XrefStatus.AMBIGUOUS)] == 1
    assert statuses[(ReferenceType.USER, XrefStatus.INACTIVE)] == 1
    assert statuses[(ReferenceType.PRODUCT, XrefStatus.AMBIGUOUS)] == 1
    codes = {(count.code, count.field): count.rows for count in report.counts}
    assert codes[("xref_missing", "OwnerId")] == 1
    assert json.dumps(report.model_dump(mode="json"))  # plain data only
