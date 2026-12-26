"""Masking policy files and the coverage check (INT-138, PRV-04, PRV-06, SPEC §8.5).
Made-up fields and values only."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.privacy import (
    COVERAGE_STEP,
    MAX_POLICY_BYTES,
    CoverageService,
    DetectionService,
    ScanNotForTableError,
    parse_policy,
    policy_text,
)
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.privacy import (
    Candidate,
    DetectionReport,
    FieldDetection,
    FieldSensitivity,
    SensitiveCategory,
)
from dataloaderpp.core.privacy_policy import (
    CoverageSource,
    FieldRule,
    FindingCode,
    MaskingPolicy,
    PolicyClassification,
    PolicyInvalidError,
    PolicyMode,
    Severity,
    Strategy,
    check_coverage,
)
from dataloaderpp.core.profiling import ProfileNotATableError
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

POLICY_TOML = """
schema_version = 1
policy_id = "crm-sandbox"
policy_version = 1
mode = "strict_sandbox"
identity_namespace = "acme-q4-qa-v1"
key_ref = "workspace-keyring/qa-mask-v1"
unknown_field_action = "block"
free_text_default = "drop"
allow_raw_export = false

[objects.Contact]
identity_key = "Legacy_Key__c"

[objects.Contact.fields.Legacy_Key__c]
classification = "sensitive_identifier"
strategy = "deterministic_token"
token_domain = "member"
unique = true

[objects.Contact.fields.FirstName]
classification = "direct_identifier"
strategy = "synthetic_first_name"

[objects.Contact.fields.Email]
classification = "direct_identifier"
strategy = "synthetic_email"
domain = "example.invalid"

[objects.Contact.fields.Birthdate]
classification = "quasi_identifier"
strategy = "date_shift"
offset_days_min = -90
offset_days_max = 90

[objects.Contact.fields.Description]
classification = "unstructured_sensitive"
strategy = "drop"

