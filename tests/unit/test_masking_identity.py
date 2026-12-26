"""INT-141: the same person across objects (SPEC §8.4 steps 1 to 6, AC-05)."""

from __future__ import annotations

import stat
import sys
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.application.privacy import MaskingService
from dataloaderpp.core.masking import (
    FieldMasked,
    MaskDomainExhaustedError,
    MaskIdentityMissingError,
    MaskTruncationError,
    MemoryAllocations,
    NamePools,
    allocate_unique,
    canonical_key,
)
from dataloaderpp.core.masking_keys import MaskKey
from dataloaderpp.core.privacy_policy import FieldRule, FindingCode, Severity
from dataloaderpp.core.privacy_policy import check_coverage as coverage_of
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.fake_rows import name_pools
from dataloaderpp.engines.masking import mask_table
from dataloaderpp.infrastructure.masking_state import SqliteAllocationFiles
from tests.unit.test_masking_strategies import Setup, _policy

POOLS = name_pools()
KEY = MaskKey(b"k" * 32, "acme-q4-qa-v1")
TINY = NamePools(
    version="tiny",
    first_names=("Avery", "Blake"),
    last_names=("Stone",),
    streets=("1 Elm St",),
    cities=("Springfield",),
    postal_codes=("10001",),
)


def _rule(**values: Any) -> FieldRule:
    return FieldRule.model_validate({"classification": "direct_identifier"} | values)


KEEP = _rule(classification="non_sensitive", strategy="keep")


def _mask(
    tmp_path: Path,
    name: str,
    columns: dict[str, list[str | None]],
    plan: list[tuple[str, FieldRule]],
    *,
    identity: str | None,
    key: MaskKey = KEY,
    pools: NamePools = POOLS,
    **options: Any,
) -> tuple[pl.DataFrame, tuple[FieldMasked, ...]]:
    rows = len(next(iter(columns.values())))
    source = tmp_path / f"{name}-in.parquet"
    target = tmp_path / f"{name}-out.parquet"
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1))} | columns).write_parquet(source)
    _, fields, _ = mask_table(
        source, target, plan, key, pools, {}, identity_column=identity, object_name=name, **options
    )
    return pl.read_parquet(target), fields


def test_the_same_member_gets_the_same_made_up_values_in_every_object(tmp_path: Path) -> None:
    name = _rule(strategy="synthetic_full_name")
    mail = _rule(strategy="synthetic_email")
    contact, fields = _mask(
        tmp_path,
        "Contact",
        {
            "Key": ["M-1", "M-2", "M-3"],
            "Name": ["Ann Lee", "Ann Lee", "Raj Iyer"],
            "Email": ["ann@client.com", "ann.lee@client.com", "raj@client.com"],
        },
        [("Key", KEEP), ("Name", name), ("Email", mail)],
        identity="Key",
    )
    case, _ = _mask(
        tmp_path,
        "Case",
        {
            "Member": ["M-3", "M-1"],
            "SuppliedName": ["R. Iyer", "Ann Lee"],
            "SuppliedEmail": ["raj.iyer@client.com", "ann@client.com"],
        },
        [("Member", KEEP), ("SuppliedName", name), ("SuppliedEmail", mail)],
        identity="Member",
    )

    names = contact["Name"].to_list()
    assert names[0] != names[1]
    assert case["SuppliedName"].to_list() == [names[2], names[0]]
    assert case["SuppliedEmail"].to_list() == [contact["Email"][2], contact["Email"][0]]
    assert {f.field: f.scope for f in fields} == {"Key": None, "Name": "entity", "Email": "entity"}


def test_separate_project_keys_isolate_outputs(tmp_path: Path) -> None:
    columns: dict[str, list[str | None]] = {"Key": ["M-1"], "Email": ["ann@client.com"]}
    plan = [("Key", KEEP), ("Email", _rule(strategy="synthetic_email"))]
    first, _ = _mask(tmp_path, "a", columns, plan, identity="Key")
    other, _ = _mask(tmp_path, "b", columns, plan, identity="Key", key=MaskKey(b"q" * 32, "x"))
    assert first["Email"][0] != other["Email"][0]


def test_identity_keys_keep_case_and_leading_zeros() -> None:
    assert canonical_key(" LM-1 ") == "LM-1"
    assert canonical_key("007") != canonical_key("7")
    assert canonical_key("ab") != canonical_key("AB")
    assert canonical_key("e\u0301") == canonical_key("\u00e9")
    assert canonical_key("  ") is None
    assert canonical_key(None) is None


