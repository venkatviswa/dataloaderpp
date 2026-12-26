"""`dlpp privacy` (INT-145, CLI-03): scan, cover, mask and gate a table from the command line.

The same services as the Mask step: a scan finds sensitive fields, a coverage check holds
a masking policy against the table, masking makes a new masked table, and the privacy gate
checks it and keeps a report that a reviewer approves. `strict` turns strict privacy on or
off for a client or a workspace, and `key create` puts a client's masking key in the OS
keyring.

Nothing here reads or writes an org. Output names fields, categories, strategies and
counts, never a value: the redacted evidence stays in the stored scan (CLI-08).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp import bootstrap
from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.privacy import (
    COVERAGE_STEP,
    MAX_POLICY_BYTES,
    STARTERS,
    GateRun,
    MaskKeyService,
    StarterTargetExistsError,
    find_starter,
    parse_fixtures,
    parse_policy,
    starter_copy,
    starter_policy,
)
from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    check_connected_scope,
    find_client,
    find_environment,
    find_workspace,
    offline,
    read_limited,
    registry,
    workspaces,
)
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural, state_of
from dataloaderpp.core.masking import FixtureSet
from dataloaderpp.core.privacy import DetectionReport, ObjectSensitivity
from dataloaderpp.core.privacy_gate import GateReport, GateState
from dataloaderpp.core.privacy_policy import CoverageReport, MaskingPolicy, PolicyInvalidError
from dataloaderpp.core.schema import ObjectDescribe, SchemaNotCachedError
from dataloaderpp.core.workspace import Workspace

app = typer.Typer(
    help="Find sensitive fields, mask a table and check it with the privacy gate.",
    no_args_is_help=True,
)
key_app = typer.Typer(
    help="The client's masking key, kept in the OS keyring.", no_args_is_help=True
)
app.add_typer(key_app, name="key")
starter_app = typer.Typer(
    help="Starter policies to copy and review: off until you set strict mode.",
    no_args_is_help=True,
)
app.add_typer(starter_app, name="starter")

#: Fixture files are read like policy files: whole, and refused past the limit.
_MAX_FIXTURE_READ = 4 * 1024 * 1024

PolicyOpt = Annotated[
    Path,
    typer.Option("--policy", exists=True, dir_okay=False, help="The masking policy file (TOML)."),
]
ObjectOpt = Annotated[
    str, typer.Option("--object", help="The object the table is for, such as Contact.")
]
EnvOpt = Annotated[
    str | None,
    typer.Option(
        "--env",
        help="Environment ID, or CLIENT/FAMILY/ENVIRONMENT names, whose saved schema to use. "
        "Nothing is read from the org.",
    ),
]


class Switch(StrEnum):
    ON = "on"
    OFF = "off"


def _policy(path: Path) -> MaskingPolicy:
    data = read_limited(path, MAX_POLICY_BYTES)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise PolicyInvalidError("The policy file isn't UTF-8 text.") from None
    return parse_policy(text)


def _fixtures(paths: list[Path]) -> dict[str, FixtureSet]:
    found: dict[str, FixtureSet] = {}
    for path in paths:
        data = read_limited(path, _MAX_FIXTURE_READ)
        fixtures = parse_fixtures(data.decode("utf-8", errors="replace"))
        found[fixtures.set_id] = fixtures
    return found


def _environment_refs(ref: str) -> list[str]:
    return [part.strip() for part in ref.split("/")]


def _describe(
    ctx: typer.Context,
    services: bootstrap.OfflineServices,
    workspace: Workspace,
    env_ref: str,
    object_name: str,
) -> ObjectDescribe:
    leaf = find_environment(services.registry, _environment_refs(env_ref))
    check_connected_scope(services.registry, workspace, leaf)
    schema = bootstrap.cached_schema(state_of(ctx).environ, leaf.id)
    if schema is None:
        raise SchemaNotCachedError
    return schema.describe(object_name)


def _labels(
    ctx: typer.Context,
    services: bootstrap.OfflineServices,
    workspace: Workspace,
    env_ref: str,
    object_name: str,
) -> ObjectSensitivity:
    leaf = find_environment(services.registry, _environment_refs(env_ref))
    check_connected_scope(services.registry, workspace, leaf)
    labels = bootstrap.cached_sensitivity(state_of(ctx).environ, leaf.id)
    if labels is None:
        raise SchemaNotCachedError
    return labels.sensitivity(object_name)


# --- scan ------------------------------------------------------------------------------------


def _scan_result(table: str, scan_id: str, report: DetectionReport) -> dict[str, object]:
    fields: list[dict[str, object]] = []
    for field in report.flagged():
        best = field.best
        fields.append(
            {
                "field": field.field_id,
                "category": None if best is None else best.category.value,
                "detector": None if best is None else best.detector_id,
                "detector_version": None if best is None else best.detector_version,
                "confidence": None if best is None else best.confidence,
                "matched": None if best is None else best.match_count,
                "scanned": field.scanned_count,
                "org_level": None if field.org is None else field.org.level,
                "org_compliance": [] if field.org is None else list(field.org.compliance),
            }
        )
    return {
        "table_id": table,
        "scan_id": scan_id,
        "rows": report.rows,
        "columns": len(report.fields),
        "detectors_version": report.detectors_version,
        "flagged": fields,
        "limitation": report.limitation,
    }


def _scan_text(report: DetectionReport) -> str:
    flagged = report.flagged()
    lines = [
        f"Scanned {plural(report.rows, 'row')} in {plural(len(report.fields), 'field')}: "
        f"{len(flagged)} look sensitive."
    ]
    for field in flagged:
        best = field.best
        found = (
            "org label only"
            if best is None
            else (
                f"{best.category.value}, {best.match_count} of {field.scanned_count} values, "
                f"{best.level}"
            )
        )
        label = (
            ""
            if field.org is None or not field.org.marked
            else (f"; org says {field.org.level or ', '.join(field.org.compliance)}")
        )
        lines.append(f"  {field.field_id}: {found}{label}")
    lines.append("  Redacted evidence is kept in the stored scan, not printed.")
    return "\n".join(lines)


@app.command("scan")
def scan(
    ctx: typer.Context,
    table: Annotated[str, typer.Argument(help="The table's artifact ID.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    object_name: Annotated[
        str | None,
        typer.Option("--object", help="With --env: add the org's own sensitivity labels."),
    ] = None,
    env_ref: EnvOpt = None,
) -> None:
    """Scan every value of a table for sensitive fields and store the scan (INT-136)."""
    if (object_name is None) != (env_ref is None):
        raise typer.BadParameter("Give --object and --env together, or neither.")
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        labels = (
            None
            if object_name is None or env_ref is None
            else _labels(ctx, services, workspace, env_ref, object_name)
        )
        done = services.detection.scan(
            workspace.id, table, sensitivity=labels, active_client=client
        )
    emit_result(
        ctx, _scan_result(table, done.artifact.id, done.report), text=_scan_text(done.report)
    )


# --- coverage --------------------------------------------------------------------------------


def _coverage_result(table: str, report: CoverageReport, stored: str | None) -> dict[str, object]:
    return {
        "table_id": table,
        "coverage_id": stored,
        "policy_id": report.policy_id,
        "policy_version": report.policy_version,
        "mode": report.mode.value,
        "object": report.object_name,
        "passed": report.passed,
        "fields": [f.model_dump(mode="json") for f in report.fields],
        "findings": [f.model_dump(mode="json") for f in report.findings],
    }


def _coverage_text(report: CoverageReport, stored: str | None) -> str:
    blocking = [f for f in report.findings if f.severity.value == "blocking"]
    head = (
        f"{plural(len(report.fields), 'field')} checked against {report.policy_id} "
        f"v{report.policy_version} ({report.mode.value}): "
        + ("covered." if report.passed else f"{plural(len(blocking), 'blocking finding')}.")
    )
    lines = [head]
    for field in report.fields:
        strategy = "no strategy" if field.strategy is None else field.strategy.value
        lines.append(f"  {field.field}: {strategy} ({field.source.value})")
    lines += [f"  {f.severity.value}: {f.message}" for f in report.findings]
    if stored is not None:
        lines.append(f"  Coverage report {stored}. Give it to `dlpp privacy mask --coverage`.")
    return "\n".join(lines)


def _newest_coverage(
    services: bootstrap.OfflineServices, workspace_id: str, table: str, client: str | None
) -> str | None:
    found = [
        a
        for a in services.workspaces.list_artifacts(workspace_id, active_client=client)
        if a.step_version == COVERAGE_STEP and a.parent_id == table
    ]
    return max(found, key=lambda a: (a.created_at, a.id)).id if found else None


@app.command("coverage")
def coverage(
    ctx: typer.Context,
    table: Annotated[str, typer.Argument(help="The table's artifact ID.")],
    policy_path: PolicyOpt,
    object_name: ObjectOpt,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    scan_id: Annotated[
        str | None, typer.Option("--scan", help="A scan of this table, to check kept fields.")
    ] = None,
    env_ref: EnvOpt = None,
) -> None:
    """Check that the policy gives every outgoing field a strategy (INT-138).

    Exit 0 when covered, 1 when a finding blocks masking.
    """
    policy = _policy(policy_path)
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        describe = (
            None if env_ref is None else _describe(ctx, services, workspace, env_ref, object_name)
        )
        report = services.coverage.check(
            workspace.id,
            table,
            policy,
            object_name,
            scan_artifact_id=scan_id,
            describe=describe,
            active_client=client,
        )
        stored = _newest_coverage(services, workspace.id, table, client)
    result = _coverage_result(table, report, stored)
    text = _coverage_text(report, stored)
    if not report.passed:
        emit_findings(ctx, result, text=text, message="The policy doesn't cover the table yet.")
        raise typer.Exit(ExitCode.FINDINGS)
    emit_result(ctx, result, text=text)


# --- mask ------------------------------------------------------------------------------------


@app.command("mask")
def mask(
    ctx: typer.Context,
    table: Annotated[str, typer.Argument(help="The table's artifact ID.")],
    policy_path: PolicyOpt,
    object_name: ObjectOpt,
    coverage_id: Annotated[
        str, typer.Option("--coverage", help="A passing coverage report of this policy.")
    ],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    fixtures: Annotated[
        list[Path] | None,
        typer.Option(
            "--fixtures", exists=True, dir_okay=False, help="An approved fixture set (TOML)."
        ),
    ] = None,
    env_ref: EnvOpt = None,
) -> None:
    """Mask the table with the policy and the client's key into a new table (INT-140)."""
    policy = _policy(policy_path)
    sets = _fixtures(fixtures or [])
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        describe = (
            None if env_ref is None else _describe(ctx, services, workspace, env_ref, object_name)
        )
        run = services.masking.run(
            workspace.id,
            table,
            policy,
            object_name,
            coverage_artifact_id=coverage_id,
            fixtures=sets,
            describe=describe,
            active_client=client,
        )
    summary = run.summary
    masked = [f for f in summary.fields if f.strategy.value != "keep"]
    kept = len(summary.fields) - len(masked)
    lines = [
        f"Masked {plural(summary.rows, 'row')} into table {run.table.id}: "
        f"{plural(len(masked), 'field')} masked, {kept} kept, {len(summary.dropped)} dropped.",
        *(
            f"  {f.field}: {f.strategy.value}"
            + (f", {f.unreadable} unreadable left empty" if f.unreadable else "")
            + (f", {f.fixtures_used} fixtures used" if f.fixtures_used is not None else "")
            for f in masked
        ),
    ]
    if summary.dropped:
        lines.append(f"  Dropped: {', '.join(summary.dropped)}")
    lines.append("  Not checked yet. Run `dlpp privacy gate` on the masked table.")
    emit_result(
        ctx,
        {
            "table_id": table,
            "masked_table_id": run.table.id,
            "rows": summary.rows,
            "policy_id": summary.policy_id,
            "policy_version": summary.policy_version,
            "mode": summary.mode.value,
            "fields": [f.model_dump(mode="json") for f in summary.fields],
            "dropped": list(summary.dropped),
            "gate_state": GateState.MASKED_UNVERIFIED.value,
        },
        text="\n".join(lines),
    )


