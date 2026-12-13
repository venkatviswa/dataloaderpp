"""Safety test: secrets are never accepted as command-line arguments (CLI-08).

Never weakened. Two checks: no option or argument anywhere in the command tree is named
like a secret, and an argument value that looks like a secret is refused before any
command runs, without being echoed.
"""

import json
import re
from typing import Any

import pytest
import typer

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import build_app, main
from tests.security._planted import PATTERN_SECRETS

SECRET_NAME = re.compile(
    r"token|secret|password|passwd|credential|api[-_]?key|private[-_]?key|session|cookie",
    re.IGNORECASE,
)


def _walk(command: Any) -> list[Any]:
    """Every parameter of a command and its subcommands (Typer vendors Click, so duck-typed)."""
    params = list(command.params)
    for sub in getattr(command, "commands", {}).values():
        params.extend(_walk(sub))
    return params


def test_no_parameter_is_named_like_a_secret() -> None:
    root = typer.main.get_command(build_app())
    names = [
        name
        for param in _walk(root)
        for name in [
            param.name or "",
            *getattr(param, "opts", []),
            *getattr(param, "secondary_opts", []),
        ]
    ]
    assert names, "the command tree has no parameters, so the check proves nothing"
    assert [name for name in names if SECRET_NAME.search(name)] == []


def test_walk_finds_a_planted_secret_option() -> None:
    app = build_app()

    @app.command()
    def login(access_token: str = "") -> None:
        del access_token

    root = typer.main.get_command(app)
    assert any(SECRET_NAME.search(p.name or "") for p in _walk(root))


@pytest.mark.parametrize("secret", PATTERN_SECRETS)
@pytest.mark.parametrize("shape", ["{s}", "--anything={s}", "Bearer {s}"])
def test_argument_that_looks_like_a_secret_is_refused(
    capsys: pytest.CaptureFixture[str], secret: str, shape: str
) -> None:
    argument = shape.format(s=secret)
    assert main(["--version", argument]) == ExitCode.USAGE
    out, err = capsys.readouterr()
    assert secret not in out + err
    assert "never" in err.lower()


def test_secret_refusal_with_json(capsys: pytest.CaptureFixture[str]) -> None:
    secret = PATTERN_SECRETS[0]
    assert main(["--json", secret]) == ExitCode.USAGE
    out, _ = capsys.readouterr()
    assert secret not in out
    assert json.loads(out)["error"] == "secret_argument"
