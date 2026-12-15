"""`dlpp schema pull` (INT-032, CLI-04, CON-06): bring the cached metadata of an
environment up to date.

The org and user are checked against the environment's binding before anything is read
(CON-04). Without ``--object`` the object list is fetched; with it, each object's cached
describe is revalidated with one "changed since?" request, or fetched in full when it is
not cached or ``--refresh`` is given. Output carries counts, outcomes and ages; object and
field names come from the org's own metadata.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

import typer

from dataloaderpp.application.schema import PulledObject, PullOutcome
from dataloaderpp.cli.commands._shared import connected, find_environment, registry
from dataloaderpp.cli.output import emit_result, plural

app = typer.Typer(help="Org metadata in the local cache.", no_args_is_help=True)


def _seconds(age: timedelta | None) -> int | None:
    return None if age is None else int(age.total_seconds())


def _ago(seconds: int | None) -> str:
    if seconds is None:
        return "age unknown"
    if seconds < 60:
        return "checked now"
    if seconds < 3600:
        return f"checked {seconds // 60} min ago"
    if seconds < 86400:
        return f"checked {seconds // 3600} h ago"
    return f"checked {plural(seconds // 86400, 'day')} ago"


_DONE = {
    PullOutcome.FETCHED: "fetched now",
    PullOutcome.UNCHANGED: "unchanged",
}


def _line(pulled: PulledObject, age: int | None) -> str:
    done = _DONE.get(pulled.outcome, "from the cache")
    when = "" if pulled.outcome is PullOutcome.FETCHED else f", {_ago(age)}"
    return f"  {pulled.name}: {plural(pulled.fields, 'field')}, {done}{when}"


@app.command("pull")
def pull(
    ctx: typer.Context,
    environment: Annotated[
        list[str],
        typer.Argument(help="Environment ID, or the client, org family and environment names."),
    ],
    objects: Annotated[
        list[str] | None,
        typer.Option("--object", help="An object API name; repeat for more."),
    ] = None,
    refresh: Annotated[
        bool, typer.Option("--refresh", help="Fetch in full even when the cache is current.")
    ] = False,
) -> None:
    """Fetch the object list, or bring named objects' describes up to date."""
    with registry(ctx) as service:
        leaf = find_environment(service, environment)
    with connected(ctx, leaf) as reads:
        org_id = reads.identity.org_id
        result: dict[str, object] = {
            "environment_id": leaf.id,
            "org_id": org_id,
            "api_version": reads.binding.api_version,
        }
        if not objects:
            listed = reads.schema.objects(refresh=True)
            result["object_list"] = {
                "count": len(listed.objects),
                "outcome": PullOutcome.FETCHED.value,
                "age_seconds": 0,
            }
            text = f"Org {org_id}: {plural(len(listed.objects), 'object')}, fetched now."
            emit_result(ctx, result, text=text)
            return
        pulled = reads.schema.pull(objects, refresh=refresh)
        ages = [_seconds(reads.schema.age(item.name)) for item in pulled]
    result["objects"] = [
        {
            "name": item.name,
            "fields": item.fields,
            "outcome": item.outcome.value,
            "age_seconds": age,
        }
        for item, age in zip(pulled, ages, strict=True)
    ]
    lines = [f"Org {org_id}, API {reads.binding.api_version}:"]
    lines += [_line(item, age) for item, age in zip(pulled, ages, strict=True)]
    emit_result(ctx, result, text="\n".join(lines))
