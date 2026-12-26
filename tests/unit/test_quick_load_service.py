"""INT-044 part 1: the Quick Load service walks one object through target, file, mapping,
check, plan, approval and job start, using only the workbench's own services (QL-01 to
QL-05, QL-08). Every name, key and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import openpyxl
import pytest

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.jobs import JobService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.quick_load import NoStrictMode, QuickLoadService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.core.advisor import LineState
from dataloaderpp.core.journal import JobApi
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.core.models import JobState, Operation, new_id
from dataloaderpp.core.quick_load import (
    BoundOrg,
    QuickCheck,
    QuickLoadMappingChangedError,
    QuickLoadNeedsWorkbenchError,
    QuickLoadNotReadyError,
    QuickLoadUnknownNotAcceptedError,
    QuickTarget,
    UpsertKeyError,
)
from dataloaderpp.core.registry import ExpectedType
from tests.unit._workbench import ACCOUNT, Clock, Workbench

#: Two clean synthetic accounts.
CLEAN = b"Legacy Key,Name,Rating Score,Notes\nQL-001,Alder Works,10,x\nQL-002,Birch Supply,20,y\n"
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


class Gate:
    """A privacy gate the test can switch to strict at any step."""

    def __init__(self) -> None:
        self.on = False
        self.asked: list[str] = []

    def strict(self, client_id: str | None, workspace_id: str) -> bool:
        self.asked.append(workspace_id)
        return self.on


class QuickSetup(Workbench):
    """The workbench's Northwind workspace plus a family, a sandbox, plans, jobs and Quick
    Load over them."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        clock = Clock()
        self.family = self.registry.create_family(self.cid, "Northwind Corp")
        self.sandbox = self.registry.create_environment(
            self.family.id, "NW UAT", ExpectedType.SANDBOX
        )
        self.plans = PlanService(self.workspaces, self.registry, self.files, now=clock)
        self.jobs = JobService(self.workspaces, self.plans, self.files, now=clock)
        self.gate = Gate()
        self.quick = QuickLoadService(
            self.registry,
            self.workspaces,
            self.imports,
            self.mappings,
            self.validation,
            self.plans,
            self.jobs,
            privacy=self.gate,
        )
        self.bound = BoundOrg(
            org_id="00D5g00000QLOAD",
            binding_id=new_id("bind"),
            profile_id=new_id("prof"),
            api_version="66.0",
            verified_at=NOW,
        )
        self.clean = tmp_path / "clean.csv"
        self.clean.write_bytes(CLEAN)

    def target(
        self, operation: Operation = Operation.INSERT, key: str | None = None
    ) -> QuickTarget:
        return QuickTarget(self.sandbox.id, "Account", operation, key)

    def checked(
        self, target: QuickTarget | None = None, path: Path | None = None
    ) -> tuple[str, QuickTarget, QuickCheck]:
        """Steps 1 to 4 for the clean file; returns the table ID, the target and the check."""
        chosen = self.target() if target is None else target
        self.quick.target(self.ws, chosen, ACCOUNT, active_client=self.cid, bound=self.bound)
        table = self.quick.import_file(
            self.ws, self.clean if path is None else path, active_client=self.cid
        )
        mapping = self.quick.suggest(self.ws, table.id, chosen, ACCOUNT, active_client=self.cid)
        saved = self.quick.save_mapping(self.ws, mapping, active_client=self.cid)
        check = self.quick.check(
            self.ws,
            table.id,
            saved.mapping_id,
            ACCOUNT,
            RoutingService(None, clock=lambda: NOW),
            AdvisorService(),
            active_client=self.cid,
        )
        self.mapping = mapping
        return table.id, chosen, check


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[QuickSetup]:
    made = QuickSetup(tmp_path)
    yield made
    made.close()


