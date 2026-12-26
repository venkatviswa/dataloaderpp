"""`dlpp export` (INT-050, CLI-02, PREP-09): write a table to a CSV or Parquet file.

The format comes from ``--format`` or the file name. In text mode the unmasked warning
goes to stderr; with ``--json`` it is in ``warnings``.

With ``--load-ready`` (INT-149) the table is checked against a saved mapping, offline, with
the org's saved schema, and its ready rows are written as the exact Bulk 2.0 CSV our own
load would send, with a manifest beside it. Every row blocked exits 10 with nothing written.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated, Final

import typer

from dataloaderpp import bootstrap
from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    check_connected_scope,
    find_environment,
    offline,
)
from dataloaderpp.cli.output import emit_result, plural, state_of
from dataloaderpp.core.exports import DATA_LOADER_NOTE, ExportFormat, ExportWarning, format_for
from dataloaderpp.core.schema import ObjectDescribe, SchemaNotCachedError
from dataloaderpp.core.workspace import Workspace

UNMASKED_WARNING: Final = (
    "Warning: this file holds the table's real values. Only a table masked on the Mask "
    "step and approved at its privacy gate is exported masked."
)
LoadReadyOpt = Annotated[
    bool,
    typer.Option(
        "--load-ready",
        help="Check the table against --mapping and write only its ready rows, as the CSV a "
        "load would send. Needs --mapping and --env.",
    ),
]
MappingOpt = Annotated[
    str | None, typer.Option("--mapping", help="With --load-ready: the saved mapping's ID.")
]
MappingVersionOpt = Annotated[
    int | None,
    typer.Option("--mapping-version", min=1, help="With --load-ready. Default: the newest."),
]
EnvOpt = Annotated[
    str | None,
    typer.Option(
        "--env",
        help="With --load-ready: environment ID, or CLIENT/FAMILY/ENVIRONMENT names, whose "
        "saved schema to use. Nothing is read from the org.",
    ),
]


def _describe(
    ctx: typer.Context,
    services: bootstrap.OfflineServices,
    workspace: Workspace,
    env_ref: str,
    object_name: str,
) -> ObjectDescribe:
    leaf = find_environment(services.registry, [part.strip() for part in env_ref.split("/")])
    check_connected_scope(services.registry, workspace, leaf)
    schema = bootstrap.cached_schema(state_of(ctx).environ, leaf.id)
    if schema is None:
        raise SchemaNotCachedError
    return schema.describe(object_name)


def _load_ready(
    ctx: typer.Context,
    table: str,
    file: Path,
    scope: tuple[str, str | None, bool],
    mapping_id: str,
    version: int | None,
    env_ref: str,
    overwrite: bool,
) -> None:
    with offline(ctx, *scope) as (services, workspace, client):
        _, mapping = services.mappings.load(workspace.id, mapping_id, version, active_client=client)
        describe = _describe(ctx, services, workspace, env_ref, mapping.object)
        run = services.validation.run(
            workspace.id, table, mapping_id, describe, active_client=client, version=version
        )
        done = services.load_ready.write(
            run, describe, str(file), active_client=client, overwrite=overwrite
        )
    manifest = done.manifest
    if ExportWarning.UNMASKED in manifest.warnings and not state_of(ctx).json_output:
        sys.stderr.write(UNMASKED_WARNING + "\n")
    key = f" on {manifest.external_id_field}" if manifest.external_id_field else ""
    checked = (
        f"Checked against mapping {manifest.mapping_id} version {manifest.mapping_version}, "
        f"{manifest.object} {manifest.operation.value}{key}"
    )
    left = (
        f"\nLeft out {plural(manifest.rows_left_out, 'row')} that can't load, listed in "
        f"{done.manifest_path}"
        if manifest.rows_left_out
        else f"\nManifest: {done.manifest_path}"
    )
    emit_result(
        ctx,
        {
            "path": str(done.path),
            "manifest_path": str(done.manifest_path),
            "format": ExportFormat.CSV.value,
            "load_ready": True,
            "rows": manifest.rows,
            "rows_left_out": manifest.rows_left_out,
            "columns": len(manifest.headers),
            "file_sha256": manifest.file_sha256,
            "warnings": [w.value for w in manifest.warnings],
            "data_loader_note": DATA_LOADER_NOTE,
        },
        text=f"{checked}\nWrote {plural(manifest.rows, 'row')} to {done.path}{left}\n"
        f"{DATA_LOADER_NOTE}",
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
    load_ready: LoadReadyOpt = False,
    mapping_id: MappingOpt = None,
    mapping_version: MappingVersionOpt = None,
    env_ref: EnvOpt = None,
) -> None:
    """Export a table to a CSV or Parquet file, with a manifest beside it. With
    --load-ready, only the rows ready to load, as the CSV a load would send."""
    if load_ready:
        if mapping_id is None or env_ref is None:
            raise typer.BadParameter("--load-ready needs --mapping and --env.")
        if (fmt or format_for(file) or ExportFormat.CSV) is not ExportFormat.CSV:
            raise typer.BadParameter("A load-ready file is CSV.")
        scope = (workspace_ref, client_ref, unassigned)
        _load_ready(ctx, table, file, scope, mapping_id, mapping_version, env_ref, overwrite)
        return
    if mapping_id is not None or mapping_version is not None or env_ref is not None:
        raise typer.BadParameter("--mapping, --mapping-version and --env go with --load-ready.")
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
