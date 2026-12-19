"""`dlpp mapping import` (INT-029, VAL-09, VAL-10, CLI-15): turn a Data Loader `.sdl`
file or an Excel mapping sheet into a mapping file. `dlpp mapping export` (INT-117) does
the reverse for a version saved on the Map page: a mapping file or an `.sdl` file.

The mapping goes only to the file named by ``--out``, which must not exist yet: constants
can be record values, so stdout gets the counts and each problem's code and line number,
never a value (CLI-08). Any problem exits 1; a file with nothing to import writes nothing.
Relationship targets need a describe, which arrives with INT-032's connected commands;
until then they are reported, not guessed.
"""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import (
    ClientOpt,
    UnassignedOpt,
    WorkspaceOpt,
    connected,
    data_columns,
    find_environment,
    offline,
    read_limited,
    table_file,
)
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.mapping import (
    MAX_MAPPING_BYTES,
    Mapping,
    Operation,
    Readiness,
    mapping_file_text,
    parse_mapping,
)
from dataloaderpp.core.mapping_import import (
    MAX_HEADER_MAP_BYTES,
    Direction,
    ImportOptions,
    MappingImport,
    MappingOutExistsError,
    default_mapping_id,
    parse_header_map,
)
from dataloaderpp.core.plans import PlanNotATableError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.mapping import check_mapping
from dataloaderpp.engines.mapping_sheet import read_mapping_sheet
from dataloaderpp.engines.parent_keys import reference_header
from dataloaderpp.engines.sdl_export import ExportFormat, left_out_words
from dataloaderpp.engines.sdl_import import parse_sdl

app = typer.Typer(help="Work with mapping files.", no_args_is_help=True)


class SourceFormat(StrEnum):
    SDL = "sdl"
    XLSX = "xlsx"


_SUFFIXES = {".sdl": SourceFormat.SDL, ".xlsx": SourceFormat.XLSX}


def _write(mapping: Mapping, out: Path) -> None:
    """Write the mapping to ``out`` without ever replacing a file that is there."""
    if out.exists():
        raise MappingOutExistsError
    partial = out.with_name(f".{out.name}.partial")
    partial.write_text(mapping_file_text(mapping), encoding="utf-8")
    try:
        os.link(partial, out)
    except FileExistsError:
        raise MappingOutExistsError from None
    finally:
        partial.unlink(missing_ok=True)


def _result(done: MappingImport, out: Path, options: ImportOptions) -> dict[str, object]:
    return {
        "out": str(out),
        "written": done.mapping is not None,
        "mapping_id": options.mapping_id,
        "fields": 0 if done.mapping is None else len(done.mapping.fields),
        "skipped_rows": done.skipped_rows,
        "problems": [{"line": p.line, "code": p.code} for p in done.problems],
    }


def _text(done: MappingImport, out: Path) -> str:
    if done.mapping is None:
        head = "Nothing to import; no file was written."
    else:
        head = f"Imported {plural(len(done.mapping.fields), 'field')} to {out}."
    lines = [head]
    if done.skipped_rows:
        lines.append(f"Skipped {plural(done.skipped_rows, 'row')} for other objects.")
    if done.problems:
        lines.append(f"Left out {plural(len(done.problems), 'line')} with problems:")
        lines += [f"  line {p.line}: {p.code}" for p in done.problems]
    return "\n".join(lines)


def _parents(mapping: Mapping, describe: ObjectDescribe) -> list[dict[str, str]]:
    """How each lookup in the mapping finds its parent (INT-116): Record ID, or a key on
    the parent object, with the header a Bulk file sends it under."""
    by_name = {item.name.lower(): item for item in describe.fields}
    found: list[dict[str, str]] = []
    for entry in mapping.fields:
        info = by_name.get(entry.target.lower())
        if info is None or info.type != "reference":
            continue
        if entry.lookup is None:
            found.append({"field": info.name, "match_by": "Id", "header": info.name})
            continue
        found.append(
            {
                "field": info.name,
                "parent": entry.lookup.object,
                "match_by": entry.lookup.field,
                "header": reference_header(info, entry.lookup),
            }
        )
    return found


