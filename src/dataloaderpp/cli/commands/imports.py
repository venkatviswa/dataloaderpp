"""`dlpp import` (INT-050, CLI-02): bring a CSV file into a workspace.

The output gives IDs, counts, column names and the numbers of skipped lines with their
reasons, never a line's content (CLI-08).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Final

import typer

from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, offline
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.imports import CsvOptions

SPREADSHEETS: Final = frozenset({".xlsx", ".xlsm", ".xls"})


def import_file(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="The CSV file."),
    ],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    delimiter: Annotated[str, typer.Option("--delimiter", help="One character.")] = ",",
    quote: Annotated[str, typer.Option("--quote", help="One character.")] = '"',
    encoding: Annotated[
        str, typer.Option("--encoding", help="utf-8, utf-16 or latin-1.")
    ] = "utf-8",
    no_header: Annotated[
        bool, typer.Option("--no-header", help="The first line is data, not names.")
    ] = False,
    skip_malformed: Annotated[
        bool,
        typer.Option("--skip-malformed", help="Skip malformed lines instead of refusing."),
    ] = False,
) -> None:
    """Import a CSV file into a workspace as a new table."""
    if file.suffix.lower() in SPREADSHEETS:
        raise typer.BadParameter("Only CSV files can be imported in this release.")
    try:
        options = parse_contract(
            CsvOptions,
            {
                "delimiter": delimiter,
                "quote": quote,
                "encoding": encoding,
                "header": not no_header,
                "skip_malformed": skip_malformed,
            },
        )
    except ContractError as error:
        fields = ", ".join(f"--{p.loc[0]}" for p in error.problems if p.loc) or "the options"
        raise typer.BadParameter(f"Check {fields}.") from None
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        imported = services.imports.import_csv(workspace.id, file, options, active_client=client)
    rejected = [{"line": r.line, "reason": r.reason.value} for r in imported.rejected]
    lines = [
        f"Imported {plural(imported.rows, 'row')} and {plural(len(imported.columns), 'column')} "
        f"as table "
        f"{imported.table.id}"
    ]
    lines += [f"Skipped line {r['line']}: {r['reason']}" for r in rejected]
    emit_result(
        ctx,
        {
            "dataset_id": imported.dataset_id,
            "source_id": imported.source.id,
            "table_id": imported.table.id,
            "table_sha256": imported.table.sha256,
            "rows": imported.rows,
            "columns": list(imported.columns),
            "rejected": rejected,
        },
        text="\n".join(lines),
    )
