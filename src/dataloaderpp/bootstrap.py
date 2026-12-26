"""Composition root (INT-008, ARCHITECTURE §2): the one place that wires infrastructure
into the clients. The CLI and, from INT-012, the desktop shell build their services here.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from dataloaderpp.application.diffs import DiffService
from dataloaderpp.application.drop_off import DropOffService
from dataloaderpp.application.environments import (
    ConnectionProfileService,
    RegistryService,
    SignInService,
)
from dataloaderpp.application.exports import ExportService, LoadReadyService
from dataloaderpp.application.fake_data import FakeDataService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.jobs import (
    BulkRecovery,
    FailureReviewService,
    FailureSummaries,
    JobService,
    ReconcileService,
    ResultExport,
    SendService,
)
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.preview import PreviewService
from dataloaderpp.application.privacy import (
    ClientPolicyService,
    CoverageService,
    DetectionService,
    MaskingService,
    MaskKeyService,
    PrivacyGateService,
    SensitivityService,
    StrictReleaseService,
)
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.application.schema import CachedOnlySource, SchemaService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.validation import ValidationService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.connectors.salesforce.auth.pkce import BrowserFlow
from dataloaderpp.connectors.salesforce.auth.pkce_session import PkceSessionOpener
from dataloaderpp.connectors.salesforce.auth.sf_cli import SfCli, SfCliSessionOpener
from dataloaderpp.connectors.salesforce.bulk_ingest import BulkIngestClient
from dataloaderpp.connectors.salesforce.bulk_query import BulkQueryClient, HttpSend
from dataloaderpp.connectors.salesforce.collections import CollectionsClient
from dataloaderpp.connectors.salesforce.limits import LimitsClient
from dataloaderpp.connectors.salesforce.lookups import SoqlRecordFinder
from dataloaderpp.connectors.salesforce.schema import DescribeClient, HttpGet
from dataloaderpp.connectors.salesforce.sensitivity import SoqlSensitivitySource
from dataloaderpp.connectors.salesforce.soql import RestSoqlReader
from dataloaderpp.connectors.salesforce.xref import SoqlReferenceReader
from dataloaderpp.core.bindings import (
    BrowserSettings,
    EnvironmentBinding,
    OrgBindingMismatchError,
    OrgIdentity,
    PkceOpener,
    SessionOpener,
    SignInMethodNotBuiltError,
)
from dataloaderpp.core.bulk_ingest import IngestTarget, IngestUpload
from dataloaderpp.core.bulk_query import QUERY_PAGE_BYTES, BulkQuerySource
from dataloaderpp.core.journal import JobRecord
from dataloaderpp.core.lookups import RecordFinder
from dataloaderpp.core.models import ExecutionPlan
from dataloaderpp.core.preferences import resolve_setting
from dataloaderpp.core.reconcile import ReconcileInputError
from dataloaderpp.core.redaction import Redactor
from dataloaderpp.core.routing import LimitsSource
from dataloaderpp.core.schema import SchemaKey
from dataloaderpp.core.soql import SoqlReader
from dataloaderpp.core.xref import ReferenceReader
from dataloaderpp.infrastructure.locations import data_dir, schema_cache_dir
from dataloaderpp.infrastructure.masking_state import SqliteAllocationFiles
from dataloaderpp.infrastructure.preferences import PreferencesStore, preferences_path
from dataloaderpp.infrastructure.privacy_policies import PolicyFolder
from dataloaderpp.infrastructure.registry import SqliteRegistry, registry_path
from dataloaderpp.infrastructure.schema_cache import FileSchemaCache
from dataloaderpp.infrastructure.secrets import KeyringWorkspaceKeys, OsKeyringStore
from dataloaderpp.infrastructure.system_memory import OsResourceProbe
from dataloaderpp.infrastructure.tls import trusted_ssl_context
from dataloaderpp.infrastructure.volume import OsVolumeProbe
from dataloaderpp.infrastructure.workspace import FileRunLocks, FileWorkspaceStore


@dataclass(frozen=True, slots=True)
class CliServices:
    """What the CLI needs from outside ``core``."""

    preferences: PreferencesStore


def _files(env: Mapping[str, str]) -> FileWorkspaceStore:
    """The workspace folders, with strict workspaces' data keys in the OS keyring
    (INT-147)."""
    return FileWorkspaceStore(data_dir(env), keys=KeyringWorkspaceKeys(OsKeyringStore()))


def build_cli_services(environ: Mapping[str, str] | None = None) -> CliServices:
    """Build the CLI's services for this environment."""
    env = os.environ if environ is None else environ
    return CliServices(preferences=PreferencesStore(preferences_path(env)))


