"""INT-025: SoqlWorkbench checks, runs, keeps and exports read-only queries (§9.2).
Synthetic only: a scripted fake reader, no Salesforce call."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.soql import SoqlWorkbench
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.models import Classification
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.soql import (
    SoqlCancelledError,
    SoqlNotAQueryError,
    SoqlPage,
    SoqlRowCapError,
    query_sha256,
)
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceEnvironmentMismatchError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore
from tests.unit._reads_fakes import SOURCE_ORG

SOQL = "SELECT Id, Name, BillingState FROM Account WHERE BillingState IN ('VA', 'MD')"
COLUMNS = ("Id", "Name", "BillingState")


def _rows(start: int, count: int) -> tuple[tuple[str | None, ...], ...]:
    return tuple(
        (f"001SYNTH00{n:05d}AAA", f"Account {n}", "VA" if n % 2 else None)
        for n in range(start, start + count)
    )


class FakeReader:
    def __init__(self, total: int, page_size: int = 2000) -> None:
        self.total = total
        self.page_size = page_size
        self.calls: list[tuple[str, str, QueryOperation]] = []

    def count(self, soql: str, operation: QueryOperation) -> int:
        self.calls.append(("count", soql, operation))
        return self.total

    def pages(self, soql: str, operation: QueryOperation) -> Iterator[SoqlPage]:
        self.calls.append(("pages", soql, operation))
        start = 0
        while start < self.total or start == 0:
            count = min(self.page_size, self.total - start)
            yield SoqlPage(columns=COLUMNS, rows=_rows(start, count), total_size=self.total)
            start += count
            if count == 0:
                break


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.store, now=clock)
        self.files = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.store, self.registry, self.files, Volume(), now=clock
        )
        self.imports = ImportService(self.workspaces, self.files, now=clock)
        self.exports = ExportService(self.workspaces, self.files, now=clock)
        self.client = self.registry.create_client("Northwind")
        self.workspace = self.workspaces.create(self.client.id, "Account cleanup Q1").workspace
        self.tmp = tmp_path

    def bench(
        self, reader: FakeReader, *, row_cap: int = 50_000, logger: logging.Logger | None = None
    ) -> SoqlWorkbench:
        return SoqlWorkbench(
            reader,
            self.workspaces,
            self.imports,
            self.exports,
            org_id=SOURCE_ORG,
            api_version="62.0",
            client_id=self.client.id,
            row_cap=row_cap,
            logger=logger,
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.store.close()


def test_check_counts_first_and_says_the_scope(setup: Setup) -> None:
    reader = FakeReader(1940)
    scope = setup.bench(reader).check(SOQL, include_deleted=True)
    assert reader.calls == [
        (
            "count",
            "SELECT COUNT() FROM Account WHERE BillingState IN ('VA', 'MD')",
            QueryOperation.QUERY_ALL,
        )
    ]
    assert scope.object_name == "Account"
    assert scope.expected_rows == 1940
    assert scope.org_id == SOURCE_ORG
    assert scope.api_version == "62.0"
    assert scope.operation is QueryOperation.QUERY_ALL


def test_check_takes_the_limit_into_account(setup: Setup) -> None:
    scope = setup.bench(FakeReader(1940)).check(SOQL + " LIMIT 10", include_deleted=False)
    assert scope.expected_rows == 10


def test_check_refuses_non_queries_before_any_call(setup: Setup) -> None:
    reader = FakeReader(1)
    with pytest.raises(SoqlNotAQueryError):
        setup.bench(reader).check("DELETE FROM Account", include_deleted=False)
    assert reader.calls == []


def test_run_reads_every_page(setup: Setup) -> None:
    result = setup.bench(FakeReader(4500)).run(SOQL, include_deleted=False)
    assert result.columns == COLUMNS
    assert len(result.rows) == 4500
    assert result.total_size == 4500
    assert result.capped is False
    assert result.operation is QueryOperation.QUERY
    assert result.query_sha256 == query_sha256(SOQL)


def test_run_stops_at_the_row_cap(setup: Setup) -> None:
    result = setup.bench(FakeReader(6000), row_cap=3000).run(SOQL, include_deleted=False)
    assert len(result.rows) == 3000
    assert result.total_size == 6000
    assert result.capped is True


def test_run_can_be_cancelled_between_pages(setup: Setup) -> None:
    seen: list[int] = []

    def cancelled() -> bool:
        seen.append(1)
        return len(seen) > 1

    with pytest.raises(SoqlCancelledError):
        setup.bench(FakeReader(6000)).run(SOQL, include_deleted=False, cancelled=cancelled)


def test_an_empty_result_has_columns_from_the_query(setup: Setup) -> None:
    result = setup.bench(FakeReader(0)).run(SOQL, include_deleted=False)
    assert result.rows == ()
    assert result.total_size == 0


def test_open_as_dataset_keeps_a_restricted_table(setup: Setup) -> None:
    bench = setup.bench(FakeReader(5))
    result = bench.run(SOQL, include_deleted=False)
    table = bench.open_as_dataset(setup.workspace.id, result, active_client=setup.client.id)
    assert table.classification is Classification.RAW_RESTRICTED
    artifacts = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert table.id in {a.id for a in artifacts}


def test_a_result_is_kept_only_in_the_orgs_own_clients_workspace(setup: Setup) -> None:
    """0.4.0 review (ENV-09): not in another client's workspace, nor an Unassigned one."""
    other = setup.registry.create_client("Fabrikam")
    theirs = setup.workspaces.create(other.id, "Theirs").workspace
    loose = setup.workspaces.create(None, "Loose").workspace
    bench = setup.bench(FakeReader(5))
    result = bench.run(SOQL, include_deleted=False)
    for workspace, client_id in ((theirs, other.id), (loose, None)):
        with pytest.raises(WorkspaceEnvironmentMismatchError):
            bench.open_as_dataset(workspace.id, result, active_client=client_id)
        assert setup.workspaces.list_artifacts(workspace.id, active_client=client_id) == []