def test_keys_that_differ_only_by_spaces_are_one_member(tmp_path: Path) -> None:
    frame, _ = _mask(
        tmp_path,
        "Contact",
        {"Key": ["M-1", " M-1 ", "007", "7"], "First": ["Ann", "Annie", "Bo", "Bo"]},
        [("Key", KEEP), ("First", _rule(strategy="synthetic_username"))],
        identity="Key",
    )
    users = frame["First"].to_list()
    assert users[0] == users[1]
    assert users[2] != users[3]


def test_strict_mode_stops_on_a_value_without_an_identity_key(tmp_path: Path) -> None:
    columns: dict[str, list[str | None]] = {
        "Key": ["M-1", None, " "],
        "First": ["Ann-1", "Bo-2", "Cy-3"],
    }
    plan = [("Key", KEEP), ("First", _rule(strategy="synthetic_first_name"))]
    with pytest.raises(MaskIdentityMissingError, match="2 row"):
        _mask(tmp_path, "s", columns, plan, identity="Key")

    frame, fields = _mask(tmp_path, "d", columns, plan, identity="Key", strict=False)
    assert all(v not in {"Ann-1", "Bo-2", "Cy-3"} for v in frame["First"].to_list())
    assert fields[1].identity_missing == 2


def test_a_blank_value_stays_blank_even_with_a_key(tmp_path: Path) -> None:
    frame, _ = _mask(
        tmp_path,
        "c",
        {"Key": ["M-1", "M-2", None], "Phone": [None, "", None]},
        [("Key", KEEP), ("Phone", _rule(strategy="synthetic_phone"))],
        identity="Key",
    )
    assert frame["Phone"].to_list() == [None, "", None]


def test_value_scope_follows_the_value(tmp_path: Path) -> None:
    frame, fields = _mask(
        tmp_path,
        "c",
        {"Key": ["M-1", "M-2"], "City": ["Leesburg", "Leesburg"]},
        [("Key", KEEP), ("City", _rule(strategy="synthetic_city", scope="value"))],
        identity="Key",
    )
    assert frame["City"][0] == frame["City"][1]
    assert fields[1].scope == "value"


def test_tokens_always_follow_the_value_so_references_still_join(tmp_path: Path) -> None:
    token = _rule(
        classification="sensitive_identifier", strategy="deterministic_token", token_domain="member"
    )
    contact, _ = _mask(
        tmp_path, "Contact", {"Key": ["M-1", "M-2"]}, [("Key", token)], identity="Key"
    )
    case, _ = _mask(
        tmp_path,
        "Case",
        {"Ref": ["M-2", "M-1"], "Owner": ["x", "y"]},
        [("Ref", token), ("Owner", KEEP)],
        identity="Ref",
    )
    assert case["Ref"].to_list() == [contact["Key"][1], contact["Key"][0]]


# --- unique fields ---------------------------------------------------------------------------


def test_unique_values_handle_collisions_and_run_out(tmp_path: Path) -> None:
    rule = _rule(strategy="synthetic_first_name", unique=True, scope="value")
    given, fresh = allocate_unique(rule, ["a", "b"], KEY, TINY, MemoryAllocations(), field="F")
    assert sorted(given.values()) == ["Avery", "Blake"]
    assert fresh == 2
    with pytest.raises(MaskDomainExhaustedError, match="3 distinct"):
        allocate_unique(rule, ["a", "b", "c"], KEY, TINY, MemoryAllocations(), field="F")


def test_unique_phones_run_out_past_the_fictional_range() -> None:
    rule = _rule(strategy="synthetic_phone", unique=True, scope="value")
    given, _ = allocate_unique(
        rule, [str(n) for n in range(300)], KEY, POOLS, MemoryAllocations(), field="P"
    )
    assert len(set(given.values())) == 300
    with pytest.raises(MaskDomainExhaustedError):
        allocate_unique(
            rule, [str(n) for n in range(1700)], KEY, POOLS, MemoryAllocations(), field="P"
        )


def test_kept_allocations_hold_across_runs(tmp_path: Path) -> None:
    files = SqliteAllocationFiles(tmp_path / "data")
    rule = _rule(strategy="synthetic_username", unique=True, scope="value")
    with files.open("cl_acme", "acme-q4-qa-v1") as store:
        first, fresh = allocate_unique(rule, ["ann", "bo"], KEY, POOLS, store, field="U")
    assert fresh == 2
    with files.open("cl_acme", "acme-q4-qa-v1") as store:
        second, fresh = allocate_unique(rule, ["bo", "cy"], KEY, POOLS, store, field="U")
    assert fresh == 1
    assert second["bo"] == first["bo"]
    assert second["cy"] not in first.values()
    with files.open("cl_acme", "acme-q4-qa-v2") as store:
        assert store.lookup("synthetic_username", ["x"]) == {}


