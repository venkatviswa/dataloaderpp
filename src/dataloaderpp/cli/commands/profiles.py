"""`dlpp profile` (INT-050, CLI-02): profile a table.

Only counts, types and lengths are printed. Top values, numeric summaries and date ranges
are record values, which CLI-08 keeps off the terminal; the stored profile keeps what the
service computed.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, offline
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.profiling import ColumnProfile, ProfileOptions


class Depth(StrEnum):
    AUTO = "auto"
    FULL = "full"
    LIGHT = "light"


_SHOWN = (
    "name",
    "position",
    "inferred_type",
    "type_share",
    "nulls",
    "blanks",
    "distinct",
    "duplicates",
    "min_length",
    "max_length",
    "mean_length",
    "flags",
)


def _column(column: ColumnProfile) -> dict[str, object]:
    return column.model_dump(mode="json", include=set(_SHOWN))


def _line(column: ColumnProfile) -> str:
    return (
        f"{column.name}  {column.inferred_type.value} ({column.type_share:.0%})  "
        f"nulls {column.nulls}  blanks {column.blanks}  distinct {column.distinct}"
    )


def profile_table(
    ctx: typer.Context,
    table: Annotated[str, typer.Argument(help="The table's artifact ID.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    sample_rows: Annotated[
        int | None,
        typer.Option("--sample-rows", min=1000, help="Profile a repeatable sample this big."),
    ] = None,
    depth: Annotated[
        Depth,
        typer.Option(
            "--depth",
            help="full adds numeric summaries and date ranges; light skips them; auto is "
            "light above 100 columns.",
        ),
    ] = Depth.AUTO,
) -> None:
    """Profile a table and store the profile."""
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        done = services.profiles.profile(
            workspace.id,
            table,
            ProfileOptions(sample_rows=sample_rows, depth=depth.value),
            active_client=client,
        )
    profile = done.profile
    head = (
        f"{plural(profile.rows, 'row')}, {plural(profile.duplicate_rows, 'duplicate row')} "
        f"({profile.method.kind}, {profile.depth})"
    )
    emit_result(
        ctx,
        {
            "table_id": table,
            "profile_id": done.artifact.id,
            "rows": profile.rows,
            "duplicate_rows": profile.duplicate_rows,
            "method": profile.method.model_dump(mode="json"),
            "depth": profile.depth,
            "columns": [_column(c) for c in profile.columns],
        },
        text="\n".join([head, *(_line(c) for c in profile.columns)]),
    )
