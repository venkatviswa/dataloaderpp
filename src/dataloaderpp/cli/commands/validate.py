"""`dlpp validate` (INT-050, CLI-15): check a file against its contract.

A valid file exits 0; a file with problems exits 1 and lists each problem's location and
type, never the value that failed. 0.2.0 checks recipe files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.cli.commands._shared import read_limited
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.output import emit_findings, emit_result, plural
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES
from dataloaderpp.core.validation import FileKind, check_file


def _where(loc: tuple[str | int, ...]) -> str:
    return ".".join(str(part) for part in loc) or "<file>"


def validate(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="The file to check."),
    ],
    kind: Annotated[FileKind, typer.Option("--kind", help="What the file is.")] = FileKind.RECIPE,
) -> None:
    """Check a recipe file against its published contract."""
    check = check_file(read_limited(file, MAX_RECIPE_BYTES), kind)
    result = {
        "kind": check.kind.value,
        "valid": check.valid,
        "recipe_id": check.recipe_id,
        "steps": check.steps,
        "sha256": check.sha256,
        "problems": [{"loc": list(p.loc), "type": p.type} for p in check.problems],
    }
    if check.valid:
        emit_result(
            ctx,
            result,
            text=f"Valid {kind.value} {check.recipe_id}: {plural(check.steps or 0, 'step')}, sha256 {check.sha256}",
        )
        return
    count = len(check.problems)
    lines = [f"Not a valid {kind.value}: {plural(count, 'problem')}"]
    lines += [f"  {_where(p.loc)}: {p.type}" for p in check.problems]
    emit_findings(
        ctx, result, text="\n".join(lines), message=f"The file has {plural(count, 'problem')}."
    )
    raise typer.Exit(ExitCode.FINDINGS)