def _parent_line(parent: dict[str, str]) -> str:
    if parent["match_by"] == "Id":
        return f"  {parent['field']}: matches its parent by record ID"
    return (
        f"  {parent['field']}: matches {parent['parent']} by {parent['match_by']} "
        f"(Bulk header {parent['header']})"
    )


@app.command("import")
def import_mapping(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(
            exists=True, dir_okay=False, readable=True, help="An .sdl file or .xlsx workbook."
        ),
    ],
    object_name: Annotated[str, typer.Option("--object", help="The target object's API name.")],
    operation: Annotated[Operation, typer.Option("--operation", help="The load operation.")],
    out: Annotated[
        Path, typer.Option("--out", dir_okay=False, help="The mapping file to write (new).")
    ],
    fmt: Annotated[
        SourceFormat | None,
        typer.Option("--format", help="sdl or xlsx. Default: from the file name."),
    ] = None,
    direction: Annotated[
        Direction,
        typer.Option("--direction", help="An .sdl file's kind: import or export."),
    ] = Direction.IMPORT,
    sheet: Annotated[
        str | None, typer.Option("--sheet", help="The sheet to read. Default: the first visible.")
    ] = None,
    headers: Annotated[
        Path | None,
        typer.Option(
            "--headers",
            exists=True,
            dir_okay=False,
            readable=True,
            help="A header map (JSON) for a sheet that does not use the template's headers.",
        ),
    ] = None,
    external_id_field: Annotated[
        str | None, typer.Option("--external-id-field", help="The upsert key field.")
    ] = None,
    mapping_id: Annotated[
        str | None,
        typer.Option("--mapping-id", help="The mapping's ID. Default: object and operation."),
    ] = None,
) -> None:
    """Import a Data Loader .sdl file or an Excel mapping sheet as a mapping file."""
    chosen = fmt or _SUFFIXES.get(file.suffix.lower())
    if chosen is None:
        raise typer.BadParameter("Name an .sdl or .xlsx file, or give --format.")
    options = parse_contract(
        ImportOptions,
        {
            "mapping_id": mapping_id or default_mapping_id(object_name, operation),
            "object": object_name,
            "operation": operation,
            "external_id_field": external_id_field,
            "direction": direction,
        },
    )
    if chosen is SourceFormat.SDL:
        done = parse_sdl(read_limited(file, MAX_MAPPING_BYTES), options)
    else:
        header_map = None
        if headers is not None:
            header_map = parse_header_map(read_limited(headers, MAX_HEADER_MAP_BYTES))
        done = read_mapping_sheet(file, options, headers=header_map, sheet=sheet)
    if done.mapping is not None:
        _write(done.mapping, out)
    result = _result(done, out, options)
    if done.problems or done.mapping is None:
        count = len(done.problems)
        message = (
            f"{plural(count, 'line')} left out with problems."
            if count
            else "Nothing to import; no file was written."
        )
        emit_findings(ctx, result, text=_text(done, out), message=message)
        raise typer.Exit(ExitCode.FINDINGS)
    emit_result(ctx, result, text=_text(done, out))


