"""INT-039: BulkQueryService runs a query job into a workspace table (§9.3, EXP-01).
Synthetic only: a scripted fake source, no Salesforce call."""

import hashlib
import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.bulk_query import BulkQueryService, QueryExport
from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_query import (
    QueryFetchError,
    QueryIncompleteError,
    QueryJob,
    QueryJobAbortedError,
    QueryJobFailedError,
    QueryJobState,
    QueryOperation,
    QueryPolicy,
    QueryRequest,
    QueryResponseInvalidError,
    QueryTimeoutError,
    ResultPage,
)
from dataloaderpp.core.models import Classification
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.soql import SoqlBulkUnsupportedError
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceEnvironmentMismatchError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.secrets import KeyringWorkspaceKeys
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore
from tests.unit.test_masking_strategies import MemoryKeyring

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bulk_query"
JOB_ID = "750R0000000zLfWIAU"
SOQL = "SELECT Id, LastName, Email FROM Contact WHERE LastName != 'Hidden'"
PAGE_1 = (FIXTURES / "page-1.csv").read_bytes()
PAGE_2 = (FIXTURES / "page-2.csv").read_bytes()


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class FakeSource:
    def __init__(
        self,
        states: list[tuple[QueryJobState, int]],
        pages: list[ResultPage] | None = None,
    ) -> None:
        self.states = list(states)
        self.pages = list(pages or [])
        self.calls: list[tuple[str, object]] = []

    def create(self, request: QueryRequest) -> QueryJob:
        self.calls.append(("create", request.operation))
        return QueryJob(id=JOB_ID, state=QueryJobState.UPLOAD_COMPLETE)

    def status(self, job_id: str) -> QueryJob:
        self.calls.append(("status", job_id))
        state, records = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return QueryJob(id=job_id, state=state, records_processed=records)

    def page(self, job_id: str, locator: str | None, max_records: int | None) -> ResultPage:
        self.calls.append(("page", (locator, max_records)))
        return self.pages.pop(0)

    def abort(self, job_id: str) -> None:
        self.calls.append(("abort", job_id))

    def delete(self, job_id: str) -> None:
        self.calls.append(("delete", job_id))
        if self.delete_fails:
            raise QueryFetchError("Salesforce answered the query job request with HTTP 503.")

    delete_fails = False


