"""INT-044: Quick Load keeps every workbench gate (QL-03, QL-04, REL-03): strict privacy
refuses at the target and again at every write step, production stays read-only, nothing
starts without a typed approval, and a rebind voids the plan. Synthetic data only."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from dataloaderpp.core.errors import ApprovalMismatchError
from dataloaderpp.core.models import new_id
from dataloaderpp.core.plans import (
    ConfirmationMismatchError,
    EnvironmentReadOnlyError,
    PlanChangedError,
    PlanTargetMismatchError,
)
from dataloaderpp.core.quick_load import QuickLoadStrictPrivacyError, QuickTarget
from dataloaderpp.core.registry import ExpectedType
from tests.unit._workbench import ACCOUNT
from tests.unit.test_quick_load_service import QuickSetup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[QuickSetup]:
    made = QuickSetup(tmp_path)
    yield made
    made.close()


def test_strict_privacy_refuses_before_any_file_is_read(setup: QuickSetup) -> None:
    setup.gate.on = True
    before = setup.workspaces.list_artifacts(setup.ws, active_client=setup.cid)
    with pytest.raises(QuickLoadStrictPrivacyError):
        setup.quick.target(setup.ws, setup.target(), ACCOUNT, active_client=setup.cid)
    assert setup.workspaces.list_artifacts(setup.ws, active_client=setup.cid) == before


def test_strict_privacy_turned_on_later_refuses_every_write_step(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    view = setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    setup.gate.on = True
    with pytest.raises(QuickLoadStrictPrivacyError):
        setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    with pytest.raises(QuickLoadStrictPrivacyError):
        setup.quick.approve(
            setup.ws, view.plan.id, typed=view.phrase, approved_by="venkat", active_client=setup.cid
        )
    setup.gate.on = False
    setup.quick.approve(
        setup.ws, view.plan.id, typed=view.phrase, approved_by="venkat", active_client=setup.cid
    )
    setup.gate.on = True
    with pytest.raises(QuickLoadStrictPrivacyError):
        setup.quick.start(setup.ws, view.plan.id, request, active_client=setup.cid)


def test_production_is_refused_at_the_first_step(setup: QuickSetup) -> None:
    production = setup.registry.create_environment(
        setup.family.id, "NW Prod", ExpectedType.PRODUCTION
    )
    target = QuickTarget(production.id, "Account", setup.target().operation)
    with pytest.raises(EnvironmentReadOnlyError):
        setup.quick.target(setup.ws, target, ACCOUNT, active_client=setup.cid)


def test_another_clients_environment_is_refused(setup: QuickSetup) -> None:
    other = setup.registry.create_client("Contoso")
    family = setup.registry.create_family(other.id, "Contoso Corp")
    sandbox = setup.registry.create_environment(family.id, "CT UAT", ExpectedType.SANDBOX)
    target = QuickTarget(sandbox.id, "Account", setup.target().operation)
    with pytest.raises(PlanTargetMismatchError):
        setup.quick.target(setup.ws, target, ACCOUNT, active_client=setup.cid)


def test_nothing_starts_without_an_approval(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    view = setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    with pytest.raises(ApprovalMismatchError):
        setup.quick.start(setup.ws, view.plan.id, request, active_client=setup.cid)


def test_a_wrong_phrase_does_not_approve(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    view = setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    with pytest.raises(ConfirmationMismatchError):
        setup.quick.approve(
            setup.ws, view.plan.id, typed="yes", approved_by="venkat", active_client=setup.cid
        )


def test_a_rebind_after_approval_voids_the_plan(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    view = setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    setup.quick.approve(
        setup.ws, view.plan.id, typed=view.phrase, approved_by="venkat", active_client=setup.cid
    )
    rebound = replace(setup.bound, binding_id=new_id("bind"))
    current = setup.quick.request(table_id, target, setup.mapping, check, rebound)
    with pytest.raises(PlanChangedError):
        setup.quick.start(setup.ws, view.plan.id, current, active_client=setup.cid)