def data_folder(environ: Mapping[str, str] | None = None) -> Path:
    """The data folder this environment uses, for the Settings page (INT-077)."""
    return data_dir(os.environ if environ is None else environ)


@contextmanager
def registry_service(environ: Mapping[str, str] | None = None) -> Iterator[RegistryService]:
    """Open registry.sqlite in the data folder and yield its service; closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        yield RegistryService(store)


@contextmanager
def connection_service(
    environ: Mapping[str, str] | None = None, *, redactor: Redactor | None = None
) -> Iterator[ConnectionProfileService]:
    """Open the registry and yield the connection profile service over the OS keyring
    (INT-020); closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        yield ConnectionProfileService(store, store, OsKeyringStore(), redactor=redactor)


def default_session_opener(environ: Mapping[str, str], redactor: Redactor | None) -> SessionOpener:
    """Delegated `sf` sign-in over the OS trust store (INT-021, CON-08, CON-02)."""
    return SfCliSessionOpener(
        SfCli(environ=environ),
        ssl_context=trusted_ssl_context,
        redactor=redactor,
        environ=environ,
    )


def default_pkce_opener(
    environ: Mapping[str, str], redactor: Redactor | None, browser: BrowserSettings
) -> PkceOpener:
    """Browser PKCE with an External Client App over the OS trust store (INT-022, CON-01,
    CON-02)."""
    flow = BrowserFlow(port=browser.port, wait=browser.wait, use_browser=browser.use_browser)
    return PkceSessionOpener(
        flow, ssl_context=trusted_ssl_context, redactor=redactor, environ=environ
    )


def _signin(
    store: SqliteRegistry,
    env: Mapping[str, str],
    redactor: Redactor | None,
    browser: BrowserSettings | None,
) -> SignInService:
    connections = ConnectionProfileService(store, store, OsKeyringStore(), redactor=redactor)
    return SignInService(
        store,
        store,
        store,
        connections,
        default_session_opener(env, redactor),
        pkce=default_pkce_opener(env, redactor, browser or BrowserSettings()),
    )


@contextmanager
def signin_service(
    environ: Mapping[str, str] | None = None,
    *,
    redactor: Redactor | None = None,
    browser: BrowserSettings | None = None,
) -> Iterator[SignInService]:
    """Open the registry and yield the sign-in service (INT-021, INT-022); closes on exit.
    The openers are looked up by name when called, so tests can replace them."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        yield _signin(store, env, redactor, browser)


@contextmanager
def workspace_services(
    environ: Mapping[str, str] | None = None,
) -> Iterator[tuple[RegistryService, WorkspaceService]]:
    """Open the registry and yield its service with the workspace service over the data
    folder; closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        yield (
            registry,
            WorkspaceService(store, registry, _files(env), OsVolumeProbe()),
        )


@contextmanager
def import_service(environ: Mapping[str, str] | None = None) -> Iterator[ImportService]:
    """Open the registry and yield the CSV import service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield ImportService(workspaces, files, resources=OsResourceProbe())


@contextmanager
def profile_service(environ: Mapping[str, str] | None = None) -> Iterator[ProfileService]:
    """Open the registry and yield the profile service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield ProfileService(workspaces, files)


@contextmanager
def transform_service(environ: Mapping[str, str] | None = None) -> Iterator[TransformService]:
    """Open the registry and yield the transform service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield TransformService(workspaces, files)


@contextmanager
def recipe_service(environ: Mapping[str, str] | None = None) -> Iterator[RecipeService]:
    """Open the registry and yield the recipe service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield RecipeService(workspaces, files, resources=OsResourceProbe())