class Timer:
    """A monotonic clock that moves only when the service sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.files = FileWorkspaceStore(
            tmp_path / "data", keys=KeyringWorkspaceKeys(MemoryKeyring())
        )
        self.workspaces = WorkspaceService(
            self.registry_store, self.registry, self.files, Volume(), now=clock
        )
        self.imports = ImportService(self.workspaces, self.files, now=clock)
        self.client = self.registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        self.timer = Timer()

    def service(
        self,
        source: FakeSource,
        *,
        policy: QueryPolicy | None = None,
        logger: logging.Logger | None = None,
    ) -> BulkQueryService:
        return BulkQueryService(
            source,
            self.workspaces,
            self.imports,
            client_id=self.client.id,
            policy=policy,
            clock=self.timer.clock,
            sleep=self.timer.sleep,
            logger=logger,
        )

    def run(
        self,
        source: FakeSource,
        *,
        request: QueryRequest | None = None,
        policy: QueryPolicy | None = None,
        logger: logging.Logger | None = None,
    ) -> QueryExport:
        return self.service(source, policy=policy, logger=logger).run(
            self.workspace.id,
            request or QueryRequest(soql=SOQL, page_size=3),
            active_client=self.client.id,
        )

    def scratch_files(self) -> list[Path]:
        tmp = Path(self.workspace.folder) / "tmp"
        return sorted(tmp.iterdir()) if tmp.exists() else []


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def _two_pages() -> list[ResultPage]:
    return [
        ResultPage(body=PAGE_1, locator="Mw", records=3),
        ResultPage(body=PAGE_2, locator=None, records=2),
    ]


def _states(*items: tuple[QueryJobState, int]) -> list[tuple[QueryJobState, int]]:
    return list(items)


COMPLETE = _states(
    (QueryJobState.IN_PROGRESS, 0),
    (QueryJobState.IN_PROGRESS, 2),
    (QueryJobState.JOB_COMPLETE, 5),
)


def test_job_runs_to_a_workspace_table(setup: Setup) -> None:
    source = FakeSource(COMPLETE, _two_pages())
    export = setup.run(source)
    assert export.job_id == JOB_ID
    assert export.operation is QueryOperation.QUERY
    assert export.pages == 2
    assert export.rows == 5
    assert export.table is not None
    assert export.source is not None
    assert export.table.row_count == 5
    assert export.table.parent_id == export.source.id
    assert export.table.classification is Classification.RAW_RESTRICTED
    joined = PAGE_1 + PAGE_2.split(b"\n", 1)[1]
    assert export.source.sha256 == hashlib.sha256(joined).hexdigest()
    assert setup.timer.slept == [1, 2]
    assert [call[0] for call in source.calls] == [
        "create",
        "status",
        "status",
        "status",
        "page",
        "page",
    ]
    assert source.calls[4:] == [("page", (None, 3)), ("page", ("Mw", 3))]
    assert setup.scratch_files() == []


def test_query_all_is_passed_on(setup: Setup) -> None:
    source = FakeSource(COMPLETE, _two_pages())
    request = QueryRequest(soql=SOQL, operation=QueryOperation.QUERY_ALL)
    export = setup.run(source, request=request)
    assert source.calls[0] == ("create", QueryOperation.QUERY_ALL)
    assert export.operation is QueryOperation.QUERY_ALL


def test_a_job_runs_only_into_the_orgs_own_clients_workspace(setup: Setup) -> None:
    """0.4.0 review (ENV-09): refused before any job, for another client's workspace or
    an Unassigned one."""
    other = setup.registry.create_client("Fabrikam")
    theirs = setup.workspaces.create(other.id, "Theirs").workspace
    loose = setup.workspaces.create(None, "Loose").workspace
    for workspace, client_id in ((theirs, other.id), (loose, None)):
        source = FakeSource(COMPLETE, _two_pages())
        with pytest.raises(WorkspaceEnvironmentMismatchError):
            setup.service(source).run(
                workspace.id, QueryRequest(soql=SOQL), active_client=client_id
            )
        assert source.calls == []
        assert setup.workspaces.list_artifacts(workspace.id, active_client=client_id) == []


def test_failed_job_stores_nothing(setup: Setup) -> None:
    source = FakeSource(_states((QueryJobState.FAILED, 0)))
    with pytest.raises(QueryJobFailedError):
        setup.run(source)
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []


def test_aborted_job_is_reported(setup: Setup) -> None:
    with pytest.raises(QueryJobAbortedError):
        setup.run(FakeSource(_states((QueryJobState.ABORTED, 0))))


def test_timeout_aborts_the_job(setup: Setup) -> None:
    source = FakeSource(_states((QueryJobState.IN_PROGRESS, 0)))
    policy = QueryPolicy(first_poll_seconds=1, max_poll_seconds=4, timeout_seconds=10)
    with pytest.raises(QueryTimeoutError):
        setup.run(source, policy=policy)
    assert source.calls[-1] == ("abort", JOB_ID)
    assert sum(setup.timer.slept) <= 10


def test_a_page_with_another_header_is_refused(setup: Setup) -> None:
    pages = [
        ResultPage(body=PAGE_1, locator="Mw", records=3),
        ResultPage(body=PAGE_2.replace(b"Email", b"Phone", 1), locator=None, records=2),
    ]
    with pytest.raises(QueryResponseInvalidError):
        setup.run(FakeSource(COMPLETE, pages))
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []
    assert setup.scratch_files() == []


def test_counts_must_add_up(setup: Setup) -> None:
    states = _states((QueryJobState.JOB_COMPLETE, 6))
    with pytest.raises(QueryIncompleteError):
        setup.run(FakeSource(states, _two_pages()))
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []


def test_page_limit(setup: Setup) -> None:
    pages = [ResultPage(body=PAGE_1, locator="Mw", records=3)] * 3
    states = _states((QueryJobState.JOB_COMPLETE, 9))
    with pytest.raises(QueryIncompleteError):
        setup.run(FakeSource(states, pages), policy=QueryPolicy(max_pages=2))


def test_empty_result_stores_nothing(setup: Setup) -> None:
    source = FakeSource(_states((QueryJobState.JOB_COMPLETE, 0)))
    export = setup.run(source)
    assert (export.rows, export.pages, export.table, export.source) == (0, 0, None, None)
    assert [call[0] for call in source.calls] == ["create", "status"]


def test_archived_workspace_is_refused_before_any_call(setup: Setup) -> None:
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    source = FakeSource(COMPLETE, _two_pages())
    with pytest.raises(RegistryArchivedError):
        setup.run(source)
    assert source.calls == []


def test_log_carries_ids_and_counts_never_the_query(setup: Setup) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.bulk_query.test")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        setup.run(FakeSource(COMPLETE, _two_pages()), logger=logger)
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    for secret in ("Hidden", "LastName", "Contact", "Fakeson", "example.invalid"):
        assert secret not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert [line["event"] for line in lines] == ["bulk_query.created", "bulk_query.stored"]
    stored = lines[-1]["fields"]
    assert stored["job_id"] == JOB_ID
    assert stored["pages"] == 2
    assert stored["rows"] == 5


# -- INT-123: started from the Query tool and `dlpp query --bulk` ---------------------


def test_progress_is_reported_while_the_job_runs_and_its_pages_are_read(setup: Setup) -> None:
    seen: list[tuple[str, int, int]] = []
    source = FakeSource(COMPLETE, _two_pages())
    export = setup.service(source).run(
        setup.workspace.id,
        QueryRequest(soql=SOQL, page_size=3),
        active_client=setup.client.id,
        on_progress=lambda p: seen.append((p.job.state.value, p.job.records_processed, p.pages)),
    )
    assert export.rows == 5
    assert seen[0] == ("UploadComplete", 0, 0)
    assert ("InProgress", 2, 0) in seen
    assert seen[-1] == ("JobComplete", 5, 2)


def test_cancel_while_running_aborts_the_job_in_salesforce(setup: Setup) -> None:
    source = FakeSource(_states((QueryJobState.IN_PROGRESS, 0)))
    polls = [0]

    def cancelled() -> bool:
        polls[0] += 1
        return polls[0] > 2

    with pytest.raises(QueryJobAbortedError) as caught:
        setup.service(source).run(
            setup.workspace.id,
            QueryRequest(soql=SOQL),
            active_client=setup.client.id,
            cancelled=cancelled,
        )
    assert "cancelled" in str(caught.value)
    assert source.calls[-1] == ("abort", JOB_ID)
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []


def test_cancel_while_reading_pages_keeps_nothing(setup: Setup) -> None:
    source = FakeSource(COMPLETE, _two_pages())
    reading = [False]

    def progress(p: object) -> None:
        reading[0] = getattr(p, "pages", 0) >= 1

    with pytest.raises(QueryJobAbortedError):
        setup.service(source).run(
            setup.workspace.id,
            QueryRequest(soql=SOQL),
            active_client=setup.client.id,
            on_progress=progress,
            cancelled=lambda: reading[0],
        )
    assert [c[0] for c in source.calls].count("page") == 1
    assert ("abort", JOB_ID) not in source.calls
    assert setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id) == []
    assert setup.scratch_files() == []


def test_soql_bulk_cannot_run_is_refused_before_a_job_is_created(setup: Setup) -> None:
    source = FakeSource(COMPLETE, _two_pages())
    service = setup.service(source)
    with pytest.raises(SoqlBulkUnsupportedError):
        service.run(
            setup.workspace.id,
            QueryRequest(soql="SELECT Industry, COUNT(Id) FROM Account GROUP BY Industry"),
            active_client=setup.client.id,
        )
    with pytest.raises(SoqlBulkUnsupportedError):
        service.run(
            setup.workspace.id,
            QueryRequest(soql="SELECT Id, BillingAddress FROM Account"),
            active_client=setup.client.id,
            compound_fields=frozenset({"billingaddress"}),
        )
    assert source.calls == []


def test_the_export_says_whether_the_job_split_into_chunks(setup: Setup) -> None:
    class Chunked(FakeSource):
        def status(self, job_id: str) -> QueryJob:
            job = super().status(job_id)
            return job.model_copy(update={"pk_chunking": True})

    export = setup.run(Chunked(COMPLETE, _two_pages()))
    assert export.pk_chunking is True


# Board 44: a strict privacy workspace deletes the ended job once its results are kept


def _strict(setup: Setup) -> None:
    setup.workspaces.set_strict_privacy(setup.workspace.id, on=True, active_client=setup.client.id)


def test_a_standard_workspace_never_deletes_the_query_job(setup: Setup) -> None:
    source = FakeSource(COMPLETE, _two_pages())
    export = setup.run(source)
    assert export.remote_deleted is None
    assert "delete" not in [call[0] for call in source.calls]


def test_a_strict_workspace_deletes_the_job_only_after_every_page_is_kept(setup: Setup) -> None:
    _strict(setup)
    source = FakeSource(COMPLETE, _two_pages())
    export = setup.run(source)
    assert export.remote_deleted is True
    assert export.table is not None
    assert [call[0] for call in source.calls][-3:] == ["page", "page", "delete"]
    assert source.calls[-1] == ("delete", JOB_ID)


def test_a_strict_workspace_deletes_a_job_that_found_nothing(setup: Setup) -> None:
    _strict(setup)
    source = FakeSource(_states((QueryJobState.JOB_COMPLETE, 0)))
    export = setup.run(source)
    assert export.remote_deleted is True
    assert [call[0] for call in source.calls] == ["create", "status", "delete"]


def test_a_failed_delete_keeps_the_result_and_says_so(setup: Setup) -> None:
    _strict(setup)
    source = FakeSource(COMPLETE, _two_pages())
    source.delete_fails = True
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.bulk_query.delete_test")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        export = setup.run(source, logger=logger)
    finally:
        logger.removeHandler(handler)
    assert export.remote_deleted is False
    assert export.rows == 5
    assert export.table is not None
    kept = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert export.table.id in {artifact.id for artifact in kept}
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    failed = [event for event in events if event.get("event") == "bulk_query.delete_failed"]
    assert failed
    assert failed[0]["fields"]["reason"] == "bulk_query_fetch_failed"


@pytest.mark.parametrize(
    ("states", "pages"),
    [
        (_states((QueryJobState.FAILED, 0)), []),
        (_states((QueryJobState.ABORTED, 0)), []),
        (_states((QueryJobState.JOB_COMPLETE, 6)), _two_pages()),
    ],
)
def test_a_strict_workspace_keeps_the_job_when_the_results_were_not_all_kept(
    setup: Setup, states: list[tuple[QueryJobState, int]], pages: list[ResultPage]
) -> None:
    _strict(setup)
    source = FakeSource(states, pages)
    with pytest.raises((QueryJobFailedError, QueryJobAbortedError, QueryIncompleteError)):
        setup.run(source)
    assert "delete" not in [call[0] for call in source.calls]


def test_a_strict_workspace_keeps_the_job_after_a_cancel(setup: Setup) -> None:
    _strict(setup)
    source = FakeSource(COMPLETE, _two_pages())
    with pytest.raises(QueryJobAbortedError):
        setup.service(source).run(
            setup.workspace.id,
            QueryRequest(soql=SOQL, page_size=3),
            active_client=setup.client.id,
            cancelled=lambda: True,
        )
    assert "delete" not in [call[0] for call in source.calls]
