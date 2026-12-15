"""`dlpp budget estimate` (INT-032, CLI-04, ADV-04): what a load of N records would cost
the org, read against its live limits.

The org and user are checked first (CON-04); the only request is ``/limits``. The
settings are the defaults a new plan gets. A load that would leave an allocation below
the block line refuses with exit 13 (ADR-0020); a warning still exits 0.
"""

from __future__ import annotations

from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import connected, find_environment, registry
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.load_settings import Adapter, LoadSettings

app = typer.Typer(help="API budget checks against the org's limits.", no_args_is_help=True)


@app.command("estimate")
def estimate(
    ctx: typer.Context,
    environment: Annotated[
        list[str],
        typer.Argument(help="Environment ID, or the client, org family and environment names."),
    ],
    object_name: Annotated[str, typer.Option("--object", help="The object API name to load.")],
    records: Annotated[int, typer.Option("--records", min=0, help="How many records.")],
    adapter: Annotated[
        Adapter | None,
        typer.Option("--adapter", help="Use this API instead of the recommended one."),
    ] = None,
) -> None:
    """Estimate a load's API cost and check it against the org's remaining limits."""
    with registry(ctx) as service:
        leaf = find_environment(service, environment)
    with connected(ctx, leaf) as reads:
        assessment = reads.routing.assess(records, object_name, LoadSettings(), preferred=adapter)
        reads.routing.require_within_budget(assessment)
    route, cost, budget = assessment.route, assessment.estimate, assessment.budget
    result = {
        "environment_id": leaf.id,
        "object": object_name,
        "records": records,
        "adapter": route.adapter.value,
        "chosen_by": route.chosen_by.value,
        "reason": route.reason,
        "api_requests": cost.api_requests,
        "budget": {
            "state": budget.state.value,
            "lines": [line.model_dump(mode="json") for line in budget.lines],
        },
    }
    lines = [
        f"{plural(records, 'record')} of {object_name} by {route.adapter.value}: "
        f"{plural(cost.api_requests, 'API request')}. Budget: {budget.state.value}.",
        *(f"  {line}" for line in budget.summary_lines()),
    ]
    emit_result(ctx, result, text="\n".join(lines))
