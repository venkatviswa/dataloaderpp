"""INT-041: `dlpp advise` (CLI-04, ADV-08, ADV-11): offline advice in text, Markdown and JSON."""

import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.advisor import MAX_SCENARIO_BYTES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "advisor"
SMALL = str(FIXTURES / "accounts-contacts.json")
LARGE = str(FIXTURES / "contacts-30000.json")


class Cli:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
        self.capsys = capsys

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(tmp_path, capsys)


def test_text_advice(cli: Cli) -> None:
    code, out, _ = cli.run("advise", SMALL)
    assert code == 0
    assert out.startswith("Scenario:")
    assert "Load Account first, then Contact" in out
    assert "[ADV-02 declared]" in out
    assert "not checked (offline)" in out


def test_markdown_and_json_formats(cli: Cli) -> None:
    code, out, _ = cli.run("advise", LARGE, "--format", "markdown")
    assert code == 0
    assert out.startswith("# Load advice")
    assert "Bulk 2.0" in out
    code, out, _ = cli.run("advise", LARGE, "--format", "json")
    assert code == 0
    data: dict[str, Any] = json.loads(out)
    assert data["mode"] == "offline"
    assert all(line["sources"] for line in data["lines"])


def test_global_json_envelope(cli: Cli) -> None:
    code, out, _ = cli.run("--json", "advise", SMALL)
    assert code == 0
    doc = json.loads(out)
    assert doc["ok"] is True
    assert doc["result"]["blocked"] is False
    assert doc["result"]["advice"]["mode"] == "offline"


def test_out_writes_a_file_and_never_replaces_one(cli: Cli, tmp_path: Path) -> None:
    target = tmp_path / "advice.md"
    code, out, _ = cli.run("advise", SMALL, "--format", "markdown", "--out", str(target))
    assert code == 0
    assert target.read_text(encoding="utf-8").startswith("# Load advice")
    assert str(target) in out
    code, _, err = cli.run("advise", SMALL, "--out", str(target))
    assert code == ExitCode.REFUSED
    assert "already exists" in err


def test_blocked_advice_exits_1(cli: Cli, tmp_path: Path) -> None:
    data = json.loads(Path(LARGE).read_text(encoding="utf-8"))
    data["objects"][1]["records"] = 160_000_000
    data["settings"] = {"bulk_records_per_job": 100_000_000}
    path = tmp_path / "huge.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    code, out, _ = cli.run("advise", str(path))
    assert code == ExitCode.FINDINGS
    assert "Bulk 2.0 records a day" in out
    code, out, _ = cli.run("--json", "advise", str(path))
    assert code == ExitCode.FINDINGS
    assert json.loads(out)["error"] == "findings"


def test_bad_scenario_is_refused(cli: Cli, tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"schema_version": 1, "objects": []}', encoding="utf-8")
    code, _, err = cli.run("advise", str(path))
    assert code == ExitCode.REFUSED
    assert "Scenario" in err
    huge = tmp_path / "huge.json"
    huge.write_bytes(b" " * (MAX_SCENARIO_BYTES + 10))
    code, _, _ = cli.run("advise", str(huge))
    assert code == ExitCode.REFUSED


def test_advisor_errors_map_to_refused() -> None:
    from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR
    from dataloaderpp.core.advisor import AdviceTargetExistsError, ScenarioTooLargeError

    for error in (ScenarioTooLargeError, AdviceTargetExistsError):
        assert EXIT_FOR_ERROR[error.code] == ExitCode.REFUSED
