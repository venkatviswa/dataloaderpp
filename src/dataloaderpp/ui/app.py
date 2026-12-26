"""The desktop entry point (INT-012): `dataloaderpp-gui`.

Builds the services through the composition root, loads `preferences.toml` (saying so if
the file was set aside), applies the skin and opens the shell. `--smoke` opens the window,
lets it draw and closes it, for the packaged smoke test (GUI-07).

``SavedConnections`` is the window's connections port (INT-023): each call opens the
registry for that call only, so a sign-in on the worker thread uses its own connection.
The Jobs page (INT-042) reads the loader's offline services over their own connection.
The Load Advisor page (INT-043) reads cached describes, or signs in only when asked.
Quick Load (INT-044) composes the workbench's services with the loader's plans and jobs;
it reads cached metadata offline and signs in only for its check. This window has no load
runner yet, so Quick Load drafts the plan and stops before approval.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from PySide6.QtWidgets import QApplication

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.bulk_query import BulkQueryService
from dataloaderpp.application.environments import ConnectionTest, RegistryService, SignInOutcome
from dataloaderpp.application.jobs import SendResult
from dataloaderpp.application.plans import TargetPlan
from dataloaderpp.application.preview import TablePreview
from dataloaderpp.application.quick_load import QuickLoadService
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.application.soql import SoqlWorkbench
from dataloaderpp.application.validation import TargetChecks
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import (
    BulkUploads,
    JobRecovery,
    LoadServices,
    OfflineServices,
    build_cli_services,
    cached_schema,
    data_folder,
    delete_job_data_on,
    keep_watching_on,
    load_services,
    offline_services,
    open_connected_load,
    open_connected_reads,
    signin_service,
)
from dataloaderpp.core.bindings import BrowserPrompt, Confirm, EnvironmentBinding
from dataloaderpp.core.bulk_query import QUERY_PAGE_BYTES, QueryPolicy
from dataloaderpp.core.connections import ConnectionProfile
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.journal import JobRecord
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.plans import request_now
from dataloaderpp.core.quick_load import BoundOrg
from dataloaderpp.core.reconcile import ErrorGroup
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.workspace import StrictStorage
from dataloaderpp.ui.advisor_view import AdvisorPresenter, AdvisorSources
from dataloaderpp.ui.branding import name_the_app
from dataloaderpp.ui.connect_dialog import ConnectionController
from dataloaderpp.ui.connect_view import ConnectionBook, ConnectPresenter
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.design import typography
from dataloaderpp.ui.environments import EnvironmentPresenter
from dataloaderpp.ui.failure_review_view import FailureReviewPresenter
from dataloaderpp.ui.fake_rows_view import FakeRowsPresenter
from dataloaderpp.ui.jobs_view import JobsPresenter
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.mask_view import MaskPresenter, MaskServices
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_view import QueryPresenter, QuerySession
from dataloaderpp.ui.quick_load_view import (
    LoadRunner,
    QuickLoadPresenter,
    QuickPort,
    QuickSession,
    failure_line,
)
from dataloaderpp.ui.settings_view import InstallInfo
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.validation_view import ValidationPresenter

#: The notice from the last start, if the preferences file had to be set aside.
LAST_NOTICE: str | None = None


def _version() -> str:
    try:
        return version("dataloaderpp")
    except PackageNotFoundError:
        return "unknown"


class _BulkTables:
    """The Query page's reads and exports of a table a Bulk query job kept (INT-123)."""

    def __init__(self, services: OfflineServices) -> None:
        self._services = services

    def open(self, workspace_id: str, table_id: str, *, active_client: str | None) -> TablePreview:
        return self._services.previews.open(workspace_id, table_id, active_client=active_client)

    def export(
        self,
        workspace_id: str,
        table_id: str,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
    ) -> object:
        return self._services.exports.export(
            workspace_id, table_id, path, fmt, active_client=active_client, overwrite=True
        )


def query_connector(
    environ: Mapping[str, str], services: OfflineServices
) -> Callable[[str], QuerySession]:
    """The Query page's port (INT-025): the environment's saved sign-in (from
    ``dlpp login``), checked against its binding, over a read-only SOQL workbench; with the
    Bulk query service, the org's limits and the workspace tables (INT-123)."""

    def connect(environment_id: str) -> QuerySession:
        environment = services.registry.get_environment(environment_id)
        client_id = services.registry.get_family(environment.org_family_id).client_id
        reads = open_connected_reads(environ, environment_id)
        org_id = reads.identity.org_id
        bench = SoqlWorkbench(
            reads.soql,
            services.workspaces,
            services.imports,
            services.exports,
            org_id=org_id,
            api_version=reads.binding.api_version,
            client_id=client_id,
        )
        bulk = None
        if reads.bulk_query is not None:
            bulk = BulkQueryService(
                reads.bulk_query,
                services.workspaces,
                services.imports,
                client_id=client_id,
                policy=QueryPolicy(max_page_bytes=QUERY_PAGE_BYTES),
            )
        return QuerySession(
            workbench=bench,
            schema=reads.schema,
            org_id=org_id,
            bulk=bulk,
            limits=reads.limits,
            tables=_BulkTables(services),
        )

    return connect


