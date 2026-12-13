"""Entry points for `dlpp` and `dataloaderpp` (INT-008, CLI-01, CLI-07, CLI-08).

``main`` is the one place every outcome becomes an exit code: usage errors are 2, typed
errors use the ADR-0020 table, anything unexpected is 4 and shows no exception text.
Arguments that look like secrets are refused before any command runs (CLI-08). Logs go
to stderr through the redacting formatter from INT-005.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from typing import Annotated

import typer

from dataloaderpp.cli.exit_codes import ExitCode, exit_code_for
from dataloaderpp.cli.output import CliState, write_error, write_result
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.redaction import Redactor, configure_logging

NOT_BUILT = "DataLoader++ is not built yet: this is the 0.1.0 repository skeleton (INT-001)."
INTERNAL_MESSAGE = "An internal error occurred. Nothing more is shown here; see the log."
REFUSED_ARGUMENT_MESSAGE = (
    "An argument looks like a secret. DataLoader++ never takes secrets on the command "
    "line; nothing was run."
)

log = logging.getLogger("dataloaderpp.cli")


def _version() -> str:
    try:
        return version("dataloaderpp")
    except PackageNotFoundError:  # pragma: no cover - only when run from an unbuilt tree
        return "0+unknown"


def build_app() -> typer.Typer:
    """Return the Typer app. Tests add commands to a fresh one."""
    app = typer.Typer(
        name="dlpp",
        help="DataLoader++: local-first Salesforce data prep, privacy masking and loading.",
        add_completion=False,
        no_args_is_help=False,
        pretty_exceptions_enable=False,
        rich_markup_mode=None,
    )

    @app.callback(invoke_without_command=True)
    def root(
        ctx: typer.Context,
        show_version: Annotated[
            bool, typer.Option("--version", help="Print the version and exit.")
        ] = False,
        json_output: Annotated[
            bool, typer.Option("--json", help="Print one JSON document instead of text.")
        ] = False,
    ) -> None:
        ctx.obj = CliState(json_output=json_output)
        if show_version:
            current = _version()
            write_result({"version": current}, text=f"dlpp {current}", json_output=json_output)
            raise typer.Exit(ExitCode.SUCCESS)
        if ctx.invoked_subcommand is None:
            write_result({"built": False}, text=NOT_BUILT, json_output=json_output)

    return app


APP = build_app()


def _looks_secret(argument: str, redactor: Redactor) -> bool:
    return redactor.scrub(argument) != argument


def main(argv: Sequence[str] | None = None, *, app: typer.Typer | None = None) -> int:
    """Run the CLI with ``argv`` and return the exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    json_output = "--json" in args
    redactor = Redactor()
    if any(_looks_secret(arg, redactor) for arg in args):
        write_error(
            exit_code=ExitCode.USAGE,
            error="secret_argument",
            message=REFUSED_ARGUMENT_MESSAGE,
            json_output=json_output,
        )
        return ExitCode.USAGE
    handler = configure_logging(sys.stderr, redactor, level=logging.WARNING)
    try:
        return _invoke(app or APP, args, json_output=json_output)
    finally:
        logging.getLogger().removeHandler(handler)


def _invoke(app: typer.Typer, args: list[str], *, json_output: bool) -> int:
    command = typer.main.get_command(app)
    try:
        # With standalone mode off, Typer returns the code of a `typer.Exit`.
        returned = command.main(args=args, prog_name="dlpp", standalone_mode=False)
    except typer.Abort:
        write_error(
            exit_code=ExitCode.REFUSED,
            error="cancelled",
            message="Cancelled; nothing was changed.",
            json_output=json_output,
        )
        return ExitCode.REFUSED
    except typer.TyperException as problem:
        # Typer's parsing errors: a usage error exits 2, any other refuses before running.
        usage = getattr(problem, "exit_code", None) == ExitCode.USAGE
        code = ExitCode.USAGE if usage else ExitCode.REFUSED
        write_error(
            exit_code=code,
            error="usage_error" if usage else "refused",
            message=_typer_message(problem),
            json_output=json_output,
        )
        return code
    except DataLoaderError as error:
        code = exit_code_for(error)
        write_error(
            exit_code=code, error=error.code, message=error.message, json_output=json_output
        )
        return code
    except Exception:
        log.exception("unexpected error in a command")
        write_error(
            exit_code=ExitCode.INTERNAL,
            error="internal_error",
            message=INTERNAL_MESSAGE,
            json_output=json_output,
        )
        return ExitCode.INTERNAL
    return returned if isinstance(returned, int) else ExitCode.SUCCESS


def _typer_message(problem: typer.TyperException) -> str:
    """Typer's message names the bad option but may quote a value, so it is scrubbed."""
    format_message = getattr(problem, "format_message", None)
    text = format_message() if callable(format_message) else type(problem).__name__
    return Redactor().scrub(str(text))


def run() -> None:
    """Console-script entry point."""
    raise SystemExit(main(sys.argv[1:]))