# --- gate ------------------------------------------------------------------------------------


def _gate_result(run: GateRun) -> dict[str, object]:
    report = run.report
    return _report_result(report) | {"gate_report_id": run.artifact.id}


def _report_result(report: GateReport) -> dict[str, object]:
    return {
        "masked_table_id": report.masked_artifact_id,
        "state": report.state.value,
        "rows": report.rows,
        "policy_id": report.policy_id,
        "policy_version": report.policy_version,
        "object": report.object_name,
        "checks": [c.value for c in report.checks],
        "findings": [f.model_dump(mode="json") for f in report.findings],
        "categories": report.categories,
        "limitations": list(report.limitations),
    }


def _gate_text(run: GateRun) -> str:
    report = run.report
    review = report.to_review()
    head = {
        GateState.VERIFIED: "Verified",
        GateState.BLOCKED: f"Blocked by {plural(len(report.blocking()), 'finding')}",
    }.get(report.state, report.state.value)
    lines = [
        f"{head}: {report.masked_artifact_id}, {plural(report.rows, 'row')}, "
        f"{plural(len(report.checks), 'check')} run. Gate report {run.artifact.id}."
    ]
    lines += [f"  {f.severity.value}: {f.message}" for f in report.findings]
    if report.state is GateState.VERIFIED:
        lines.append(
            "  Approve it with `dlpp privacy approve`"
            + (f" and --reviewed ({plural(len(review), 'finding')} to review)." if review else ".")
        )
    return "\n".join(lines)