def _client_of(registry: RegistryService) -> Callable[[str], str]:
    """The client an environment belongs to, for the scope check before rows are made."""

    def client_of(environment_id: str) -> str:
        environment = registry.get_environment(environment_id)
        return registry.get_family(environment.org_family_id).client_id

    return client_of


def target_connector(environ: Mapping[str, str]) -> Callable[[str, bool], TargetSession | None]:
    """The Mapping and Validate pages' port (INT-031). Offline it reads the environment's
    cached metadata with no request; with ``sign_in`` it opens the environment's saved
    sign-in (checked against its binding) for the parent lookups and Check owners (INT-118),
    read-only. None when the environment was never bound."""

    def target(environment_id: str, sign_in: bool) -> TargetSession | None:
        if sign_in:
            reads = open_connected_reads(environ, environment_id)
            return TargetSession(
                schema=reads.schema,
                finder=reads.records,
                org_id=reads.identity.org_id,
                references=reads.references,
            )
        schema = cached_schema(environ, environment_id)
        return None if schema is None else TargetSession(schema=schema)

    return target


def advisor_connector(environ: Mapping[str, str]) -> Callable[[str, bool], AdvisorSources | None]:
    """The Load Advisor page's port (INT-043). As a schema snapshot it reads the
    environment's cached describes with no request and no ``/limits``; connected it opens
    the saved sign-in (checked against its binding) and reads describes and ``/limits``,
    read-only. None when the environment was never bound."""

    def sources(environment_id: str, connected: bool) -> AdvisorSources | None:
        if connected:
            reads = open_connected_reads(environ, environment_id)
            return AdvisorSources(
                describes=reads.schema,
                limits=reads.limits,
                snapshot=False,
                org_id=reads.identity.org_id,
            )
        schema = cached_schema(environ, environment_id)
        if schema is None:
            return None
        return AdvisorSources(describes=schema, limits=None, snapshot=True)

    return sources


def quick_connector(environ: Mapping[str, str]) -> QuickPort:
    """Quick Load's port (INT-044 part 2). Offline it reads the environment's cached
    describes with no request, for the target and mapping steps; connected, for the check,
    it opens the saved sign-in (checked against its binding) and reads describes, ``/limits``
    and target records, read-only, and returns the verified binding the plan is frozen
    against. None when the environment was never bound."""

    def session(environment_id: str, connected: bool) -> QuickSession | None:
        if connected:
            reads = open_connected_reads(environ, environment_id)
            bound = BoundOrg(
                org_id=reads.identity.org_id,
                binding_id=reads.binding.id,
                profile_id=reads.binding.profile_id,
                api_version=reads.binding.api_version,
                verified_at=datetime.now(UTC),
            )
            return QuickSession(
                schema=reads.schema,
                routing=reads.routing,
                advisor=AdvisorService(describes=reads.schema, limits=reads.limits),
                bound=bound,
                finder=TargetChecks(finder=reads.records, org_id=reads.identity.org_id),
            )
        schema = cached_schema(environ, environment_id)
        if schema is None:
            return None
        return QuickSession(
            schema=schema,
            routing=RoutingService(None),
            advisor=AdvisorService(describes=schema, snapshot=True),
        )

    return session


def load_runner(environ: Mapping[str, str]) -> LoadRunner:
    """Quick Load's runner (INT-066): sends a started job through the same send service as
    `dlpp run`, on the page's worker. Each call opens its own registry connection and signs
    in with the target's profile, checked against its binding, so the worker shares nothing
    with the window. The plan request is rebuilt from that sign-in, so the send's final
    checks compare the approved plan with the org it is about to write to."""

    def run(workspace_id: str, job: JobRecord, *, active_client: str | None) -> str:
        with load_services(environ) as loads:
            sender = loads.sender
            plan = sender.plan_of(workspace_id, job.header.id, active_client=active_client)
            mapping = sender.mapping_of(workspace_id, plan, active_client=active_client)
            session = open_connected_load(environ, plan.target_environment_id)
            reads = session.reads
            current = request_now(
                plan,
                org_id=reads.identity.org_id,
                binding_id=reads.binding.id,
                profile_id=reads.binding.profile_id,
                api_version=reads.binding.api_version,
            )
            describe = reads.schema.describe(mapping.object)
            result = sender.send(
                workspace_id,
                job.header.id,
                describe,
                session.writes,
                current=current,
                active_client=active_client,
            )
            line = result.line()
            if result.failed:
                why = failure_line(
                    _top_errors(
                        loads, workspace_id, job.header.id, result, describe, active_client
                    ),
                    result.failed,
                )
                line = f"{line} {why}"
        return line

    return run


