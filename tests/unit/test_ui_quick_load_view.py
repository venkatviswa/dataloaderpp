"""INT-044 part 2: the Quick Load page's presenter walks the five steps through the Quick
Load service, words each step, keeps the load on its target (ENV-08), voids the plan when
the person goes back, and starts a job only by the typed phrase and only with a runner
(QL-01 to QL-05, QL-08, GUI-04). Every name, key and value here is made up."""

from __future__ import annotations

import getpass
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.core.journal import JobRecord
from dataloaderpp.core.models import JobState, Operation
from dataloaderpp.core.plans import ConfirmationMismatchError, ProductionNotAcknowledgedError
from dataloaderpp.core.registry import AccessPolicy, ExpectedType
from dataloaderpp.core.schema import GlobalDescribe, ObjectDescribe, ObjectSummary
from dataloaderpp.ui import quick_load_view as view
from dataloaderpp.ui.quick_load_view import (
    NO_RUNNER,
    NOT_BOUND,
    NOT_MAPPED,
    QuickLoadPresenter,
    QuickLoadUiError,
    QuickSession,
    StepIndex,
    Tone,
)
from tests.unit._workbench import ACCOUNT
from tests.unit.test_quick_load_service import NOW, QuickSetup, _with_unknown


class Schema:
    def objects(self) -> GlobalDescribe:
        return GlobalDescribe(
            objects=(
                ObjectSummary(name="Contact", label="Contact"),
                ObjectSummary(name="Account", label="Account"),
            )
        )

    def describe(self, object_name: str) -> ObjectDescribe:
        assert object_name.lower() == "account"
        return ACCOUNT


class Port:
    """Sessions for the sandbox only; records each call as (environment, connected)."""

    def __init__(self, setup: QuickSetup) -> None:
        self.known = {setup.sandbox.id}
        self.bound_org = setup.bound
        self.calls: list[tuple[str, bool]] = []
        self.bound = True

    def __call__(self, environment_id: str, connected: bool) -> QuickSession | None:
        self.calls.append((environment_id, connected))
        if environment_id not in self.known:
            return None
        return QuickSession(
            schema=Schema(),
            routing=RoutingService(None, clock=lambda: NOW),
            advisor=AdvisorService(),
            bound=self.bound_org if connected and self.bound else None,
        )


class Runner:
    def __init__(self) -> None:
        self.ran: list[tuple[str, str, str | None]] = []

    def __call__(self, workspace_id: str, job: JobRecord, *, active_client: str | None) -> str:
        self.ran.append((workspace_id, job.header.id, active_client))
        return "2 rows sent"