[objects.Contact.fields.Status__c]
classification = "approved_business_attribute"
strategy = "keep"
"""


def _policy(**changes: Any) -> MaskingPolicy:
    base = parse_policy(POLICY_TOML)
    return MaskingPolicy.model_validate(base.model_dump() | changes)


def _rule(**values: Any) -> FieldRule:
    return FieldRule.model_validate(values)


def _field(name: str, **values: Any) -> FieldInfo:
    return FieldInfo.model_validate({"name": name, "label": name, "type": "string"} | values)


# --- the policy file ------------------------------------------------------------------------


def test_the_spec_style_policy_reads_from_toml() -> None:
    policy = parse_policy(POLICY_TOML)
    contact = policy.rules_for("contact")
    assert contact is not None
    assert contact.identity_key == "Legacy_Key__c"
    assert contact.fields["Email"].strategy is Strategy.SYNTHETIC_EMAIL
    assert policy.mode is PolicyMode.STRICT_SANDBOX


def test_writing_and_reading_back_gives_the_same_policy() -> None:
    policy = parse_policy(POLICY_TOML)
    text = policy_text(policy)
    assert parse_policy(text) == policy
    assert "on_exhaustion" not in text
    assert "approved_sink" not in text


def test_the_fingerprint_changes_with_any_edit() -> None:
    policy = parse_policy(POLICY_TOML)
    assert policy.fingerprint() == parse_policy(policy_text(policy)).fingerprint()
    assert _policy(policy_version=2).fingerprint() != policy.fingerprint()


def test_broken_toml_names_the_line_only() -> None:
    with pytest.raises(PolicyInvalidError, match=r"isn't valid TOML \(line 2\)"):
        parse_policy('policy_id = "a"\nkey_ref = secret-value-here\n')


def test_a_rule_problem_names_where_but_no_value() -> None:
    text = POLICY_TOML.replace('token_domain = "member"\n', "")
    with pytest.raises(PolicyInvalidError) as caught:
        parse_policy(text)
    message = str(caught.value)
    assert "objects.Contact.fields.Legacy_Key__c" in message
    assert "token_domain" in message


def test_a_large_file_is_refused() -> None:
    with pytest.raises(PolicyInvalidError, match="1 MB"):
        parse_policy("# " + "x" * MAX_POLICY_BYTES)


def test_an_unknown_setting_is_refused() -> None:
    with pytest.raises(PolicyInvalidError):
        parse_policy(POLICY_TOML + '\nsecret_key = "abc"\n')


@pytest.mark.parametrize(
    "ref", ["", "no-slash", "a/b/c", "UPPER/x", "a/" + "b" * 61, "-a/b", "a/b c"]
)
def test_a_key_reference_is_an_opaque_name_not_key_material(ref: str) -> None:
    with pytest.raises(ValidationError):
        _policy(key_ref=ref)


def test_strict_mode_never_allows_raw_export() -> None:
    with pytest.raises(ValidationError, match="raw export"):
        _policy(allow_raw_export=True)
    assert _policy(allow_raw_export=True, mode="draft").allow_raw_export


def test_a_field_named_twice_in_different_case_is_refused() -> None:
    data = parse_policy(POLICY_TOML).model_dump()
    data["objects"]["Contact"]["fields"]["firstname"] = data["objects"]["Contact"]["fields"][
        "FirstName"
    ]
    with pytest.raises(ValidationError, match="once per object"):
        MaskingPolicy.model_validate(data)


# --- field rules ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "needed"),
    [
        ({"strategy": "deterministic_token"}, "token_domain"),
        ({"strategy": "approved_test_fixture"}, "fixture_set"),
        ({"strategy": "generalize"}, "granularity"),
        ({"strategy": "bucket"}, "bucket_size"),
        ({"strategy": "date_shift"}, "offset_days"),
        ({"strategy": "date_shift", "offset_days_min": 5, "offset_days_max": 1}, "offset_days"),
        ({"strategy": "date_shift", "offset_days_min": 0, "offset_days_max": 0}, "offset_days"),
    ],
)
def test_a_strategy_needs_its_settings(values: dict[str, Any], needed: str) -> None:
    with pytest.raises(ValidationError, match=needed):
        _rule(classification="quasi_identifier", **values)


def test_fixtures_always_block_when_used_up() -> None:
    rule = _rule(
        classification="government_identifier",
        strategy="approved_test_fixture",
        fixture_set="tin-v1",
    )
    assert rule.on_exhaustion == "block"
    with pytest.raises(ValidationError):
        _rule(
            classification="government_identifier",
            strategy="approved_test_fixture",
            fixture_set="tin-v1",
            on_exhaustion="random",
        )


@pytest.mark.parametrize(
    "domain", ["example.invalid", "qa.example.com", "mail.test", "EXAMPLE.ORG"]
)
def test_reserved_email_domains_need_no_approval(domain: str) -> None:
    assert _rule(classification="direct_identifier", strategy="synthetic_email", domain=domain)


def test_a_real_email_domain_needs_an_approved_sink() -> None:
    with pytest.raises(ValidationError, match="approved_sink"):
        _rule(classification="direct_identifier", strategy="synthetic_email", domain="acme.com")
    assert _rule(
        classification="direct_identifier",
        strategy="synthetic_email",
        domain="acme.com",
        approved_sink=True,
    )


def test_free_text_is_dropped_nulled_or_redacted_unless_approved() -> None:
    for strategy in ("drop", "null", "redact"):
        assert _rule(classification="unstructured_sensitive", strategy=strategy)
    with pytest.raises(ValidationError, match="Free text"):
        _rule(classification="unstructured_sensitive", strategy="keep")
    assert _rule(classification="unstructured_sensitive", strategy="keep", approved_free_text=True)


def test_a_sensitive_field_cannot_be_kept_as_it_is() -> None:
    with pytest.raises(ValidationError, match="can't be kept"):
        _rule(classification="direct_identifier", strategy="keep")
    assert _rule(classification="non_sensitive", strategy="keep")


# --- coverage ---------------------------------------------------------------------------------


def _codes(report: Any) -> list[tuple[FindingCode, str | None]]:
    return [(f.code, f.field) for f in report.findings]


def test_full_coverage_passes() -> None:
    columns = ("Legacy_Key__c", "FirstName", "Email", "Birthdate", "Description", "Status__c")
    report = check_coverage(parse_policy(POLICY_TOML), "Contact", columns, artifact_id="art_x")
    assert report.passed
    assert report.findings == ()
    assert report.artifact_id == "art_x"
    assert {f.source for f in report.fields} == {CoverageSource.POLICY}


def test_an_unnamed_field_blocks_in_strict_mode_and_warns_in_draft() -> None:
    policy = parse_policy(POLICY_TOML)
    strict = check_coverage(policy, "Contact", ("FirstName", "Phone"))
    assert not strict.passed
    assert (FindingCode.UNCLASSIFIED, "Phone") in _codes(strict)
    draft = check_coverage(_policy(mode="draft"), "Contact", ("FirstName", "Phone"))
    assert draft.passed
    assert draft.findings[0].severity is Severity.WARNING


def test_with_drop_as_the_unknown_action_an_unnamed_field_is_dropped() -> None:
    report = check_coverage(_policy(unknown_field_action="drop"), "Contact", ("Phone",))
    assert report.passed
    assert report.fields[0].strategy is Strategy.DROP
    assert _codes(report)[0] == (FindingCode.DROPPED_UNKNOWN, "Phone")


def test_detected_free_text_takes_the_free_text_default() -> None:
    detection = DetectionReport(
        rows=3,
        fields=(
            FieldDetection(
                field_id="Notes",
                scanned_count=3,
                candidates=(
                    Candidate(
                        category=SensitiveCategory.FREE_TEXT,
                        detector_id="free_text.long_values",
                        detector_version="privacy-detectors/1",
                        confidence=0.6,
                        name_match=False,
                        match_count=3,
                        scanned_count=3,
                    ),
                ),
            ),
        ),
    )
    report = check_coverage(
        _policy(free_text_default="redact"), "Contact", ("Notes",), detection=detection
    )
    assert report.passed
    assert report.fields[0].source is CoverageSource.FREE_TEXT_DEFAULT
    assert report.fields[0].strategy is Strategy.REDACT


def test_a_kept_field_that_looks_sensitive_is_a_warning() -> None:
    detection = DetectionReport(
        rows=1,
        fields=(
            FieldDetection(
                field_id="Status__c",
                scanned_count=1,
                candidates=(
                    Candidate(
                        category=SensitiveCategory.EMAIL,
                        detector_id="email",
                        detector_version="privacy-detectors/1",
                        confidence=0.8,
                        name_match=False,
                        match_count=1,
                        scanned_count=1,
                    ),
                ),
                org=FieldSensitivity(field="Status__c", level="Restricted"),
            ),
        ),
    )
    report = check_coverage(
        parse_policy(POLICY_TOML), "Contact", ("Status__c",), detection=detection
    )
    assert report.passed
    assert [f.code for f in report.findings if f.code.startswith("kept")] == [
        FindingCode.KEPT_BUT_DETECTED,
        FindingCode.KEPT_BUT_ORG_LABELLED,
    ]
    assert "email" in report.findings[0].message.lower()


def test_dropping_a_required_field_or_redacting_a_unique_one_blocks() -> None:
    describe = ObjectDescribe(
        name="Contact",
        label="Contact",
        fields=(
            _field("Description", nillable=False, createable=True),
            _field("Code__c", unique=True),
            _field("Legacy_Key__c", unique=True),
        ),
    )
    policy = MaskingPolicy.model_validate(
        parse_policy(POLICY_TOML).model_dump()
        | {
            "objects": {
                "Contact": {
                    "fields": {
                        "Description": {
                            "classification": "unstructured_sensitive",
                            "strategy": "drop",
                        },
                        "Code__c": {"classification": "sensitive_identifier", "strategy": "redact"},
                        "Legacy_Key__c": {
                            "classification": "sensitive_identifier",
                            "strategy": "deterministic_token",
                            "token_domain": "member",
                        },
                    }
                }
            }
        }
    )
    report = check_coverage(
        policy, "Contact", ("Description", "Code__c", "Legacy_Key__c"), describe=describe
    )
    assert not report.passed
    assert _codes(report) == [
        (FindingCode.REQUIRED_EMPTIED, "Description"),
        (FindingCode.UNIQUE_CONSTANT, "Code__c"),
    ]


def test_an_object_missing_from_the_policy_blocks() -> None:
    report = check_coverage(parse_policy(POLICY_TOML), "Case", ("Subject",))
    assert not report.passed
    assert _codes(report)[0] == (FindingCode.OBJECT_NOT_IN_POLICY, None)


def test_unused_rules_and_a_missing_identity_key_are_reported() -> None:
    report = check_coverage(parse_policy(POLICY_TOML), "Contact", ("FirstName",))
    codes = _codes(report)
    assert (FindingCode.UNUSED_RULE, "Email") in codes
    assert (FindingCode.IDENTITY_KEY_MISSING, "Legacy_Key__c") in codes
    assert report.passed


def test_field_names_match_whatever_their_case() -> None:
    report = check_coverage(parse_policy(POLICY_TOML), "contact", ("firstname",))
    assert report.fields[0].classification is PolicyClassification.DIRECT_IDENTIFIER


# --- the service --------------------------------------------------------------------------------

CSV = (
    b"Legacy_Key__c,FirstName,Email,Phone\n"
    b"LM-000001,Ann,ann@example.invalid,555-0101\n"
    b"LM-000002,Bob,bob@example.invalid,555-0102\n"
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        registry = RegistryService(self.registry_store, now=clock)
        store = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, registry, store, Volume(), now=clock
        )
        self.detection = DetectionService(self.workspaces, store, now=clock)
        self.coverage = CoverageService(self.workspaces, store, now=clock)
        self.client = registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "contacts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, store, now=clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def test_the_service_checks_the_table_columns_and_keeps_the_report(setup: Setup) -> None:
    report = setup.coverage.check(
        setup.workspace.id,
        setup.imported.table.id,
        parse_policy(POLICY_TOML),
        "Contact",
        active_client=setup.client.id,
    )
    assert [f.field for f in report.fields] == ["Legacy_Key__c", "FirstName", "Email", "Phone"]
    assert (FindingCode.UNCLASSIFIED, "Phone") in _codes(report)
    assert report.artifact_id == setup.imported.table.id
    kept = [
        a
        for a in setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
        if a.step_version == COVERAGE_STEP
    ]
    assert len(kept) == 1
    assert kept[0].parent_id == setup.imported.table.id


def test_the_service_uses_a_scan_of_the_same_table_only(setup: Setup) -> None:
    scan = setup.detection.scan(
        setup.workspace.id, setup.imported.table.id, active_client=setup.client.id
    )
    report = setup.coverage.check(
        setup.workspace.id,
        setup.imported.table.id,
        parse_policy(POLICY_TOML),
        "Contact",
        scan_artifact_id=scan.artifact.id,
        active_client=setup.client.id,
    )
    assert report.fields
    with pytest.raises(ScanNotForTableError):
        setup.coverage.check(
            setup.workspace.id,
            setup.imported.table.id,
            parse_policy(POLICY_TOML),
            "Contact",
            scan_artifact_id=setup.imported.source.id,
            active_client=setup.client.id,
        )


def test_only_a_table_can_be_checked(setup: Setup) -> None:
    with pytest.raises(ProfileNotATableError):
        setup.coverage.check(
            setup.workspace.id,
            setup.imported.source.id,
            parse_policy(POLICY_TOML),
            "Contact",
            active_client=setup.client.id,
        )