def test_a_capped_result_is_not_kept(setup: Setup) -> None:
    bench = setup.bench(FakeReader(6000), row_cap=3000)
    result = bench.run(SOQL, include_deleted=False)
    with pytest.raises(SoqlRowCapError) as caught:
        bench.open_as_dataset(setup.workspace.id, result, active_client=setup.client.id)
    assert "Bulk query" in str(caught.value)
    with pytest.raises(SoqlRowCapError):
        bench.export(
            setup.workspace.id,
            result,
            str(setup.tmp / "out.csv"),
            ExportFormat.CSV,
            active_client=setup.client.id,
        )


@pytest.mark.parametrize("fmt", [ExportFormat.CSV, ExportFormat.PARQUET])
def test_export_writes_the_file_and_a_manifest_with_the_source(
    setup: Setup, fmt: ExportFormat
) -> None:
    bench = setup.bench(FakeReader(5))
    result = bench.run(SOQL, include_deleted=True)
    target = setup.tmp / f"accounts.{fmt.value}"
    run = bench.export(setup.workspace.id, result, str(target), fmt, active_client=setup.client.id)
    assert target.exists()
    manifest = json.loads(run.manifest_path.read_text(encoding="utf-8"))
    assert manifest["rows"] == 5
    assert manifest["classification"] == "RAW_RESTRICTED"
    assert manifest["source"] == {
        "kind": "soql",
        "org_id": SOURCE_ORG,
        "api_version": "62.0",
        "operation": "queryAll",
        "query_sha256": query_sha256(SOQL),
    }
    assert "VA" not in run.manifest_path.read_text(encoding="utf-8")


def test_an_archived_workspace_is_refused(setup: Setup) -> None:
    bench = setup.bench(FakeReader(2))
    result = bench.run(SOQL, include_deleted=False)
    setup.workspaces.archive(setup.workspace.id, active_client=setup.client.id)
    with pytest.raises(RegistryArchivedError):
        bench.open_as_dataset(setup.workspace.id, result, active_client=setup.client.id)


def test_logs_carry_the_fingerprint_and_counts_never_the_query(setup: Setup) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.soql.test")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        bench = setup.bench(FakeReader(3), logger=logger)
        bench.check(SOQL, include_deleted=False)
        result = bench.run(SOQL, include_deleted=False)
        bench.open_as_dataset(setup.workspace.id, result, active_client=setup.client.id)
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    for secret in ("BillingState", "'VA'", "Account 1", "Account"):
        assert secret not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert [line["event"] for line in lines] == ["soql.checked", "soql.ran", "soql.kept"]
    assert lines[1]["fields"]["rows"] == 3
    assert len(lines[1]["fields"]["fingerprint"]) == 16
