"""INT-033: PlanService creates, shows and approves frozen plans in a workspace (CLI-05,
§11.2, AC-11, AC-24)."""

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.models import ApprovalMethod, Operation, new_id
from dataloaderpp.core.plans import (
    ConfirmationMismatchError,
    PlanNotATableError,
    PlanNotFoundError,
    PlanTargetMismatchError,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import ExpectedType, RegistryArchivedError
from dataloaderpp.core.workspace import ArtifactNotFoundError, WorkspaceScopeError
from tests.plan_setup import PlanSetup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[PlanSetup]:
    made = PlanSetup(tmp_path)
    yield made
    made.close()


def test_create_freezes_the_request_with_the_workspace_checksum(setup: PlanSetup) -> None:
    plan = setup.create()
    assert plan.artifact_id == setup.table.id
    assert plan.artifact_sha256 == setup.table.sha256
    assert plan.target_environment_id == setup.sandbox.id
    assert plan.operation is Operation.INSERT
    assert setup.files.get_plan(setup.workspace.folder, plan.id) == plan


def test_show_before_approval(setup: PlanSetup) -> None:
    plan = setup.create()
    view = setup.plans.show(setup.workspace.id, plan.id, active_client=setup.client.id)
    assert view.plan == plan
    assert view.approvals == ()
    assert not view.approved
    assert view.phrase == plan.plan_hash[:8]
    assert view.environment == setup.sandbox


def test_approve_with_the_phrase(setup: PlanSetup) -> None:
    plan = setup.create()
    approval = setup.approve(plan, f"  {plan.plan_hash[:8].upper()} ")
    assert approval.plan_id == plan.id
    assert approval.plan_hash == plan.plan_hash
    assert approval.method is ApprovalMethod.TERMINAL
    assert approval.approved_by == "venkat"
    view = setup.plans.show(setup.workspace.id, plan.id, active_client=setup.client.id)
    assert view.approved
    assert view.approvals == (approval,)


def test_wrong_phrase_records_nothing(setup: PlanSetup) -> None:
    plan = setup.create()
    with pytest.raises(ConfirmationMismatchError):
        setup.approve(plan, "yes")
    assert setup.files.list_approvals(setup.workspace.folder, plan.id) == []


def test_approval_method_is_ui_or_terminal_only(setup: PlanSetup) -> None:
    plan = setup.create()
    with pytest.raises(ContractError):
        setup.plans.approve(
            setup.workspace.id,
            plan.id,
            typed=setup.phrase(plan),
            approved_by="venkat",
            method="auto",  # type: ignore[arg-type]
            active_client=setup.client.id,
        )
    assert setup.files.list_approvals(setup.workspace.folder, plan.id) == []


def test_approver_name_is_required(setup: PlanSetup) -> None:
    plan = setup.create()
    with pytest.raises(ContractError):
        setup.plans.approve(
            setup.workspace.id,
            plan.id,
            typed=setup.phrase(plan),
            approved_by="",
            method=ApprovalMethod.UI,
            active_client=setup.client.id,
        )


def test_several_approvals_are_kept(setup: PlanSetup) -> None:
    plan = setup.create()
    first = setup.approve(plan)
    second = setup.approve(plan)
    view = setup.plans.show(setup.workspace.id, plan.id, active_client=setup.client.id)
    assert view.approvals == (first, second)


def test_unknown_plan(setup: PlanSetup) -> None:
    with pytest.raises(PlanNotFoundError):
        setup.plans.show(setup.workspace.id, new_id("plan"), active_client=setup.client.id)
    with pytest.raises(PlanNotFoundError):
        setup.plans.approve(
            setup.workspace.id,
            new_id("plan"),
            typed="00000000",
            approved_by="venkat",
            method=ApprovalMethod.UI,
            active_client=setup.client.id,
        )


def test_list_plans(setup: PlanSetup) -> None:
    one = setup.create()
    two = setup.create(setup.request(operation=Operation.UPDATE))
    assert setup.plans.list(setup.workspace.id, active_client=setup.client.id) == [one, two]


def test_unknown_artifact(setup: PlanSetup) -> None:
    with pytest.raises(ArtifactNotFoundError):
        setup.create(setup.request(artifact_id=new_id("art")))


def test_source_file_is_not_a_table(setup: PlanSetup) -> None:
    with pytest.raises(PlanNotATableError):
        setup.create(setup.request(artifact_id=setup.imported.source.id))


def test_archived_environment_refuses(setup: PlanSetup) -> None:
    setup.registry.archive_environment(setup.sandbox.id)
    with pytest.raises(RegistryArchivedError):
        setup.create()


def test_archived_family_refuses(setup: PlanSetup) -> None:
    setup.registry.archive_family(setup.family.id)
    with pytest.raises(RegistryArchivedError):
        setup.create()


def test_environment_of_another_client_refuses(setup: PlanSetup) -> None:
    other = setup.registry.create_client("Globex")
    family = setup.registry.create_family(other.id, "Globex")
    environment = setup.registry.create_environment(family.id, "Globex UAT", ExpectedType.SANDBOX)
    with pytest.raises(PlanTargetMismatchError):
        setup.create(setup.request(environment))


def test_unassigned_workspace_cannot_plan(setup: PlanSetup, tmp_path: Path) -> None:
    loose = setup.workspaces.create(None, "Loose").workspace
    with pytest.raises(PlanTargetMismatchError):
        setup.plans.create(loose.id, setup.request(), active_client=None)


def test_workspace_of_another_client_is_out_of_scope(setup: PlanSetup) -> None:
    other = setup.registry.create_client("Globex")
    with pytest.raises(WorkspaceScopeError):
        setup.plans.create(setup.workspace.id, setup.request(), active_client=other.id)


def test_archived_workspace_refuses(setup: PlanSetup) -> None:
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        setup.create()


def test_restart_keeps_plans_and_approvals(setup: PlanSetup) -> None:
    """AC-11: a new service over the same files sees the plan and its approval."""
    plan = setup.create()
    approval = setup.approve(plan)
    setup.plans = setup.service()
    view = setup.plans.show(setup.workspace.id, plan.id, active_client=setup.client.id)
    assert view.plan == plan
    assert view.approvals == (approval,)
    assert setup.require(plan) == (plan, approval)


def test_logs_ids_and_hash_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("tests.int033.plans")
    configure_logging(stream, Redactor(), logger=logger)
    setup = PlanSetup(tmp_path, logger=logger)
    try:
        plan = setup.create(setup.request(settings={"time_zone": "Pacific/Auckland"}))
        setup.approve(plan)
        setup.require(plan, setup.request(settings={"time_zone": "Pacific/Auckland"}))
    finally:
        setup.close()
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    events = [line["event"] for line in lines]
    assert events == ["plan.created", "plan.approved", "plan.cleared"]
    text = stream.getvalue()
    assert plan.plan_hash in text
    assert "Pacific/Auckland" not in text
    assert "venkat" not in text
    assert "time_zone" not in text


def test_plans_for_target_lists_every_plan_that_writes_to_it(setup: PlanSetup) -> None:
    """INT-023 (ENV-12): a rebind lists the plans its old binding leaves blocked."""
    first = setup.create()
    setup.approve(first)
    second = setup.create(setup.request(operation=Operation.UPDATE))
    other = setup.environment(ExpectedType.SANDBOX, "Acme QA")
    setup.create(setup.request(other))
    found = setup.plans.plans_for_target(setup.client.id, setup.sandbox.id)
    assert [f.plan.id for f in found] == [first.id, second.id]
    assert [f.approved for f in found] == [True, False]
    assert {f.workspace_name for f in found} == {"Q4"}
    assert {f.workspace_id for f in found} == {setup.workspace.id}
    assert setup.plans.plans_for_target(setup.client.id, new_id("env")) == []
