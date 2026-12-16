"""`dlpp export` (INT-050, CLI-02, PREP-09): write a table to a CSV or Parquet file.

The format comes from ``--format`` or the file name. In text mode the unmasked warning
goes to stderr; with ``--json`` it is in ``warnings``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated, Final

import typer

from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, offline
from dataloaderpp.cli.output import emit_result, plural, state_of
from dataloaderpp.core.exports import ExportFormat, ExportWarning, format_for

UNMASKED_WARNING: Final = (
    "Warning: this file holds the table's real values. This version does not mask data; "
    "masked export comes with the privacy studio (0.5.0)."
)


def export(
    ctx: typer.Context,
    table: Annotated[str, typer.Argument(help="The table's artifact ID.")],
    file: Annotated[Path, typer.Argument(dir_okay=False, help="The file to write.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    fmt: Annotated[
        ExportFormat | None,
        typer.Option("--format", help="csv or parquet. Default: from the file name."),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace the file if it exists.")
    ] = False,
) -> None:
    """Export a table to a CSV or Parquet file, with a manifest beside it."""
    chosen = fmt or format_for(file)
    if chosen is None:
        raise typer.BadParameter("Name a .csv or .parquet file, or give --format.")
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        done = services.exports.export(
            workspace.id, table, str(file), chosen, active_client=client, overwrite=overwrite
        )
    manifest = done.manifest
    if ExportWarning.UNMASKED in done.warnings and not state_of(ctx).json_output:
        sys.stderr.write(UNMASKED_WARNING + "\n")
    left_out = f", left out {manifest.columns_excluded}" if manifest.columns_excluded else ""
    emit_result(
        ctx,
        {
            "path": str(done.path),
            "manifest_path": str(done.manifest_path),
            "format": manifest.format.value,
            "rows": manifest.rows,
            "columns": len(manifest.columns),
            "columns_excluded": manifest.columns_excluded,
            "file_sha256": manifest.file_sha256,
            "warnings": [w.value for w in done.warnings],
        },
        text=f"Exported {plural(manifest.rows, 'row')} and {plural(len(manifest.columns), 'column')}"
        f"{left_out} to "
        f"{done.path}\nManifest: {done.manifest_path}",
    )
