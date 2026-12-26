"""Each client's masking policy file (INT-144)."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from dataloaderpp.application.privacy import (
    ClientPolicyExistsError,
    ClientPolicyMissingError,
    ClientPolicyService,
    StarterNotFoundError,
    starter_text,
)
from dataloaderpp.core.privacy_policy import (
    FieldRule,
    FreeTextDefault,
    PolicyClassification,
    PolicyInvalidError,
    PolicyMode,
    Strategy,
    UnknownFieldAction,
)
from dataloaderpp.infrastructure.privacy_policies import PolicyFolder

CLIENT = "client_0123456789abcdef"


@pytest.fixture
def service(tmp_path: Path) -> ClientPolicyService:
    return ClientPolicyService(PolicyFolder(tmp_path))


def test_a_new_client_has_no_policy(service: ClientPolicyService) -> None:
    assert service.policy(CLIENT) is None
    assert service.text(CLIENT) is None
    with pytest.raises(ClientPolicyMissingError):
        service.require(CLIENT)


def test_starting_copies_the_starter_with_its_notes_as_a_draft(
    service: ClientPolicyService,
) -> None:
    policy = service.start(CLIENT, "general-crm")
    assert policy.mode is PolicyMode.DRAFT
    assert service.text(CLIENT) == starter_text("general-crm")
    with pytest.raises(ClientPolicyExistsError):
        service.start(CLIENT, "healthcare")
    with pytest.raises(StarterNotFoundError):
        service.start("demo", "nope")


def test_a_changed_rule_is_the_next_version_and_the_same_rule_changes_nothing(
    service: ClientPolicyService,
) -> None:
    first = service.start(CLIENT, "general-crm")
    rule = FieldRule(
        classification=PolicyClassification.SENSITIVE_IDENTIFIER,
        strategy=Strategy.DETERMINISTIC_TOKEN,
        token_domain="member-id",
    )
    second = service.set_rule(CLIENT, "contact", "Member_Id__c", rule)
    assert second.policy_version == first.policy_version + 1
    rules = second.rules_for("Contact")
    assert rules is not None
    found = rules.rule_for("member_id__c")
    assert found is not None
    assert found[1] == rule
    again = service.set_rule(CLIENT, "Contact", "member_id__c", rule)
    assert again.policy_version == second.policy_version
    assert service.require(CLIENT) == second


def test_settings_change_and_a_strict_policy_can_be_kept(service: ClientPolicyService) -> None:
    service.start(CLIENT, "general-crm")
    changed = service.set_settings(
        CLIENT,
        mode=PolicyMode.STRICT_SANDBOX,
        unknown_field_action=UnknownFieldAction.DROP,
        free_text_default=FreeTextDefault.REDACT,
    )
    assert changed.mode is PolicyMode.STRICT_SANDBOX
    assert changed.unknown_field_action is UnknownFieldAction.DROP
    assert changed.free_text_default is FreeTextDefault.REDACT
    assert service.require(CLIENT) == changed


def test_a_bad_file_changes_nothing(service: ClientPolicyService) -> None:
    service.start(CLIENT, "general-crm")
    before = service.text(CLIENT)
    with pytest.raises(PolicyInvalidError):
        service.replace(CLIENT, 'policy_id = "Bad Id"\n')
    assert service.text(CLIENT) == before


def test_a_whole_file_can_replace_the_policy(service: ClientPolicyService) -> None:
    first = service.start(CLIENT, "general-crm")
    replaced = service.replace(CLIENT, starter_text("healthcare"))
    assert replaced.policy_version == first.policy_version + 1
    assert replaced.policy_id != first.policy_id


def test_a_client_id_must_name_a_file(tmp_path: Path) -> None:
    folder = PolicyFolder(tmp_path)
    for bad in ("", "../x", "a/b", "a.b"):
        with pytest.raises(ValueError, match="client id"):
            folder.path(bad)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes")
def test_the_folder_and_file_are_owner_only(tmp_path: Path, service: ClientPolicyService) -> None:
    service.start(CLIENT, "general-crm")
    folder = tmp_path / "privacy-policies"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / f"{CLIENT}.toml").stat().st_mode) == 0o600
    assert not list(folder.glob("*.partial"))


@pytest.mark.skipif(sys.platform == "win32", reason="links need privileges on Windows")
def test_a_linked_folder_is_refused(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    (data / "privacy-policies").symlink_to(elsewhere)
    folder = PolicyFolder(data)
    with pytest.raises(OSError, match="link"):
        folder.read(CLIENT)
    with pytest.raises(OSError, match="link"):
        folder.write(CLIENT, "x")
