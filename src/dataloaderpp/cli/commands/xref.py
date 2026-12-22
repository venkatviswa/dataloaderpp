"""`dlpp xref build` (INT-032, CLI-04, XREF-01): translation tables for a table's
reference columns, read from a source and a target environment.

Both sign-ins are checked against their bindings first (CON-04). Each reference type the
table needs gets one JSON file in a new folder named by ``--out``; a folder that is already
there is refused before anything is read. Only bounded, read-only queries are made. The
files hold record IDs and keys such as usernames, so the folder is owner-only.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    check_connected_scope,
    connected,
    find_environment,
    offline,
    read_limited,
    table_file,
)
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.mapping import MAX_MAPPING_BYTES, parse_mapping
from dataloaderpp.core.xref import UserKey, XrefOutExistsError, XrefTableError, table_bytes
from dataloaderpp.engines.xref import build_for_table

app = typer.Typer(help="Translation tables between two orgs.", no_args_is_help=True)


def _write_folder(out: Path, files: dict[str, bytes]) -> None:
    """Create ``out`` (it must not exist) and write each file into it, owner-only."""
    try:
        out.mkdir(mode=0o700)
    except FileExistsError:
        raise XrefOutExistsError from None
    try:
        if sys.platform != "win32":
            out.chmod(0o700)
        for name, data in files.items():
            handle = os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
    except BaseException:
        with contextlib.suppress(OSError):
            shutil.rmtree(out)
        raise


def _count(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


@app.command("build")
def build(
    ctx: typer.Context,
    source: Annotated[str, typer.Option("--source", help="The source environment ID.")],
    target: Annotated[str, typer.Option("--target", help="The target environment ID.")],
    mapping_file: Annotated[
        Path, typer.Option("--mapping", help="The mapping file the table will load with.")
    ],
    workspace: WorkspaceOpt,
    table: Annotated[str, typer.Option("--table", help="The workspace table to read.")],
    out: Annotated[Path, typer.Option("--out", help="A new folder for the tables.")],
    client: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    user_key: Annotated[
        UserKey, typer.Option("--user-key", help="How users are matched across the orgs.")
    ] = UserKey.USERNAME,
) -> None:
    """Build the translation tables a table's reference columns need."""
    if out.exists():
        raise XrefOutExistsError
    mapping = parse_mapping(read_limited(mapping_file, MAX_MAPPING_BYTES))
    with offline(ctx, workspace, client, unassigned) as (services, found, client_id):
        source_env = find_environment(services.registry, [source])
        target_env = find_environment(services.registry, [target])
        if source_env.id == target_env.id:
            raise typer.BadParameter("--source and --target must be different environments.")
        # Both orgs are the workspace's client's (ENV-09), checked before either sign-in.
        check_connected_scope(services.registry, found, source_env)
        check_connected_scope(services.registry, found, target_env)
        path = table_file(services, found, table, client_id)
        if path is None:
            raise XrefTableError
        with connected(ctx, source_env) as source_reads, connected(ctx, target_env) as reads:
            describe = reads.schema.describe(mapping.object)
            outcome = build_for_table(
                path,
                mapping,
                describe,
                source_reads.references,
                reads.references,
                user_key=user_key,
                source_binding_id=source_reads.binding.id,
                target_binding_id=reads.binding.id,
                target_org_id=reads.identity.org_id,
                built_at=datetime.now(UTC),
            )
    files = {f"{kind.value}.json": table_bytes(built) for kind, built in outcome.tables.items()}
    _write_folder(out, files)
    tables = [
        {"reference_type": kind.value, "entries": len(built.entries), "file": f"{kind.value}.json"}
        for kind, built in outcome.tables.items()
    ]
    unchecked = sorted(kind.value for kind in outcome.unchecked)
    result = {"out": str(out), "tables": tables, "unchecked": unchecked, "queries": outcome.queries}
    lines = [f"Wrote {plural(len(tables), 'translation table')} to {out}:"]
    lines += [
        f"  {kind.value}: {_count(len(built.entries), 'entry', 'entries')}"
        for kind, built in outcome.tables.items()
    ]
    if unchecked:
        lines.append(f"  Not readable in an org, so not checked: {', '.join(unchecked)}.")
    lines.append(f"{_count(outcome.queries, 'query', 'queries')} made.")
    emit_result(ctx, result, text="\n".join(lines))
