"""Quick Load service (INT-044, SPEC §3.4).

Five steps for one object, each a call into the workbench's own services: the import
service reads the file, the mapping service suggests and saves the mapping, the validation
service, the router and the Load Advisor check it, the plan service freezes and approves the
plan, and the job service starts the job. Nothing here builds a plan, an approval or a job
record itself, so no gate can be skipped (QL-03). The privacy gate is asked at the target and
again before every write step (QL-04, REL-03).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.jobs import JobService
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.plans import PlanService, PlanView
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.application.validation import TargetChecks, ValidationService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core import mapping as mapping_model
from dataloaderpp.core.advisor import Scenario, ScenarioObject
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.imports import CsvOptions, XlsxOptions
from dataloaderpp.core.journal import JobApi, JobRecord
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.mapping import Mapping, SourceColumn, mapping_sha256
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.models import Approval, ApprovalMethod, Artifact, ExecutionPlan, Operation
from dataloaderpp.core.plans import PlanRequest
from dataloaderpp.core.preflight import PreflightOptions
from dataloaderpp.core.quick_load import (
    BoundOrg,
    QuickCheck,
    QuickContext,
    QuickLoadMappingChangedError,
    QuickLoadNotReadyError,
    QuickLoadStrictPrivacyError,
    QuickLoadUnknownNotAcceptedError,
    QuickTarget,
    UpsertKeyError,
    context_for,
    require_file,
    require_operation,
)
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.routing import ROUTE_PREFIX, route_settings
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.workspace import ArtifactNotFoundError
from dataloaderpp.core.xref import DEFAULT_OWNER_SETTING, user_match_version

_LOGGER = logging.getLogger("dataloaderpp.quick_load")

_JOB_API = {Adapter.COLLECTIONS: JobApi.REST_COLLECTIONS, Adapter.BULK2: JobApi.BULK_INGEST}


#: Board 44: the Settings line, mirrored in the Load step for one job.
DELETE_JOB_DATA: Final = "Delete job data at Salesforce after results are saved"


class PrivacyGate(Protocol):
    """Whether the workspace or its client is in strict privacy mode (QL-04)."""

    def strict(self, client_id: str | None, workspace_id: str) -> bool: ...


class NoStrictMode:
    """Strict privacy mode arrives with the privacy studio (0.6.0); until then nothing is
    strict. The refusal itself is built and tested with a strict gate."""

    def strict(self, client_id: str | None, workspace_id: str) -> bool:
        return False


class QuickLoadService:
    """The five steps of Quick Load over the workbench's services."""

    def __init__(
        self,
        registry: RegistryService,
        workspaces: WorkspaceService,
        imports: ImportService,
        mappings: MappingService,
        validation: ValidationService,
        plans: PlanService,
        jobs: JobService,
        *,
        privacy: PrivacyGate | None = None,
        delete_job_data: Callable[[], bool] | None = None,
        refuse_strict: bool = True,
        logger: logging.Logger | None = None,
    ) -> None:
        self._registry = registry
        self._workspaces = workspaces
        self._imports = imports
        self._mappings = mappings
        self._validation = validation
        self._plans = plans
        self._jobs = jobs
        self._privacy: PrivacyGate = privacy if privacy is not None else NoStrictMode()
        #: Board 44: whether ``jobs.delete_job_data`` is on now, for the plan's settings line.
        self._delete_job_data = delete_job_data
        #: QL-04: the Quick Load tool refuses a strict workspace. The workbench's own load
        #: (Plan this load, `dlpp plan create`) runs over this service with this off, and
        #: relies on the plan service's strict release checks (INT-143) instead.
        self._refuse_strict = refuse_strict
        self._logger = logger if logger is not None else _LOGGER

    # Gates

    def _require_not_strict(self, workspace_id: str, active_client: str | None) -> None:
        if not self._refuse_strict:
            return
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if self._privacy.strict(workspace.client_id, workspace.id):
            log_event(
                self._logger, logging.WARNING, "quick_load.refused", workspace_id=workspace.id
            )
            raise QuickLoadStrictPrivacyError

    def context(self, environment_id: str, bound: BoundOrg | None = None) -> QuickContext:
        """The breadcrumb, type and verified org ID that every step shows (QL-01)."""
        environment = self._registry.get_environment(environment_id)
        family = self._registry.get_family(environment.org_family_id)
        client = self._registry.get_client(family.client_id)
        return context_for(client.display_name, family.display_name, environment, bound)

    # Step 1: target

    def target(
        self,
        workspace_id: str,
        target: QuickTarget,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
        bound: BoundOrg | None = None,
    ) -> QuickContext:
        """Refuse what Quick Load doesn't offer or the target doesn't allow, before any file
        is read: strict privacy, delete, a read-only or foreign environment, an upsert
        without an external ID on the object."""
        self._require_not_strict(workspace_id, active_client)
        require_operation(target.operation)
        self._plans.check_target(workspace_id, target.environment_id, active_client=active_client)
        if target.operation is Operation.UPSERT:
            key = target.external_id_field
            if key is None or not any(
                field.name.lower() == key.lower() and field.external_id for field in describe.fields
            ):
                raise UpsertKeyError
        elif target.external_id_field is not None:
            raise UpsertKeyError
        return self.context(target.environment_id, bound)

    # Step 2: file

    def import_file(
        self,
        workspace_id: str,
        path: Path,
        *,
        active_client: str | None,
        csv: CsvOptions | None = None,
        xlsx: XlsxOptions | None = None,
    ) -> Artifact:
        """Import a CSV or XLSX into the workspace, as the workbench does; return the table."""
        suffix = require_file(path)
        if suffix == ".csv":
            options = csv if csv is not None else CsvOptions()
            return self._imports.import_csv(
                workspace_id, path, options, active_client=active_client
            ).table
        sheet = xlsx if xlsx is not None else XlsxOptions()
        return self._imports.import_xlsx(
            workspace_id, path, sheet, active_client=active_client
        ).table

    # Step 3: mapping

    def columns(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> tuple[str, ...]:
        """The imported table's columns, in file order, for the mapping step's rows."""
        return self._mappings.columns(workspace_id, artifact_id, active_client=active_client)

    def suggest(
        self,
        workspace_id: str,
        artifact_id: str,
        target: QuickTarget,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
    ) -> Mapping:
        """A first mapping from the mapping service's suggestions: the best column for each
        field, every other column left out. The person reviews it before it is saved."""
        columns = self._mappings.columns(workspace_id, artifact_id, active_client=active_client)
        operation = mapping_model.Operation(target.operation.value)
        samples = self._mappings.samples(workspace_id, artifact_id, active_client=active_client)
        suggestions = self._mappings.suggest(
            [SourceColumn(name=name) for name in columns], describe, operation, samples
        )
        used: set[str] = set()
        targets: set[str] = set()
        entries: list[dict[str, str]] = []
        for item in sorted(suggestions, key=lambda s: (-s.score, s.source)):
            if item.source in used or item.target.lower() in targets:
                continue
            used.add(item.source)
            targets.add(item.target.lower())
            entries.append({"target": item.target, "source": item.source})
        key = target.external_id_field
        return parse_contract(
            Mapping,
            {
                "mapping_id": f"quick-{target.object_name.lower().replace('_', '-')}"[:64],
                "object": target.object_name,
                "operation": operation.value,
                "external_id_field": key,
                "fields": entries,
                "excluded_sources": [name for name in columns if name not in used],
            },
        )

    def save_mapping(
        self, workspace_id: str, mapping: Mapping, *, active_client: str | None
    ) -> MappingVersion:
        """Save the reviewed mapping as a version, like any mapping in the workspace."""
        return self._mappings.save(workspace_id, mapping, active_client=active_client)

    def newest_version(
        self, workspace_id: str, mapping_id: str, *, active_client: str | None
    ) -> int | None:
        """The newest saved version of ``mapping_id``, or None before any save (INT-097)."""
        versions = self._mappings.versions(workspace_id, mapping_id, active_client=active_client)
        return versions[-1].version if versions else None

    # Step 4: check

    def check(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping_id: str,
        describe: ObjectDescribe,
        routing: RoutingService,
        advisor: AdvisorService,
        *,
        active_client: str | None,
        settings: LoadSettings | None = None,
        finder: TargetChecks | None = None,
        preferred: Adapter | None = None,
        version: int | None = None,
    ) -> QuickCheck:
        """Everything the workbench checks, read-only: the mapping, the rows, the API route
        and budget, and the Load Advisor's summary for this one object (QL-08). ``preferred``
        asks the router for that API instead of its own pick (`dlpp plan create --api`).
        ``version`` is the saved mapping version to check (the newest when None); it is
        loaded once, and the validation run and the plan use that same version (INT-068)."""
        chosen = settings if settings is not None else LoadSettings()
        saved, mapping = self._mappings.load(
            workspace_id, mapping_id, version, active_client=active_client
        )
        columns = self._mappings.columns(workspace_id, artifact_id, active_client=active_client)
        report = self._mappings.check(mapping, describe, columns)
        run = self._validation.run(
            workspace_id,
            artifact_id,
            mapping_id,
            describe,
            active_client=active_client,
            version=saved.version,
            target=finder,
            options=PreflightOptions(
                source_time_zone=chosen.source_time_zone, date_order=chosen.date_order
            ),
        )
        owners = self._mappings.tables_for(
            workspace_id,
            mapping,
            active_client=active_client,
            org_id=finder.org_id if finder else None,
        )
        records = self._artifact(workspace_id, artifact_id, active_client).row_count
        assessment = routing.assess(records, mapping.object, chosen, preferred=preferred)
        scenario = Scenario(
            objects=(
                ScenarioObject(
                    name=mapping.object,
                    operation=Operation(mapping.operation.value),
                    records=records,
                ),
            ),
            settings=chosen,
            threshold=assessment.route.threshold,
        )
        # Only the fields this mapping fills can need a second pass (INT-111).
        advice = advisor.advise(
            scenario, loaded={mapping.object: {item.target for item in mapping.fields}}
        )
        return QuickCheck(
            mapping=report,
            validation=run.summary,
            route=assessment.route,
            budget=assessment.budget,
            advice=advice,
            settings_lines=chosen.summary_lines() + self._delete_line(workspace_id, active_client),
            mapping_version=saved,
            owner_version=user_match_version(owners.values()),
        )

    def _delete_line(self, workspace_id: str, active_client: str | None) -> tuple[str, ...]:
        """Board 44: the job data delete, as the Load step shows it for this job. A strict
        workspace always deletes; elsewhere the Settings line decides."""
        if self._delete_job_data is None:
            return ()
        if self._privacy.strict(active_client, workspace_id):
            name = self._workspaces.get(workspace_id, active_client=active_client).display_name
            return (f"{DELETE_JOB_DATA}: on and locked, {name} is a strict workspace.",)
        state = "on" if self._delete_job_data() else "off"
        return (f"{DELETE_JOB_DATA}: {state}, from Settings.",)

    def _artifact(self, workspace_id: str, artifact_id: str, active_client: str | None) -> Artifact:
        for artifact in self._workspaces.list_artifacts(workspace_id, active_client=active_client):
            if artifact.id == artifact_id:
                return artifact
        raise ArtifactNotFoundError

    # Step 5: approve and run

    def request(
        self,
        artifact_id: str,
        target: QuickTarget,
        mapping: Mapping,
        check: QuickCheck,
        bound: BoundOrg,
        settings: LoadSettings | None = None,
    ) -> PlanRequest:
        """The plan request for this load. Rebuilt from the current binding before the run,
        it is what the job service compares with the approved plan. The mapping hash is the
        checked version's; a ``mapping`` that is not that version is refused (INT-068)."""
        if mapping_sha256(mapping) != check.mapping_version.sha256:
            raise QuickLoadMappingChangedError
        chosen = settings if settings is not None else LoadSettings()
        pairs = dict(chosen.to_plan_settings())
        pairs.update(route_settings(check.route))
        if mapping.default_owner is not None:
            pairs[DEFAULT_OWNER_SETTING] = mapping.default_owner
        return parse_contract(
            PlanRequest,
            {
                "artifact_id": artifact_id,
                "mapping_sha256": check.mapping_version.sha256,
                "target_environment_id": target.environment_id,
                "target_org_id": bound.org_id,
                "target_binding_id": bound.binding_id,
                "target_profile_id": bound.profile_id,
                "operation": target.operation.value,
                "api_version": bound.api_version,
                "settings": pairs,
                "translation_version": check.owner_version,
            },
        )

    def draft_plan(
        self,
        workspace_id: str,
        request: PlanRequest,
        check: QuickCheck,
        *,
        active_client: str | None,
        accept_unknown: bool = False,
    ) -> PlanView:
        """Freeze the plan through the plan service once the check found nothing blocking.
        Results the check left unknown need ``accept_unknown``, which the page sets only when
        the person confirms on screen (INT-069). The view carries the phrase the person types
        to approve it."""
        self._require_not_strict(workspace_id, active_client)
        require_operation(request.operation)
        if not check.ready:
            raise QuickLoadNotReadyError(check.blocking_reasons)
        if check.unknowns and not accept_unknown:
            raise QuickLoadUnknownNotAcceptedError(check.unknowns)
        if request.mapping_sha256 != check.mapping_version.sha256:
            raise QuickLoadMappingChangedError
        plan = self._plans.create(workspace_id, request, active_client=active_client)
        log_event(
            self._logger,
            logging.INFO,
            "quick_load.planned",
            workspace_id=workspace_id,
            plan_id=plan.id,
            plan_hash=Safe(plan.plan_hash),
            unknown_accepted=len(check.unknowns),
        )
        return self._plans.show(workspace_id, plan.id, active_client=active_client)

    def production_load(self, environment_id: str) -> bool:
        """Whether approving a load to this environment needs the production
        acknowledgement (INT-148): declared production or verified production."""
        return self._plans.needs_acknowledgement(environment_id)

    def approve(
        self,
        workspace_id: str,
        plan_id: str,
        *,
        typed: str,
        approved_by: str,
        active_client: str | None,
        production_acknowledged: bool = False,
    ) -> Approval:
        """Approve by the typed code, through the plan service (production needs the
        acknowledgement too, INT-148)."""
        self._require_not_strict(workspace_id, active_client)
        return self._plans.approve(
            workspace_id,
            plan_id,
            typed=typed,
            approved_by=approved_by,
            method=ApprovalMethod.UI,
            active_client=active_client,
            production_acknowledged=production_acknowledged,
        )

    def start(
        self, workspace_id: str, plan_id: str, current: PlanRequest, *, active_client: str | None
    ) -> JobRecord:
        """Start the job through the job service, which refuses unless an approval covers
        the plan and ``current`` (rebuilt from the binding now) still matches it. The API is
        the one the plan froze."""
        self._require_not_strict(workspace_id, active_client)
        plan: ExecutionPlan = self._plans.show(
            workspace_id, plan_id, active_client=active_client
        ).plan
        adapter = Adapter(dict(plan.settings)[ROUTE_PREFIX + "adapter"])
        return self._jobs.start(
            workspace_id, plan_id, current, _JOB_API[adapter], active_client=active_client
        )
