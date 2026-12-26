"""INT-143: a strict workspace loads through the workbench, never through Quick Load.

Plan this load and `dlpp plan create` run over the Quick Load service with its own strict
refusal off (QL-04 stays for the Quick Load tool), and the plan service's strict release
checks decide: Validate's clean rows of an approved masked table go to a verified sandbox,
and everything else is refused. Every name, key and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.jobs import JobService
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.plans import PlanService, PlanView
from dataloaderpp.application.quick_load import QuickLoadService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.application.validation import ValidationService
from dataloaderpp.core.bindings import VerifiedType
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.models import JobState, Operation, new_id
from dataloaderpp.core.plans import PlanRequest
from dataloaderpp.core.quick_load import (
    BoundOrg,
    QuickCheck,
    QuickLoadStrictPrivacyError,
    QuickTarget,
)
from dataloaderpp.core.registry import AccessPolicy, ExpectedType
from dataloaderpp.core.strict_release import StrictArtifactError, StrictTargetError
from dataloaderpp.engines.privacy_gate import rows_outside
from tests.unit.test_masking_strategies import Setup
from tests.unit.test_strict_release import CONTACT, Strict

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
MAPPING = Mapping.model_validate(
    {
        "mapping_id": "contacts",
        "object": "Contact",
        "operation": "insert",
        "fields": [
            {"target": "Legacy_Key__c", "source": "Legacy_Key__c"},
            {"target": "FirstName", "source": "FirstName"},
        ],
    }
)


class Route(Strict):
    """A strict client's workspace with real environments of each verified type, and the
    workbench's load (Quick Load's service with its own refusal off) over plans that run
    the strict release checks."""

    def __init__(self, setup: Setup) -> None:
        super().__init__(setup)
        workspaces, store = setup.workspaces, setup.store
        self.mappings = MappingService(workspaces, store)
        self.validation = ValidationService(workspaces, store, self.mappings)
        self.plans = PlanService(workspaces, self.registry, store, release=self.release)
        self.jobs = JobService(workspaces, self.plans, store)
        family = self.registry.create_family(self.client, "Acme Corp")
        self.envs: dict[str, str] = {}
        for name, expected, verified in (
            ("sandbox", ExpectedType.SANDBOX, VerifiedType.SANDBOX),
            ("production", ExpectedType.PRODUCTION, VerifiedType.PRODUCTION),
            ("developer", ExpectedType.DEVELOPER, VerifiedType.DEVELOPER),
            ("unverified", ExpectedType.SANDBOX, None),
        ):
            env = self.registry.create_environment(
                family.id, f"Acme {name}", expected, access_policy=AccessPolicy.READ_WRITE
            )
            self.envs[name] = env.id
            if verified is not None:
                self.bindings.types[env.id] = verified
        self.bound = BoundOrg(
            org_id="00D5g00000STRCT",
            binding_id=new_id("bind"),
            profile_id=new_id("prof"),
            api_version="66.0",
            verified_at=NOW,
        )
        self.workbench = self.service(refuse_strict=False)
        self.quick_load = self.service(refuse_strict=True)
        self.strict_client()

    def service(self, *, refuse_strict: bool) -> QuickLoadService:
        setup = self.setup
        return QuickLoadService(
            self.registry,
            setup.workspaces,
            None,  # type: ignore[arg-type]  # no file is imported on this route
            self.mappings,
            self.validation,
            self.plans,
            self.jobs,
            privacy=self.release,
            refuse_strict=refuse_strict,
        )

    @property
    def ws(self) -> str:
        return self.setup.workspace.id

    def clean_rows(self, table_id: str) -> str:
        """Validate's clean rows of ``table_id``, as Plan this load starts from (INT-088)."""
        saved = self.mappings.save(self.ws, MAPPING, active_client=self.client)
        run = self.validation.run(
            self.ws, table_id, saved.mapping_id, CONTACT, active_client=self.client
        )
        return self.validation.keep_clean(run, active_client=self.client).table.id

    def checked(self, table_id: str) -> QuickCheck:
        saved = self.mappings.save(self.ws, MAPPING, active_client=self.client)
        return self.workbench.check(
            self.ws,
            table_id,
            saved.mapping_id,
            CONTACT,
            RoutingService(None, clock=lambda: NOW),
            AdvisorService(),
            active_client=self.client,
        )

    def plan(
        self, table_id: str, environment: str = "sandbox"
    ) -> tuple[str, tuple[PlanView, PlanRequest]]:
        """Check, request and draft, as Plan this load and `dlpp plan create` do."""
        check = self.checked(table_id)
        target = QuickTarget(self.envs[environment], "Contact", Operation.INSERT, None)
        request = self.workbench.request(table_id, target, MAPPING, check, self.bound)
        view = self.workbench.draft_plan(
            self.ws, request, check, active_client=self.client, accept_unknown=True
        )
        return view.plan.id, (view, request)


