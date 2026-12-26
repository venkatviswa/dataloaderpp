"""Entry points for `dlpp` and `dataloaderpp` (INT-008, CLI-01, CLI-07, CLI-08).

``main`` is the one place every outcome becomes an exit code: usage errors are 2, typed
errors use the ADR-0020 table, anything unexpected is 4 and shows no exception text.
Arguments that look like secrets are refused before any command runs (CLI-08). Logs go
to stderr through the redacting formatter from INT-005. The output format follows STO-04:
``--json`` or ``--text``, then ``DLPP_CLI_OUTPUT``, then ``preferences.toml``, then text.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from importlib.metadata import PackageNotFoundError, version
from typing import Annotated

import typer

from dataloaderpp.bootstrap import build_cli_services
from dataloaderpp.cli.commands import (
    advise,
    budget,
    clients,
    diffs,
    environments,
    exports,
    fake,
    imports,
    jobs,
    mapping,
    mcp,
    plans,
    privacy,
    profiles,
    query,
    recipes,
    runs,
    schema,
    sheets,
    signin,
    trace,
    validate,
    workspaces,
    xref,
)
from dataloaderpp.cli.exit_codes import ExitCode, exit_code_for
from dataloaderpp.cli.output import CliState, write_error, write_result
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preferences import (
    InvalidSettingError,
    OutputFormat,
    Preferences,
    resolve_setting,
)
from dataloaderpp.core.redaction import Redactor, configure_logging

WELCOME_TITLE = "an open-source Salesforce data migration workbench."
FIRST_COMMANDS = (
    ("dlpp workspace create demo --unassigned", "make a workspace"),
    ("dlpp import examples/accounts.csv --workspace demo --unassigned", "import a file"),
    ("dlpp profile <table ID> --workspace demo --unassigned", "profile the table"),
    ("dlpp --help", "every command"),
)
WINDOW_COMMAND = ("dataloaderpp-gui", "open the window (needs the gui extra)")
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


def _welcome(current: str) -> str:
    """What `dlpp` alone prints: the version and the first few commands (INT-081)."""
    rows = (*FIRST_COMMANDS, WINDOW_COMMAND)
    width = max(len(command) for command, _ in rows)
    lines = [f"DataLoader++ {current}, {WELCOME_TITLE}", "", "Start here:"]
    lines += [f"  {command.ljust(width)}  {note}" for command, note in rows]
    return "\n".join(lines)


def build_app() -> typer.Typer:
    """Return the Typer app. Tests add commands to a fresh one."""
    app = typer.Typer(
        name="dlpp",
        help="DataLoader++: local-first Salesforce data prep, validation and loading.",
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
            bool | None,
            typer.Option(
                "--json/--text",
                help="Print one JSON document, or text. Default: DLPP_CLI_OUTPUT, then "
                "preferences.toml, then text.",
            ),
        ] = None,
    ) -> None:
        state = ctx.obj if isinstance(ctx.obj, CliState) else CliState()
        if json_output is not None:
            state = replace(state, json_output=json_output)
        ctx.obj = state
        json_output = state.json_output
        if show_version:
            current = _version()
            write_result({"version": current}, text=f"dlpp {current}", json_output=json_output)
            raise typer.Exit(ExitCode.SUCCESS)
        if ctx.invoked_subcommand is None:
            current = _version()
            write_result(
                {
                    "version": current,
                    "title": WELCOME_TITLE,
                    "first_commands": [command for command, _ in FIRST_COMMANDS],
                    "window_command": WINDOW_COMMAND[0],
                },
                text=_welcome(current),
                json_output=json_output,
            )

    app.add_typer(clients.app, name="client")
    app.add_typer(environments.app, name="env")
    app.add_typer(workspaces.app, name="workspace")
    app.command("import")(imports.import_file)
    app.command("sheets")(sheets.sheets)
    app.command("profile")(profiles.profile_table)
    app.add_typer(recipes.app, name="recipe")
    app.add_typer(mapping.app, name="mapping")
    app.command("validate")(validate.validate)
    app.command("diff")(diffs.diff)
    app.command("export")(exports.export)
    app.add_typer(advise.app, name="advise")
    app.add_typer(plans.app, name="plan")
    app.add_typer(jobs.app, name="job")
    app.command("run")(runs.run)
    app.command("trace")(trace.trace)
    app.command("fake")(fake.fake)
    app.add_typer(mcp.app, name="mcp")
    app.command("query")(query.run_query)
    app.command("login")(signin.login)
    app.command("verify")(signin.verify)
    app.add_typer(schema.app, name="schema")
    app.add_typer(xref.app, name="xref")
    app.add_typer(budget.app, name="budget")
    app.add_typer(privacy.app, name="privacy")
    return app


APP = build_app()


def _looks_secret(argument: str, redactor: Redactor) -> bool:
    return redactor.scrub(argument) != argument


def _output_option(args: Sequence[str]) -> OutputFormat | None:
    """``--json`` or ``--text`` from the command line; the last one wins."""
    chosen: OutputFormat | None = None
    for arg in args:
        if arg == "--json":
            chosen = OutputFormat.JSON
        elif arg == "--text":
            chosen = OutputFormat.TEXT
    return chosen


def _load_preferences(environ: Mapping[str, str]) -> Preferences:
    loaded = build_cli_services(environ).preferences.load()
    if loaded.notice:
        sys.stderr.write(f"Note: {loaded.notice}\n")
    return loaded.preferences


def main(
    argv: Sequence[str] | None = None,
    *,
    app: typer.Typer | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Run the CLI with ``argv`` and return the exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    env = os.environ if environ is None else environ
    option = _output_option(args)
    redactor = Redactor()
    handler = configure_logging(sys.stderr, redactor, level=logging.WARNING)
    try:
        try:
            output = resolve_setting(
                "cli.output", option=option, environ=env, preferences=_load_preferences(env)
            )
        except InvalidSettingError as error:
            write_error(
                exit_code=ExitCode.USAGE,
                error=error.code,
                message=error.message,
                json_output=option is OutputFormat.JSON,
            )
            return ExitCode.USAGE
        json_output = output.value is OutputFormat.JSON
        if any(_looks_secret(arg, redactor) for arg in args):
            write_error(
                exit_code=ExitCode.USAGE,
                error="secret_argument",
                message=REFUSED_ARGUMENT_MESSAGE,
                json_output=json_output,
            )
            return ExitCode.USAGE
        return _invoke(app or APP, args, json_output=json_output, environ=env, redactor=redactor)
    finally:
        logging.getLogger().removeHandler(handler)


def _invoke(
    app: typer.Typer,
    args: list[str],
    *,
    json_output: bool,
    environ: Mapping[str, str],
    redactor: Redactor | None = None,
) -> int:
    command = typer.main.get_command(app)
    try:
        # With standalone mode off, Typer returns the code of a `typer.Exit`.
        returned = command.main(
            args=args,
            prog_name="dlpp",
            standalone_mode=False,
            obj=CliState(json_output=json_output, environ=environ, redactor=redactor),
        )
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
