"""INT-033 security, changed by INT-148: a read-only environment refuses a plan at creation,
approval and the gate; a production environment can be loaded, and its approval needs I
understand this is a production load as well as the short code, at approval and again at
the gate (CON-04, ENV-07, AC-24, AC-31)."""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from dataloaderpp.core.bindings import VerifiedType
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.plans import (
    ConfirmationMismatchError,
    EnvironmentReadOnlyError,
    ProductionNotAcknowledgedError,
)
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


def test_production_is_loadable_by_default_but_never_without_the_acknowledgement(
    setup: PlanSetup,
) -> None:
    """INT-148 replaces test_production_is_read_only_by_default: production is read-write
    when made, and the approval refuses until the acknowledgement is given."""
    production = setup.environment(ExpectedType.PRODUCTION, "Acme Prod")
    assert production.access_policy is AccessPolicy.READ_WRITE
    plan = setup.create(setup.request(production))
    with pytest.raises(ProductionNotAcknowledgedError):
        setup.approve(plan)
    assert setup.files.list_approvals(setup.workspace.folder, plan.id) == []
    approval = setup.approve(plan, production_acknowledged=True)
    assert approval.production_acknowledged is True
    assert setup.require(plan, setup.request(production)) == (plan, approval)


def test_a_read_only_production_still_refuses(setup: PlanSetup) -> None:
    production = setup.environment(ExpectedType.PRODUCTION, "Acme Prod", AccessPolicy.READ_ONLY)
    with pytest.raises(EnvironmentReadOnlyError):
        setup.create(setup.request(production))
    assert setup.plans.list(setup.workspace.id, active_client=setup.client.id) == []


def test_a_read_only_sandbox_refuses_too(setup: PlanSetup) -> None:
    sandbox = setup.environment(ExpectedType.SANDBOX, "Acme Dev", AccessPolicy.READ_ONLY)
    with pytest.raises(EnvironmentReadOnlyError):
        setup.create(setup.request(sandbox))


def test_production_needs_the_short_code_and_the_acknowledgement(setup: PlanSetup) -> None:
    """INT-148 replaces test_production_set_to_read_write_needs_the_alias: the tick box takes
    the place of typing the environment's name; the short code stays, and neither one is
    enough alone."""
    production = setup.environment(ExpectedType.PRODUCTION, "Acme Prod", AccessPolicy.READ_WRITE)
    plan = setup.create(setup.request(production))
    short = plan.plan_hash[:8]
    assert setup.phrase(plan) == short
    with pytest.raises(ConfirmationMismatchError):
        setup.approve(plan, "0" * 8, production_acknowledged=True)
    with pytest.raises(ConfirmationMismatchError):
        setup.approve(plan, f"Acme Prod {short}", production_acknowledged=True)
    with pytest.raises(ProductionNotAcknowledgedError):
        setup.approve(plan, short)
    approval = setup.approve(plan, short, production_acknowledged=True)
    assert setup.require(plan, setup.request(production)) == (plan, approval)


def test_an_approval_without_the_acknowledgement_does_not_open_the_gate(
    setup: PlanSetup,
) -> None:
    """INT-148: an approval saved without the acknowledgement (one made before it, or a
    target changed to production after it) never starts a production load."""
    plan = setup.create()
    setup.approve(plan)
    changed = parse_contract(
        Environment, setup.sandbox.model_dump() | {"expected_type": ExpectedType.PRODUCTION}
    )
    setup.registry_store.update_environment(changed)
    with pytest.raises(ProductionNotAcknowledgedError):
        setup.require(plan)


def test_a_verified_production_needs_it_whatever_its_label(setup: PlanSetup) -> None:
    """INT-148, CON-04: the acknowledgement follows the org the binding verified, so an
    environment relabelled Sandbox after a production sign-in still asks for it."""
    verified = SimpleNamespace(verified_type=VerifiedType.PRODUCTION)
    setup.plans = setup.service(binding_of=lambda _environment_id: verified)
    plan = setup.create()
    assert setup.plans.needs_acknowledgement(setup.sandbox.id)
    with pytest.raises(ProductionNotAcknowledgedError):
        setup.approve(plan)
    approval = setup.approve(plan, production_acknowledged=True)
    assert setup.require(plan) == (plan, approval)


def test_a_sandbox_needs_no_acknowledgement(setup: PlanSetup) -> None:
    plan = setup.create()
    approval = setup.approve(plan)
    assert approval.production_acknowledged is False
    assert setup.require(plan) == (plan, approval)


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
