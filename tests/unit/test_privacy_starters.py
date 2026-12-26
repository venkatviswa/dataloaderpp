"""INT-146, SPEC §8.7: the five starter policies ship as drafts, off until reviewed.

A draft can't approve a masked table (the gate test is in test_cli_privacy.py). A copy
keeps the notes and takes its own ID, namespace and key reference. Every example is
synthetic: no value in a starter looks like an ID, a phone number or an address.
"""

from __future__ import annotations

import re

import pytest

from dataloaderpp.application.privacy import (
    STARTERS,
    StarterNotFoundError,
    find_starter,
    parse_policy,
    starter_copy,
    starter_policy,
    starter_text,
)
from dataloaderpp.core.masking import mask_plan
from dataloaderpp.core.privacy_policy import (
    MaskingPolicy,
    PolicyClassification,
    PolicyInvalidError,
    PolicyMode,
    Strategy,
    check_coverage,
)

NAMES = [s.name for s in STARTERS]


def test_the_five_industries_of_section_8_7_ship() -> None:
    assert NAMES == [
        "general-crm",
        "healthcare",
        "financial-services",
        "insurance",
        "public-sector",
    ]


@pytest.mark.parametrize("name", NAMES)
def test_each_starter_is_a_valid_draft_with_its_notes(name: str) -> None:
    text = starter_text(name)
    policy = starter_policy(name)
    assert policy.mode is PolicyMode.DRAFT
    assert policy.policy_id == f"starter-{name}"
    assert policy.identity_namespace == f"starter-{name}-v1"
    assert not policy.allow_raw_export
    assert text.startswith("# Starter policy: ")
    assert 'set mode = "strict_sandbox"' in text
    assert "made-up examples" in text


@pytest.mark.parametrize("name", NAMES)
def test_every_rule_masks_and_free_text_goes(name: str) -> None:
    policy = starter_policy(name)
    for object_name, rules in policy.objects.items():
        for field, rule in rules.fields.items():
            if rule.classification is PolicyClassification.UNSTRUCTURED_SENSITIVE:
                assert rule.strategy in {Strategy.DROP, Strategy.REDACT}, field
                assert not rule.approved_free_text, field
            if rule.strategy is Strategy.KEEP:
                assert rule.classification in {
                    PolicyClassification.APPROVED_BUSINESS_ATTRIBUTE,
                    PolicyClassification.NON_SENSITIVE,
                }, field
        # Reviewed and switched to strict, the starter covers its own fields completely.
        strict = MaskingPolicy.model_validate(policy.model_dump() | {"mode": "strict_sandbox"})
        report = check_coverage(strict, object_name, list(rules.fields))
        assert report.passed, (object_name, report.findings)
        assert len(dict(mask_plan(strict, report))) == len(rules.fields)


@pytest.mark.parametrize("name", NAMES)
def test_a_starter_holds_no_value_that_could_be_real(name: str) -> None:
    body = "\n".join(line for line in starter_text(name).splitlines() if not line.startswith("#"))
    assert not re.search(r"\d{3}-\d{2}-\d{4}", body)  # an SSN shape
    assert not re.search(r"\d{3}[-. ]\d{3}[-. ]\d{4}", body)  # a phone shape
    assert "@" not in body
    for value in re.findall(r'^\w+ = "([^"]*)"$', body, flags=re.MULTILINE):
        assert not re.search(r"\d{5,}", value), value


def test_a_copy_takes_its_own_id_namespace_and_key_and_stays_a_draft() -> None:
    text, policy = starter_copy(
        "healthcare",
        policy_id="example-health-qa",
        identity_namespace="example-q1-qa-v1",
        key_ref="workspace-keyring/example-q1-qa-v1",
    )
    assert policy.policy_id == "example-health-qa"
    assert policy.identity_namespace == "example-q1-qa-v1"
    assert policy.key_ref == "workspace-keyring/example-q1-qa-v1"
    assert policy.mode is PolicyMode.DRAFT
    assert text.startswith("# Starter policy: Healthcare")
    assert parse_policy(text) == policy
    assert policy.objects == starter_policy("healthcare").objects


def test_a_copy_with_left_out_settings_keeps_the_starters() -> None:
    _, policy = starter_copy("insurance", identity_namespace="example-ins-v2")
    assert policy.policy_id == "starter-insurance"
    assert policy.key_ref == "workspace-keyring/starter-insurance-v1"


@pytest.mark.parametrize(
    "changes",
    [
        {"identity_namespace": "Not A Slug"},
        {"key_ref": "no-slash"},
        {"policy_id": 'x"\nallow_raw_export = true'},
        {"policy_id": "a\\b"},
    ],
)
def test_a_bad_setting_is_refused(changes: dict[str, str]) -> None:
    with pytest.raises(PolicyInvalidError):
        starter_copy("general-crm", **changes)


def test_an_unknown_starter_names_the_ones_there_are() -> None:
    with pytest.raises(StarterNotFoundError, match="general-crm, healthcare"):
        find_starter("retail")
    assert find_starter(" Healthcare ").name == "healthcare"
