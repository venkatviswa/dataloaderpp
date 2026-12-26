"""INT-088: plan this load from Validate. The validated table and its saved mapping version
go to the Load step, where Quick Load's check, typed approval and runner take over. The
target comes from the mapping, the mapping version is the one the checks ran against, the
rows left out stay out, and nothing is sent before the typed approval. Every name, key and
value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.models import Artifact, JobState, Operation
from dataloaderpp.core.plans import ConfirmationMismatchError, ProductionNotAcknowledgedError
from dataloaderpp.ui.quick_load_view import (
    NO_RUNNER,
    VALIDATED_SOURCE,
    QuickLoadPresenter,
    QuickLoadUiError,
    StepIndex,
)
from tests.unit._workbench import ACCOUNT
from tests.unit.test_ui_quick_load_view import Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def _validated(
    setup: Setup, operation: Operation = Operation.INSERT, key: str | None = None
) -> tuple[Artifact, Mapping, int]:
    """The clean table and its saved mapping, as Validate hands them on."""
    target = setup.target(operation, key)
    table = setup.quick.import_file(setup.ws, setup.clean, active_client=setup.cid)
    mapping = setup.quick.suggest(setup.ws, table.id, target, ACCOUNT, active_client=setup.cid)
    saved = setup.quick.save_mapping(setup.ws, mapping, active_client=setup.cid)
    return table, mapping, saved.version


def test_the_load_starts_at_the_check_with_the_validated_table(setup: Setup) -> None:
    made = setup.presenter()
    table, mapping, version = _validated(setup)
    assert made.plan_validated(table, mapping, version, excluded=1)
    assert made.step is StepIndex.CHECK
    assert made.from_validate
    assert made.mapping_version == version
    target = made.target
    assert target is not None
    assert (target.object_name, target.operation) == ("Account", Operation.INSERT)
    lines = {line.caption: line.value for line in made.plan_lines()}
    assert lines["Table"] == f"{VALIDATED_SOURCE} · 2 rows"
    assert lines["Mapping"] == f"v{version}, pinned to this plan"
    assert lines["Object"] == "Account · Insert"
    assert lines["Rows"] == "2 to send · 1 left out, listed in the manifest"
    # Nothing has signed in or been sent yet.
    assert all(not connected for _, connected in setup.port.calls)
    assert setup.runner.ran == []


def test_the_check_plans_it_and_the_typed_approval_runs_it(setup: Setup) -> None:
    made = setup.presenter()
    table, mapping, version = _validated(setup)
    assert made.plan_validated(table, mapping, version)
    assert made.checked(made.check_job()())
    assert made.step is StepIndex.RUN
    approval = made.approval()
    assert approval is not None
    captions = [line.caption for line in approval.summary]
    assert "Table" in captions
    assert "File" not in captions
    assert approval.run_label == "Run insert on NW UAT"
    with pytest.raises(ConfirmationMismatchError):
        made.approve_and_start("WRONG1")
    assert made.job is None
    assert setup.runner.ran == []
    job = made.approve_and_start(approval.phrase)
    assert job.events[-1].state is JobState.APPROVED
    made.ran(made.run_job()())
    assert setup.runner.ran == [(setup.ws, job.header.id, setup.cid)]
    plan = made.plan
    assert plan is not None
    assert plan.plan.artifact_id == table.id


def test_an_upsert_keeps_the_mappings_key(setup: Setup) -> None:
    made = setup.presenter()
    key = made.key_fields("Account")[0]
    table, mapping, version = _validated(setup, Operation.UPSERT, key)
    assert made.plan_validated(table, mapping, version)
    target = made.target
    assert target is not None
    assert target.external_id_field == key
    lines = {line.caption: line.value for line in made.plan_lines()}
    assert lines["Object"] == f"Account · Upsert on {key}"


def test_a_read_only_target_stays_refused(setup: Setup) -> None:
    made = setup.presenter()
    made.start_over()
    made.set_environment(setup.locked.id, "NW Locked")
    table, mapping, version = _validated(setup)
    assert not made.plan_validated(table, mapping, version)
    blocked = made.blocked
    assert blocked is not None
    assert blocked.kind == "read_only"
    assert made.plan is None


def test_a_production_plan_needs_the_box_ticked(setup: Setup) -> None:
    """INT-148: Plan this load to production plans it; the approval needs the box."""
    made = setup.presenter()
    made.start_over()
    made.set_environment(setup.production.id, "NW Prod")
    table, mapping, version = _validated(setup)
    assert made.plan_validated(table, mapping, version)
    assert made.checked(made.check_job()())
    approval = made.approval()
    assert approval is not None
    assert approval.production
    with pytest.raises(ProductionNotAcknowledgedError):
        made.approve_and_start(approval.phrase)
    job = made.approve_and_start(approval.phrase, production_acknowledged=True)
    assert job.events[-1].state is JobState.APPROVED


def test_without_a_runner_nothing_can_be_approved(setup: Setup) -> None:
    made = setup.presenter(runner=False)
    table, mapping, version = _validated(setup)
    assert made.plan_validated(table, mapping, version)
    assert made.checked(made.check_job()())
    approval = made.approval()
    assert approval is not None
    assert not approval.can_run
    assert approval.reason == NO_RUNNER
    with pytest.raises(QuickLoadUiError):
        made.approve_and_start(approval.phrase)


def test_with_no_workspace_there_is_nothing_to_plan(setup: Setup) -> None:
    made = QuickLoadPresenter(setup.quick, setup.port, runner=setup.runner)
    made.set_environment(setup.sandbox.id, "NW UAT")
    table, mapping, version = _validated(setup)
    with pytest.raises(QuickLoadUiError):
        made.plan_validated(table, mapping, version)


def test_a_plan_open_on_an_older_mapping_refuses_to_check(setup: Setup) -> None:
    """INT-097: Load planned with v2 after he saved v3 on Map. A plan opened with v2 now
    refuses the check once a newer version is saved, and says where to go."""
    made = setup.presenter()
    table, mapping, version = _validated(setup)
    assert made.plan_validated(table, mapping, version)
    dropped = mapping.fields[-1]
    newer = mapping.model_copy(
        update={
            "fields": mapping.fields[:-1],
            "excluded_sources": [*mapping.excluded_sources, dropped.source],
        }
    )
    saved = setup.quick.save_mapping(setup.ws, newer, active_client=setup.cid)
    assert saved.version == version + 1
    with pytest.raises(QuickLoadUiError) as refused:
        made.check_job()
    assert str(refused.value) == (
        f"Mapping v{saved.version} was saved after these checks. Run the checks again on Validate."
    )
    assert all(not connected for _, connected in setup.port.calls)