def test_the_allocation_file_holds_no_value_and_is_owner_only(tmp_path: Path) -> None:
    files = SqliteAllocationFiles(tmp_path / "data")
    rule = _rule(strategy="synthetic_username", unique=True, scope="value")
    with files.open("cl_acme", "ns") as store:
        allocate_unique(rule, ["ann.lee@client.com"], KEY, POOLS, store, field="U")
    path = files.path("cl_acme")
    assert b"ann.lee" not in path.read_bytes()
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    with pytest.raises(ValueError, match="client id"):
        files.path("../x")


def test_unique_values_follow_the_member_too(tmp_path: Path) -> None:
    frame, fields = _mask(
        tmp_path,
        "c",
        {"Key": ["M-1", "M-1", "M-2"], "Email": ["a@x.com", "b@x.com", "a@x.com"]},
        [("Key", KEEP), ("Email", _rule(strategy="synthetic_email", unique=True))],
        identity="Key",
    )
    emails = frame["Email"].to_list()
    assert emails[0] == emails[1] != emails[2]
    assert fields[1].allocated == 2


# --- lengths and record IDs ------------------------------------------------------------------


def test_a_made_up_value_too_long_for_its_field_stops_the_run(tmp_path: Path) -> None:
    with pytest.raises(MaskTruncationError, match="Email"):
        _mask(
            tmp_path,
            "c",
            {"Email": ["ann@client.com"]},
            [("Email", _rule(strategy="synthetic_email"))],
            identity=None,
            lengths={"email": 10},
        )
    assert not (tmp_path / "c-out.parquet").exists()
    frame, _ = _mask(
        tmp_path,
        "ok",
        {"Email": ["ann@client.com"], "Long": ["x" * 50]},
        [("Email", _rule(strategy="synthetic_email")), ("Long", KEEP)],
        identity=None,
        lengths={"email": 80, "long": 10},
    )
    assert frame.height == 1


def test_coverage_warns_about_kept_source_record_ids() -> None:
    policy = _policy(unknown_field_action="drop")
    rules = policy.model_dump()
    rules["objects"]["Contact"]["fields"]["AccountId"] = {
        "classification": "approved_business_attribute",
        "strategy": "keep",
    }
    policy = type(policy).model_validate(rules)
    describe = ObjectDescribe.model_validate(
        {
            "name": "Contact",
            "label": "Contact",
            "fields": [
                FieldInfo.model_validate(
                    {"name": "AccountId", "label": "Account", "type": "reference"}
                ).model_dump()
            ],
        }
    )
    report = coverage_of(policy, "Contact", ["AccountId"], describe=describe)
    found = [f for f in report.findings if f.code is FindingCode.SOURCE_RECORD_ID]
    assert found
    assert found[0].severity is Severity.WARNING


# --- the service -----------------------------------------------------------------------------


def test_the_service_keeps_allocations_and_checks_lengths(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    try:
        files = SqliteAllocationFiles(tmp_path / "data")
        service = MaskingService(
            setup.workspaces, setup.store, setup.keys, allocations=files, pools=lambda: POOLS
        )
        policy = _policy()
        rules = policy.model_dump()
        rules["objects"]["Contact"]["fields"]["Email"]["unique"] = True
        policy = type(policy).model_validate(rules)
        covered = setup.covered(policy)
        args = (setup.workspace.id, setup.table.id, policy, "Contact")
        run = service.run(
            *args,
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )
        email = {f.field: f for f in run.summary.fields}["Email"]
        assert email.scope == "entity"
        assert email.allocated == 2
        assert files.path(setup.client.id).exists()
        again = service.run(
            *args,
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )
        assert {f.field: f for f in again.summary.fields}["Email"].allocated == 0
        assert again.table.sha256 == run.table.sha256
        describe = ObjectDescribe.model_validate(
            {
                "name": "Contact",
                "label": "Contact",
                "fields": [{"name": "Email", "label": "Email", "type": "email", "length": 8}],
            }
        )
        with pytest.raises(MaskTruncationError):
            service.run(
                *args,
                coverage_artifact_id=covered,
                fixtures=setup.fixtures,
                describe=describe,
                active_client=setup.client.id,
            )
    finally:
        setup.registry_store.close()