def _top_errors(
    loads: LoadServices,
    workspace_id: str,
    job_id: str,
    result: SendResult,
    describe: ObjectDescribe,
    active_client: str | None,
) -> tuple[ErrorGroup, ...]:
    """The failed rows grouped as Jobs groups them (INT-098). A Bulk job's results are read
    back with the target and upload rebuilt from its plan; any trouble leaves the line as it
    was, since Job history still shows each row."""
    try:
        if result.adapter is Adapter.BULK2:
            target, upload = loads.sender.rebuild_bulk(
                workspace_id, job_id, lambda _name: describe, active_client=active_client
            )
            return loads.reconciler.errors(
                workspace_id, job_id, target=target, upload=upload, active_client=active_client
            )
        return loads.reconciler.errors(workspace_id, job_id, active_client=active_client)
    except DataLoaderError:
        return ()


class DataFolderStorage:
    """The Settings page's privacy port (board 44): the workspace service, asked about the
    disk that holds the data folder."""

    def __init__(self, workspaces: WorkspaceService, folder: Path) -> None:
        self._workspaces = workspaces
        self._folder = folder

    def storage(self, active_client: str | None, *, again: bool = False) -> StrictStorage:
        return self._workspaces.storage(self._folder, active_client, again=again)


def quick_load(
    environ: Mapping[str, str],
    services: OfflineServices,
    loads: LoadServices,
    *,
    refuse_strict: bool = True,
) -> QuickLoadPresenter:
    """Quick Load over the workbench's own services and the loader's plans and jobs, with
    the runner that sends the approved job (INT-066)."""
    service = QuickLoadService(
        services.registry,
        services.workspaces,
        services.imports,
        services.mappings,
        services.validation,
        loads.plans,
        loads.jobs,
        privacy=loads.release,
        delete_job_data=lambda: delete_job_data_on(environ),
        refuse_strict=refuse_strict,
    )
    return QuickLoadPresenter(service, quick_connector(environ), runner=load_runner(environ))