@contextmanager
def export_service(environ: Mapping[str, str] | None = None) -> Iterator[ExportService]:
    """Open the registry and yield the export service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        release = StrictReleaseService(
            workspaces,
            registry,
            PrivacyGateService(workspaces, files),
            binding_of=store.latest_binding,
        )
        yield ExportService(workspaces, files, release=release)


@contextmanager
def diff_service(environ: Mapping[str, str] | None = None) -> Iterator[DiffService]:
    """Open the registry and yield the diff service over the data folder; closes on exit."""
    with offline_services(environ) as services:
        yield services.diffs


@dataclass(frozen=True, slots=True)
class OfflineServices:
    """Every offline service over one registry connection, for the CLI's data commands
    (INT-050) and the parity suite."""

    registry: RegistryService
    workspaces: WorkspaceService
    imports: ImportService
    profiles: ProfileService
    previews: PreviewService
    recipes: RecipeService
    exports: ExportService
    diffs: DiffService
    mappings: MappingService
    validation: ValidationService
    #: Made-up rows for one object, stored as a table (INT-135).
    fake_data: FakeDataService
    #: Sensitive field detection over a table (INT-136).
    detection: DetectionService
    coverage: CoverageService
    #: Masking keys live in the OS keyring, apart from sign-in tokens (INT-139).
    mask_keys: MaskKeyService
    #: Masking a covered table with the client's key (INT-140).
    masking: MaskingService
    gate: PrivacyGateService
    #: Each client's masking policy, edited by the privacy screens (INT-144).
    policies: ClientPolicyService
    #: The strict privacy checks: here for files out of a strict workspace (INT-151).
    release: StrictReleaseService
    #: Validate's ready rows as a load-ready CSV for another tool (INT-149).
    load_ready: LoadReadyService


@contextmanager
def offline_services(environ: Mapping[str, str] | None = None) -> Iterator[OfflineServices]:
    """Open the registry once and yield every offline service; closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        mappings = MappingService(workspaces, files)
        imports = ImportService(workspaces, files, resources=OsResourceProbe())
        mask_keys = MaskKeyService(OsKeyringStore())
        gate = PrivacyGateService(workspaces, files)
        release = StrictReleaseService(workspaces, registry, gate, binding_of=store.latest_binding)
        validation = ValidationService(workspaces, files, mappings)
        yield OfflineServices(
            registry=registry,
            workspaces=workspaces,
            imports=imports,
            profiles=ProfileService(workspaces, files),
            previews=PreviewService(workspaces),
            recipes=RecipeService(workspaces, files, resources=OsResourceProbe()),
            exports=ExportService(workspaces, files, release=release),
            diffs=DiffService(workspaces, files),
            mappings=mappings,
            validation=validation,
            fake_data=FakeDataService(imports),
            detection=DetectionService(workspaces, files),
            coverage=CoverageService(workspaces, files),
            mask_keys=mask_keys,
            masking=MaskingService(
                workspaces, files, mask_keys, allocations=SqliteAllocationFiles(data_dir(env))
            ),
            gate=gate,
            policies=ClientPolicyService(PolicyFolder(data_dir(env))),
            release=release,
            load_ready=LoadReadyService(workspaces, validation, mappings, files, release=release),
        )


@dataclass(frozen=True, slots=True)
class LoadServices:
    """The plan, job and reconcile services over one registry connection, for `dlpp plan`
    and `dlpp job` (INT-045)."""

    registry: RegistryService
    workspaces: WorkspaceService
    plans: PlanService
    jobs: JobService
    reconciler: ReconcileService
    #: Sends a started job under its run lock (INT-066).
    sender: SendService
    #: Saves an ended job's successes or failures as a file (INT-130).
    exporter: ResultExport
    #: Groups an ended job's failures with a fix per group (INT-131).
    failures: FailureReviewService
    #: The optional past-failure summaries, kept only while the setting is on (INT-131).
    summaries: FailureSummaries
    #: Where every input row went, stage by stage (INT-133).
    drop_off: DropOffService
    #: The strict privacy release checks the plans and sends run (INT-143).
    release: StrictReleaseService


