"""`dlpp recipe run` (INT-050, CLI-02, PREP-06): run a recipe file on a table.

The file is read up to 1 MiB plus a byte and parsed as INT-016 does. The output gives
IDs, the recipe's hash and each step's counts, never a step's parameters (CLI-08).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    offline,
    read_limited,
)
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES, parse_recipe, recipe_sha256
from dataloaderpp.engines.recipes import StepOutcome

app = typer.Typer(help="Run recipe files.", no_args_is_help=True)


def _step(outcome: StepOutcome) -> dict[str, object]:
    return {"step_id": outcome.step_id} | outcome.result.model_dump(mode="json")


def _step_line(outcome: StepOutcome) -> str:
    r = outcome.result
    return (
        f"  {outcome.step_id}: {plural(r.rows_in, 'row')} in, {r.rows_out} out, "
        f"{plural(r.cells_changed, 'cell')} changed, {r.rows_quarantined} set aside, "
        f"{r.rows_skipped} skipped"
    )


@app.command("run")
def run(
    ctx: typer.Context,
    recipe_file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="The recipe file."),
    ],
    table: Annotated[str, typer.Argument(help="The table's artifact ID.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Run on the first 1,000 rows and store nothing."),
    ] = False,
    allow_skip: Annotated[
        bool,
        typer.Option("--allow-skip", help="Allow steps that skip rows that fail."),
    ] = False,
) -> None:
    """Run a recipe file on a table, as a new table."""
    recipe = parse_recipe(read_limited(recipe_file, MAX_RECIPE_BYTES))
    head = {"recipe_id": recipe.recipe_id, "recipe_sha256": recipe_sha256(recipe)}
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        if dry_run:
            sample = services.recipes.dry_run(
                workspace.id, table, recipe, active_client=client, authorize_skip=allow_skip
            )
        else:
            done = services.recipes.run(
                workspace.id, table, recipe, active_client=client, authorize_skip=allow_skip
            )
    if dry_run:
        text = [
            f"Dry run of {recipe.recipe_id} on {plural(sample.sample_rows, 'row')}: "
            f"{plural(sample.rows_out, 'row')} out. Nothing was stored."
        ]
        emit_result(
            ctx,
            {"dry_run": True}
            | head
            | {
                "sample_limit": sample.sample_limit,
                "sample_rows": sample.sample_rows,
                "rows_out": sample.rows_out,
                "steps": [_step(s) for s in sample.steps],
            },
            text="\n".join(text + [_step_line(s) for s in sample.steps]),
        )
        return
    quarantines = [
        {"step_id": step_id, "artifact_id": artifact.id, "rows": artifact.row_count}
        for step_id, artifact in done.quarantines
    ]
    text = [
        f"Ran {recipe.recipe_id}: {plural(done.rows_in, 'row')} in, {done.rows_out} out. "
        f"New table {done.table.id}",
        *(_step_line(s) for s in done.steps),
        *(
            f"Set aside by {q['step_id']}: {plural(int(str(q['rows'])), 'row')} in {q['artifact_id']}"
            for q in quarantines
        ),
    ]
    emit_result(
        ctx,
        {"dry_run": False}
        | head
        | {
            "table_id": done.table.id,
            "table_sha256": done.table.sha256,
            "rows_in": done.rows_in,
            "rows_out": done.rows_out,
            "quarantines": quarantines,
            "steps": [_step(s) for s in done.steps],
        },
        text="\n".join(text),
    )
