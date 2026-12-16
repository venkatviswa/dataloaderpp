"""INT-008: the Typer CLI's global options, output shapes and exit-code mapping."""

import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest
import typer

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import WELCOME_TITLE, build_app, main
from dataloaderpp.core.errors import ApprovalMismatchError

VERSION = version("dataloaderpp")
PLANTED = "Canary Q. Personfield"


def _app_with_test_commands() -> typer.Typer:
    app = build_app()

    @app.command()
    def refuse() -> None:
        raise ApprovalMismatchError("This plan has no approval.")

    @app.command()
    def crash() -> None:
        raise RuntimeError(PLANTED)

    @app.command()
    def hello(ctx: typer.Context) -> None:
        from dataloaderpp.cli.output import emit_result

        emit_result(ctx, {"greeting": "hello"}, text="hello")

    return app


def test_version_text(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--version"]) == 0
    out, err = capsys.readouterr()
    assert out.strip() == f"dlpp {VERSION}"
    assert err == ""


@pytest.mark.parametrize("argv", [["--version", "--json"], ["--json", "--version"]])
def test_version_json(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    assert main(argv) == 0
    assert json.loads(capsys.readouterr().out) == {
        "ok": True,
        "exit_code": 0,
        "result": {"version": VERSION},
    }


def test_no_command_prints_the_welcome(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"DataLoader++ {VERSION}, {WELCOME_TITLE}")
    for command in ("dlpp workspace create", "dlpp import", "dlpp profile", "dlpp --help"):
        assert command in out
    assert "dataloaderpp-gui" in out


def test_no_command_in_json_gives_the_version_and_first_commands(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--json"]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["version"] == VERSION
    assert result["title"] == WELCOME_TITLE
    assert result["first_commands"][0].startswith("dlpp workspace create")


def test_help_lists_global_options(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "--version" in out
    assert "--json" in out


def test_unknown_option_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--no-such-option"]) == ExitCode.USAGE
    out, err = capsys.readouterr()
    assert out == ""
    assert "--no-such-option" in err


def test_unknown_option_with_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--json", "--no-such-option"]) == ExitCode.USAGE
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is False
    assert doc["exit_code"] == 2
    assert doc["error"] == "usage_error"


def test_result_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    app = _app_with_test_commands()
    assert main(["hello"], app=app) == 0
    assert capsys.readouterr().out.strip() == "hello"
    assert main(["--json", "hello"], app=app) == 0
    assert json.loads(capsys.readouterr().out)["result"] == {"greeting": "hello"}


def test_typed_error_exits_with_its_code(capsys: pytest.CaptureFixture[str]) -> None:
    app = _app_with_test_commands()
    assert main(["refuse"], app=app) == ExitCode.APPROVAL_REQUIRED
    out, err = capsys.readouterr()
    assert out == ""
    assert err.strip() == "Error: This plan has no approval."


def test_typed_error_json(capsys: pytest.CaptureFixture[str]) -> None:
    app = _app_with_test_commands()
    assert main(["--json", "refuse"], app=app) == ExitCode.APPROVAL_REQUIRED
    assert json.loads(capsys.readouterr().out) == {
        "ok": False,
        "exit_code": 14,
        "error": "approval_mismatch",
        "message": "This plan has no approval.",
    }


@pytest.mark.parametrize("argv", [["crash"], ["--json", "crash"]])
def test_unexpected_exception_exits_4_without_its_text(
    capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    app = _app_with_test_commands()
    assert main(argv, app=app) == ExitCode.INTERNAL
    out, err = capsys.readouterr()
    assert PLANTED not in out
    assert PLANTED not in err
    assert "Traceback" not in out + err
    assert "internal error" in (out + err).lower()


def test_run_exits_with_main_status(monkeypatch: pytest.MonkeyPatch) -> None:
    from dataloaderpp.cli.main import run

    monkeypatch.setattr("sys.argv", ["dlpp", "--version"])
    with pytest.raises(SystemExit) as caught:
        run()
    assert caught.value.code == 0


def test_installed_entry_point_runs() -> None:
    scripts = Path(sys.executable).parent
    dlpp = scripts / ("dlpp.exe" if sys.platform == "win32" else "dlpp")
    if not dlpp.exists():
        pytest.skip("the dlpp entry point is not installed beside this interpreter")
    result = subprocess.run(  # noqa: S603 - our own installed entry point, fixed arguments
        [str(dlpp), "--version", "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["result"]["version"] == VERSION


# Part 2: the output format follows STO-04 (option, DLPP_CLI_OUTPUT, preferences.toml, text).


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DLPP_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DLPP_CLI_OUTPUT", raising=False)
    return tmp_path


def test_environment_variable_turns_on_json(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DLPP_CLI_OUTPUT", "json")
    app = _app_with_test_commands()
    assert main(["hello"], app=app) == 0
    assert json.loads(capsys.readouterr().out)["result"] == {"greeting": "hello"}


def test_preferences_file_turns_on_json(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (data_dir / "preferences.toml").write_text(
        'schema_version = 1\n[cli]\noutput = "json"\n', encoding="utf-8"
    )
    assert main(["--version"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == {"version": VERSION}


def test_text_option_beats_environment_and_file(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (data_dir / "preferences.toml").write_text(
        'schema_version = 1\n[cli]\noutput = "json"\n', encoding="utf-8"
    )
    monkeypatch.setenv("DLPP_CLI_OUTPUT", "json")
    app = _app_with_test_commands()
    assert main(["--text", "hello"], app=app) == 0
    assert capsys.readouterr().out.strip() == "hello"


def test_environment_beats_file(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (data_dir / "preferences.toml").write_text(
        'schema_version = 1\n[cli]\noutput = "json"\n', encoding="utf-8"
    )
    monkeypatch.setenv("DLPP_CLI_OUTPUT", "text")
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"dlpp {VERSION}"


def test_bad_environment_value_is_a_usage_error_without_the_value(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DLPP_CLI_OUTPUT", PLANTED)
    assert main(["--version"]) == ExitCode.USAGE
    out, err = capsys.readouterr()
    assert out == ""
    assert "DLPP_CLI_OUTPUT" in err
    assert PLANTED not in err


def test_bad_environment_value_with_json_option(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DLPP_CLI_OUTPUT", "xml")
    assert main(["--json", "--version"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == {"version": VERSION}


def test_corrupt_preferences_are_set_aside_and_the_run_goes_on(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (data_dir / "preferences.toml").write_text("not = = toml " + PLANTED, encoding="utf-8")
    assert main(["--version"]) == 0
    out, err = capsys.readouterr()
    assert out.strip() == f"dlpp {VERSION}"
    assert "preferences.toml.bak-" in err
    assert PLANTED not in err
    assert not (data_dir / "preferences.toml").exists()
