"""`dlpp query` (INT-123, CLI-04, board 27): run one read-only SOQL SELECT against an
environment and keep the result as a workspace table.

A plain run reads up to the workbench's row cap through the REST query API; a result past
the cap is refused and points at ``--bulk``. With ``--bulk`` the query runs as one Bulk 2.0
query job instead, with no row cap; what Bulk can't run (GROUP BY, COUNT(), OFFSET and the
rest) is refused before any job is created. ``--all`` includes deleted and archived records.
``--out`` also writes the table to a CSV or Parquet file, with a manifest beside it.

Nothing here writes a record: a Bulk query job's own create, and its abort when the run is
interrupted, are its only writes.
"""

from __future__ import annotations

import signal
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Final

import typer

from dataloaderpp.application.bulk_query import BulkQueryService, QueryProgress
from dataloaderpp.application.soql import SoqlWorkbench
from dataloaderpp.bootstrap import ConnectedReads, OfflineServices
from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    check_connected_scope,
    connected,
    find_environment,
    offline,
)
from dataloaderpp.cli.output import emit_result, state_of
from dataloaderpp.core.bulk_query import (
    QUERY_PAGE_BYTES,
    QueryOperation,
    QueryPolicy,
    QueryRequest,
)
from dataloaderpp.core.errors import DataLoaderError, parse_contract
from dataloaderpp.core.exports import ExportFormat, format_for
from dataloaderpp.core.soql import QuerySource, parse_select, query_sha256
from dataloaderpp.core.workspace import Workspace

NO_BULK: Final = "This sign-in can't run Bulk query jobs."
_COMPOUND_TYPES: Final = frozenset({"address", "location"})


def _count(count: int, noun: str) -> str:
    return f"{count:,} {noun}" if count == 1 else f"{count:,} {noun}s"


def _environment_refs(ref: str) -> list[str]:
    """``--env`` as an environment ID, or as CLIENT/FAMILY/ENVIRONMENT names."""
    parts = [part.strip() for part in ref.split("/")]
    return parts if len(parts) == 3 else [ref.strip()]


def _compound_fields(reads: ConnectedReads, text: str) -> frozenset[str]:
    """The FROM object's address and location fields, casefolded, for the Bulk gate. An
    object that can't be described gives none; Salesforce still refuses them."""
    try:
        described = reads.schema.describe(parse_select(text).object_name)
    except DataLoaderError:
        return frozenset()
    return frozenset(
        f.name.casefold() for f in described.fields if f.type.casefold() in _COMPOUND_TYPES
    )


@contextmanager
def _interruptible() -> Iterator[Callable[[], bool]]:
    """A cancel flag that Ctrl+C sets, so a running job is aborted at Salesforce rather
    than left running. Outside the main thread the flag never sets."""
    pressed = [False]

    def handle(signum: int, frame: object) -> None:
        pressed[0] = True

    try:
        previous = signal.signal(signal.SIGINT, handle)
    except ValueError:
        yield lambda: False
        return
    try:
        yield lambda: pressed[0]
    finally:
        signal.signal(signal.SIGINT, previous)


def _progress(json_output: bool) -> Callable[[QueryProgress], None]:
    """Progress lines on stderr in text mode: one per job state, then per file read."""
    seen: set[tuple[str, int]] = set()

    def report(update: QueryProgress) -> None:
        if json_output:
            return
        key = (update.job.state.value, update.pages)
        if key in seen:
            return
        seen.add(key)
        records = _count(update.job.records_processed, "record")
        files = f", {_count(update.pages, 'file')} read" if update.pages else ""
        sys.stderr.write(f"  {update.job.state.value}: {records}{files}\n")

    return report


def _export(
    services: OfflineServices,
    workspace: Workspace,
    table_id: str,
    out: Path,
    fmt: ExportFormat,
    *,
    client_id: str | None,
    source: QuerySource,
    overwrite: bool,
) -> str:
    done = services.exports.export(
        workspace.id,
        table_id,
        str(out),
        fmt,
        active_client=client_id,
        overwrite=overwrite,
        source=source,
    )
    return str(done.path)


def _deleted_line(deleted: bool | None) -> list[str]:
    """Board 44: what happened to the job at Salesforce, in a strict privacy workspace."""
    if deleted is None:
        return []
    if deleted:
        return ["job deleted at Salesforce after the results were saved"]
    return ["the job couldn't be deleted at Salesforce, so it is still there"]


