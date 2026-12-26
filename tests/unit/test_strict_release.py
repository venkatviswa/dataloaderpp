"""INT-143: strict privacy release at load time (REL-03, CON-04, AC-06, AC-07)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.privacy import (
    NotStrict,
    PrivacyGateService,
    StrictReleaseService,
)
from dataloaderpp.core.bindings import VerifiedType
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.mapping import FieldEntry, Lookup, Mapping, Operation
from dataloaderpp.core.models import Artifact, Classification, JobState, new_id, sha256_file
from dataloaderpp.core.quick_load import QuickLoadStrictPrivacyError
from dataloaderpp.core.reconcile import RETRY_STEP
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.core.strict_release import (
    StrictArtifactError,
    StrictMappingError,
    StrictTargetError,
)
from dataloaderpp.core.workspace import StagedArtifact, Workspace
from dataloaderpp.engines.privacy_gate import rows_outside
from dataloaderpp.engines.transforms import schema_hash
from tests.plan_setup import PlanSetup
from tests.unit._workbench import ACCOUNT
from tests.unit.test_masking_strategies import POOLS as SERVICE_POOLS
from tests.unit.test_masking_strategies import Setup
from tests.unit.test_send_service import SendSetup, sinks


class Bindings:
    """Stands in for the registry's bindings: an environment's verified org type."""

    def __init__(self) -> None:
        self.types: dict[str, VerifiedType] = {}

    def __call__(self, environment_id: str) -> Any:
        verified = self.types.get(environment_id)
        return None if verified is None else SimpleNamespace(verified_type=verified)


class Strict:
    def __init__(self, setup: Setup) -> None:
        self.setup = setup
        self.registry = RegistryService(setup.registry_store)
        self.gate = PrivacyGateService(
            setup.workspaces, setup.store, pools=lambda: SERVICE_POOLS, logger=setup.logger
        )
        self.bindings = Bindings()
        self.release = StrictReleaseService(
            setup.workspaces,
            self.registry,
            self.gate,
            binding_of=self.bindings,
            logger=setup.logger,
        )
        self.client = setup.client.id
        self.bindings.types.update(
            {
                "sandbox": VerifiedType.SANDBOX,
                "scratch": VerifiedType.SCRATCH,
                "production": VerifiedType.PRODUCTION,
                "developer": VerifiedType.DEVELOPER,
            }
        )

    @property
    def workspace(self) -> Workspace:
        return self.setup.workspaces.get(self.setup.workspace.id, active_client=self.client)

    def strict_client(self, *, on: bool = True) -> None:
        self.registry.set_client_strict_privacy(self.client, on=on)

    def masked(self, *, approve: bool = True) -> str:
        setup = self.setup
        covered = setup.covered()
        run = setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            setup.policy,
            "Contact",
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=self.client,
        )
        checked = self.gate.verify(
            setup.workspace.id,
            run.table.id,
            setup.policy,
            "Contact",
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=self.client,
        )
        if approve:
            self.gate.approve(
                setup.workspace.id,
                checked.artifact.id,
                setup.policy,
                reviewer="QA lead",
                active_client=self.client,
            )
        return run.table.id

    def check(self, artifact_id: str, environment: str = "sandbox") -> None:
        self.release.check(self.workspace, artifact_id, environment, active_client=self.client)

    def path(self, artifact_id: str) -> Path:
        return self.setup.workspaces.artifact_path(
            self.setup.workspace.id, artifact_id, active_client=self.client
        )

    def retry(self, parent: str, frame: pl.DataFrame) -> str:
        """A retry table of ``frame`` cut from ``parent``, stored as the Jobs page would."""
        setup = self.setup
        workspace = self.workspace
        output = setup.store.scratch(workspace.folder) / f"{new_id('rty')}-out.parquet"
        frame.write_parquet(output)
        table = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": setup.table.dataset_id,
                "classification": Classification.DERIVED_RESTRICTED,
                "sha256": sha256_file(output),
                "schema_hash": schema_hash(output),
                "row_count": frame.height,
                "parent_id": parent,
                "step_version": RETRY_STEP,
                "created_at": setup.table.created_at,
            },
        )
        setup.workspaces.add_artifacts(
            workspace.id, (StagedArtifact(table, output),), active_client=self.client
        )
        return table.id


@pytest.fixture
def strict(tmp_path: Path) -> Iterator[Strict]:
    setup = Setup(tmp_path)
    try:
        yield Strict(setup)
    finally:
        setup.registry_store.close()


def test_a_workspace_that_isnt_strict_passes_untouched(strict: Strict) -> None:
    assert not strict.release.is_strict(strict.workspace)
    strict.check(strict.setup.table.id, "production")
    strict.check(strict.setup.table.id, "unbound")
    assert not strict.release.strict(strict.client, strict.setup.workspace.id)


def test_strict_mode_is_set_on_the_client_or_the_workspace(strict: Strict) -> None:
    strict.strict_client()
    assert strict.release.is_strict(strict.workspace)
    assert strict.release.strict(strict.client, strict.setup.workspace.id)
    strict.strict_client(on=False)
    assert not strict.release.is_strict(strict.workspace)
    strict.setup.workspaces.set_strict_privacy(
        strict.setup.workspace.id, on=True, active_client=strict.client
    )
    assert strict.release.is_strict(strict.workspace)
    # The registry keeps both settings across a reopen.
    assert strict.setup.registry_store.get_workspace(strict.setup.workspace.id).strict_privacy
    strict.strict_client()
    assert strict.registry.get_client(strict.client).strict_privacy
    log = strict.setup.stream.getvalue() + ""
    assert "Acme" not in log


def test_only_an_approved_masked_table_goes_to_a_sandbox_or_scratch_org(strict: Strict) -> None:
    strict.strict_client()
    with pytest.raises(StrictArtifactError, match="isn't a masked table"):
        strict.check(strict.setup.table.id)
    unapproved = strict.masked(approve=False)
    with pytest.raises(StrictArtifactError, match="no privacy gate approval"):
        strict.check(unapproved)

    masked = strict.masked()
    strict.check(masked, "sandbox")
    strict.check(masked, "scratch")
    for environment, words in (
        ("production", "a production org"),
        ("developer", "a developer org"),
        ("unbound", "not verified yet"),
    ):
        with pytest.raises(StrictTargetError, match=words):
            strict.check(masked, environment)
    log = strict.setup.stream.getvalue()
    assert "privacy.release.cleared" in log
    assert "strict_release_target" in log
    assert "strict_release_artifact" in log
    for value in ("Ann", "ann@client.com", "LM-1", "S-111-A"):
        assert value not in log


def test_a_masked_table_changed_after_approval_is_refused(strict: Strict) -> None:
    """INT-147: a strict workspace is sealed, so the plain copy is made again from the
    stored file when it no longer matches, and a changed stored file doesn't open, so no
    approval matches it."""
    strict.strict_client()
    masked = strict.masked()
    copy = strict.path(masked)
    copy.chmod(0o600)
    copy.write_bytes(copy.read_bytes() + b"\n")
    strict.check(masked)  # the edited copy is not what gets read
    stored = Path(strict.setup.workspace.folder) / "artifacts" / masked
    stored.chmod(0o600)
    stored.write_bytes(stored.read_bytes() + b"\n")
    copy.chmod(0o600)
    copy.unlink()  # as after closing the workspace: the next read opens the stored file
    with pytest.raises(StrictArtifactError, match="no privacy gate approval"):
        strict.check(masked)


def test_a_retry_table_cut_from_an_approved_table_passes_only_unchanged(strict: Strict) -> None:
    strict.strict_client()
    masked = strict.masked()
    rows = pl.read_parquet(strict.path(masked))

    subset = strict.retry(masked, rows.head(1))
    strict.check(subset)
    again = strict.retry(subset, rows.head(1))
    strict.check(again)

    column = next(c for c in rows.columns if c == "FirstName")
    edited = strict.retry(masked, rows.head(1).with_columns(pl.lit("Zed").alias(column)))
    with pytest.raises(StrictArtifactError, match="1 rows of the retry table"):
        strict.check(edited)
    narrower = strict.retry(masked, rows.head(1).drop(column))
    with pytest.raises(StrictArtifactError, match="columns differ"):
        strict.check(narrower)


def test_rows_outside_compares_every_column_with_empty_values_equal(tmp_path: Path) -> None:
    parent = tmp_path / "parent.parquet"
    pl.DataFrame({"a": ["1", None, "3"], "b": ["x", "y", None]}).write_parquet(parent)
    child = tmp_path / "child.parquet"
    pl.DataFrame({"b": ["y", None], "a": [None, "3"]}).write_parquet(child)
    assert rows_outside(child, parent) == 0
    pl.DataFrame({"a": ["1"], "b": ["z"]}).write_parquet(child)
    assert rows_outside(child, parent) == 1
    pl.DataFrame({"a": ["1"]}).write_parquet(child)
    assert rows_outside(child, parent) is None


def _field(name: str, kind: str = "string", **values: Any) -> FieldInfo:
    return FieldInfo.model_validate({"name": name, "label": name, "type": kind} | values)


CONTACT = ObjectDescribe(
    name="Contact",
    label="Contact",
    fields=(
        _field("Legacy_Key__c", external_id=True),
        _field("FirstName"),
        _field("Email", "email"),
        _field("ReportsToId", "reference", reference_to=("Contact",)),
        _field("RecordTypeId", "reference", reference_to=("RecordType",)),
        _field("OwnerId", "reference", reference_to=("User",)),
    ),
)


def _mapping(*entries: dict[str, Any]) -> Mapping:
    return Mapping.model_validate(
        {
            "mapping_id": "contacts",
            "object": "Contact",
            "operation": Operation.INSERT,
            "fields": [FieldEntry.model_validate(e) for e in entries],
        }
    )


def test_the_mapping_sends_no_source_record_id_and_keys_still_meet(strict: Strict) -> None:
    masked = strict.masked()

    def check(mapping: Mapping) -> None:
        strict.release.check_mapping(
            strict.setup.workspace.id, masked, mapping, CONTACT, active_client=strict.client
        )

    raw_reference = _mapping({"target": "ReportsToId", "source": "Legacy_Key__c"})
    check(raw_reference)  # not strict yet: nothing is checked
    strict.strict_client()
    with pytest.raises(StrictMappingError, match="ReportsToId would get record IDs"):
        check(raw_reference)

    check(
        _mapping(
            {"target": "FirstName", "source": "FirstName"},
            {"target": "RecordTypeId", "constant": "012000000000001AAA"},
            {"target": "OwnerId", "source": "Email", "match_user_by": "email"},
            {
                "target": "ReportsToId",
                "source": "Legacy_Key__c",
                "lookup": Lookup(object="Contact", field="Legacy_Key__c"),
            },
        )
    )
    with pytest.raises(StrictMappingError, match=r"masked differently from Contact\.FirstName"):
        check(
            _mapping(
                {
                    "target": "ReportsToId",
                    "source": "Legacy_Key__c",
                    "lookup": Lookup(object="Contact", field="FirstName"),
                }
            )
        )
    # A parent with no approved masked table here can't be compared, so it isn't refused.
    check(
        _mapping(
            {
                "target": "ReportsToId",
                "source": "Legacy_Key__c",
                "lookup": Lookup(object="Account", field="Member_Key__c"),
            }
        )
    )


def test_the_gate_report_names_each_keyed_fields_domain(strict: Strict) -> None:
    masked = strict.masked()
    report = strict.gate.released(strict.setup.workspace.id, masked, active_client=strict.client)
    assert report is not None
    domains = {f.field: f.domain for f in report.fields}
    assert domains["Legacy_Key__c"] == "member"
    assert domains["FirstName"] == "synthetic_first_name"
    assert domains["Notes__c"] is None
    assert report.identity_namespace == "acme-q4-qa-v1"
    assert report.key_ref == "workspace-keyring/qa-mask-v1"


# --- the write paths ------------------------------------------------------------------------


class Recording:
    def __init__(self, refuse: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.refuse = refuse

    def check(
        self, workspace: Workspace, artifact_id: str, environment_id: str, *, active_client: Any
    ) -> None:
        self.calls.append((artifact_id, environment_id))
        if self.refuse is not None:
            raise self.refuse


@pytest.fixture
def plans(tmp_path: Path) -> Iterator[PlanSetup]:
    made = PlanSetup(tmp_path)
    yield made
    made.close()


def test_plan_create_and_every_require_approved_run_the_release_check(plans: PlanSetup) -> None:
    recording = Recording()
    plans.plans._release = recording
    plan = plans.create()
    plans.approve(plan)
    plans.require(plan)
    plans.require(plan)
    assert recording.calls == [(plans.table.id, plans.sandbox.id)] * 3

    recording.refuse = StrictTargetError(None)
    with pytest.raises(StrictTargetError):
        plans.require(plan)
    with pytest.raises(StrictTargetError):
        plans.create()


def test_a_strict_client_cant_plan_a_raw_table(plans: PlanSetup) -> None:
    release = StrictReleaseService(
        plans.workspaces,
        plans.registry,
        PrivacyGateService(plans.workspaces, plans.files),
        binding_of=lambda _: SimpleNamespace(verified_type=VerifiedType.SANDBOX),  # type: ignore[arg-type,return-value]
    )
    plans.plans._release = release
    plans.create()
    plans.registry.set_client_strict_privacy(plans.client.id, on=True)
    with pytest.raises(StrictArtifactError, match="isn't a masked table"):
        plans.create()


def test_the_default_release_check_never_refuses(plans: PlanSetup) -> None:
    assert not NotStrict().is_strict(plans.workspace)
    NotStrict().check(plans.workspace, plans.table.id, "anywhere", active_client=None)


def test_quick_load_refuses_in_strict_mode() -> None:
    error = QuickLoadStrictPrivacyError()
    assert error.code == "quick_load_strict_privacy"
    assert "privacy gate" in str(error)


class RefusingMappings:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def check_mapping(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping: Mapping,
        describe: ObjectDescribe,
        *,
        active_client: Any,
    ) -> None:
        self.seen.append(mapping.object)
        raise StrictMappingError("refused for the test")


def test_a_send_runs_the_mapping_check_before_any_request(tmp_path: Path) -> None:
    setup = SendSetup(tmp_path)
    try:
        refusing = RefusingMappings()
        setup.sender._release = refusing
        job = setup.started()
        fake = sinks()
        with pytest.raises(StrictMappingError):
            setup.send(job, ACCOUNT, fake)
        assert refusing.seen == ["Account"]
        assert fake.collections.sent == []
        assert setup.state(job) is JobState.APPROVED
    finally:
        setup.close()