def past_failures_on(environ: Mapping[str, str]) -> bool:
    """Whether ``advisor.past_failures`` is on now: read each time, so a change on the
    Settings page counts at once (INT-131)."""
    loaded = PreferencesStore(preferences_path(environ)).load().preferences
    return bool(
        resolve_setting(
            "advisor.past_failures", option=None, environ=environ, preferences=loaded
        ).value
    )


def delete_job_data_on(environ: Mapping[str, str]) -> bool:
    """Whether ``jobs.delete_job_data`` is on now, read each time (INT-128)."""
    loaded = PreferencesStore(preferences_path(environ)).load().preferences
    return bool(
        resolve_setting(
            "jobs.delete_job_data", option=None, environ=environ, preferences=loaded
        ).value
    )


def keep_watching_on(environ: Mapping[str, str]) -> bool:
    """Whether ``loading.keep_watching`` is on now, read each time (INT-132)."""
    loaded = PreferencesStore(preferences_path(environ)).load().preferences
    return bool(
        resolve_setting(
            "loading.keep_watching", option=None, environ=environ, preferences=loaded
        ).value
    )


@contextmanager
def load_services(environ: Mapping[str, str] | None = None) -> Iterator[LoadServices]:
    """Open the registry once and yield the loader's offline services; closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = _files(env)
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        release = StrictReleaseService(
            workspaces,
            registry,
            PrivacyGateService(workspaces, files),
            binding_of=store.latest_binding,
        )
        plans = PlanService(
            workspaces, registry, files, release=release, binding_of=store.latest_binding
        )
        jobs = JobService(workspaces, plans, files, locks=FileRunLocks())

        def delete_job_data(workspace_id: str, client: str | None) -> bool:
            # INT-128: the setting, or a strict privacy workspace whatever it says.
            return delete_job_data_on(env) or release.strict(client, workspace_id)

        sender = SendService(
            jobs,
            plans,
            workspaces,
            MappingService(workspaces, files),
            release=release,
            delete_job_data=delete_job_data,
        )

        def object_of(workspace_id: str, plan: ExecutionPlan, client: str | None) -> str:
            return sender.mapping_of(workspace_id, plan, active_client=client).object

        summaries = FailureSummaries(
            files, workspaces, enabled=lambda: past_failures_on(env), object_of=object_of
        )
        reconciler = ReconcileService(jobs, plans, workspaces, files, on_reconciled=summaries.keep)
        yield LoadServices(
            registry=registry,
            workspaces=workspaces,
            plans=plans,
            jobs=jobs,
            reconciler=reconciler,
            sender=sender,
            exporter=ResultExport(reconciler, jobs, workspaces),
            failures=FailureReviewService(reconciler, jobs, plans, workspaces, object_of=object_of),
            summaries=summaries,
            drop_off=DropOffService(
                workspaces, files, jobs=jobs, plans=plans, reconciler=reconciler
            ),
            release=release,
        )


def reference_reader(http: HttpGet, api_version: str) -> ReferenceReader:
    """The read-only SOQL reader for translation tables (INT-030). Looked up by name when
    called, so tests can replace it."""
    return SoqlReferenceReader(http, api_version)


@dataclass(frozen=True, slots=True)
class ConnectedReads:
    """Read-only services over one verified session (INT-032, CON-04). Nothing here writes
    to the org."""

    schema: SchemaService
    routing: RoutingService
    references: ReferenceReader
    identity: OrgIdentity
    binding: EnvironmentBinding
    soql: SoqlReader
    #: Finds target records by ID or key for the lookup checks (INT-031).
    records: RecordFinder
    #: Reads ``/limits`` for connected load advice (INT-043).
    limits: LimitsSource
    #: Runs Bulk 2.0 query jobs (INT-123); its pages may be up to ``QUERY_PAGE_BYTES``.
    #: Only reads: the job's own create and abort are its only writes.
    bulk_query: BulkQuerySource | None = None
    #: Reads each field's Data Sensitivity Level and compliance tags (INT-137), read-only.
    sensitivity: SensitivityService | None = None


@dataclass(frozen=True, slots=True)
class WriteClients:
    """The two write clients over one verified session (INT-066): ``LoadSinks``."""

    collections: CollectionsClient
    bulk: BulkIngestClient


@dataclass(frozen=True, slots=True)
class ConnectedLoad:
    """A verified session's read services and its write clients (INT-066). Only the job
    runner is given the write clients, and only for an approved job."""

    reads: ConnectedReads
    writes: WriteClients


def _wide(http: HttpSend) -> HttpSend:
    """``http`` with a reply cap that fits a Bulk query result page, when it can make one
    (INT-123); a transport without ``with_reply_cap`` is used as it is."""
    widen = getattr(http, "with_reply_cap", None)
    if not callable(widen):
        return http
    wide: HttpSend = widen(QUERY_PAGE_BYTES)
    return wide


def open_connected_reads(
    environ: Mapping[str, str] | None,
    environment_id: str,
    *,
    redactor: Redactor | None = None,
) -> ConnectedReads:
    """Sign in with the environment's one profile, check the org and user against its
    binding, then return the read services at the binding's API version. A mismatch raises
    before any request is made; an unbound environment is refused. The window keeps the
    result for as long as it shows the environment (INT-025)."""
    return open_connected_load(environ, environment_id, redactor=redactor).reads


def open_connected_load(
    environ: Mapping[str, str] | None,
    environment_id: str,
    *,
    redactor: Redactor | None = None,
) -> ConnectedLoad:
    """``open_connected_reads`` plus the Collections and Bulk ingest clients over the same
    verified session (INT-066). Making the clients sends nothing."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        signin = _signin(store, env, redactor, None)
        connected = signin.connect(signin.profile_for(environment_id))
    http = getattr(connected.session, "http", None)
    if http is None:
        msg = "This sign-in can't make Salesforce requests yet."
        raise SignInMethodNotBuiltError(msg)
    identity, binding = connected.identity, connected.binding
    version = binding.api_version
    key = SchemaKey(
        environment_id=binding.environment_id,
        org_id=identity.org_id,
        api_version=version,
        user_id=identity.user_id,
    )
    limits = LimitsClient(http, version)
    soql = RestSoqlReader(http, version)
    cache = FileSchemaCache(schema_cache_dir(env))
    reads = ConnectedReads(
        schema=SchemaService(DescribeClient(http, version), cache, key),
        routing=RoutingService(limits),
        references=reference_reader(http, version),
        identity=identity,
        binding=binding,
        soql=soql,
        records=SoqlRecordFinder(http, version),
        limits=limits,
        bulk_query=BulkQueryClient(_wide(http), version, max_page_bytes=QUERY_PAGE_BYTES),
        sensitivity=SensitivityService(SoqlSensitivitySource(soql), cache, key),
    )
    writes = WriteClients(
        collections=CollectionsClient(http, version), bulk=BulkIngestClient(http, version)
    )
    return ConnectedLoad(reads=reads, writes=writes)


