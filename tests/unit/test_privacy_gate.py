"""INT-142: the privacy gate and its redacted evidence report (SPEC §8.6)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.application.privacy import (
    APPROVAL_STEP,
    GATE_STEP,
    PrivacyGateService,
)
from dataloaderpp.core.masking import FixtureSet, NamePools
from dataloaderpp.core.privacy import Candidate, FieldDetection, FieldSensitivity, SensitiveCategory
from dataloaderpp.core.privacy_gate import (
    GateBlockedError,
    GateCheck,
    GateFinding,
    GateReviewRequiredError,
    GateSeverity,
    GateStaleError,
    GateState,
)
from dataloaderpp.core.privacy_policy import FieldRule, MaskingPolicy
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.masking import mask_table
from dataloaderpp.engines.privacy_gate import verify_masked
from tests.unit.test_masking_identity import KEY, POOLS
from tests.unit.test_masking_strategies import POOLS as SERVICE_POOLS
from tests.unit.test_masking_strategies import Setup, _policy

FIRST = POOLS.first_names[0]
LAST = POOLS.last_names[0]


def _rule(**values: Any) -> FieldRule:
    return FieldRule.model_validate({"classification": "direct_identifier"} | values)


KEEP = _rule(classification="non_sensitive", strategy="keep")


def _parquet(path: Path, columns: dict[str, list[str | None]]) -> Path:
    rows = len(next(iter(columns.values())))
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1))} | columns).write_parquet(path)
    return path


def _gate(
    tmp_path: Path,
    before: dict[str, list[str | None]],
    after: dict[str, list[str | None]],
    plan: list[tuple[str, FieldRule]],
    *,
    identity: str | None = None,
    kept: dict[str, FieldDetection] | None = None,
    fixtures: dict[str, FixtureSet] | None = None,
    pools: NamePools = POOLS,
) -> tuple[GateFinding, ...]:
    _, findings = verify_masked(
        _parquet(tmp_path / "before.parquet", before),
        _parquet(tmp_path / "after.parquet", after),
        plan,
        pools,
        fixtures or {},
        identity_column=identity,
        kept=kept or {},
    )
    return findings


def _blocks(findings: tuple[GateFinding, ...]) -> set[tuple[GateCheck, str | None]]:
    return {(f.check, f.field) for f in findings if f.severity is GateSeverity.BLOCK}


def test_a_table_masked_by_the_policy_passes(tmp_path: Path) -> None:
    plan = [
        ("Key", KEEP),
        ("First", _rule(strategy="synthetic_first_name")),
        ("Full", _rule(strategy="synthetic_full_name")),
        ("Email", _rule(strategy="synthetic_email", unique=True)),
        ("Phone", _rule(strategy="synthetic_phone")),
        ("User", _rule(strategy="synthetic_username")),
        (
            "Ref",
            _rule(
                classification="sensitive_identifier",
                strategy="deterministic_token",
                token_domain="m",
            ),
        ),
        (
            "Born",
            _rule(
                classification="quasi_identifier",
                strategy="date_shift",
                offset_days_min=1,
                offset_days_max=9,
            ),
        ),
        (
            "Year",
            _rule(classification="quasi_identifier", strategy="generalize", granularity="year"),
        ),
        (
            "Income",
            _rule(classification="sensitive_attribute", strategy="bucket", bucket_size=1000),
        ),
        ("Note", _rule(classification="unstructured_sensitive", strategy="redact")),
        ("Gone", _rule(strategy="drop")),
    ]
    source = _parquet(
        tmp_path / "in.parquet",
        {
            "Key": ["M-1", "M-2", "M-1"],
            "First": ["Ann", "Raj", "Ann"],
            "Full": ["Ann Lee", "Raj Iyer", "Ann Lee"],
            "Email": ["ann@client.com", "raj@client.com", "ann@client.com"],
            "Phone": ["703-555-1234", None, "703-555-1234"],
            "User": ["alee", "riyer", "alee"],
            "Ref": ["M-1", "M-2", "M-1"],
            "Born": ["1980-02-03", "1975-11-30", "1980-02-03"],
            "Year": ["1980-02-03", "1975-11-30", None],
            "Income": ["52310", "71000.5", "x"],
            "Note": ["call later", "", None],
            "Gone": ["a", "b", "c"],
        },
    )
    target = tmp_path / "out.parquet"
    mask_table(source, target, plan, KEY, POOLS, {}, identity_column="Key", object_name="Contact")
    _, findings = verify_masked(source, target, plan, POOLS, {}, identity_column="Key", kept={})
    assert _blocks(findings) == set()
    assert not [f for f in findings if f.severity is GateSeverity.REVIEW]


def test_a_value_equal_to_its_source_blocks_unless_it_was_already_safe(tmp_path: Path) -> None:
    findings = _gate(
        tmp_path,
        {
            "Email": ["ann@client.com", "ann.lee.abcdef@example.invalid"],
            "Phone": ["(212) 555-0101", "x"],
        },
        {
            "Email": ["ann@client.com", "ann.lee.abcdef@example.invalid"],
            "Phone": ["(212) 555-0101", "(212) 555-0102"],
        },
        [
            ("Email", _rule(strategy="synthetic_email")),
            ("Phone", _rule(strategy="synthetic_phone")),
        ],
    )
    blocking = [f for f in findings if f.severity is GateSeverity.BLOCK]
    assert {(f.check, f.field, f.count) for f in blocking} == {
        (GateCheck.CARRY_OVER, "Email", 1),
        (GateCheck.OUTPUT_SHAPE, "Email", 1),
    }


def test_two_original_name_values_in_one_row_block(tmp_path: Path) -> None:
    plan = [
        ("First", _rule(strategy="synthetic_first_name")),
        ("Last", _rule(strategy="synthetic_last_name")),
    ]
    one = _gate(
        tmp_path, {"First": [FIRST], "Last": ["Zed"]}, {"First": [FIRST], "Last": [LAST]}, plan
    )
    assert _blocks(one) == set()
    assert [f.severity for f in one if f.check is GateCheck.CARRY_OVER] == [GateSeverity.INFO]

    both = _gate(
        tmp_path, {"First": [FIRST], "Last": [LAST]}, {"First": [FIRST], "Last": [LAST]}, plan
    )
    assert (GateCheck.CARRY_OVER, None) in _blocks(both)


def test_values_that_dont_look_made_up_block(tmp_path: Path) -> None:
    findings = _gate(
        tmp_path,
        {"First": ["Ann"], "Phone": ["1"], "Ref": ["M-1"], "User": ["al"], "Full": ["A B"]},
        {
            "First": ["Zzzq"],
            "Phone": ["(212) 555-0200"],
            "Ref": ["M-1-token"],
            "User": ["al"],
            "Full": [FIRST],
        },
        [
            ("First", _rule(strategy="synthetic_first_name")),
            ("Phone", _rule(strategy="synthetic_phone")),
            (
                "Ref",
                _rule(
                    classification="sensitive_identifier",
                    strategy="deterministic_token",
                    token_domain="m",
                ),
            ),
            ("User", _rule(strategy="synthetic_username")),
            ("Full", _rule(strategy="synthetic_full_name")),
        ],
    )
    shapes = {f for c, f in _blocks(findings) if c is GateCheck.OUTPUT_SHAPE}
    assert shapes == {"First", "Phone", "Ref", "User", "Full"}


def test_fixtures_and_redaction_are_checked(tmp_path: Path) -> None:
    fixtures = {
        "ssn": FixtureSet(set_id="ssn", subtype="ssn", approved=True, values=("900-00-0001",))
    }
    findings = _gate(
        tmp_path,
        {"SSN": ["S-1", "900-00-0001"], "Note": ["a", "b"]},
        {"SSN": ["900-00-0002", "900-00-0001"], "Note": ["[REDACTED]", "b"]},
        [
            (
                "SSN",
                _rule(
                    classification="government_identifier",
                    strategy="approved_test_fixture",
                    fixture_set="ssn",
                ),
            ),
            ("Note", _rule(classification="unstructured_sensitive", strategy="redact")),
        ],
        fixtures=fixtures,
    )
    assert _blocks(findings) == {
        (GateCheck.OUTPUT_SHAPE, "SSN"),
        (GateCheck.OUTPUT_SHAPE, "Note"),
        (GateCheck.CARRY_OVER, "Note"),
    }


def test_missing_extra_and_emptied_fields_block(tmp_path: Path) -> None:
    findings = _gate(
        tmp_path,
        {"First": ["Ann", "Bo"], "Gone": ["x", "y"], "Null": ["a", "b"], "Last": ["Lee", "Ng"]},
        {"First": [FIRST, None], "Gone": ["x", "y"], "Null": ["a", None]},
        [
            ("First", _rule(strategy="synthetic_first_name")),
            ("Gone", _rule(strategy="drop")),
            ("Null", _rule(strategy="null")),
            ("Last", _rule(strategy="synthetic_last_name")),
        ],
    )
    assert _blocks(findings) == {
        (GateCheck.EXECUTION, "Gone"),
        (GateCheck.EXECUTION, "Last"),
        (GateCheck.EXECUTION, "First"),
        (GateCheck.OUTPUT_SHAPE, "Null"),
    }


def test_a_row_count_that_differs_blocks(tmp_path: Path) -> None:
    _parquet(tmp_path / "before.parquet", {"First": ["Ann", "Bo"]})
    pl.DataFrame({LINEAGE_COLUMN: [1], "First": [FIRST]}).write_parquet(tmp_path / "after.parquet")
    _, findings = verify_masked(
        tmp_path / "before.parquet",
        tmp_path / "after.parquet",
        [("First", _rule(strategy="synthetic_first_name"))],
        POOLS,
        {},
        identity_column=None,
        kept={},
    )
    assert (GateCheck.EXECUTION, None) in _blocks(findings)


def test_repeats_in_unique_fields_and_split_members_block(tmp_path: Path) -> None:
    findings = _gate(
        tmp_path,
        {
            "Key": ["M-1", "M-1", "M-2"],
            "Email": ["a@x.com", "a@x.com", "b@x.com"],
            "First": ["A", "A", "B"],
        },
        {
            "Key": ["M-1", "M-1", "M-2"],
            "Email": ["ann.lee.abcdef@example.invalid"] * 3,
            "First": [POOLS.first_names[0], POOLS.first_names[1], POOLS.first_names[2]],
        },
        [
            ("Key", KEEP),
            ("Email", _rule(strategy="synthetic_email", unique=True, scope="value")),
            ("First", _rule(strategy="synthetic_first_name")),
        ],
        identity="Key",
    )
    assert _blocks(findings) == {(GateCheck.UNIQUENESS, "Email"), (GateCheck.CONSISTENCY, "First")}


def test_generalization_is_recomputed_and_zip3_goes_to_review(tmp_path: Path) -> None:
    findings = _gate(
        tmp_path,
        {"Zip": ["20176", "20176-1234", "bad"], "Age": ["34", "95", "7"]},
        {"Zip": ["201", "201", None], "Age": ["30-34", "90+", "0-9"]},
        [
            (
                "Zip",
                _rule(classification="quasi_identifier", strategy="generalize", granularity="zip3"),
            ),
            (
                "Age",
                _rule(
                    classification="quasi_identifier",
                    strategy="generalize",
                    granularity="age_band_5",
                ),
            ),
        ],
    )
    assert _blocks(findings) == {(GateCheck.OUTPUT_SHAPE, "Age")}
    assert [f.field for f in findings if f.severity is GateSeverity.REVIEW] == ["Zip"]


def _detection(field: str, category: SensitiveCategory, *, marked: bool = False) -> FieldDetection:
    return FieldDetection(
        field_id=field,
        scanned_count=2,
        candidates=(
            Candidate(
                category=category,
                detector_id=f"core.{category.value}",
                detector_version="1",
                confidence=0.9,
                name_match=False,
                match_count=2,
                scanned_count=2,
            ),
        ),
        org=FieldSensitivity(field=field, level="Restricted") if marked else None,
    )


def test_kept_fields_that_still_look_sensitive(tmp_path: Path) -> None:
    findings = _gate(
        tmp_path,
        {"Code": ["a", "b"], "Owner": ["c", "d"]},
        {"Code": ["a", "b"], "Owner": ["c", "d"]},
        [("Code", KEEP), ("Owner", KEEP)],
        kept={
            "Code": _detection("Code", SensitiveCategory.SSN),
            "Owner": _detection("Owner", SensitiveCategory.NAME, marked=True),
        },
    )
    assert _blocks(findings) == {(GateCheck.KEPT_FIELDS, "Code")}
    review = [f for f in findings if f.severity is GateSeverity.REVIEW]
    assert {f.field for f in review} == {"Owner"}
    assert len(review) == 2


# --- the service -----------------------------------------------------------------------------


@pytest.fixture
def setup(tmp_path: Path) -> Any:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def _masked(setup: Setup, policy: MaskingPolicy | None = None) -> tuple[str, str]:
    policy = policy or setup.policy
    covered = setup.covered(policy)
    run = setup.masking.run(
        setup.workspace.id,
        setup.table.id,
        policy,
        "Contact",
        coverage_artifact_id=covered,
        fixtures=setup.fixtures,
        active_client=setup.client.id,
    )
    return run.table.id, covered


def _service(setup: Setup) -> PrivacyGateService:
    return PrivacyGateService(
        setup.workspaces, setup.store, pools=lambda: SERVICE_POOLS, logger=setup.logger
    )


def test_the_gate_verifies_freezes_and_voids(setup: Setup) -> None:
    gate = _service(setup)
    masked, covered = _masked(setup)
    client = setup.client.id
    assert gate.status(setup.workspace.id, masked, setup.policy, active_client=client).state is (
        GateState.MASKED_UNVERIFIED
    )
    run = gate.verify(
        setup.workspace.id,
        masked,
        setup.policy,
        "Contact",
        coverage_artifact_id=covered,
        fixtures=setup.fixtures,
        active_client=client,
    )
    assert run.report.state is GateState.VERIFIED, run.report.findings
    assert run.artifact.step_version == GATE_STEP
    assert run.artifact.parent_id == masked
    assert run.report.categories["direct_identifier"] == 2
    assert {f.field: f.status for f in run.report.fields}["Notes__c"] == "dropped"
    assert gate.status(setup.workspace.id, masked, setup.policy, active_client=client).state is (
        GateState.VERIFIED
    )

    approval = gate.approve(
        setup.workspace.id, run.artifact.id, setup.policy, reviewer="QA lead", active_client=client
    )
    assert approval.masked_sha256 == run.report.masked_sha256
    stored = [
        a
        for a in setup.workspaces.list_artifacts(setup.workspace.id, active_client=client)
        if a.step_version == APPROVAL_STEP
    ]
    assert len(stored) == 1
    status = gate.status(setup.workspace.id, masked, setup.policy, active_client=client)
    assert status.state is GateState.MASKED_APPROVED

    changed = _policy(policy_version=2)
    assert gate.status(setup.workspace.id, masked, changed, active_client=client).state is (
        GateState.VOIDED
    )
    path = setup.workspaces.artifact_path(setup.workspace.id, masked, active_client=client)
    path.chmod(0o600)
    path.write_bytes(path.read_bytes() + b"\n")
    assert gate.status(setup.workspace.id, masked, setup.policy, active_client=client).state is (
        GateState.VOIDED
    )

    log = setup.stream.getvalue()
    assert "privacy.gate.checked" in log
    assert "privacy.gate.approved" in log
    for value in ("Ann", "ann@client.com", "S-111-A", "1980-02-03", "LM-1"):
        assert value not in log
        body = setup.workspaces.read_artifact(
            setup.workspace.id, run.artifact.id, active_client=client
        )
        assert value.encode() not in body


def test_a_changed_table_blocks_the_gate_and_the_approval(setup: Setup) -> None:
    gate = _service(setup)
    masked, covered = _masked(setup)
    client = setup.client.id
    run = gate.verify(
        setup.workspace.id,
        masked,
        setup.policy,
        "Contact",
        coverage_artifact_id=covered,
        fixtures=setup.fixtures,
        active_client=client,
    )
    path = setup.workspaces.artifact_path(setup.workspace.id, masked, active_client=client)
    path.chmod(0o600)
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(GateStaleError, match="masked table"):
        gate.approve(
            setup.workspace.id, run.artifact.id, setup.policy, reviewer="QA", active_client=client
        )
    again = gate.verify(
        setup.workspace.id,
        masked,
        setup.policy,
        "Contact",
        coverage_artifact_id=covered,
        fixtures=setup.fixtures,
        active_client=client,
    )
    assert again.report.state is GateState.BLOCKED
    assert [f.check for f in again.report.blocking()] == [GateCheck.CHECKSUM]
    with pytest.raises(GateBlockedError):
        gate.approve(
            setup.workspace.id, again.artifact.id, setup.policy, reviewer="QA", active_client=client
        )


def test_review_findings_need_the_reviewers_confirmation(setup: Setup) -> None:
    rules = setup.policy.model_dump()
    rules["objects"]["Contact"]["fields"]["Notes__c"] = {
        "classification": "unstructured_sensitive",
        "strategy": "keep",
        "approved_free_text": True,
    }
    policy = MaskingPolicy.model_validate(rules)
    gate = _service(setup)
    masked, covered = _masked(setup, policy)
    client = setup.client.id
    run = gate.verify(
        setup.workspace.id,
        masked,
        policy,
        "Contact",
        coverage_artifact_id=covered,
        fixtures=setup.fixtures,
        active_client=client,
    )
    assert run.report.state is GateState.VERIFIED
    assert {f.field for f in run.report.to_review()} == {"Notes__c"}
    with pytest.raises(GateReviewRequiredError):
        gate.approve(
            setup.workspace.id, run.artifact.id, policy, reviewer="QA", active_client=client
        )
    approval = gate.approve(
        setup.workspace.id,
        run.artifact.id,
        policy,
        reviewer="QA",
        reviewed=True,
        active_client=client,
    )
    assert approval.reviewed == len(run.report.to_review())