def test_five_steps_end_in_an_approved_job_on_the_frozen_api(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    assert check.ready, check.blocking_reasons
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    view = setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    assert not view.approved
    approval = setup.quick.approve(
        setup.ws, view.plan.id, typed=view.phrase, approved_by="venkat", active_client=setup.cid
    )
    assert approval.covers(view.plan)
    job = setup.quick.start(setup.ws, view.plan.id, request, active_client=setup.cid)
    assert job.events[-1].state is JobState.APPROVED
    assert job.header.plan_id == view.plan.id
    assert job.header.expected == 2
    # Two rows go by REST Collections, as the router chose and the plan froze.
    assert check.route.adapter is Adapter.COLLECTIONS
    assert job.header.api is JobApi.REST_COLLECTIONS
    # The privacy gate was asked at the target and before every write step.
    assert len(setup.gate.asked) == 4


def test_the_plan_binds_the_route_and_the_load_settings(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    settings = dict(request.settings)
    assert settings["route.adapter"] == "collections"
    assert settings["load.assignment"] == "none"
    assert request.target_org_id == setup.bound.org_id
    assert request.target_binding_id == setup.bound.binding_id


def test_the_suggested_mapping_maps_each_field_once_and_leaves_the_rest_out(
    setup: QuickSetup,
) -> None:
    _, _, check = setup.checked()
    targets = {entry.target for entry in setup.mapping.fields}
    assert {"Legacy_Key__c", "Name", "Rating_Score__c"} <= targets
    assert "Notes" in setup.mapping.excluded_sources
    sources = [entry.source for entry in setup.mapping.fields]
    assert len(sources) == len(set(sources))
    assert check.mapping.readiness is not Readiness.BLOCKED


def test_every_step_shows_the_path_the_type_and_the_verified_org(setup: QuickSetup) -> None:
    context = setup.quick.target(
        setup.ws, setup.target(), ACCOUNT, active_client=setup.cid, bound=setup.bound
    )
    assert context.breadcrumb == "Northwind / Northwind Corp / NW UAT"
    assert context.type_text == "Sandbox"
    assert context.text.endswith("Org 00D5g00000QLOAD ✓ Verified")
    unbound = setup.quick.context(setup.sandbox.id)
    assert unbound.org_text == "Org ID not verified yet: sign in to check it"


def test_delete_goes_to_the_workbench(setup: QuickSetup) -> None:
    with pytest.raises(QuickLoadNeedsWorkbenchError):
        setup.quick.target(
            setup.ws, setup.target(Operation.DELETE), ACCOUNT, active_client=setup.cid
        )


@pytest.mark.parametrize("key", [None, "Name", "Missing__c"])
def test_an_upsert_needs_an_external_id_field_of_the_object(
    setup: QuickSetup, key: str | None
) -> None:
    with pytest.raises(UpsertKeyError):
        setup.quick.target(
            setup.ws, setup.target(Operation.UPSERT, key), ACCOUNT, active_client=setup.cid
        )


def test_an_upsert_on_an_external_id_runs_to_a_ready_check(setup: QuickSetup) -> None:
    target = setup.target(Operation.UPSERT, "legacy_key__c")
    _, _, check = setup.checked(target)
    assert check.ready, check.blocking_reasons
    assert setup.mapping.external_id_field == "legacy_key__c"


def test_a_key_is_only_for_upsert(setup: QuickSetup) -> None:
    with pytest.raises(UpsertKeyError):
        setup.quick.target(
            setup.ws,
            setup.target(Operation.INSERT, "Legacy_Key__c"),
            ACCOUNT,
            active_client=setup.cid,
        )


@pytest.mark.parametrize("name", ["accounts.parquet", "accounts.txt", "accounts.xls"])
def test_only_csv_and_xlsx_are_imported(setup: QuickSetup, name: str) -> None:
    path = setup.tmp / name
    path.write_bytes(CLEAN)
    with pytest.raises(QuickLoadNeedsWorkbenchError):
        setup.quick.import_file(setup.ws, path, active_client=setup.cid)


def test_an_xlsx_file_imports_its_first_sheet(setup: QuickSetup) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    for line in CLEAN.decode().splitlines():
        sheet.append(line.split(","))
    path = setup.tmp / "accounts.xlsx"
    book.save(path)
    table = setup.quick.import_file(setup.ws, path, active_client=setup.cid)
    assert table.row_count == 2


def test_blocked_rows_block_the_plan(setup: QuickSetup) -> None:
    # The workbench's own table has a name too long for Salesforce (row 3).
    target = setup.target()
    mapping = setup.quick.suggest(
        setup.ws, setup.table.id, target, ACCOUNT, active_client=setup.cid
    )
    saved = setup.quick.save_mapping(setup.ws, mapping, active_client=setup.cid)
    check = setup.quick.check(
        setup.ws,
        setup.table.id,
        saved.mapping_id,
        ACCOUNT,
        RoutingService(None, clock=lambda: NOW),
        AdvisorService(),
        active_client=setup.cid,
    )
    assert not check.ready
    request = setup.quick.request(setup.table.id, target, mapping, check, setup.bound)
    with pytest.raises(QuickLoadNotReadyError) as raised:
        setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    assert raised.value.reasons == check.blocking_reasons


def test_without_a_gate_nothing_is_strict() -> None:
    assert NoStrictMode().strict("client", "workspace") is False


# INT-068: one mapping version from the check to the frozen plan


def _check(setup: QuickSetup, table_id: str, mapping_id: str, version: int | None) -> QuickCheck:
    return setup.quick.check(
        setup.ws,
        table_id,
        mapping_id,
        ACCOUNT,
        RoutingService(None, clock=lambda: NOW),
        AdvisorService(),
        active_client=setup.cid,
        version=version,
    )


def test_a_check_pins_the_version_it_was_given(setup: QuickSetup) -> None:
    table_id, _, first = setup.checked()
    saved = first.mapping_version
    # Another window saves a newer version of the same mapping before this page checks.
    newer = setup.mapping.model_copy(update={"fields": setup.mapping.fields[:1]})
    later = setup.quick.save_mapping(setup.ws, newer, active_client=setup.cid)
    assert later.version == saved.version + 1
    check = _check(setup, table_id, saved.mapping_id, saved.version)
    assert check.mapping_version == saved
    assert check.validation.mapping_version == saved.version


def test_a_check_with_no_version_names_the_newest_it_used(setup: QuickSetup) -> None:
    table_id, _, first = setup.checked()
    newer = setup.mapping.model_copy(update={"fields": setup.mapping.fields[:1]})
    later = setup.quick.save_mapping(setup.ws, newer, active_client=setup.cid)
    check = _check(setup, table_id, first.mapping_version.mapping_id, None)
    assert check.mapping_version == later
    assert check.validation.mapping_version == later.version


def test_the_frozen_plan_names_the_checked_version(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    assert request.mapping_sha256 == check.mapping_version.sha256
    view = setup.quick.draft_plan(setup.ws, request, check, active_client=setup.cid)
    assert view.plan.mapping_sha256 == check.mapping_version.sha256


def test_a_mapping_changed_after_the_check_is_refused(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    changed = setup.mapping.model_copy(update={"fields": setup.mapping.fields[:1]})
    with pytest.raises(QuickLoadMappingChangedError):
        setup.quick.request(table_id, target, changed, check, setup.bound)


def test_a_plan_for_another_mapping_hash_is_refused(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    request = setup.quick.request(table_id, target, setup.mapping, check, setup.bound)
    other = request.model_copy(update={"mapping_sha256": "c" * 64})
    with pytest.raises(QuickLoadMappingChangedError):
        setup.quick.draft_plan(setup.ws, other, check, active_client=setup.cid)
    assert setup.plans.list(setup.ws, active_client=setup.cid) == []


# INT-069: unknown results are allowed only after the person accepts them on screen


def _with_unknown(check: QuickCheck, rows: int = 1, *, mapping: bool = False) -> QuickCheck:
    """The check as if ``rows`` rows (and, with ``mapping``, the mapping) came back unknown,
    such as a lookup that could not be checked."""
    validation = check.validation.model_copy(
        update={"rows_unknown": rows, "rows_ready": check.validation.rows_ready - rows}
    )
    report = (
        check.mapping.model_copy(update={"readiness": Readiness.UNKNOWN})
        if mapping
        else check.mapping
    )
    return replace(check, validation=validation, mapping=report)


def test_unknown_results_do_not_block_the_check(setup: QuickSetup) -> None:
    _, _, check = setup.checked()
    unknown = _with_unknown(check, mapping=True)
    assert unknown.ready
    assert unknown.blocking_reasons == ()
    assert unknown.unknowns == (
        "The mapping's fit for the object could not be fully checked.",
        "1 row(s) could not be fully checked, so their result is unknown.",
    )


def test_a_clean_check_has_no_unknowns(setup: QuickSetup) -> None:
    _, _, check = setup.checked()
    assert check.unknowns == ()


def test_unknown_results_need_acceptance_before_the_plan(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    unknown = _with_unknown(check)
    request = setup.quick.request(table_id, target, setup.mapping, unknown, setup.bound)
    with pytest.raises(QuickLoadUnknownNotAcceptedError) as raised:
        setup.quick.draft_plan(setup.ws, request, unknown, active_client=setup.cid)
    assert raised.value.unknowns == unknown.unknowns
    assert setup.plans.list(setup.ws, active_client=setup.cid) == []


def test_accepted_unknown_results_freeze_the_plan(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    unknown = _with_unknown(check)
    request = setup.quick.request(table_id, target, setup.mapping, unknown, setup.bound)
    view = setup.quick.draft_plan(
        setup.ws, request, unknown, active_client=setup.cid, accept_unknown=True
    )
    assert view.plan.mapping_sha256 == check.mapping_version.sha256


def test_accepting_unknown_never_lets_blocked_rows_through(setup: QuickSetup) -> None:
    table_id, target, check = setup.checked()
    blocked = replace(
        _with_unknown(check),
        validation=_with_unknown(check).validation.model_copy(update={"rows_blocked": 1}),
    )
    request = setup.quick.request(table_id, target, setup.mapping, blocked, setup.bound)
    with pytest.raises(QuickLoadNotReadyError):
        setup.quick.draft_plan(
            setup.ws, request, blocked, active_client=setup.cid, accept_unknown=True
        )


def test_the_warnings_count_validation_and_mapping_as_well_as_the_advisor(
    setup: QuickSetup,
) -> None:
    _, _, check = setup.checked()
    warned = replace(
        check,
        validation=check.validation.model_copy(update={"rows_warning": 2}),
        mapping=check.mapping.model_copy(update={"readiness": Readiness.WARNING}),
    )
    advisor = tuple(line.text for line in check.advice.lines if line.state is LineState.WARNING)
    assert warned.warnings == (
        "The mapping has warnings for the object.",
        "2 row(s) have validation warnings.",
        *advisor,
    )


# Board 44: the job data delete, mirrored in the Load step's settings for one job


def test_the_settings_lines_end_with_the_job_data_delete(setup: QuickSetup) -> None:
    setting = [False]
    setup.quick = QuickLoadService(
        setup.registry,
        setup.workspaces,
        setup.imports,
        setup.mappings,
        setup.validation,
        setup.plans,
        setup.jobs,
        privacy=setup.gate,
        delete_job_data=lambda: setting[0],
    )
    _, _, check = setup.checked()
    assert check.settings_lines[-1] == (
        "Delete job data at Salesforce after results are saved: off, from Settings."
    )
    setting[0] = True
    table_id, _, check = setup.checked()
    assert check.settings_lines[-1].endswith(": on, from Settings.")
    # Quick Load itself is off in a strict workspace; the check Plan this load and
    # `dlpp plan create` run says it.
    setup.gate.on = True
    setting[0] = False
    saved = setup.quick.save_mapping(setup.ws, setup.mapping, active_client=setup.cid)
    check = _check(setup, table_id, saved.mapping_id, None)
    assert check.settings_lines[-1].endswith(": on and locked, Accounts is a strict workspace.")


def test_without_the_setting_no_delete_line_is_added(setup: QuickSetup) -> None:
    _, _, check = setup.checked()
    assert not any("Delete job data" in line for line in check.settings_lines)
