"""`dlpp fake` (INT-135): made-up rows for one object, stored as a workspace table.

The object's fields come from the schema saved on this computer for the environment:
no sign-in and no request. The rows are stored through the import path, so Map,
Validate, plan, approve and load treat them like an imported file; this command loads
nothing. Without ``--seed`` a seed is drawn and printed, so the same rows can be made
again.

Output names fields and reasons, never a value.
"""

from __future__ import annotations

import secrets
from collections import Counter
from typing import Annotated

import typer

from dataloaderpp import bootstrap
from dataloaderpp.application.fake_data import FakeData
from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    check_connected_scope,
    find_environment,
    offline,
)
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural, state_of
from dataloaderpp.core.fake_data import (
    DEFAULT_LOCALE,
    LOCALES,
    MAX_ROWS,
    MAX_SEED,
    SKIP_TEXT,
    FakeRequest,
)
from dataloaderpp.core.schema import SchemaNotCachedError


def _result(environment_id: str, data: FakeData) -> dict[str, object]:
    plan = data.plan
    return {
        "environment_id": environment_id,
        "object": plan.object_name,
        "table_artifact_id": data.imported.table.id,
        "dataset_id": data.imported.dataset_id,
        "rows": data.imported.rows,
        "seed": data.request.seed,
        "locale": data.request.locale,
        "required_only": data.request.required_only,
        "filled": [{"field": c.name, "kind": c.kind.value} for c in plan.columns],
        "skipped": [
            {"field": s.field, "reason": s.reason.value, "required": s.required}
            for s in plan.skipped
        ],
        "required_missing": [s.field for s in plan.required_missing],
        "faker_version": data.faker_version,
        "step_version": data.step_version,
    }


def _text(data: FakeData) -> str:
    plan = data.plan
    lines = [
        f"Made {plural(data.imported.rows, 'row')} for {plan.object_name} in table "
        f"{data.imported.table.id} (seed {data.request.seed}, {data.request.locale}).",
        f"  {plural(len(plan.columns), 'field')} filled, {len(plan.skipped)} left out.",
    ]
    counts = Counter(SKIP_TEXT[item.reason] for item in plan.skipped)
    lines += [f"    {count} left out: {reason}" for reason, count in counts.most_common()]
    missing = [item.field for item in plan.required_missing]
    if missing:
        lines.append(
            f"  {plural(len(missing), 'required field')} get no value, so a load of these rows "
            f"would fail: {', '.join(missing)}"
        )
    lines.append("  Nothing was loaded. Map, validate and plan the table to load it.")
    return "\n".join(lines)


def fake(
    ctx: typer.Context,
    object_name: Annotated[str, typer.Argument(metavar="OBJECT", help="The object's API name.")],
    environment: Annotated[
        list[str],
        typer.Argument(help="Environment ID, or the client, org family and environment names."),
    ],
    workspace: WorkspaceOpt,
    rows: Annotated[
        int, typer.Option("--rows", min=1, max=MAX_ROWS, help=f"How many rows, 1 to {MAX_ROWS:,}.")
    ],
    seed: Annotated[
        int | None,
        typer.Option(
            "--seed",
            min=0,
            max=MAX_SEED,
            help="The same seed makes the same rows again. Drawn and printed when left out.",
        ),
    ] = None,
    locale: Annotated[
        str,
        typer.Option("--locale", help=f"Names and addresses from: {', '.join(LOCALES)}."),
    ] = DEFAULT_LOCALE,
    required_only: Annotated[
        bool, typer.Option("--required-only", help="Fill only the fields that need a value.")
    ] = False,
    client: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Make up rows for one object from its saved fields and store them as a table (INT-135).

    Reads the schema saved on this computer; nothing is sent to Salesforce and nothing is
    loaded. Exit 0, or 1 when a required field gets no value.
    """
    request = FakeRequest(
        rows=rows,
        seed=secrets.randbelow(MAX_SEED + 1) if seed is None else seed,
        locale=locale,
        required_only=required_only,
    )
    with offline(ctx, workspace, client, unassigned) as (services, found, client_id):
        leaf = find_environment(services.registry, environment)
        check_connected_scope(services.registry, found, leaf)
        schema = bootstrap.cached_schema(state_of(ctx).environ, leaf.id)
        if schema is None:
            raise SchemaNotCachedError
        describe = schema.describe(object_name)
        data = services.fake_data.make(found.id, describe, request, active_client=client_id)
    result = _result(leaf.id, data)
    text = _text(data)
    if data.plan.required_missing:
        emit_findings(
            ctx,
            result,
            text=text,
            message="The table is stored, but some required fields get no value.",
        )
        raise typer.Exit(ExitCode.FINDINGS)
    emit_result(ctx, result, text=text)
