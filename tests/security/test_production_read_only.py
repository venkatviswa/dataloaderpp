"""INT-033 security: production is read-only by default; a read-only environment refuses a
plan at creation, approval and the gate; a production environment set to read-write needs
its alias typed (CON-04, AC-24)."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.plans import ConfirmationMismatchError, EnvironmentReadOnlyError
from dataloaderpp.core.registry import (
    AccessPolicy,
    Environment,
    ExpectedType,
    RegistryArchivedError,
)
from tests.plan_setup import PlanSetup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[PlanSetup]:
    made = PlanSetup(tmp_path)
    yield made
    made.close()


def _set_policy(setup: PlanSetup, environment: Environment, policy: AccessPolicy) -> None:
    """The registry has no policy editor yet (INT-023), so the store is changed directly."""
    changed = parse_contract(Environment, environment.model_dump() | {"access_policy": policy})
    setup.registry_store.update_environment(changed)


def test_production_is_read_only_by_default(setup: PlanSetup) -> None:
    production = setup.environment(ExpectedType.PRODUCTION, "Acme Prod")
    assert production.access_policy is AccessPolicy.READ_ONLY
    with pytest.raises(EnvironmentReadOnlyError):
        setup.create(setup.request(production))
    assert setup.plans.list(setup.workspace.id, active_client=setup.client.id) == []


def test_a_read_only_sandbox_refuses_too(setup: PlanSetup) -> None:
    sandbox = setup.environment(ExpectedType.SANDBOX, "Acme Dev", AccessPolicy.READ_ONLY)
    with pytest.raises(EnvironmentReadOnlyError):
        setup.create(setup.request(sandbox))


def test_production_set_to_read_write_needs_the_alias(setup: PlanSetup) -> None:
    production = setup.environment(ExpectedType.PRODUCTION, "Acme Prod", AccessPolicy.READ_WRITE)
    plan = setup.create(setup.request(production))
    short = plan.plan_hash[:8]
    assert setup.phrase(plan) == f"Acme Prod {short}"
    with pytest.raises(ConfirmationMismatchError):
        setup.approve(plan, short)
    with pytest.raises(ConfirmationMismatchError):
        setup.approve(plan, f"acme prod {short}")
    approval = setup.approve(plan, f"Acme Prod {short}")
    assert setup.require(plan, setup.request(production)) == (plan, approval)


def test_read_only_after_approval_stops_the_gate(setup: PlanSetup) -> None:
    plan = setup.create()
    setup.approve(plan)
    _set_policy(setup, setup.sandbox, AccessPolicy.READ_ONLY)
    with pytest.raises(EnvironmentReadOnlyError):
        setup.require(plan)


def test_read_only_before_approval_stops_the_approval(setup: PlanSetup) -> None:
    plan = setup.create()
    _set_policy(setup, setup.sandbox, AccessPolicy.READ_ONLY)
    with pytest.raises(EnvironmentReadOnlyError):
        setup.approve(plan)
    assert setup.files.list_approvals(setup.workspace.folder, plan.id) == []


def test_archived_after_approval_stops_the_gate(setup: PlanSetup) -> None:
    """AC-24: an archived environment cannot launch a new job."""
    plan = setup.create()
    setup.approve(plan)
    setup.registry.archive_environment(setup.sandbox.id)
    with pytest.raises(RegistryArchivedError):
        setup.require(plan)


def test_archived_before_approval_stops_the_approval(setup: PlanSetup) -> None:
    plan = setup.create()
    setup.registry.archive_environment(setup.sandbox.id)
    with pytest.raises(RegistryArchivedError):
        setup.approve(plan)


def test_archived_client_stops_the_gate(setup: PlanSetup) -> None:
    plan = setup.create()
    setup.approve(plan)
    setup.registry.archive_client(setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.require(plan)