@app.command("gate")
def gate(
    ctx: typer.Context,
    masked: Annotated[str, typer.Argument(help="The masked table's artifact ID.")],
    policy_path: PolicyOpt,
    object_name: ObjectOpt,
    coverage_id: Annotated[
        str, typer.Option("--coverage", help="The coverage report the masking used.")
    ],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    fixtures: Annotated[
        list[Path] | None,
        typer.Option(
            "--fixtures", exists=True, dir_okay=False, help="The fixture sets the masking used."
        ),
    ] = None,
) -> None:
    """Check a masked table row by row and keep the gate report (INT-142).

    Exit 0 when verified, 11 when a finding blocks it.
    """
    policy = _policy(policy_path)
    sets = _fixtures(fixtures or [])
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        run = services.gate.verify(
            workspace.id,
            masked,
            policy,
            object_name,
            coverage_artifact_id=coverage_id,
            fixtures=sets,
            active_client=client,
        )
    result = _gate_result(run)
    text = _gate_text(run)
    if run.report.state is GateState.BLOCKED:
        emit_findings(
            ctx,
            result,
            text=text,
            message="The privacy gate blocked the masked table.",
            exit_code=ExitCode.PRIVACY_GATE_BLOCKED,
        )
        raise typer.Exit(ExitCode.PRIVACY_GATE_BLOCKED)
    emit_result(ctx, result, text=text)


