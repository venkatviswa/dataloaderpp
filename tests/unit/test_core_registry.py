"""INT-006: registry contracts (ENV-01, ENV-02, ENV-05, ENV-10, §5.1.1)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from dataloaderpp.core.errors import ContractError, DataLoaderError, parse_contract
from dataloaderpp.core.registry import (
    NAME_MAX,
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RecentEntry,
    RecentKind,
    RegistryArchivedError,
    RegistryConflictError,
    RegistryNotFoundError,
    RegistryStatus,
    RegistryVersionError,
    name_key,
    new_client_id,
    new_environment_id,
    new_family_id,
    new_recent_id,
)
from tests.security._planted import PATTERN_SECRETS, PLANTED, REGISTERED_SECRETS

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


def _client(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"id": new_client_id(), "display_name": "Acme", "created_at": NOW}
    data.update(changes)
    return data


def test_id_prefixes() -> None:
    assert new_client_id().startswith("client_")
    assert new_family_id().startswith("family_")
    assert new_environment_id().startswith("env_")
    assert new_recent_id().startswith("recent_")
    assert new_client_id() != new_client_id()


def test_client_defaults_and_frozen() -> None:
    client = parse_contract(Client, _client())
    assert client.status is RegistryStatus.ACTIVE
    assert client.archived_at is None
    with pytest.raises(ValueError, match="frozen"):
        client.display_name = "Other"  # type: ignore[misc]


@pytest.mark.parametrize(
    "changes",
    [
        {"id": new_family_id()},
        {"id": "client_not-hex"},
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "x" * (NAME_MAX + 1)},
        {"display_name": "Acme\x00Corp"},
        {"display_name": "Acme\x1b[31m"},
        {"display_name": "Acme\u202eCorp"},
        {"display_name": 7},
        {"created_at": datetime(2026, 12, 13, 10, 0)},  # noqa: DTZ001 - naive on purpose
        {"status": "archived"},
        {"archived_at": NOW},
        {"policy_ref": "anything"},
    ],
)
def test_bad_client_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ContractError):
        parse_contract(Client, _client(**changes))


def test_archived_needs_its_time() -> None:
    client = parse_contract(Client, _client(status="archived", archived_at=NOW))
    assert client.status is RegistryStatus.ARCHIVED


def test_record_like_names_are_allowed() -> None:
    # A client may well be called something that looks like a record value.
    assert parse_contract(Client, _client(display_name=PLANTED[-1])).display_name == PLANTED[-1]


def test_names_are_trimmed_and_spaces_collapsed() -> None:
    client = parse_contract(Client, _client(display_name="  Acme \t  Corp  "))
    assert client.display_name == "Acme Corp"


def test_name_key_folds_case_and_spaces() -> None:
    assert name_key("  ACME   corp ") == name_key("acme corp") == "acme corp"
    assert name_key("Straße") == name_key("STRASSE")


@pytest.mark.parametrize(
    "secret", [REGISTERED_SECRETS[0], *PATTERN_SECRETS, "client_secret=abc123456"]
)
def test_secret_looking_names_refused_without_quoting(secret: str) -> None:
    name = f"Acme {secret}"
    assert len(name) <= NAME_MAX
    with pytest.raises(ContractError) as caught:
        parse_contract(Client, _client(display_name=name))
    for value in PLANTED:
        assert value not in str(caught.value)


def test_org_family_and_environment() -> None:
    family = parse_contract(
        OrgFamily,
        {
            "id": new_family_id(),
            "client_id": new_client_id(),
            "display_name": "Core CRM",
            "created_at": NOW,
        },
    )
    env = parse_contract(
        Environment,
        {
            "id": new_environment_id(),
            "org_family_id": family.id,
            "alias": "UAT",
            "expected_type": "sandbox",
            "access_policy": "read_write",
            "created_at": NOW,
        },
    )
    assert env.expected_type is ExpectedType.SANDBOX
    assert env.access_policy is AccessPolicy.READ_WRITE
    assert env.status is RegistryStatus.ACTIVE


def test_environment_needs_type_and_policy() -> None:
    with pytest.raises(ContractError):
        parse_contract(
            Environment,
            {
                "id": new_environment_id(),
                "org_family_id": new_family_id(),
                "alias": "Prod",
                "created_at": NOW,
            },
        )


def test_recent_entries() -> None:
    workspace = parse_contract(
        RecentEntry,
        {
            "id": new_recent_id(),
            "client_id": new_client_id(),
            "kind": "workspace",
            "ref_id": "ws_" + "a" * 32,
            "opened_at": NOW,
        },
    )
    assert workspace.kind is RecentKind.WORKSPACE
    source = parse_contract(
        RecentEntry,
        {
            "id": new_recent_id(),
            "client_id": None,
            "kind": "source_file",
            "source_path": "/tmp/import.csv",  # noqa: S108 - a stored string, never opened
            "opened_at": NOW,
        },
    )
    assert source.client_id is None


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "workspace", "ref_id": None, "source_path": "/tmp/a.csv"},  # noqa: S108
        {"kind": "artifact", "ref_id": "art_" + "b" * 32, "source_path": "/tmp/a.csv"},  # noqa: S108
        {"kind": "source_file", "ref_id": "art_" + "b" * 32, "source_path": None},
        {"kind": "source_file", "ref_id": None, "source_path": ""},
        {"kind": "source_file", "ref_id": None, "source_path": "a\x00b"},
        {"kind": "workspace", "ref_id": "C:/clients/acme", "source_path": None},
    ],
)
def test_bad_recent_entries(changes: dict[str, Any]) -> None:
    data = {"id": new_recent_id(), "client_id": None, "opened_at": NOW, **changes}
    with pytest.raises(ContractError):
        parse_contract(RecentEntry, data)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (RegistryConflictError("A client with this name is already active."), "registry_conflict"),
        (RegistryNotFoundError("client"), "registry_not_found"),
        (RegistryArchivedError("client"), "registry_archived"),
        (RegistryVersionError(3, 1), "registry_version"),
    ],
)
def test_error_codes(error: DataLoaderError, code: str) -> None:
    assert error.code == code
    assert error.message


def test_not_found_names_the_kind_only() -> None:
    error = RegistryNotFoundError("environment")
    assert "environment" in error.message