@app.command("check")
def check(
    ctx: typer.Context,
    mapping_file: Annotated[Path, typer.Argument(help="The mapping file to check.")],
    environment: Annotated[
        list[str],
        typer.Argument(help="Environment ID, or the client, org family and environment names."),
    ],
    workspace: WorkspaceOpt,
    table: Annotated[str, typer.Option("--table", help="The workspace table it will load.")],
    client: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Check a mapping against the org's live metadata and a table's columns (INT-032).

    Exit 0 when ready, 1 for warnings or what could not be checked, 10 when blocked.
    """
    mapping = parse_mapping(read_limited(mapping_file, MAX_MAPPING_BYTES))
    with offline(ctx, workspace, client, unassigned) as (services, found, client_id):
        leaf = find_environment(services.registry, environment)
        path = table_file(services, found, table, client_id)
        if path is None:
            raise PlanNotATableError
        columns = data_columns(path)
        with connected(ctx, leaf) as reads:
            describe = reads.schema.describe(mapping.object)
    report = check_mapping(mapping, describe, columns)
    present = set(columns)
    mapped = [
        entry.target
        for entry in mapping.fields
        if entry.source is not None and entry.source in present
    ]
    parents = _parents(mapping, describe)
    result = {
        "environment_id": leaf.id,
        "object": describe.name,
        "readiness": report.readiness.value,
        "mapped": mapped,
        "mapped_columns": report.mapped,
        "unmapped_columns": report.unmapped,
        "excluded_columns": report.excluded,
        "findings": [finding.model_dump(mode="json") for finding in report.findings],
        "parents": parents,
    }
    lines = [
        f"{describe.name}: {report.readiness.value}. "
        f"{plural(report.mapped, 'column')} mapped, {report.unmapped} unmapped, "
        f"{report.excluded} excluded."
    ]
    lines += [
        "  "
        + " ".join(
            part
            for part in (finding.readiness.value, finding.code, finding.target, finding.source)
            if part
        )
        for finding in report.findings
    ]
    lines += [_parent_line(parent) for parent in parents]
    text = "\n".join(lines)
    if report.readiness is Readiness.PASS_LOCAL:
        emit_result(ctx, result, text=text)
        return
    blocked = report.readiness is Readiness.BLOCKED
    code = ExitCode.VALIDATION_BLOCKED if blocked else ExitCode.FINDINGS
    emit_findings(
        ctx,
        result,
        text=text,
        message="The mapping is blocked for this org." if blocked else "The mapping has findings.",
        exit_code=int(code),
        error="mapping_blocked" if blocked else "findings",
    )
    raise typer.Exit(code)


@app.command("export")
def export_mapping(
    ctx: typer.Context,
    mapping_id: Annotated[
        str, typer.Argument(help="The saved mapping's ID, for example account-upsert.")
    ],
    workspace: WorkspaceOpt,
    out: Annotated[Path, typer.Option("--out", dir_okay=False, help="The file to write (new).")],
    environment: Annotated[
        list[str] | None,
        typer.Argument(
            help="For .sdl: an environment whose fields give each lookup's relationship name."
        ),
    ] = None,
    version: Annotated[
        int | None, typer.Option("--version", min=1, help="The version. Default: the newest.")
    ] = None,
    fmt: Annotated[
        ExportFormat | None,
        typer.Option("--format", help="json or sdl. Default: .sdl files sdl, others json."),
    ] = None,
    client: ClientOpt = None,
    unassigned: UnassignedOpt = False,
) -> None:
    """Export a mapping saved on the Map page as a mapping file or a Data Loader .sdl file.

    Exit 0 when written whole, 1 when written with something an .sdl file can't carry.
    """
    chosen = fmt or (ExportFormat.SDL if out.suffix.lower() == ".sdl" else ExportFormat.JSON)
    if out.exists():
        raise MappingOutExistsError
    with offline(ctx, workspace, client, unassigned) as (services, found, client_id):
        describe = None
        if chosen is ExportFormat.SDL and environment:
            leaf = find_environment(services.registry, environment)
            _record, mapping = services.mappings.load(
                found.id, mapping_id, version, active_client=client_id
            )
            with connected(ctx, leaf) as reads:
                describe = reads.schema.describe(mapping.object)
        done = services.mappings.export(
            found.id, mapping_id, version, chosen, active_client=client_id, describe=describe
        )
        services.mappings.write_export(out, done.text)
    result = {
        "out": str(out),
        "mapping_id": done.mapping_id,
        "version": done.version,
        "format": done.format.value,
        "fields": done.entries,
        "left_out": [{"code": item.code, "target": item.target} for item in done.left_out],
        "guessed": list(done.guessed),
    }
    lines = [
        f"Exported {done.mapping_id} v{done.version} ({plural(done.entries, 'field')}) to {out}."
    ]
    if done.guessed:
        lines.append(
            "Relationship names taken from field names: "
            f"{', '.join(done.guessed)}. Name an environment to read them from its fields."
        )
    if done.left_out:
        lines.append("Left out of the .sdl file:")
        lines += [f"  {left_out_words(item)}" for item in done.left_out]
        emit_findings(
            ctx,
            result,
            text="\n".join(lines),
            message=f"{plural(len(done.left_out), 'item')} left out of the .sdl file.",
        )
        raise typer.Exit(ExitCode.FINDINGS)
    emit_result(ctx, result, text="\n".join(lines))