@app.command("approve")
def approve(
    ctx: typer.Context,
    gate_report: Annotated[str, typer.Argument(help="The gate report's artifact ID.")],
    policy_path: PolicyOpt,
    reviewer: Annotated[str, typer.Option("--reviewer", help="Who approves it.")],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    reviewed: Annotated[
        bool,
        typer.Option("--reviewed", help="You looked at the findings the gate marked for review."),
    ] = False,
) -> None:
    """Approve a verified masked table. Any later change to it or the policy voids this."""
    if not reviewer.strip():
        raise typer.BadParameter("Give the reviewer's name.")
    policy = _policy(policy_path)
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        approval = services.gate.approve(
            workspace.id,
            gate_report,
            policy,
            reviewer=reviewer.strip(),
            reviewed=reviewed,
            active_client=client,
        )
    emit_result(
        ctx,
        {
            "gate_report_id": approval.gate_artifact_id,
            "masked_table_id": approval.masked_artifact_id,
            "masked_sha256": approval.masked_sha256,
            "reviewed": approval.reviewed,
            "approved_at": approval.approved_at.isoformat(),
            "state": GateState.MASKED_APPROVED.value,
        },
        text=(
            f"Approved {approval.masked_artifact_id}. It is frozen at checksum "
            f"{approval.masked_sha256[:12]}; any change to it or the policy voids the approval."
        ),
    )