class SavedConnections:
    """The connections port over the composition root (INT-023)."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        self._environ = environ

    def profiles(self, environment_id: str) -> list[ConnectionProfile]:
        with signin_service(self._environ) as signin:
            return signin.profiles(environment_id)

    def binding(self, environment_id: str) -> EnvironmentBinding | None:
        with signin_service(self._environ) as signin:
            return signin.binding(environment_id)

    def login_browser(
        self,
        environment_id: str,
        consumer_key: str,
        my_domain: str | None,
        prompt: BrowserPrompt,
        confirm: Confirm,
    ) -> SignInOutcome:
        with signin_service(self._environ) as signin:
            return signin.login_pkce(
                environment_id, consumer_key, prompt, confirm=confirm, my_domain=my_domain
            )

    def login_sf_cli(self, environment_id: str, alias: str, confirm: Confirm) -> SignInOutcome:
        with signin_service(self._environ) as signin:
            return signin.login_sf_cli(environment_id, alias, confirm=confirm)

    def test(self, profile_id: str) -> ConnectionTest:
        with signin_service(self._environ) as signin:
            return signin.inspect(profile_id)

    def rebind(self, profile_id: str, confirm: Confirm) -> SignInOutcome:
        with signin_service(self._environ) as signin:
            return signin.rebind(profile_id, confirm=confirm)

    def disconnect(self, profile_id: str) -> None:
        with signin_service(self._environ) as signin:
            signin.disconnect(profile_id)

    def archive_profile(self, profile_id: str) -> None:
        with signin_service(self._environ) as signin:
            signin.archive_profile(profile_id)

    def plans_for_target(self, client_id: str, environment_id: str) -> list[TargetPlan]:
        with load_services(self._environ) as loads:
            return loads.plans.plans_for_target(client_id, environment_id)


def connection_controller(
    environ: Mapping[str, str], services: OfflineServices
) -> ConnectionController:
    """The book, the Connect presenter and their controller over saved connections."""
    registry = services.registry

    def client_of(environment_id: str) -> str | None:
        family = registry.get_environment(environment_id).org_family_id
        return registry.get_family(family).client_id

    book = ConnectionBook(SavedConnections(environ))
    return ConnectionController(ConnectPresenter(book, client_of))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dataloaderpp-gui", add_help=True)
    parser.add_argument("--smoke", action="store_true", help="Open, draw and close.")
    parser.add_argument("--version", action="version", version=_version())
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    global LAST_NOTICE
    try:
        args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as stop:
        return int(stop.code or 0)
    app = QApplication.instance() or QApplication(["dataloaderpp-gui"])
    assert isinstance(app, QApplication)  # noqa: S101 - widgets need a QApplication
    # INT-089: the name and icon the Dock, Cmd-Tab, the taskbar and Alt-Tab show.
    name_the_app(app)
    environ = dict(os.environ)
    store = build_cli_services(environ).preferences
    loaded = store.load()
    LAST_NOTICE = loaded.notice
    # INT-056: load the bundled Inter. Only the Data Explorer uses it until the new look
    # is accepted; the other screens keep the system font until their own redesign.
    typography.load_fonts()
    font = app.font()
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * loaded.preferences.appearance.font_scale)
    # The application font, set before the window, so the stylesheet's headings follow it.
    app.setFont(font)
    with offline_services(environ) as services, load_services(environ) as loads:
        registry = services.registry
        presenter = ShellPresenter(
            registry,
            services.workspaces,
            store,
            loaded=loaded.preferences,
            environ=environ,
            # Home's step tracker and Quick offline import (INT-057).
            tables=services.mappings,
            imports=services.imports,
        )
        # INT-115: start on the client picked last, not always the first by name.
        presenter.select_client(presenter.start_client())
        connections = connection_controller(environ, services)
        target = target_connector(environ)
        window = MainWindow(
            presenter,
            EnvironmentPresenter(registry, connections.presenter.book),
            data=DataPresenter(services.previews, services.profiles),
            prepare=PreparePresenter(services.previews, services.recipes),
            query=QueryPresenter(query_connector(environ, services)),
            mapping=MappingPresenter(services.mappings, services.previews, target),
            validation=ValidationPresenter(
                services.validation,
                services.mappings,
                services.previews,
                target,
                services.exports,
                services.load_ready,
            ),
            jobs=JobsPresenter(
                loads.jobs,
                loads.plans,
                loads.reconciler,
                loads.registry,
                BulkUploads(environ, loads.sender),
                loads.exporter,
                loads.drop_off,
                recovery=JobRecovery(environ),
                auto_watch=lambda: keep_watching_on(environ),
            ),
            advisor=AdvisorPresenter(
                services.previews,
                services.mappings,
                advisor_connector(environ),
                # INT-131: the opt-in past-failure warnings; none while the setting is off.
                past=lambda workspace_id, client_id: loads.summaries.for_workspace(
                    workspace_id, active_client=client_id
                ),
            ),
            review=FailureReviewPresenter(
                loads.failures, loads.jobs, BulkUploads(environ, loads.sender)
            ),
            summaries=loads.summaries,
            # Board 44: the data folder's disk and the client's strict workspaces.
            privacy=DataFolderStorage(services.workspaces, data_folder(environ)),
            # INT-135: Make up rows on the Import page, from the saved schema only.
            fake_rows=FakeRowsPresenter(target, services.fake_data, _client_of(registry)),
            # INT-144: the Mask step, over the same services as `dlpp privacy`.
            mask=MaskPresenter(
                MaskServices(
                    workspaces=services.workspaces,
                    registry=services.registry,
                    detection=services.detection,
                    coverage=services.coverage,
                    masking=services.masking,
                    gate=services.gate,
                    policies=services.policies,
                    keys=services.mask_keys,
                )
            ),
            quick_load=quick_load(environ, services, loads),
            # INT-088: Plan this load on the Load step has its own load, over the same
            # services, approval and runner as Quick Load.
            # A strict workspace loads here, never in Quick Load (QL-04): the plan service's
            # strict release checks clear only an approved masked table to a sandbox.
            plan_load=quick_load(environ, services, loads, refuse_strict=False),
            connections=connections,
            install=InstallInfo(
                version=_version(),
                data_folder=data_folder(environ),
                preferences_file=store.path,
            ),
        )
        window.refresh()
        if loaded.notice:
            window.statusBar().showMessage(loaded.notice)
        window.show()
        if args.smoke:
            app.processEvents()
            window.close()
            return 0
        return app.exec()
