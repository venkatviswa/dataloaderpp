"""`dlpp mapping import` (INT-029, VAL-09, VAL-10, CLI-15): turn a Data Loader `.sdl`
file or an Excel mapping sheet into a mapping file.

The mapping goes only to the file named by ``--out``, which must not exist yet: constants
can be record values, so stdout gets the counts and each problem's code and line number,
never a value (CLI-08). Any problem exits 1; a file with nothing to import writes nothing.
Relationship targets need a describe, which arrives with INT-032's connected commands;
until then they are reported, not guessed.
"""

from __future__ import annotations

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import read_limited
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.mapping import MAX_MAPPING_BYTES, Mapping, Operation
from dataloaderpp.core.mapping_import import (
    MAX_HEADER_MAP_BYTES,
    Direction,
    ImportOptions,
    MappingImport,
    MappingOutExistsError,
    default_mapping_id,
    parse_header_map,
)
from dataloaderpp.engines.mapping_sheet import read_mapping_sheet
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
    text = json.dumps(mapping.model_dump(mode="json", exclude_none=True), indent=2)
    partial = out.with_name(f".{out.name}.partial")
    partial.write_text(text + "\n", encoding="utf-8")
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
