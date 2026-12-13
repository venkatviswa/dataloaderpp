"""`dlpp diff` (INT-050, CLI-02): compare two tables of a workspace.

Counts and column names only: rows matched, added and removed, columns added, removed and
retyped, and how many cells changed in each column (CLI-08).
"""

from __future__ import annotations

from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, offline
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.diffs import TableDiff


def _text(diff: TableDiff) -> str:
    if diff.identical:
        return f"The tables are identical: {plural(diff.rows_a, 'row')}."
    lines = [
        f"{plural(diff.rows_a, 'row')} and {plural(diff.rows_b, 'row')}: {diff.rows_matched} matched, "
        f"{diff.rows_added} added, {diff.rows_removed} removed"
    ]
    for label, names in (
        ("Columns added", diff.columns_added),
        ("Columns removed", diff.columns_removed),
        ("Columns retyped", diff.columns_retyped),
    ):
        if names:
            lines.append(f"{label}: {', '.join(names)}")
    lines += [f"  {c.column}: {plural(c.cells, 'cell')} changed" for c in diff.cells_changed]
    return "\n".join(lines)


def diff(
    ctx: typer.Context,
    first: Annotated[str, typer.Argument(help="The first table's artifact ID.")],
    second: Annotated[str, typer.Argument(help="The second table's artifact ID.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Compare two tables row by row. Shows counts, never values."""
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        found = services.diffs.compare(workspace.id, first, second, active_client=client)
    emit_result(
        ctx,
        {"first_id": first, "second_id": second}
        | found.model_dump(mode="json")
        | {"cells_changed_total": found.cells_changed_total, "identical": found.identical},
        text=_text(found),
    )