class Setup(QuickSetup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.production = self.registry.create_environment(
            self.family.id, "NW Prod", ExpectedType.PRODUCTION
        )
        self.other = self.registry.create_environment(
            self.family.id, "NW Dev", ExpectedType.SANDBOX
        )
        # INT-148: production is loadable by default now, so the read-only refusal is shown
        # on an environment set read-only on purpose.
        self.locked = self.registry.create_environment(
            self.family.id, "NW Locked", ExpectedType.SANDBOX, access_policy=AccessPolicy.READ_ONLY
        )
        self.port = Port(self)
        self.port.known |= {self.production.id, self.other.id, self.locked.id}
        self.runner = Runner()

    def presenter(self, *, runner: bool = True) -> QuickLoadPresenter:
        made = QuickLoadPresenter(
            self.quick, self.port, runner=self.runner if runner else None, user=lambda: "venkat"
        )
        made.set_environment(self.sandbox.id, "NW UAT")
        made.set_workspace(self.ws, self.cid)
        return made

    def walk(self, made: QuickLoadPresenter, path: Path | None = None) -> bool:
        """Steps 1 to 4 for the clean file (or ``path``); True when the plan is drafted."""
        assert made.choose_target("Account", Operation.INSERT, None)
        made.imported(made.import_job(self.clean if path is None else path)())
        made.save_mapping()
        return made.checked(made.check_job()())


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def test_five_steps_end_in_a_job_handed_to_the_runner(setup: Setup) -> None:
    made = setup.presenter()
    assert [step.state for step in made.steps()] == ["current", "todo", "todo", "todo", "todo"]
    assert made.choose_target("Account", Operation.INSERT, None)
    assert made.steps()[1].state == "current"
    made.imported(made.import_job(setup.clean)())
    assert made.steps()[2].state == "current"
    assert made.file_text == "clean.csv · 2 rows"
    assert made.save_mapping() == 1
    assert made.steps()[3].state == "current"
    assert made.checked(made.check_job()())
    assert made.step is StepIndex.RUN
    assert [step.state for step in made.steps()] == ["done", "done", "done", "done", "current"]
    approval = made.approval()
    assert approval is not None
    assert approval.can_run
    assert approval.run_label == "Run insert on NW UAT"
    assert made.typed_matches(approval.phrase)
    assert not made.typed_matches("nope")
    job = made.approve_and_start(approval.phrase)
    assert job.events[-1].state is JobState.APPROVED
    plan = made.plan
    assert plan is not None
    assert job.header.plan_id == plan.plan.id
    made.ran(made.run_job()())
    assert setup.runner.ran == [(setup.ws, job.header.id, setup.cid)]
    assert made.outcome == "2 rows sent"
    # The approval was recorded under the person's name, not a generic one.
    shown = setup.plans.show(setup.ws, plan.plan.id, active_client=setup.cid)
    assert shown.approved
    assert shown.approvals[0].approved_by == "venkat"
    # Offline for the target, connected only for the check.
    assert setup.port.calls[-1] == (setup.sandbox.id, True)
    assert all(not connected for _, connected in setup.port.calls[:-1])


def test_without_a_runner_run_stays_off_and_nothing_is_approved(setup: Setup) -> None:
    made = setup.presenter(runner=False)
    assert setup.walk(made)
    approval = made.approval()
    assert approval is not None
    assert not approval.can_run
    assert approval.reason == NO_RUNNER
    with pytest.raises(QuickLoadUiError):
        made.approve_and_start(approval.phrase)
    plan = made.plan
    assert plan is not None
    assert not setup.plans.show(setup.ws, plan.plan.id, active_client=setup.cid).approved
    assert made.job is None


def test_a_wrong_phrase_is_refused_and_starts_nothing(setup: Setup) -> None:
    made = setup.presenter()
    assert setup.walk(made)
    with pytest.raises(ConfirmationMismatchError):
        made.approve_and_start("WRONG1")
    assert made.job is None
    assert setup.runner.ran == []


def test_the_approval_screen_shows_the_load_and_its_safeguards(setup: Setup) -> None:
    made = setup.presenter()
    assert setup.walk(made)
    approval = made.approval()
    assert approval is not None
    summary = {line.caption: line.value for line in approval.summary}
    assert summary["Object"] == "Account · Insert"
    assert summary["Rows"] == "2 to send"
    assert summary["API"].startswith("REST Collections, about 1 request")
    assert summary["File"] == "clean.csv · mapping v1"
    plan = made.plan
    assert plan is not None
    assert summary["Plan hash"] == f"{plan.plan.plan_hash[:4]}…{plan.plan.plan_hash[-4:]}"
    words = {item.text: item.tone for item in approval.safeguards}
    assert words["Org verified this session"] is Tone.SUCCESS
    assert words["Required fields mapped"] is Tone.SUCCESS
    assert words["Plan frozen"] is Tone.SUCCESS
    # Offline routing has no /limits, so the budget reads as not checked, not as fine.
    assert words["API budget not checked"] is Tone.WARNING
    assert approval.settings
    assert "✓ Verified" in made.context_text()
    # INT-074: one plain sentence says what Run does.
    assert approval.execution == (
        "Insert 2 Account rows into NW UAT with REST Collections, in about 1 request."
    )


def test_an_upsert_offers_the_objects_external_id_fields(setup: Setup) -> None:
    made = setup.presenter()
    assert made.objects() == ("Account", "Contact")
    keys = made.key_fields("Account")
    assert keys
    assert "Name" not in keys
    assert made.choose_target("Account", Operation.UPSERT, keys[0])
    target = made.target
    assert target is not None
    assert target.external_id_field == keys[0]
    # A key given with insert is dropped rather than sent.
    made.back()
    assert made.choose_target("Account", Operation.INSERT, keys[0])
    target = made.target
    assert target is not None
    assert target.external_id_field is None


def test_read_only_and_strict_privacy_are_their_own_blocked_states(setup: Setup) -> None:
    made = setup.presenter()
    made.set_environment(setup.locked.id, "NW Locked")
    assert not made.choose_target("Account", Operation.INSERT, None)
    blocked = made.blocked
    assert blocked is not None
    assert blocked.kind == "read_only"
    assert blocked.title == view.READ_ONLY_TITLE
    assert blocked.text == view.READ_ONLY_TEXT
    assert made.step is StepIndex.TARGET
    made.set_environment(setup.sandbox.id, "NW UAT")
    assert made.blocked is None
    setup.gate.on = True
    assert not made.choose_target("Account", Operation.INSERT, None)
    blocked = made.blocked
    assert blocked is not None
    assert blocked.kind == "strict"
    assert "masking policy" in blocked.text


def test_a_production_load_needs_the_box_ticked(setup: Setup) -> None:
    """INT-148, board 45: production is not refused; Run needs the box ticked as well as
    the short code, and the service refuses an approval without it."""
    made = setup.presenter()
    made.set_environment(setup.production.id, "NW Prod")
    assert made.choose_target("Account", Operation.INSERT, None)
    assert made.blocked is None
    made.imported(made.import_job(setup.clean)())
    assert made.save_mapping() == 1
    assert made.checked(made.check_job()())
    approval = made.approval()
    assert approval is not None
    assert approval.production
    assert "NW Prod" in approval.production_note
    assert view.PRODUCTION_ACK == "I understand this is a production load"
    assert not made.typed_matches(approval.phrase)
    assert made.typed_matches(approval.phrase, acknowledged=True)
    with pytest.raises(ProductionNotAcknowledgedError):
        made.approve_and_start(approval.phrase)
    assert made.job is None
    job = made.approve_and_start(approval.phrase, production_acknowledged=True)
    assert job.events[-1].state is JobState.APPROVED
    plan = made.plan
    assert plan is not None
    shown = setup.plans.show(setup.ws, plan.plan.id, active_client=setup.cid)
    assert shown.approvals[0].production_acknowledged is True


def test_a_sandbox_load_shows_no_box(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    made.save_mapping()
    assert made.checked(made.check_job()())
    approval = made.approval()
    assert approval is not None
    assert not approval.production
    assert approval.production_note == ""


def test_an_unbound_environment_says_to_connect_first(setup: Setup) -> None:
    made = setup.presenter()
    made.set_environment("env_unknown", "Nowhere")
    with pytest.raises(QuickLoadUiError, match="Connect it first"):
        made.choose_target("Account", Operation.INSERT, None)
    assert NOT_BOUND.startswith("This environment has no saved sign-in")


def test_the_tree_never_retargets_an_open_load(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    assert not made.set_environment(setup.other.id, "NW Dev")
    target = made.target
    assert target is not None
    assert target.environment_id == setup.sandbox.id
    assert made.environment_label == "NW UAT"
    assert "This load stays on NW UAT" in made.tree_note
    assert "NW Dev" in made.tree_note
    # Back to the target step, the tree's environment is the load's again.
    made.back()
    assert made.target is None
    assert made.environment_label == "NW Dev"
    assert made.tree_note == ""


def test_going_back_past_the_check_voids_the_plan(setup: Setup) -> None:
    made = setup.presenter()
    assert setup.walk(made)
    assert made.plan is not None
    made.back()
    assert made.steps()[3].state == "current"
    made.back()
    assert made.step is StepIndex.MAP
    assert made.plan is None
    assert made.check is None
    assert made.approval() is None
    made.save_mapping()
    assert made.checked(made.check_job()())
    assert made.plan is not None


def test_the_mapping_rows_follow_the_file_and_can_be_changed(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    rows = made.map_rows()
    assert [row.source for row in rows] == ["Legacy Key", "Name", "Rating Score", "Notes"]
    notes = rows[-1]
    assert not notes.mapped
    assert notes.target == NOT_MAPPED
    assert made.map_summary() == "3 mapped · 1 left out"
    assert "AnnualRevenue" in made.field_choices()
    # A field takes one column: giving Name to Notes leaves the Name column out.
    made.set_field("Notes", "Name")
    by_source = {row.source: row for row in made.map_rows()}
    assert by_source["Notes"].target == "Name"
    assert not by_source["Name"].mapped
    made.set_field("Notes", None)
    assert not {row.source: row for row in made.map_rows()}["Notes"].mapped
    assert made.map_summary() == "2 mapped · 2 left out"


def test_the_last_mapped_column_cant_be_left_out(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    for row in made.map_rows()[:2]:
        made.set_field(row.source, None)
    with pytest.raises(QuickLoadUiError, match="at least one"):
        made.set_field("Rating Score", None)


def test_blocked_rows_keep_the_load_at_the_check_with_reasons(setup: Setup) -> None:
    made = setup.presenter()
    assert not setup.walk(made, setup.tmp / "accounts.csv")
    assert made.step is StepIndex.CHECK
    assert made.plan is None
    reasons = made.reasons()
    assert reasons[0] == "The mapping is not ready for the object."
    assert any(reason.startswith("A required field has no column") for reason in reasons[1:])
    # The workbench's own file maps no required name, so the mapping blocks the load.
    tiles = {tile.key: tile for tile in made.tiles()}
    assert tiles["mapping"].tone is Tone.DANGER
    assert tiles["mapping"].value == "Blocked"
    assert tiles["budget"].value == "Not checked"
    assert tiles["api"].value == "REST Collections"
    words = {word for _tone, word, _text, _rules in made.advisor_lines()}
    assert words <= {"Info", "Warning", "Blocks", "Not checked"}
    assert all(rules for *_rest, rules in made.advisor_lines())


def test_a_new_workspace_starts_a_new_load(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.set_workspace(None, None)
    assert made.target is None
    assert made.step is StepIndex.TARGET
    with pytest.raises(QuickLoadUiError, match="workspace"):
        made.choose_target("Account", Operation.INSERT, None)


def test_the_approver_is_the_operating_system_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(getpass, "getuser", lambda: "  sam  ")
    assert view.approver() == "sam"

    def fails() -> str:
        raise OSError

    monkeypatch.setattr(getpass, "getuser", fails)
    assert view.approver() == view.UNKNOWN_USER


# INT-068: the page checks the version it saved


def test_the_page_checks_the_version_it_saved(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    version = made.save_mapping()
    job = made.check_job()
    # Another window saves a newer version of the same mapping before the check runs.
    newest = setup.mappings.mappings(setup.ws, active_client=setup.cid)[0]
    _, mapping = setup.mappings.load(setup.ws, newest.mapping_id, active_client=setup.cid)
    newer = mapping.model_copy(update={"fields": mapping.fields[:1]})
    assert setup.mappings.save(setup.ws, newer, active_client=setup.cid).version == version + 1
    assert made.checked(job())
    check = made.check
    assert check is not None
    assert check.mapping_version.version == version
    assert check.validation.mapping_version == version
    assert made.plan is not None
    assert made.plan.plan.mapping_sha256 == check.mapping_version.sha256


# INT-069: unknown results wait at the check for the person to accept them


def _walk_unknown(setup: Setup, made: QuickLoadPresenter) -> bool:
    """Steps 1 to 4 with one row's result unknown; True when the plan is drafted."""
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    made.save_mapping()
    session, check = made.check_job()()
    return made.checked((session, _with_unknown(check)))


def test_unknown_results_wait_at_the_check_for_acceptance(setup: Setup) -> None:
    made = setup.presenter()
    assert not _walk_unknown(setup, made)
    assert made.step is StepIndex.CHECK
    assert made.plan is None
    assert made.awaiting_unknown
    assert made.reasons() == ()
    assert made.unknowns() == ("1 row(s) could not be fully checked, so their result is unknown.",)
    # The rows tile counts only rows known to be ready.
    tiles = {tile.key: tile for tile in made.tiles()}
    assert tiles["ready"].value == "1"


def test_accepting_unknown_results_drafts_the_plan(setup: Setup) -> None:
    made = setup.presenter()
    assert not _walk_unknown(setup, made)
    assert made.accept_unknown()
    assert made.step is StepIndex.RUN
    assert made.plan is not None
    assert not made.awaiting_unknown
    approval = made.approval()
    assert approval is not None
    words = {item.text: item.tone for item in approval.safeguards}
    assert words["1 unknown result accepted"] is Tone.WARNING
    assert approval.warnings[0] == (
        "1 row(s) could not be fully checked, so their result is unknown."
    )


def test_a_clean_check_never_asks_to_accept_unknown(setup: Setup) -> None:
    made = setup.presenter()
    assert setup.walk(made)
    assert not made.awaiting_unknown
    assert made.unknowns() == ()
    with pytest.raises(QuickLoadUiError):
        made.accept_unknown()


def test_the_approval_counts_every_warning(setup: Setup) -> None:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    made.save_mapping()
    session, check = made.check_job()()
    warned = replace(check, validation=check.validation.model_copy(update={"rows_warning": 2}))
    assert made.checked((session, warned))
    approval = made.approval()
    assert approval is not None
    assert approval.warnings == warned.warnings
    words = {item.text: item.tone for item in approval.safeguards}
    count = len(warned.warnings)
    assert words[f"{count} warning{'' if count == 1 else 's'} to review"] is Tone.WARNING


def test_the_open_workspace_and_the_loads_environment(setup: Setup) -> None:
    """INT-072: the page compares a change that waited with these."""
    made = setup.presenter()
    assert made.workspace_id == setup.ws
    assert made.client_id == setup.cid
    assert made.load_environment_id == setup.sandbox.id
    assert made.choose_target("Account", Operation.INSERT, None)
    assert not made.set_environment(setup.other.id, "NW Dev")
    assert made.load_environment_id == setup.sandbox.id


def test_a_check_set_aside_leaves_no_plan_until_a_fresh_check(setup: Setup) -> None:
    """INT-072: a check whose context moved is dropped; approval needs a fresh check."""
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    made.save_mapping()
    made.check_job()()
    made.drop_check()
    assert made.step is StepIndex.CHECK
    assert made.check is None
    assert made.plan is None
    assert made.approval() is None
    with pytest.raises(QuickLoadUiError):
        made.approve_and_start("anything")
    assert made.checked(made.check_job()())
    assert made.plan is not None
