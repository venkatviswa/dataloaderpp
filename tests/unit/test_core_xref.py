"""INT-030: translation table contracts, overrides file and default owner setting
(XREF-01, XREF-03, XREF-05, CLI-15, DEC-12)."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.xref import (
    DEFAULT_OWNER_SETTING,
    MAX_OVERRIDES_BYTES,
    DefaultOwner,
    MatchMethod,
    ReferenceType,
    TranslationStaleError,
    TranslationTable,
    UserKey,
    UsernameRule,
    XrefEntry,
    XrefOverridesTooLargeError,
    XrefStatus,
    XrefTableError,
    default_owner_from_settings,
    overrides_json_schema,
    overrides_sha256,
    parse_default_owner,
    parse_overrides,
    parse_table,
    require_current,
    table_bytes,
    translation_version,
)

SRC_BINDING = "bind_" + "1" * 32
TGT_BINDING = "bind_" + "2" * 32
OTHER_BINDING = "bind_" + "3" * 32
ORG = "00DDn0000000TgtAAA"
SCHEMA_A = "a" * 64
SCHEMA_B = "b" * 64
NOW = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)

U_SRC1 = "005Dn0000000Sr1AAA"
U_SRC2 = "005Dn0000000Sr2AAA"
U_TGT1 = "005Dn0000000Tg1AAA"


def _entry(source: str, target: str | None, status: XrefStatus) -> XrefEntry:
    return XrefEntry(
        source_id=source,
        source_key="jane@acme.example",
        target_id=target,
        match_method=MatchMethod.USERNAME,
        status=status,
    )


def _table(**changes: object) -> TranslationTable:
    data: dict[str, object] = {
        "reference_type": ReferenceType.USER,
        "source_binding_id": SRC_BINDING,
        "target_binding_id": TGT_BINDING,
        "target_org_id": ORG,
        "target_schema": SCHEMA_A,
        "user_key": UserKey.USERNAME,
        "entries": (
            _entry(U_SRC2, None, XrefStatus.MISSING),
            _entry(U_SRC1, U_TGT1, XrefStatus.MATCHED),
        ),
        "built_at": NOW,
    }
    data.update(changes)
    return TranslationTable.model_validate(data)


# Table and version


def test_version_ignores_build_time_and_entry_order() -> None:
    first = _table()
    later = _table(built_at=NOW + timedelta(hours=3))
    swapped = _table(entries=tuple(reversed(first.entries)))
    assert first.version == later.version == swapped.version
    assert first.version.startswith("xref-")
    assert len(first.version) == len("xref-") + 16
    assert [entry.source_id for entry in first.entries] == [U_SRC1, U_SRC2]


@pytest.mark.parametrize(
    "change",
    [
        {"target_binding_id": OTHER_BINDING},
        {"source_binding_id": OTHER_BINDING},
        {"target_schema": SCHEMA_B},
        {"overrides_sha256": "c" * 64},
        {"username_rule": UsernameRule(target_suffix=".uat")},
        {"entries": (_entry(U_SRC1, U_TGT1, XrefStatus.MATCHED),)},
    ],
)
def test_version_changes_with_anything_bound(change: dict[str, object]) -> None:
    assert _table(**change).version != _table().version


def test_entries_are_unique_by_source_id() -> None:
    with pytest.raises(ContractError):
        _table(
            entries=(
                _entry(U_SRC1, U_TGT1, XrefStatus.MATCHED),
                _entry(U_SRC1, None, XrefStatus.MISSING),
            )
        )


def test_a_matched_entry_needs_a_target_and_a_missing_one_has_none() -> None:
    with pytest.raises(ContractError):
        _table(entries=(_entry(U_SRC1, None, XrefStatus.MATCHED),))
    with pytest.raises(ContractError):
        _table(entries=(_entry(U_SRC1, U_TGT1, XrefStatus.MISSING),))


def test_table_round_trips_and_refuses_bad_bytes() -> None:
    table = _table()
    raw = table_bytes(table)
    assert table_bytes(parse_table(raw)) == raw
    assert parse_table(raw).version == table.version
    with pytest.raises(XrefTableError):
        parse_table(b"not json")
    with pytest.raises(ContractError):
        parse_table(json.dumps({"reference_type": "user"}).encode())


def test_translation_version_covers_every_table() -> None:
    users = _table()
    queues = _table(reference_type=ReferenceType.QUEUE, user_key=None, entries=())
    assert translation_version([]) is None
    both = translation_version([users, queues])
    assert both == translation_version([queues, users])
    assert both is not None
    assert both.startswith("xref-")
    assert both != translation_version([users])


def test_require_current_refuses_a_rebound_or_refreshed_target() -> None:
    tables = [_table()]
    require_current(tables, target_binding_id=TGT_BINDING, target_schema=SCHEMA_A)
    with pytest.raises(TranslationStaleError) as rebound:
        require_current(tables, target_binding_id=OTHER_BINDING, target_schema=SCHEMA_A)
    with pytest.raises(TranslationStaleError):
        require_current(tables, target_binding_id=TGT_BINDING, target_schema=SCHEMA_B)
    assert TGT_BINDING not in str(rebound.value)
    assert rebound.value.code == "translation_stale"


# Username rule


@pytest.mark.parametrize(
    ("rule", "username", "expected"),
    [
        (UsernameRule(), "jane@acme.example", "jane@acme.example"),
        (UsernameRule(target_suffix=".uat"), "jane@acme.example", "jane@acme.example.uat"),
        (
            UsernameRule(source_suffix=".dev", target_suffix=".uat"),
            "jane@acme.example.DEV",
            "jane@acme.example.uat",
        ),
        (UsernameRule(source_suffix=".dev"), "jane@acme.example", "jane@acme.example"),
    ],
)
def test_username_rule(rule: UsernameRule, username: str, expected: str) -> None:
    assert rule.apply(username) == expected


def test_username_rule_refuses_odd_suffixes() -> None:
    with pytest.raises(ContractError):
        UsernameRule.model_validate({"target_suffix": "has space"})


# Overrides file

OVERRIDES = {
    "version": 1,
    "overrides": [
        {"reference_type": "user", "source_key": "gone@acme.example", "target_key": "kim@acme.uat"},
        {"reference_type": "record_type", "source_key": "Account.Old", "action": "exclude"},
    ],
}


def test_overrides_parse_and_hash() -> None:
    overrides = parse_overrides(json.dumps(OVERRIDES).encode())
    assert len(overrides.overrides) == 2
    assert overrides.overrides[1].target_key is None
    assert overrides_sha256(overrides) == overrides_sha256(parse_overrides(json.dumps(OVERRIDES)))


@pytest.mark.parametrize(
    "bad",
    [
        {"version": 2, "overrides": []},
        {"version": 1, "overrides": [{"reference_type": "user", "source_key": "a"}]},
        {
            "version": 1,
            "overrides": [
                {
                    "reference_type": "user",
                    "source_key": "a",
                    "action": "exclude",
                    "target_key": "b",
                }
            ],
        },
        {
            "version": 1,
            "overrides": [
                {"reference_type": "user", "source_key": "A@x", "target_key": "b"},
                {"reference_type": "user", "source_key": "a@X", "action": "exclude"},
            ],
        },
        {"version": 1, "overrides": [{"reference_type": "pricebook_entry", "source_key": "a"}]},
        {"version": 1, "overrides": [], "extra": True},
    ],
)
def test_overrides_refuse_bad_shapes(bad: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        parse_overrides(json.dumps(bad).encode())


def test_overrides_refuse_duplicate_keys_non_json_and_huge_files() -> None:
    with pytest.raises(ContractError):
        parse_overrides(b'{"version": 1, "version": 1, "overrides": []}')
    with pytest.raises(ContractError):
        parse_overrides(b"[1]")
    with pytest.raises(XrefOverridesTooLargeError):
        parse_overrides(b" " * (MAX_OVERRIDES_BYTES + 1))


def test_overrides_schema_refuses_unknown_fields() -> None:
    schema = overrides_json_schema()
    assert schema["$schema"].startswith("https://json-schema.org/")
    assert schema["additionalProperties"] is False


# Default owner (DEC-12)


def test_default_owner_setting_reads_a_user_or_a_queue() -> None:
    assert parse_default_owner("user:kim@acme.uat") == DefaultOwner(
        reference_type=ReferenceType.USER, key="kim@acme.uat"
    )
    assert parse_default_owner("queue:Support_Tier1") == DefaultOwner(
        reference_type=ReferenceType.QUEUE, key="Support_Tier1"
    )
    pairs = [("load.all_or_none", "false"), (DEFAULT_OWNER_SETTING, "queue:Support_Tier1")]
    assert default_owner_from_settings(pairs) == parse_default_owner("queue:Support_Tier1")
    assert default_owner_from_settings([("load.all_or_none", "false")]) is None
    assert default_owner_from_settings([(DEFAULT_OWNER_SETTING, "")]) is None


@pytest.mark.parametrize("bad", ["kim@acme.uat", "record_type:Account.X", "user:", "queue:a b"])
def test_default_owner_setting_refuses_anything_else(bad: str) -> None:
    with pytest.raises(ContractError):
        parse_default_owner(bad)
