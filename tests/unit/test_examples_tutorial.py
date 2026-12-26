"""INT-081: the five-minute tutorial in docs/GETTING_STARTED.md works offline, with the
numbers it quotes, on the made-up files in examples/."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.main import main

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
GUIDE = ROOT / "docs" / "GETTING_STARTED.md"
SCOPE = ["--workspace", "demo", "--unassigned"]


class Tutorial:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
        self.capsys = capsys

    def text(self, *args: str) -> str:
        assert main(list(args), environ=self.env) == 0
        return self.capsys.readouterr().out

    def result(self, *args: str) -> dict[str, Any]:
        out = self.text("--json", *args)
        doc: dict[str, Any] = json.loads(out)
        assert doc["ok"] is True
        result: dict[str, Any] = doc["result"]
        return result


@pytest.fixture
def tutorial(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Tutorial:
    return Tutorial(tmp_path, capsys)


def test_the_tutorial_runs_offline_with_the_numbers_the_guide_quotes(
    tutorial: Tutorial, tmp_path: Path
) -> None:
    tutorial.text("workspace", "create", "demo", "--unassigned")

    imported = tutorial.result("import", str(EXAMPLES / "accounts.csv"), *SCOPE)
    assert imported["rows"] == 42
    assert len(imported["columns"]) == 7

    profile = tutorial.result("profile", imported["table_id"], *SCOPE)
    assert profile["duplicate_rows"] == 2
    states = next(c for c in profile["columns"] if c["name"] == "BillingState")
    assert states["distinct"] == 8

    recipe = EXAMPLES / "tidy-accounts.recipe.json"
    assert "Valid recipe tidy-accounts: 6 steps" in tutorial.text("validate", str(recipe))

    ran = tutorial.result("recipe", "run", str(recipe), imported["table_id"], *SCOPE)
    assert (ran["rows_in"], ran["rows_out"]) == (42, 37)
    assert [(q["step_id"], q["rows"]) for q in ran["quarantines"]] == [("customer-since", 3)]

    target = tmp_path / "accounts-clean.csv"
    exported = tutorial.result("export", ran["table_id"], str(target), *SCOPE)
    assert exported
    lines = target.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 38
    assert lines[1] == "LEG-0001,Northwind Traders,Retail,VA,301-555-0171,2016-09-04,150"
    assert (tmp_path / "accounts-clean.csv.manifest.json").is_file()

    advice = tutorial.text("advise", str(EXAMPLES / "load-scenario.json"))
    assert "Load Account first, then Contact" in advice

    tutorial.text("workspace", "archive", "demo", "--unassigned", "--yes")


def test_the_guide_quotes_the_same_commands_and_numbers() -> None:
    guide = GUIDE.read_text(encoding="utf-8")
    for line in (
        "dlpp workspace create demo --unassigned",
        "dlpp import examples/accounts.csv --workspace demo --unassigned",
        "dlpp validate examples/tidy-accounts.recipe.json",
        "dlpp advise examples/load-scenario.json",
        "42 rows in, 37 out",
        "dlpp workspace archive demo --unassigned",
    ):
        assert line in guide


def test_the_examples_hold_made_up_data_only() -> None:
    text = (EXAMPLES / "accounts.csv").read_text(encoding="utf-8")
    phones = [row.split(",")[4] for row in text.splitlines()[1:] if row.split(",")[4]]
    assert all("555" in phone for phone in phones)
    assert "@" not in text


def test_the_repo_carries_the_apache_license_the_readme_names() -> None:
    root = EXAMPLES.parent
    assert "](LICENSE)" in (root / "README.md").read_text(encoding="utf-8")
    text = (root / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in text
    assert "Version 2.0, January 2004" in text
    assert "END OF TERMS AND CONDITIONS" in text


def test_every_picture_the_readme_shows_is_in_the_repo() -> None:
    root = EXAMPLES.parent
    readme = (root / "README.md").read_text(encoding="utf-8")
    pictures = re.findall(r"!\[[^\]]+\]\(([^)]+\.png)\)", readme)
    assert len(pictures) == 11
    for picture in pictures:
        assert (root / picture).is_file(), picture
