"""INT-006: RegistryService rules over the store (ENV-01, ENV-02, ENV-10, STO-08)."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RECENTS_KEEP, RegistryService
from dataloaderpp.bootstrap import registry_service
from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import (
    AccessPolicy,
    ExpectedType,
    RecentKind,
    RegistryArchivedError,
    RegistryConflictError,
    RegistryNotFoundError,
    RegistryStatus,
)
from dataloaderpp.infrastructure.registry import SqliteRegistry


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


@pytest.fixture
def service(tmp_path: Path) -> Iterator[RegistryService]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield RegistryService(store, now=Clock())
    finally:
        store.close()


def _ws(n: int) -> str:
    return f"ws_{n:032x}"


def test_client_lifecycle(service: RegistryService) -> None:
    client = service.create_client("  Acme   Corp ")
    assert client.display_name == "Acme Corp"
    assert service.get_client(client.id) == client
    renamed = service.rename_client(client.id, "Acme Holdings")
    assert renamed.id == client.id
    assert renamed.display_name == "Acme Holdings"
    archived = service.archive_client(client.id)
    assert archived.status is RegistryStatus.ARCHIVED
    assert archived.archived_at is not None
    assert service.list_clients() == []
    assert service.list_clients(include_archived=True) == [archived]


def test_bad_names_are_contract_errors(service: RegistryService) -> None:
    with pytest.raises(ContractError):
        service.create_client("")
    client = service.create_client("Acme")
    with pytest.raises(ContractError):
        service.rename_client(client.id, "x" * 81)


def test_duplicate_active_client_name(service: RegistryService) -> None:
    service.create_client("Acme")
    with pytest.raises(RegistryConflictError):
        service.create_client("ACME")


def test_search_by_name_part(service: RegistryService) -> None:
    acme = service.create_client("Acme Corp")
    service.create_client("Globex")
    old = service.create_client("Acme Old")
    service.archive_client(old.id)
    assert service.search_clients("acme") == [acme]
    assert {c.id for c in service.search_clients("ACME", include_archived=True)} == {
        acme.id,
        old.id,
    }
    assert service.search_clients("") == service.list_clients()


def test_twenty_families_and_many_sandboxes(service: RegistryService) -> None:
    client = service.create_client("Acme")
    families = [service.create_family(client.id, f"Family {n}") for n in range(20)]
    for n in range(6):
        service.create_environment(families[0].id, f"Sandbox {n}", ExpectedType.SANDBOX)
    assert len(service.list_families(client.id)) == 20
    assert len(service.list_environments(families[0].id)) == 6


def test_every_type_defaults_to_read_write(service: RegistryService) -> None:
    """INT-148: production is no longer read-only by default; the approval asks instead."""
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    prod = service.create_environment(family.id, "Prod", ExpectedType.PRODUCTION)
    uat = service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    assert prod.access_policy is AccessPolicy.READ_WRITE
    assert uat.access_policy is AccessPolicy.READ_WRITE
    assert not prod.access_chosen
    dev = service.create_environment(
        family.id, "Dev", ExpectedType.DEVELOPER, access_policy=AccessPolicy.READ_ONLY
    )
    assert dev.access_policy is AccessPolicy.READ_ONLY
    assert dev.access_chosen


def test_a_production_left_read_only_can_be_opened_or_kept(service: RegistryService) -> None:
    """INT-148: a production saved read-only by the old default (access_chosen False) can be
    opened with Allow writes or kept with Keep read-only; either one marks it chosen."""
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    prod = service.create_environment(family.id, "Prod", ExpectedType.PRODUCTION)
    old = service.edit_environment(
        prod.id,
        alias="Prod",
        expected_type=ExpectedType.PRODUCTION,
        access_policy=AccessPolicy.READ_ONLY,
    )
    assert old.access_chosen  # changing Writes is a choice
    kept = service.keep_access_policy(prod.id)
    assert kept.access_chosen
    assert kept.access_policy is AccessPolicy.READ_ONLY
    renamed = service.edit_environment(
        prod.id,
        alias="Prod EU",
        expected_type=ExpectedType.PRODUCTION,
        access_policy=AccessPolicy.READ_ONLY,
    )
    assert renamed.access_chosen


def test_second_production_refused(service: RegistryService) -> None:
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    prod = service.create_environment(family.id, "Prod", ExpectedType.PRODUCTION)
    with pytest.raises(RegistryConflictError, match="production"):
        service.create_environment(family.id, "Prod EU", ExpectedType.PRODUCTION)
    service.archive_environment(prod.id)
    service.create_environment(family.id, "Prod EU", ExpectedType.PRODUCTION)


def test_archived_parent_refuses_children_and_changes(service: RegistryService) -> None:
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    service.archive_client(client.id)
    with pytest.raises(RegistryArchivedError):
        service.create_family(client.id, "Service")
    with pytest.raises(RegistryArchivedError):
        service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    with pytest.raises(RegistryArchivedError):
        service.rename_client(client.id, "Other")
    with pytest.raises(RegistryArchivedError):
        service.archive_client(client.id)


def test_archived_family_refuses_environments(service: RegistryService) -> None:
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    service.archive_family(family.id)
    with pytest.raises(RegistryArchivedError):
        service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    with pytest.raises(RegistryArchivedError):
        service.rename_family(family.id, "New")


def test_archived_environment_cannot_be_renamed(service: RegistryService) -> None:
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    env = service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    service.archive_environment(env.id)
    with pytest.raises(RegistryArchivedError):
        service.rename_environment(env.id, "QA")
    renamed_ok = service.create_environment(family.id, "QA", ExpectedType.SANDBOX)
    assert service.rename_environment(renamed_ok.id, "QA 2").alias == "QA 2"


def test_archive_does_not_cascade(service: RegistryService) -> None:
    client = service.create_client("Acme")
    family = service.create_family(client.id, "Core")
    env = service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    service.archive_client(client.id)
    assert service.get_family(family.id).status is RegistryStatus.ACTIVE
    assert service.get_environment(env.id).status is RegistryStatus.ACTIVE


def test_unknown_ids(service: RegistryService) -> None:
    with pytest.raises(RegistryNotFoundError):
        service.create_family("client_" + "0" * 32, "Core")
    with pytest.raises(RegistryNotFoundError):
        service.archive_environment("env_" + "0" * 32)


# Recents (STO-08)


def test_recents_are_client_scoped(service: RegistryService) -> None:
    a = service.create_client("A")
    b = service.create_client("B")
    service.record_recent(a.id, RecentKind.WORKSPACE, ref_id=_ws(1))
    service.record_recent(b.id, RecentKind.WORKSPACE, ref_id=_ws(2))
    service.record_recent(None, RecentKind.SOURCE_FILE, source_path="/data/in.csv")
    assert [r.ref_id for r in service.list_recents(a.id)] == [_ws(1)]
    assert [r.ref_id for r in service.list_recents(b.id)] == [_ws(2)]
    assert [r.source_path for r in service.list_recents(None)] == ["/data/in.csv"]


def test_recents_capped_newest_first_reopen_moves_up(service: RegistryService) -> None:
    client = service.create_client("Acme")
    for n in range(RECENTS_KEEP + 5):
        service.record_recent(client.id, RecentKind.WORKSPACE, ref_id=_ws(n))
    recents = service.list_recents(client.id)
    assert RECENTS_KEEP == 20
    assert len(recents) == RECENTS_KEEP
    assert recents[0].ref_id == _ws(RECENTS_KEEP + 4)
    service.record_recent(client.id, RecentKind.WORKSPACE, ref_id=_ws(10))
    assert service.list_recents(client.id)[0].ref_id == _ws(10)
    assert len(service.list_recents(client.id)) == RECENTS_KEEP


def test_recents_for_an_archived_client_are_refused(service: RegistryService) -> None:
    client = service.create_client("Acme")
    service.archive_client(client.id)
    with pytest.raises(RegistryArchivedError):
        service.record_recent(client.id, RecentKind.WORKSPACE, ref_id=_ws(1))


def test_bad_recent_is_a_contract_error(service: RegistryService) -> None:
    with pytest.raises(ContractError):
        service.record_recent(None, RecentKind.WORKSPACE, source_path="/data/in.csv")


def test_clear_recents(service: RegistryService) -> None:
    a = service.create_client("A")
    b = service.create_client("B")
    service.record_recent(a.id, RecentKind.WORKSPACE, ref_id=_ws(1))
    service.record_recent(b.id, RecentKind.ARTIFACT, ref_id="art_" + "1" * 32)
    service.record_recent(None, RecentKind.WORKSPACE, ref_id=_ws(3))
    assert service.clear_recents(a.id) == 1
    assert service.list_recents(a.id) == []
    assert service.list_recents(b.id) != []
    assert service.clear_all_recents() == 2
    assert service.list_recents(b.id) == []
    assert service.list_recents(None) == []


def test_remember_recents_off_stops_and_clears(service: RegistryService) -> None:
    client = service.create_client("Acme")
    assert service.remember_recents() is True
    service.record_recent(client.id, RecentKind.WORKSPACE, ref_id=_ws(1))
    service.set_remember_recents(enabled=False)
    assert service.remember_recents() is False
    assert service.list_recents(client.id) == []
    assert service.record_recent(client.id, RecentKind.WORKSPACE, ref_id=_ws(2)) is None
    assert service.list_recents(client.id) == []
    service.set_remember_recents(enabled=True)
    assert service.record_recent(client.id, RecentKind.WORKSPACE, ref_id=_ws(3)) is not None


def test_log_lines_hold_ids_and_never_names(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.Logger("test.registry")
    configure_logging(stream, Redactor(), logger=logger, level=logging.DEBUG)
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        service = RegistryService(store, now=Clock(), logger=logger)
        client = service.create_client("Canary Client Name")
        family = service.create_family(client.id, "Canary Family Name")
        env = service.create_environment(family.id, "Canary Alias", ExpectedType.PRODUCTION)
        service.rename_client(client.id, "Canary Renamed")
        service.record_recent(client.id, RecentKind.SOURCE_FILE, source_path="/canary/path.csv")
        service.archive_environment(env.id)
    finally:
        store.close()
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert {line["event"] for line in lines} >= {
        "registry.client_created",
        "registry.family_created",
        "registry.environment_created",
        "registry.client_renamed",
        "registry.recent_recorded",
        "registry.environment_archived",
    }
    text = stream.getvalue()
    assert client.id in text
    for word in ("Canary Client", "Canary Family", "Canary Alias", "Canary Renamed", "/canary"):
        assert word not in text


def test_bootstrap_opens_the_registry_in_the_data_folder(tmp_path: Path) -> None:
    with registry_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        client = service.create_client("Acme")
    assert (tmp_path / "registry.sqlite").exists()
    with registry_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert service.get_client(client.id).display_name == "Acme"


# INT-013: Edit… in the Environment Manager changes name, type and writes in one change.


def _family_with_prod(service: RegistryService) -> tuple[str, str, str]:
    client = service.create_client("Edit Synthetic")
    family = service.create_family(client.id, "Sales")
    prod = service.create_environment(family.id, "PROD", ExpectedType.PRODUCTION)
    uat = service.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
    return family.id, prod.id, uat.id


def test_edit_environment_changes_name_type_and_writes_together(service: RegistryService) -> None:
    _, _, uat = _family_with_prod(service)
    edited = service.edit_environment(
        uat,
        alias="UAT 2",
        expected_type=ExpectedType.DEVELOPER,
        access_policy=AccessPolicy.READ_ONLY,
    )
    assert edited.id == uat
    assert (edited.alias, edited.expected_type, edited.access_policy) == (
        "UAT 2",
        ExpectedType.DEVELOPER,
        AccessPolicy.READ_ONLY,
    )
    assert service.get_environment(uat) == edited


def test_edit_environment_refuses_a_second_production(service: RegistryService) -> None:
    _, _, uat = _family_with_prod(service)
    with pytest.raises(RegistryConflictError):
        service.edit_environment(
            uat,
            alias="UAT",
            expected_type=ExpectedType.PRODUCTION,
            access_policy=AccessPolicy.READ_ONLY,
        )
    assert service.get_environment(uat).expected_type is ExpectedType.SANDBOX


def test_edit_environment_refuses_an_archived_one(service: RegistryService) -> None:
    _, prod, _ = _family_with_prod(service)
    service.archive_environment(prod)
    with pytest.raises(RegistryArchivedError):
        service.edit_environment(
            prod,
            alias="PROD",
            expected_type=ExpectedType.PRODUCTION,
            access_policy=AccessPolicy.READ_WRITE,
        )


def test_edit_environment_refuses_a_bad_name(service: RegistryService) -> None:
    _, _, uat = _family_with_prod(service)
    with pytest.raises(ContractError):
        service.edit_environment(
            uat,
            alias="   ",
            expected_type=ExpectedType.SANDBOX,
            access_policy=AccessPolicy.READ_WRITE,
        )
