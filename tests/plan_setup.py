"""INT-033: a registry, a workspace with an imported table, an environment and a plan
service, shared by the plan tests."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Approval, ApprovalMethod, ExecutionPlan, Operation, new_id
from dataloaderpp.core.plans import PlanRequest, confirmation_phrase
from dataloaderpp.core.registry import AccessPolicy, Environment, ExpectedType
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Name,Phone\nAnn,555-0100\nBob,555-0101\n"


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class PlanSetup:
    """One client, one workspace with a source and a table, one family with a sandbox."""

    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.tmp_path = tmp_path
        self.clock = Clock()
        self.logger = logger
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        self.registry = RegistryService(self.registry_store, now=self.clock)
        self.files = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.files, Volume(), now=self.clock
        )
        self.plans = self.service()
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        self.family = self.registry.create_family(self.client.id, "Acme Corp")
        self.sandbox = self.registry.create_environment(
            self.family.id, "Acme UAT", ExpectedType.SANDBOX
        )
        source = tmp_path / "contacts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, self.files, now=self.clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )
        self.table = self.imported.table
        self.binding_id = new_id("bind")
        self.profile_id = new_id("prof")

    def service(self, binding_of: Callable[[str], Any] | None = None) -> PlanService:
        return PlanService(
            self.workspaces,
            self.registry,
            self.files,
            binding_of=binding_of,
            now=self.clock,
            logger=self.logger,
        )

    def environment(
        self,
        expected_type: ExpectedType,
        alias: str,
        access_policy: AccessPolicy | None = None,
    ) -> Environment:
        return self.registry.create_environment(
            self.family.id, alias, expected_type, access_policy=access_policy
        )

    def request(self, environment: Environment | None = None, **changes: Any) -> PlanRequest:
        target = self.sandbox if environment is None else environment
        fields: dict[str, Any] = {
            "artifact_id": self.table.id,
            "mapping_sha256": "b" * 64,
            "target_environment_id": target.id,
            "target_org_id": "00D5g00000ABCDE",
            "target_binding_id": self.binding_id,
            "target_profile_id": self.profile_id,
            "operation": Operation.INSERT,
            "api_version": "66.0",
            "settings": {"assignment_rules": "off", "time_zone": "UTC"},
            "translation_version": None,
            "policy_version": None,
        }
        fields.update(changes)
        return parse_contract(PlanRequest, fields)

    def create(self, request: PlanRequest | None = None) -> ExecutionPlan:
        return self.plans.create(
            self.workspace.id,
            self.request() if request is None else request,
            active_client=self.client.id,
        )

    def phrase(self, plan: ExecutionPlan) -> str:
        environment = self.registry.get_environment(plan.target_environment_id)
        return confirmation_phrase(plan, environment)

    def approve(
        self,
        plan: ExecutionPlan,
        typed: str | None = None,
        *,
        production_acknowledged: bool = False,
    ) -> Approval:
        return self.plans.approve(
            self.workspace.id,
            plan.id,
            typed=self.phrase(plan) if typed is None else typed,
            approved_by="venkat",
            method=ApprovalMethod.TERMINAL,
            active_client=self.client.id,
            production_acknowledged=production_acknowledged,
        )

    def require(
        self, plan: ExecutionPlan, current: PlanRequest | None = None
    ) -> tuple[ExecutionPlan, Approval]:
        return self.plans.require_approved(
            self.workspace.id,
            plan.id,
            self.request() if current is None else current,
            active_client=self.client.id,
        )

    def close(self) -> None:
        self.registry_store.close()