@pytest.fixture
def route(tmp_path: Path) -> Iterator[Route]:
    setup = Setup(tmp_path)
    try:
        yield Route(setup)
    finally:
        setup.registry_store.close()


def test_validated_rows_of_an_approved_masked_table_load_to_a_verified_sandbox(
    route: Route,
) -> None:
    masked = route.masked()
    clean = route.clean_rows(masked)
    assert rows_outside(route.path(clean), route.path(masked)) == 0
    assert route.release.is_strict(route.workspace)

    route.workbench.target(
        route.ws,
        QuickTarget(route.envs["sandbox"], "Contact", Operation.INSERT, None),
        CONTACT,
        active_client=route.client,
        bound=route.bound,
    )
    plan_id, (view, request) = route.plan(clean)
    approval = route.workbench.approve(
        route.ws, plan_id, typed=view.phrase, approved_by="qa", active_client=route.client
    )
    assert approval.covers(view.plan)
    job = route.workbench.start(route.ws, plan_id, request, active_client=route.client)
    assert job.events[-1].state is JobState.APPROVED
    # The CLI approves with the plan service and starts with the job service directly;
    # both run the same release check, and it still clears this table.
    route.plans.require_approved(route.ws, plan_id, request, active_client=route.client)


def test_a_retry_of_failed_validated_rows_loads_only_unchanged_rows(route: Route) -> None:
    """Retry (INT-127) cuts a table of failed rows from the table a job loaded: from
    Validate's clean rows here. It plans only while every row is unchanged."""
    clean = route.clean_rows(route.masked())
    rows = pl.read_parquet(route.path(clean))
    route.plan(route.retry(clean, rows.head(1)))
    edited = route.retry(clean, rows.head(1).with_columns(pl.lit("Zed").alias("FirstName")))
    with pytest.raises(StrictArtifactError, match="1 rows of the retry table"):
        route.plan(edited)


def test_the_quick_load_tool_still_refuses_a_strict_workspace(route: Route) -> None:
    target = QuickTarget(route.envs["sandbox"], "Contact", Operation.INSERT, None)
    with pytest.raises(QuickLoadStrictPrivacyError):
        route.quick_load.target(
            route.ws, target, CONTACT, active_client=route.client, bound=route.bound
        )


def test_an_unmasked_or_unapproved_table_is_refused(route: Route) -> None:
    with pytest.raises(StrictArtifactError, match="isn't a masked table"):
        route.plan(route.clean_rows(route.setup.table.id))
    unapproved = route.masked(approve=False)
    with pytest.raises(StrictArtifactError, match="no privacy gate approval"):
        route.plan(route.clean_rows(unapproved))


@pytest.mark.parametrize(
    ("environment", "words"),
    [
        ("production", "a production org"),
        ("developer", "a developer org"),
        ("unverified", "not verified yet"),
    ],
)
def test_production_developer_and_unverified_orgs_are_refused(
    route: Route, environment: str, words: str
) -> None:
    clean = route.clean_rows(route.masked())
    with pytest.raises(StrictTargetError, match=words):
        route.plan(clean, environment)