@app.command("status")
def status(
    ctx: typer.Context,
    masked: Annotated[str, typer.Argument(help="The masked table's artifact ID.")],
    policy_path: PolicyOpt,
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Where a masked table stands now: not checked, verified, blocked, approved or voided."""
    policy = _policy(policy_path)
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        found = services.gate.status(workspace.id, masked, policy, active_client=client)
    emit_result(
        ctx,
        {"masked_table_id": masked, "state": found.state.value},
        text=f"{masked}: {found.state.value.replace('_', ' ')}.",
    )


# --- strict ----------------------------------------------------------------------------------


@app.command("strict")
def strict(
    ctx: typer.Context,
    switch: Annotated[Switch, typer.Argument(help="on or off.")],
    client_ref: Annotated[
        str, typer.Option("--client", help="Client ID, or the exact name of an active client.")
    ],
    workspace_ref: Annotated[
        str | None,
        typer.Option("--workspace", help="Set it for this workspace only, not the whole client."),
    ] = None,
) -> None:
    """Turn strict privacy on or off for a client, or for one of its workspaces (INT-143).

    While it is on, loads go only to a verified sandbox or scratch org, and only approved
    masked tables, or Validate's clean rows or retry tables cut from them, can be loaded.
    """
    on = switch is Switch.ON
    if workspace_ref is None:
        with registry(ctx) as service:
            client = find_client(service, client_ref)
            changed = service.set_client_strict_privacy(client.id, on=on)
        emit_result(
            ctx,
            {"client_id": changed.id, "strict_privacy": changed.strict_privacy},
            text=f"Strict privacy is {switch.value} for client {changed.display_name}.",
        )
        return
    with workspaces(ctx) as (service, workspace_service):
        client = find_client(service, client_ref)
        found = find_workspace(workspace_service, workspace_ref, client.id)
        changed_ws = workspace_service.set_strict_privacy(found.id, on=on, active_client=client.id)
    tail = (
        " The client's own setting is on, so the workspace stays strict."
        if not on and client.strict_privacy
        else ""
    )
    emit_result(
        ctx,
        {
            "workspace_id": changed_ws.id,
            "strict_privacy": changed_ws.strict_privacy,
            "client_strict_privacy": client.strict_privacy,
        },
        text=f"Strict privacy is {switch.value} for workspace {changed_ws.display_name}.{tail}",
    )


# --- key -------------------------------------------------------------------------------------


@key_app.command("create")
def key_create(
    ctx: typer.Context,
    policy_path: PolicyOpt,
    client_ref: Annotated[
        str, typer.Option("--client", help="Client ID, or the exact name of an active client.")
    ],
) -> None:
    """Make the client's masking key for the policy's namespace, in the OS keyring (INT-139).

    The key is never printed. An existing key is never replaced.
    """
    policy = _policy(policy_path)
    with offline_keys(ctx) as (service, keys):
        client = find_client(service, client_ref)
        keys.create(client.id, policy)
    emit_result(
        ctx,
        {"client_id": client.id, "identity_namespace": policy.identity_namespace},
        text=(
            f"Made a masking key for {client.display_name}, namespace "
            f"{policy.identity_namespace}. It stays in this computer's keyring."
        ),
    )


@starter_app.command("list")
def starter_list(ctx: typer.Context) -> None:
    """The starter policies that ship with the app (INT-146)."""
    rows: list[dict[str, object]] = []
    lines = [f"{len(STARTERS)} starter policies, each a draft until you review it:"]
    for found in STARTERS:
        policy = starter_policy(found.name)
        fields = sum(len(o.fields) for o in policy.objects.values())
        rows.append(
            {
                "name": found.name,
                "title": found.title,
                "covers": found.covers,
                "objects": sorted(policy.objects),
                "fields": fields,
            }
        )
        lines.append(f"  {found.name}: {found.title}, {found.covers} ({plural(fields, 'rule')})")
    lines.append("Copy one with `dlpp privacy starter copy NAME FILE`, then review every rule.")
    emit_result(ctx, {"starters": rows}, text="\n".join(lines))


@starter_app.command("copy")
def starter_copy_command(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="The starter, from `dlpp privacy starter list`.")],
    out: Annotated[
        Path, typer.Argument(dir_okay=False, help="The new rules file. It must not exist.")
    ],
    policy_id: Annotated[
        str | None, typer.Option("--policy-id", help="The copy's policy ID.")
    ] = None,
    namespace: Annotated[
        str | None,
        typer.Option("--namespace", help="The copy's masking namespace, e.g. client-q1-v1."),
    ] = None,
    key_ref: Annotated[
        str | None, typer.Option("--key-ref", help="The copy's key reference, e.g. store/name.")
    ] = None,
) -> None:
    """Copy a starter policy to a file you can edit. The copy stays a draft (§8.7)."""
    text, policy = starter_copy(
        name, policy_id=policy_id, identity_namespace=namespace, key_ref=key_ref
    )
    _write_new(text, out)
    emit_result(
        ctx,
        {
            "starter": find_starter(name).name,
            "path": str(out),
            "policy_id": policy.policy_id,
            "identity_namespace": policy.identity_namespace,
            "mode": policy.mode.value,
        },
        text=(
            f"Copied the {find_starter(name).title} starter to {out}. It is a draft: review "
            'every rule, add your own fields, then set mode = "strict_sandbox" before a '
            "masked table can be approved with it."
        ),
    )


def _write_new(text: str, out: Path) -> None:
    """Write ``text`` to ``out`` without ever replacing a file that is there."""
    if out.exists():
        raise StarterTargetExistsError
    partial = out.with_name(f".{out.name}.partial")
    partial.write_text(text, encoding="utf-8")
    try:
        os.link(partial, out)
    except FileExistsError:
        raise StarterTargetExistsError from None
    finally:
        partial.unlink(missing_ok=True)


@contextmanager
def offline_keys(ctx: typer.Context) -> Iterator[tuple[RegistryService, MaskKeyService]]:
    """The registry and the masking key service over the data folder ``main`` was given."""
    with bootstrap.mask_key_services(state_of(ctx).environ) as services:
        yield services
