"""INT-118: a column of owners' emails matched to the target org's users, saved as a user
match table, and applied to rows (XREF-01, XREF-03, XREF-04, DEC-12). Every record here is
made up."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.connectors.salesforce.schema import parse_object_describe
from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.lookups import MAX_BATCH_VALUES
from dataloaderpp.core.mapping import Mapping, mapping_sha256
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.xref import (
    DefaultOwnerInvalidError,
    DefaultOwnerNotAllowedError,
    ReferenceQuery,
    UserKey,
    UserMatchEntry,
    UserMatchTable,
    XrefStatus,
    XrefTableError,
    parse_user_match,
    user_match_bytes,
    user_match_version,
)
from dataloaderpp.engines.user_match import (
    apply_user_match,
    build_user_match,
    check_default_owner,
    distinct_keys,
    pick_tables,
    user_match_counts,
    user_match_fields,
)

NOW = datetime(2026, 12, 19, 10, 51, tzinfo=UTC)
ORG = "00DDn0000000TgtAAA"


def _id(prefix: str, tag: str) -> str:
    return f"{prefix}Dn0000000{tag}AAA"


JANE, BOB, ANN1, ANN2, OLD, QUEUE = (
    _id("005", "Jan"),
    _id("005", "Bob"),
    _id("005", "An1"),
    _id("005", "An2"),
    _id("005", "Old"),
    _id("00G", "Que"),
)


def _user(rid: str, email: str, *, active: bool = True, username: str = "") -> dict[str, Any]:
    return {
        "Id": rid,
        "Email": email,
        "Username": username or email,
        "FederationIdentifier": None,
        "IsActive": active,
    }


USERS = [
    _user(JANE, "jane@northwind.example"),
    _user(BOB, "Bob@Northwind.example", username="bob.admin@northwind.example"),
    _user(ANN1, "ann@northwind.example"),
    _user(ANN2, "ann@northwind.example", username="ann2@northwind.example"),
    _user(OLD, "old@northwind.example", active=False),
]


class FakeReader:
    """Answers User and Group queues by case-insensitive key; counts queries."""

    def __init__(self, users: list[dict[str, Any]]) -> None:
        self.users = users
        self.queries: list[ReferenceQuery] = []

    def read(self, query: ReferenceQuery) -> list[dict[str, Any]]:
        self.queries.append(query)
        assert len(query.values) <= MAX_BATCH_VALUES
        assert "Id" in query.fields
        if query.object_name == "Group":
            wanted = {value.lower() for value in query.values}
            if "support_tier1" in wanted:
                return [{"Id": QUEUE, "DeveloperName": "Support_Tier1"}]
            return []
        assert query.object_name == "User"
        assert query.key_field is not None
        wanted = {value.lower() for value in query.values}
        return [
            {name: user[name] for name in query.fields}
            for user in self.users
            if str(user[query.key_field]).lower() in wanted
        ]


MAPPING = Mapping.model_validate(
    {
        "mapping_id": "accounts",
        "object": "Account",
        "operation": "insert",
        "fields": [
            {"source": "Name", "target": "Name"},
            {"source": "Owner Email", "target": "OwnerId", "match_user_by": "email"},
        ],
    }
)
OWNER = MAPPING.fields[1]
COLUMN = [
    "jane@northwind.example",
    " JANE@northwind.example ",
    "bob@northwind.example",
    "ann@northwind.example",
    "old@northwind.example",
    "nobody@northwind.example",
    None,
    "",
]


def _table(default_owner: str | None = None) -> UserMatchTable:
    return build_user_match(
        COLUMN,
        OWNER,
        FakeReader(USERS),
        target_org_id=ORG,
        default_owner=default_owner,
        built_at=NOW,
    )


def test_distinct_keys_trims_lowers_and_drops_blanks() -> None:
    assert distinct_keys(COLUMN) == [
        "ann@northwind.example",
        "bob@northwind.example",
        "jane@northwind.example",
        "nobody@northwind.example",
        "old@northwind.example",
    ]


def test_build_matches_one_active_user_and_names_the_rest() -> None:
    table = _table()
    statuses = {entry.key: (entry.status, entry.target_id) for entry in table.entries}
    assert statuses == {
        "jane@northwind.example": (XrefStatus.MATCHED, JANE),
        "bob@northwind.example": (XrefStatus.MATCHED, BOB),
        "ann@northwind.example": (XrefStatus.AMBIGUOUS, None),
        "old@northwind.example": (XrefStatus.INACTIVE, OLD),
        "nobody@northwind.example": (XrefStatus.MISSING, None),
    }
    assert table.field == "OwnerId"
    assert table.source_column == "Owner Email"
    assert table.user_key is UserKey.EMAIL
    assert table.version.startswith("users-")


def test_build_reads_users_in_bounded_batches_and_only_reads() -> None:
    reader = FakeReader(USERS)
    many = [f"user{number}@northwind.example" for number in range(MAX_BATCH_VALUES * 2 + 5)]
    table = build_user_match(
        many, OWNER, reader, target_org_id=ORG, default_owner=None, built_at=NOW
    )
    assert len(reader.queries) == 3
    assert {query.object_name for query in reader.queries} == {"User"}
    assert {query.key_field for query in reader.queries} == {"Email"}
    assert all(entry.status is XrefStatus.MISSING for entry in table.entries)


def test_build_by_username_uses_the_username_field() -> None:
    entry = OWNER.model_copy(update={"match_user_by": "username"})
    reader = FakeReader(USERS)
    table = build_user_match(
        ["bob.admin@northwind.example", "bob@northwind.example"],
        entry,
        reader,
        target_org_id=ORG,
        default_owner=None,
        built_at=NOW,
    )
    assert reader.queries[0].key_field == "Username"
    found = {item.key: item.status for item in table.entries}
    assert found["bob.admin@northwind.example"] is XrefStatus.MATCHED
    assert found["bob@northwind.example"] is XrefStatus.MISSING  # only his email


def test_default_owner_user_and_queue_resolve() -> None:
    by_user = _table("user:jane@northwind.example")
    assert by_user.default_owner_id == JANE
    by_queue = _table("queue:Support_Tier1")
    assert by_queue.default_owner_id == QUEUE


def test_default_owner_must_resolve() -> None:
    with pytest.raises(DefaultOwnerInvalidError):
        _table("user:old@northwind.example")
    with pytest.raises(DefaultOwnerInvalidError):
        _table("queue:No_Such_Queue")


def test_apply_gives_codes_and_ids_per_row() -> None:
    code, target = apply_user_match(pl.Series(COLUMN), _table())
    assert code.to_list() == [
        None,
        None,
        None,
        "xref_ambiguous",
        "xref_inactive",
        "xref_missing",
        None,
        None,
    ]
    assert target.to_list() == [JANE, JANE, BOB, None, None, None, None, None]


def test_apply_with_default_owner_fills_every_unmatched_row() -> None:
    code, target = apply_user_match(pl.Series(COLUMN), _table("queue:Support_Tier1"))
    assert code.to_list()[3:6] == ["xref_default_owner"] * 3
    assert target.to_list()[3:6] == [QUEUE] * 3
    assert target.to_list()[:3] == [JANE, JANE, BOB]


def test_the_default_owner_covers_owners_only() -> None:
    approver = OWNER.model_copy(update={"target": "Approver__c"})
    table = build_user_match(
        COLUMN,
        approver,
        FakeReader(USERS),
        target_org_id=ORG,
        default_owner="user:jane@northwind.example",
        built_at=NOW,
    )
    code, target = apply_user_match(pl.Series(COLUMN), table)
    assert code.to_list()[3:6] == ["xref_ambiguous", "xref_inactive", "xref_missing"]
    assert target.to_list()[3:6] == [None, None, None]


SCHEMA = Path(__file__).resolve().parents[1] / "fixtures" / "schema"


def _account(owner_takes: list[str]) -> ObjectDescribe:
    data = json.loads((SCHEMA / "account.json").read_bytes())
    for field in data["fields"]:
        if field["name"] == "OwnerId":
            field["referenceTo"] = owner_takes
    return parse_object_describe(json.dumps(data).encode())


def test_a_queue_cannot_be_the_default_owner_of_a_user_only_owner_field() -> None:
    by_queue = _table("queue:Support_Tier1")
    with pytest.raises(DefaultOwnerNotAllowedError):
        check_default_owner(by_queue, _account(["User"]))
    check_default_owner(by_queue, _account(["Group", "User"]))
    check_default_owner(_table("user:jane@northwind.example"), _account(["User"]))


def test_apply_without_a_table_leaves_rows_unchecked_and_new_values_not_in_table() -> None:
    code, _ = apply_user_match(pl.Series(["a@northwind.example", None]), None)
    assert code.to_list() == ["xref_unchecked", None]
    code, _ = apply_user_match(pl.Series(["brand.new@northwind.example"]), _table())
    assert code.to_list() == ["xref_not_in_table"]


def test_counts_match_the_board() -> None:
    counts = user_match_counts(pl.Series(COLUMN), _table())
    assert counts.matched_rows == 3
    assert counts.defaulted_rows == 0
    assert (counts.ambiguous_keys, counts.inactive_keys, counts.missing_keys) == (1, 1, 1)
    assert counts.unmatched_keys == 3
    with_default = user_match_counts(pl.Series(COLUMN), _table("user:jane@northwind.example"))
    assert with_default.defaulted_rows == 3


def test_table_round_trips_and_its_version_ignores_build_time() -> None:
    table = _table("user:jane@northwind.example")
    again = parse_user_match(user_match_bytes(table))
    assert again == table
    later = table.model_copy(update={"built_at": NOW + timedelta(hours=1)})
    assert later.version == table.version
    assert b"version" not in user_match_bytes(table)


def test_table_file_is_refused_when_it_does_not_fit() -> None:
    with pytest.raises((XrefTableError, ContractError)):
        parse_user_match(b'{"field": "OwnerId"}')
    with pytest.raises(XrefTableError):
        parse_user_match(b"[]")


def test_entries_must_be_consistent() -> None:
    with pytest.raises(ValueError, match="target"):
        UserMatchEntry(key="a", status=XrefStatus.MISSING, target_id=JANE)
    with pytest.raises(ValueError, match="once"):
        UserMatchTable(
            field="OwnerId",
            source_column="Owner Email",
            user_key=UserKey.EMAIL,
            target_org_id=ORG,
            entries=(
                UserMatchEntry(key="a", status=XrefStatus.MISSING),
                UserMatchEntry(key="a", status=XrefStatus.MISSING),
            ),
            built_at=NOW,
        )


def test_version_for_several_tables_is_stable() -> None:
    one, two = _table(), _table("user:jane@northwind.example")
    assert user_match_version([]) is None
    assert user_match_version([one]) == one.version
    assert user_match_version([one, two]) == user_match_version([two, one])
    assert user_match_version([one, two]) not in (one.version, two.version)


def test_pick_tables_takes_the_newest_that_fits() -> None:
    old = _table()
    new = old.model_copy(update={"built_at": NOW + timedelta(minutes=5)})
    other_default = _table("user:jane@northwind.example")
    picked = pick_tables([old, new, other_default], MAPPING, org_id=ORG)
    assert picked == {"ownerid": new}
    assert pick_tables([old], MAPPING, org_id="00DDn0000000OthAAA") == {}
    defaulted = MAPPING.model_copy(update={"default_owner": "user:jane@northwind.example"})
    assert pick_tables([old, other_default], defaulted) == {"ownerid": other_default}


def test_mapping_fields_and_fingerprint() -> None:
    assert user_match_fields(MAPPING) == (OWNER,)
    plain = Mapping.model_validate(
        {
            "mapping_id": "accounts",
            "object": "Account",
            "operation": "insert",
            "fields": [
                {"source": "Name", "target": "Name"},
                {"source": "Owner Email", "target": "OwnerId"},
            ],
        }
    )
    unset = plain.model_copy(update={"fields": [plain.fields[0], plain.fields[1].model_copy()]})
    assert mapping_sha256(plain) == mapping_sha256(unset)
    assert mapping_sha256(plain) != mapping_sha256(MAPPING)
    assert mapping_sha256(MAPPING) != mapping_sha256(
        MAPPING.model_copy(update={"default_owner": "queue:Support_Tier1"})
    )


def test_match_user_by_needs_a_column_and_no_lookup() -> None:
    with pytest.raises(ValueError, match="match_user_by"):
        Mapping.model_validate(
            {
                "mapping_id": "accounts",
                "object": "Account",
                "operation": "insert",
                "fields": [{"target": "OwnerId", "constant": "x", "match_user_by": "email"}],
            }
        )
    with pytest.raises(ValueError, match="default_owner"):
        Mapping.model_validate(
            {
                "mapping_id": "accounts",
                "object": "Account",
                "operation": "insert",
                "fields": [{"source": "Owner", "target": "OwnerId", "default_owner": "x"}],
            }
        )