def cached_schema(environ: Mapping[str, str] | None, environment_id: str) -> SchemaService | None:
    """The environment's cached metadata, read with no sign-in and no request (INT-031):
    what isn't cached yet is refused. None when the environment was never bound."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        binding = _signin(store, env, None, None).binding(environment_id)
    if binding is None:
        return None
    key = SchemaKey(
        environment_id=binding.environment_id,
        org_id=binding.org_id,
        api_version=binding.api_version,
    )
    return SchemaService(CachedOnlySource(), FileSchemaCache(schema_cache_dir(env)), key)


def cached_sensitivity(
    environ: Mapping[str, str] | None, environment_id: str
) -> SensitivityService | None:
    """The environment's saved sensitivity labels (INT-137), read with no sign-in and no
    request: an object whose labels aren't saved is refused. None when the environment
    was never bound."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        binding = _signin(store, env, None, None).binding(environment_id)
    if binding is None:
        return None
    key = SchemaKey(
        environment_id=binding.environment_id,
        org_id=binding.org_id,
        api_version=binding.api_version,
    )
    return SensitivityService(None, FileSchemaCache(schema_cache_dir(env)), key)


@contextmanager
def mask_key_services(
    environ: Mapping[str, str] | None = None,
) -> Iterator[tuple[RegistryService, MaskKeyService]]:
    """The registry and the masking key service, whose keys live in the OS keyring apart
    from sign-in tokens (INT-139, INT-145)."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        yield RegistryService(store), MaskKeyService(OsKeyringStore())


#: The note when a Bulk job's environment has no saved sign-in (INT-071, INT-120).
NO_SAVED_SCHEMA = (
    "This job's environment has no saved sign-in, so its schema isn't on this computer. "
    "Connect to the environment once to see the job's errors."
)


class BulkUploads:
    """The uploads port of the Jobs page and of `dlpp job errors` and `retry` (INT-071,
    INT-120). It rebuilds an ended Bulk job's target and
    upload from the job's plan through the send service, describing the mapped object from
    the schema saved on this computer for the plan's target: no sign-in and no request. The
    send service checks the rebuild against what the job sent."""

    def __init__(self, environ: Mapping[str, str], sender: SendService) -> None:
        self._environ = environ
        self._sender = sender

    def rebuild_bulk(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> tuple[IngestTarget, IngestUpload]:
        plan = self._sender.plan_of(workspace_id, job_id, active_client=active_client)
        schema = cached_schema(self._environ, plan.target_environment_id)
        if schema is None:
            raise ReconcileInputError(NO_SAVED_SCHEMA)
        return self._sender.rebuild_bulk(
            workspace_id, job_id, schema.describe, active_client=active_client
        )


class JobRecovery:
    """The recovery port of the Jobs page and of `dlpp job resume` (INT-127, INT-132).

    ``mark_not_sent`` ends a lost Bulk job that never uploaded with its rows not sent,
    rebuilding its upload from the schema saved on this computer: no sign-in and no
    request. ``keep_watching`` signs in with the plan target's saved profile (a refresh,
    never a browser), checks the org is the one the plan was approved for, and watches the
    job to its end over that session. Each call opens its own registry connection, so a
    worker thread shares nothing with the window."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        self._environ = environ

    def unsent(self, workspace_id: str, *, active_client: str | None) -> tuple[str, ...]:
        with load_services(self._environ) as loads:
            recovery = BulkRecovery(loads.jobs, loads.sender)
            return recovery.unsent(workspace_id, active_client=active_client)

    def mark_not_sent(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        with load_services(self._environ) as loads:
            plan = loads.sender.plan_of(workspace_id, job_id, active_client=active_client)
            schema = cached_schema(self._environ, plan.target_environment_id)
            if schema is None:
                raise ReconcileInputError(NO_SAVED_SCHEMA)
            recovery = BulkRecovery(loads.jobs, loads.sender)
            return recovery.mark_not_sent(
                workspace_id, job_id, schema.describe, active_client=active_client
            )

    def keep_watching(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> JobRecord:
        with load_services(self._environ) as loads:
            plan = loads.sender.plan_of(workspace_id, job_id, active_client=active_client)
            session = open_connected_load(self._environ, plan.target_environment_id)
            found = session.reads.identity.org_id
            if found != plan.target_org_id:
                raise OrgBindingMismatchError(plan.target_org_id, found)
            recovery = BulkRecovery(loads.jobs, loads.sender)
            return recovery.keep_watching(
                workspace_id,
                job_id,
                session.reads.schema.describe,
                session.writes.bulk,
                active_client=active_client,
            )


@contextmanager
def connected_load(
    environ: Mapping[str, str] | None,
    environment_id: str,
    *,
    redactor: Redactor | None = None,
) -> Iterator[ConnectedLoad]:
    """``open_connected_load`` for one command (INT-066)."""
    yield open_connected_load(environ, environment_id, redactor=redactor)


@contextmanager
def connected_reads(
    environ: Mapping[str, str] | None,
    environment_id: str,
    *,
    redactor: Redactor | None = None,
) -> Iterator[ConnectedReads]:
    """``open_connected_reads`` for one command (INT-032)."""
    yield open_connected_reads(environ, environment_id, redactor=redactor)
