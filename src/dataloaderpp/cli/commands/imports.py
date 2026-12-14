"""`dlpp import` (INT-050, INT-010, INT-051, CLI-02): bring a CSV file, one sheet of a
workbook or a Parquet file into a workspace.

A CSV's delimiter is guessed from its first lines unless ``--delimiter`` gives one. The
output gives IDs, counts, column names, the delimiter used, the sheet's number and name and
the numbers of skipped lines with their reasons, never a line's content or a value (CLI-08).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Final

import typer

from dataloaderpp.application.imports import ImportService
from dataloaderpp.cli.commands._shared import ClientOpt, UnassignedOpt, WorkspaceOpt, offline
from dataloaderpp.cli.output import emit_result, plural
from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.imports import CsvOptions, DelimiterGuess, XlsxOptions

WORKBOOKS: Final = frozenset({".xlsx", ".xlsm"})
OLD_EXCEL: Final = ".xls"
PARQUET: Final = ".parquet"
AUTO: Final = "auto"
_DELIMITER_NAMES: Final = {
    ",": "comma",
    "\t": "tab",
    ";": "semicolon",
    "|": "pipe",
    "~": "tilde",
    "^": "caret",
}
_CSV_ONLY: Final = {
    "delimiter": "--delimiter",
    "quote": "--quote",
    "encoding": "--encoding",
    "skip_malformed": "--skip-malformed",
}
_WORKBOOK_ONLY: Final = {"sheet": "--sheet", "sheet_number": "--sheet-number"}


def _given(ctx: typer.Context, names: dict[str, str]) -> list[str]:
    """The flags of ``names`` typed on the command line. Typer ships its own copy of
    Click, so the parameter source is compared by name."""
    return [
        flag
        for name, flag in names.items()
        if getattr(ctx.get_parameter_source(name), "name", None) == "COMMANDLINE"
    ]


def _options[T: (CsvOptions, XlsxOptions)](model: type[T], fields: dict[str, Any]) -> T:
    try:
        return parse_contract(model, fields)
    except ContractError as error:
        flags = {"sheet_name": "sheet"}
        named = ", ".join(
            f"--{flags.get(str(p.loc[0]), str(p.loc[0])).replace('_', '-')}"
            for p in error.problems
            if p.loc
        )
        raise typer.BadParameter(f"Check {named or '--sheet and --sheet-number'}.") from None


def import_file(
    ctx: typer.Context,
    file: Annotated[
        Path,
        typer.Argument(
            exists=True, dir_okay=False, readable=True, help="A CSV file or an .xlsx workbook."
        ),
    ],
    workspace_ref: WorkspaceOpt,
    client_ref: ClientOpt = None,
    unassigned: UnassignedOpt = False,
    delimiter: Annotated[
        str,
        typer.Option("--delimiter", help="CSV: one character, or auto to guess from the file."),
    ] = AUTO,
    quote: Annotated[str, typer.Option("--quote", help="CSV: one character.")] = '"',
    encoding: Annotated[
        str,
        typer.Option(
            "--encoding", help="CSV: utf-8 (default, recommended), utf-16, cp1252 or latin-1."
        ),
    ] = "utf-8",
    no_header: Annotated[
        bool, typer.Option("--no-header", help="The first line or row is data, not names.")
    ] = False,
    skip_malformed: Annotated[
        bool,
        typer.Option("--skip-malformed", help="CSV: skip malformed lines instead of refusing."),
    ] = False,
    sheet: Annotated[
        str | None, typer.Option("--sheet", help="Workbook: the sheet's exact name.")
    ] = None,
    sheet_number: Annotated[
        int | None,
        typer.Option("--sheet-number", help="Workbook: the sheet's position, from 1."),
    ] = None,
) -> None:
    """Import a CSV file, one sheet of a workbook or a Parquet file into a workspace as a new
    table."""
    suffix = file.suffix.lower()
    if suffix == OLD_EXCEL:
        raise typer.BadParameter(
            "Excel 97-2003 (.xls) files can't be read; save the file as .xlsx."
        )
    if suffix in WORKBOOKS:
        if refused := _given(ctx, _CSV_ONLY):
            raise typer.BadParameter(f"{', '.join(refused)} applies to CSV files only.")
        _import_workbook(
            ctx,
            file,
            _options(
                XlsxOptions,
                {"sheet_name": sheet, "sheet_number": sheet_number, "header": not no_header},
            ),
            (workspace_ref, client_ref, unassigned),
        )
        return
    if refused := _given(ctx, _WORKBOOK_ONLY):
        raise typer.BadParameter(f"{', '.join(refused)} applies to workbooks only.")
    if suffix == PARQUET:
        if refused := _given(ctx, _CSV_ONLY):
            raise typer.BadParameter(f"{', '.join(refused)} applies to CSV files only.")
        if no_header:
            raise typer.BadParameter("--no-header doesn't apply to Parquet files.")
        _import_parquet(ctx, file, (workspace_ref, client_ref, unassigned))
        return
    fields: dict[str, Any] = {
        "quote": quote,
        "encoding": encoding,
        "header": not no_header,
        "skip_malformed": skip_malformed,
    }
    guess = None
    if delimiter == AUTO:
        # Check the quote and the encoding first, with a stand-in delimiter that differs
        # from the quote, so a bad option is a usage error before the file is read.
        checked = _options(CsvOptions, fields | {"delimiter": "," if quote != "," else "\t"})
        guess = ImportService.guess_delimiter(file, encoding=checked.encoding, quote=checked.quote)
        delimiter = guess.delimiter
    options = _options(CsvOptions, fields | {"delimiter": delimiter})
    with offline(ctx, workspace_ref, client_ref, unassigned) as (services, workspace, client):
        imported = services.imports.import_csv(workspace.id, file, options, active_client=client)
    rejected = [{"line": r.line, "reason": r.reason.value} for r in imported.rejected]
    lines = [
        f"Imported {plural(imported.rows, 'row')} and {plural(len(imported.columns), 'column')} "
        f"as table {imported.table.id}"
    ]
    lines.append(_delimiter_line(options.delimiter, guess))
    lines += [f"Skipped line {r['line']}: {r['reason']}" for r in rejected]
    emit_result(
        ctx,
        {
            "format": "csv",
            "dataset_id": imported.dataset_id,
            "source_id": imported.source.id,
            "table_id": imported.table.id,
            "table_sha256": imported.table.sha256,
            "rows": imported.rows,
            "columns": list(imported.columns),
            "delimiter": {
                "used": options.delimiter,
                "guessed": guess is not None,
                "consistent": guess.consistent if guess is not None else None,
            },
            "rejected": rejected,
        },
        text="\n".join(lines),
    )


def _delimiter_line(delimiter: str, guess: DelimiterGuess | None) -> str:
    name = _DELIMITER_NAMES.get(delimiter, delimiter)
    if guess is None:
        return f"Delimiter: {name}"
    noun = "line" if guess.records_checked == 1 else "lines"
    line = (
        f"Delimiter: {name}, guessed from the first {guess.records_checked} {noun}; "
        "--delimiter changes it"
    )
    if not guess.consistent:
        line += ". The lines split differently; check the table or give --delimiter"
    return line


def _import_parquet(ctx: typer.Context, file: Path, scope: tuple[str, str | None, bool]) -> None:
    with offline(ctx, *scope) as (services, workspace, client):
        imported = services.imports.import_parquet(workspace.id, file, active_client=client)
    emit_result(
        ctx,
        {
            "format": "parquet",
            "dataset_id": imported.dataset_id,
            "source_id": imported.source.id,
            "table_id": imported.table.id,
            "table_sha256": imported.table.sha256,
            "rows": imported.rows,
            "columns": list(imported.columns),
            "rejected": [],
        },
        text=(
            f"Imported {plural(imported.rows, 'row')} and "
            f"{plural(len(imported.columns), 'column')} as table {imported.table.id}"
        ),
    )


def _import_workbook(
    ctx: typer.Context,
    file: Path,
    options: XlsxOptions,
    scope: tuple[str, str | None, bool],
) -> None:
    with offline(ctx, *scope) as (services, workspace, client):
        imported = services.imports.import_xlsx(workspace.id, file, options, active_client=client)
    emit_result(
        ctx,
        {
            "format": "xlsx",
            "dataset_id": imported.dataset_id,
            "source_id": imported.source.id,
            "table_id": imported.table.id,
            "table_sha256": imported.table.sha256,
            "sheet": {"number": imported.sheet.number, "name": imported.sheet.name},
            "rows": imported.rows,
            "columns": list(imported.columns),
            "rejected": [],
        },
        text=(
            f"Imported {plural(imported.rows, 'row')} and "
            f"{plural(len(imported.columns), 'column')} from sheet {imported.sheet.number} "
            f"as table {imported.table.id}"
        ),
    )
