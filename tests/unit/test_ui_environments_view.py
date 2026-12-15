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
from dataloaderpp.core.registry import AccessPolicy, ExpectedType
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.ui.environments import Chip, EnvironmentPresenter, NodeKind


@pytest.fixture
def registry(tmp_path: Path) -> Iterator[RegistryService]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield RegistryService(store)
    finally:
        store.close()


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


def test_a_production_shows_its_type_read_only_and_not_verified(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    details = presenter.details(NodeKind.ENVIRONMENT, estate["prod"])
    assert details.chips == (
        Chip("Production", "info"),
        Chip("Read-only", "danger"),
        Chip("Not verified", "neutral"),
    )
    assert details.note == "Production is read-only by default."
    assert details.secondary == ("set_source", "set_target")
    assert details.profile is None


def test_a_sandbox_has_no_read_only_chip(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    details = presenter.details(NodeKind.ENVIRONMENT, estate["uat"])
    assert details.chips == (Chip("Sandbox", "info"), Chip("Not verified", "neutral"))
    assert details.note == "Production is read-only by default."


def test_a_production_open_for_writes_says_so(
    presenter: EnvironmentPresenter, registry: RegistryService, estate: dict[str, str]
) -> None:
    registry.edit_environment(
        estate["prod"],
        alias="PROD",
        expected_type=ExpectedType.PRODUCTION,
        access_policy=AccessPolicy.READ_WRITE,
    )
    details = presenter.details(NodeKind.ENVIRONMENT, estate["prod"])
    assert Chip("Read-only", "danger") not in details.chips
    assert details.note == "Writes are allowed on this production environment."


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