def run_query(
    ctx: typer.Context,
    soql: Annotated[str, typer.Argument(help="One SOQL SELECT, in quotes.")],
    env_ref: Annotated[
        str,
        typer.Option(
            "--env",
            help="Environment ID, or CLIENT/FAMILY/ENVIRONMENT names, such as Acme/Core/UAT.",
        ),
    ],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    include_deleted: Annotated[
        bool, typer.Option("--all", help="Include deleted and archived records.")
    ] = False,
    bulk: Annotated[
        bool,
        typer.Option("--bulk", help="Run as one Bulk query job: no row cap, 1 Bulk query job."),
    ] = False,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out", dir_okay=False, help="Also write the result to a .csv or .parquet file."
        ),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace the --out file if it exists.")
    ] = False,
) -> None:
    """Run a read-only SOQL query and keep the result as a workspace table."""
    fmt = None if out is None else format_for(out)
    if out is not None and fmt is None:
        raise typer.BadParameter("Name a .csv or .parquet file for --out.")
    operation = QueryOperation.QUERY_ALL if include_deleted else QueryOperation.QUERY
    json_output = state_of(ctx).json_output
    # The query is read before anything else, so a bad one is a usage error (2) with or
    # without --bulk, before any sign-in.
    parse_select(soql)
    request = parse_contract(QueryRequest, {"soql": soql, "operation": operation}) if bulk else None
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client_id):
        leaf = find_environment(services.registry, _environment_refs(env_ref))
        environment_client = check_connected_scope(services.registry, workspace, leaf)
        with connected(ctx, leaf) as reads:
            org_id = reads.identity.org_id
            source = parse_contract(
                QuerySource,
                {
                    "org_id": org_id,
                    "api_version": reads.binding.api_version,
                    "operation": operation,
                    "query_sha256": query_sha256(soql),
                },
            )
            if not bulk:
                bench = SoqlWorkbench(
                    reads.soql,
                    services.workspaces,
                    services.imports,
                    services.exports,
                    org_id=org_id,
                    api_version=reads.binding.api_version,
                    client_id=environment_client,
                )
                result = bench.run(soql, include_deleted=include_deleted)
                table = bench.open_as_dataset(workspace.id, result, active_client=client_id)
                written = None
                if out is not None and fmt is not None:
                    written = _export(
                        services,
                        workspace,
                        table.id,
                        out,
                        fmt,
                        client_id=client_id,
                        source=source,
                        overwrite=overwrite,
                    )
                rows = len(result.rows)
                lines = [f"Query: {_count(rows, 'row')}, kept as table {table.id}"]
                if written is not None:
                    lines.append(f"wrote {written}")
                emit_result(
                    ctx,
                    {
                        "run_as": "query",
                        "operation": operation.value,
                        "rows": rows,
                        "table_id": table.id,
                        "file": written,
                    },
                    text="\n".join(lines),
                )
                return
            if reads.bulk_query is None or request is None:
                raise DataLoaderError(NO_BULK)
            service = BulkQueryService(
                reads.bulk_query,
                services.workspaces,
                services.imports,
                client_id=environment_client,
                policy=QueryPolicy(max_page_bytes=QUERY_PAGE_BYTES),
            )
            compound = _compound_fields(reads, soql)
            with _interruptible() as cancelled:
                export = service.run(
                    workspace.id,
                    request,
                    active_client=client_id,
                    compound_fields=compound,
                    on_progress=_progress(json_output),
                    cancelled=cancelled,
                )
        table_id = None if export.table is None else export.table.id
        written = None
        if out is not None and fmt is not None and table_id is not None:
            written = _export(
                services,
                workspace,
                table_id,
                out,
                fmt,
                client_id=client_id,
                source=source,
                overwrite=overwrite,
            )
    lines = [
        f"Bulk query {export.job_id}",
        f"done: {_count(export.rows, 'row')}, {_count(export.pages, 'file')}",
    ]
    if written is not None:
        lines.append(f"wrote {written}")
    elif table_id is not None:
        lines.append(f"kept as table {table_id}")
    lines.extend(_deleted_line(export.remote_deleted))
    emit_result(
        ctx,
        {
            "run_as": "bulk",
            "operation": operation.value,
            "job_id": export.job_id,
            "rows": export.rows,
            "files": export.pages,
            "table_id": table_id,
            "file": written,
            "split_into_chunks": export.pk_chunking,
            "deleted_at_salesforce": export.remote_deleted,
        },
        text="\n".join(lines),
    )
