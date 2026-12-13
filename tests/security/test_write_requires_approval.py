"""INT-033 security: no write without an approval bound to the exact plan hash, and any
change to what was approved voids it (CLI-05, CLI-06, XREF-05)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from dataloaderpp.application.transforms import TransformService
from dataloaderpp.core.errors import ApprovalMismatchError
from dataloaderpp.core.models import Approval, ApprovalMethod, Operation, new_id
from dataloaderpp.core.plans import ConfirmationMismatchError, PlanChangedError
from dataloaderpp.core.registry import new_environment_id
from dataloaderpp.core.transforms import Operation as TransformOperation
from tests.plan_setup import PlanSetup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[PlanSetup]:
    made = PlanSetup(tmp_path)
    yield made
    made.close()


def test_no_approval_no_write(setup: PlanSetup) -> None:
    plan = setup.create()
    with pytest.raises(ApprovalMismatchError):
        setup.require(plan)


def test_approved_plan_clears_the_gate(setup: PlanSetup) -> None:
    plan = setup.create()
    approval = setup.approve(plan)
    assert setup.require(plan) == (plan, approval)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mapping_sha256", "c" * 64),
        ("settings", {"assignment_rules": "on", "time_zone": "UTC"}),
        ("settings", {"assignment_rules": "off", "time_zone": "UTC", "batch_size": "10"}),
        ("translation_version", "xref-1"),
        ("target_binding_id", new_id("bind")),
        ("target_profile_id", new_id("prof")),
        ("target_org_id", "00D5g00000ZZZZZ"),
        ("operation", Operation.UPSERT),
        ("api_version", "65.0"),
        ("policy_version", "p1"),
    ],
)
def test_any_change_after_approval_voids_it(setup: PlanSetup, field: str, value: Any) -> None:
    plan = setup.create()
    setup.approve(plan)
    with pytest.raises(PlanChangedError):
        setup.require(plan, setup.request(**{field: value}))


def test_a_different_artifact_voids_it(setup: PlanSetup) -> None:
    plan = setup.create()
    setup.approve(plan)
    step = TypeAdapter(TransformOperation).validate_python({"op": "trim", "columns": ["Name"]})
    changed = TransformService(setup.workspaces, setup.files, now=setup.clock).apply(
        setup.workspace.id, setup.table.id, step, active_client=setup.client.id
    )
    with pytest.raises(PlanChangedError):
        setup.require(plan, setup.request(artifact_id=changed.table.id))


def test_a_different_environment_voids_it(setup: PlanSetup) -> None:
    plan = setup.create()
    setup.approve(plan)
    with pytest.raises(PlanChangedError):
        setup.require(plan, setup.request(target_environment_id=new_environment_id()))


def test_translation_version_change_voids_it(setup: PlanSetup) -> None:
    """XREF-05: a new translation table version needs a new approval."""
    plan = setup.create(setup.request(translation_version="xref-1"))
    setup.approve(plan)
    assert setup.require(plan, setup.request(translation_version="xref-1"))[0] == plan
    with pytest.raises(PlanChangedError):
        setup.require(plan, setup.request(translation_version="xref-2"))


def test_approval_of_another_plan_does_not_cover(setup: PlanSetup) -> None:
    one = setup.create()
    two = setup.create(setup.request(operation=Operation.UPDATE))
    setup.approve(one)
    with pytest.raises(ApprovalMismatchError):
        setup.require(two, setup.request(operation=Operation.UPDATE))


def test_approval_with_a_wrong_hash_does_not_cover(setup: PlanSetup) -> None:
    """Even an approval row written straight to the store must carry the exact hash."""
    plan = setup.create()
    setup.files.record_approval(
        setup.workspace.folder,
        Approval(
            id=new_id("apr"),
            plan_id=plan.id,
            plan_hash="0" * 64,
            approved_by="someone",
            method=ApprovalMethod.UI,
            approved_at=setup.clock(),
        ),
    )
    with pytest.raises(ApprovalMismatchError):
        setup.require(plan)


@pytest.mark.parametrize("typed", ["", "y", "yes", "--yes", "approve", "true"])
def test_no_shortcut_approves(setup: PlanSetup, typed: str) -> None:
    plan = setup.create()
    with pytest.raises(ConfirmationMismatchError):
        setup.approve(plan, typed)
    with pytest.raises(ApprovalMismatchError):
        setup.require(plan)


def test_a_new_plan_needs_its_own_approval(setup: PlanSetup) -> None:
    """A changed request is a new plan with a new ID; the old approval does not carry over."""
    old = setup.create()
    setup.approve(old)
    new = setup.create(setup.request(mapping_sha256="c" * 64))
    assert new.id != old.id
    assert new.plan_hash != old.plan_hash
    with pytest.raises(ApprovalMismatchError):
        setup.require(new, setup.request(mapping_sha256="c" * 64))
