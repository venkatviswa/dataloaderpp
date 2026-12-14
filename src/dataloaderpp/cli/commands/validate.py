"""`dlpp validate` (INT-050, CLI-15): check a file against its contract.

A valid file exits 0; a file with problems exits 1 and lists each problem's location and
type, never the value that failed. It checks recipe, mapping and translation overrides
files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import read_limited
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural
from dataloaderpp.core.validation import SIZE_LIMITS, FileCheck, FileKind, check_file


def _where(loc: tuple[str | int, ...]) -> str:
    return ".".join(str(part) for part in loc) or "<file>"


def _result(check: FileCheck) -> dict[str, object]:
    result: dict[str, object] = {"kind": check.kind.value, "valid": check.valid}
    if check.kind is FileKind.MAPPING:
        result |= {"mapping_id": check.mapping_id, "fields": check.fields}
    elif check.kind is FileKind.XREF_OVERRIDES:
        result |= {"overrides": check.overrides}
    else:
        result |= {"recipe_id": check.recipe_id, "steps": check.steps}
    result |= {
        "sha256": check.sha256,
        "problems": [{"loc": list(p.loc), "type": p.type} for p in check.problems],
    }
    return result


def _valid_text(check: FileCheck) -> str:
    if check.kind is FileKind.MAPPING:
        counted = plural(check.fields or 0, "field")
        return f"Valid mapping {check.mapping_id}: {counted}, sha256 {check.sha256}"
    if check.kind is FileKind.XREF_OVERRIDES:
        counted = plural(check.overrides or 0, "override")
        return f"Valid translation overrides: {counted}, sha256 {check.sha256}"
    counted = plural(check.steps or 0, "step")
    return f"Valid recipe {check.recipe_id}: {counted}, sha256 {check.sha256}"


def validate(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="The file to check."),
    ],
    kind: Annotated[FileKind, typer.Option("--kind", help="What the file is.")] = FileKind.RECIPE,
) -> None:
    """Check a recipe, mapping or translation overrides file against its published contract."""
    check = check_file(read_limited(file, SIZE_LIMITS[kind]), kind)
    result = _result(check)
    if check.valid:
        emit_result(
            ctx,
            result,
            text=_valid_text(check),
        )
        return
    count = len(check.problems)
    lines = [f"Not a valid {kind.value}: {plural(count, 'problem')}"]
    lines += [f"  {_where(p.loc)}: {p.type}" for p in check.problems]
    emit_findings(
        ctx, result, text="\n".join(lines), message=f"The file has {plural(count, 'problem')}."
    )
    raise typer.Exit(ExitCode.FINDINGS)
