"""INT-058: what the redesigned Environment Manager shows for a node (ENV-06, ENV-07, GUI-05).

The chips beside the breadcrumb, the actions shown as their own buttons, the note under them
and the rows in the concept's order, all decided without Qt over the real registry service.
All names are synthetic.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.registry import AccessPolicy, Environment, ExpectedType
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.ui.environments import Chip, EnvironmentPresenter, NodeKind


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteRegistry]:
    made = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def registry(store: SqliteRegistry) -> RegistryService:
    return RegistryService(store)


def _old_default(store: SqliteRegistry, environment_id: str) -> None:
    """A production saved read-only by the default before INT-148, never chosen since."""
    env = store.get_environment(environment_id)
    assert env is not None
    changed = parse_contract(
        Environment,
        env.model_dump() | {"access_policy": AccessPolicy.READ_ONLY, "access_chosen": False},
    )
    store.update_environment(changed)


@pytest.fixture
def estate(registry: RegistryService) -> dict[str, str]:
    acme = registry.create_client("Acme Synthetic")
    sales = registry.create_family(acme.id, "Sales")
    prod = registry.create_environment(sales.id, "PROD", ExpectedType.PRODUCTION)
    uat = registry.create_environment(sales.id, "UAT", ExpectedType.SANDBOX)
    return {"acme": acme.id, "sales": sales.id, "prod": prod.id, "uat": uat.id}


@pytest.fixture
def presenter(registry: RegistryService, estate: dict[str, str]) -> EnvironmentPresenter:
    return EnvironmentPresenter(registry)


def test_rows_follow_the_concepts_order(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    details = presenter.details(NodeKind.ENVIRONMENT, estate["uat"])
    assert [label for label, _value in details.rows] == [
        "Verified type",
        "Declared type",
        "Org ID",
        "State",
        "API version",
        "Write access",
        "Environment ID",
    ]
    assert dict(details.rows)["Write access"] == "Allowed"


def test_a_production_shows_its_type_and_not_verified(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    details = presenter.details(NodeKind.ENVIRONMENT, estate["prod"])
    assert details.chips == (Chip("Production", "info"), Chip("Not verified", "neutral"))
    assert details.note == (
        "Loads to production need I understand this is a production load at approval."
    )
    assert details.note_actions == ()
    assert details.secondary == ("set_source", "set_target")
    assert details.profile is None


def test_a_sandbox_has_no_read_only_chip_and_no_note(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    details = presenter.details(NodeKind.ENVIRONMENT, estate["uat"])
    assert details.chips == (Chip("Sandbox", "info"), Chip("Not verified", "neutral"))
    assert details.note == ""


def test_any_read_only_environment_says_so(
    presenter: EnvironmentPresenter, registry: RegistryService, estate: dict[str, str]
) -> None:
    """INT-148: the Read-only chip and note belong to any read-only environment."""
    registry.edit_environment(
        estate["uat"],
        alias="UAT",
        expected_type=ExpectedType.SANDBOX,
        access_policy=AccessPolicy.READ_ONLY,
    )
    details = presenter.details(NodeKind.ENVIRONMENT, estate["uat"])
    assert Chip("Read-only", "danger") in details.chips
    assert details.note == "This environment is read-only, so every load to it is refused."
    assert details.note_actions == ()
    assert dict(details.rows)["Write access"] == "Read-only"


def test_a_production_left_read_only_by_the_old_default_offers_both(
    presenter: EnvironmentPresenter,
    registry: RegistryService,
    store: SqliteRegistry,
    estate: dict[str, str],
) -> None:
    """INT-148, board 45: saved environments are not changed; the note says production can
    now be loaded and offers Allow writes and Keep read-only."""
    _old_default(store, estate["prod"])
    details = presenter.details(NodeKind.ENVIRONMENT, estate["prod"])
    assert Chip("Read-only", "danger") in details.chips
    assert details.note == "Production can now be loaded. This one is still read-only."
    assert details.note_actions == (
        ("allow_writes", "Allow writes"),
        ("keep_read_only", "Keep read-only"),
    )
    assert dict(details.rows)["Write access"] == "Read-only (set by the old default)"
    presenter.keep_read_only(estate["prod"])
    kept = presenter.details(NodeKind.ENVIRONMENT, estate["prod"])
    assert kept.note_actions == ()
    assert kept.note == "This environment is read-only, so every load to it is refused."
    assert registry.get_environment(estate["prod"]).access_policy is AccessPolicy.READ_ONLY
    _old_default(store, estate["prod"])
    presenter.allow_writes(estate["prod"])
    opened = registry.get_environment(estate["prod"])
    assert opened.access_policy is AccessPolicy.READ_WRITE
    assert opened.access_chosen
    assert presenter.details(NodeKind.ENVIRONMENT, estate["prod"]).note_actions == ()


def test_an_archived_environment_offers_no_buttons(
    presenter: EnvironmentPresenter, registry: RegistryService, estate: dict[str, str]
) -> None:
    registry.archive_environment(estate["uat"])
    presenter.set_show_archived(True)
    details = presenter.details(NodeKind.ENVIRONMENT, estate["uat"])
    assert Chip("Archived", "neutral") in details.chips
    assert details.secondary == ()


def test_clients_and_families_have_no_chips_or_note(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    for kind, node in ((NodeKind.CLIENT, estate["acme"]), (NodeKind.FAMILY, estate["sales"])):
        details = presenter.details(kind, node)
        assert details.chips == ()
        assert details.secondary == ()
        assert details.note == ""
        assert details.profile is None
