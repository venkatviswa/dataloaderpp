"""`dlpp sheets` (INT-010, CLI-02): list a workbook's sheets before importing one.

Reads the workbook in place and stores nothing, so it needs no workspace. The output gives
each sheet's number, name and whether it is hidden, never a cell value (CLI-08).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from dataloaderpp.application.imports import ImportService
from dataloaderpp.cli.output import emit_result


def sheets(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="An .xlsx workbook."),
    ],
) -> None:
    """List the sheets of a workbook with their numbers."""
    found = ImportService.list_sheets(file)
    lines = [f"{s.number}  {s.name}{'' if s.visible else ' (hidden)'}" for s in found]
    emit_result(
        ctx,
        {"sheets": [{"number": s.number, "name": s.name, "visible": s.visible} for s in found]},
        text="\n".join(lines),
    )
