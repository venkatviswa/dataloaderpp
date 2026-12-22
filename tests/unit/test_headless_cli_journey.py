"""INT-049, AC-39: the whole load from the command line alone, step by step, with the
documented exit code at each step (CLI-11 to CLI-15, CLI-17).

It runs in the headless CI job, where PySide6 is not installed. A fake org stands in for
the Developer Edition: the delegated `sf` sign-in, the describe, /limits and sObject
Collections answers are made up, so nothing reaches Salesforce. The live run against a
real Developer Edition org is Venkat's.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.connectors.salesforce.schema import HttpReply
from dataloaderpp.core.bindings import VerifiedType
from tests.unit._reads_fakes import (
    BASE,
    SOURCE_ORG,
    TARGET_ORG,
    TARGET_USER,
    FakeOrgHttp,
    ReadOpener,
)
from tests.unit._signin_fakes import ACCESS_TOKEN, identity

OTHER_ORG = SOURCE_ORG  # a valid made-up org ID that isn't the one bound

OPENER = "dataloaderpp.bootstrap.default_session_opener"
TERMINAL = "dataloaderpp.cli.commands._shared.is_terminal"
ORG = ["Example Co", "Main", "Dev"]
SCOPE = ["--workspace", "Accounts load", "--client", "Example Co"]
ROWS = "Name,Legacy_Key\nAlder Works,QL-001\nBirch Supply,QL-002\n"
SDL = "Name=Name\nLegacy_Key=Legacy_Key__c\n"
SAVED = (
    {"id": "001000000000001AAA", "success": True, "errors": []},
    {"id": "001000000000002AAA", "success": True, "errors": []},
)


class LoadOrgHttp(FakeOrgHttp):
    """The fake org, also answering the one Collections write with both rows saved."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[tuple[str, str]] = []

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        if method == "GET":
            return super().send(method, path, body, headers=headers)
        self.writes.append((method, path))
        assert path.startswith(f"{BASE}/composite/sobjects")
        return HttpReply(200, json.dumps(list(SAVED)).encode())


class Journey:
    """Runs `dlpp` as a person would, one step at a time, keeping each step's exit code."""

    def __init__(self, tmp: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.tmp = tmp
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(tmp / "data")}
        self.codes: list[tuple[str, int]] = []

    def step(self, name: str, *args: str, code: int = ExitCode.SUCCESS) -> dict[str, Any]:
        returned = main(["--json", *args], environ=self.env)
        out = self.capsys.readouterr().out
        self.codes.append((name, returned))
        assert returned == code, f"{name}: {out}"
        assert ACCESS_TOKEN not in out
        doc: dict[str, Any] = json.loads(out)
        assert doc["exit_code"] == code
        return doc

    def file(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path


@pytest.fixture
def org(monkeypatch: pytest.MonkeyPatch) -> LoadOrgHttp:
    opener = ReadOpener()
    http = LoadOrgHttp()
    opener.http["target-dev"] = http
    opener.found["target-dev"] = identity(
        org_id=TARGET_ORG, user_id=TARGET_USER, verified_type=VerifiedType.DEVELOPER
    )
    monkeypatch.setattr(OPENER, lambda environ, redactor: opener)
    return http


@pytest.fixture
def journey(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Journey:
    return Journey(tmp_path, capsys)


def _approve(journey: Journey, plan_id: str, phrase: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(TERMINAL, lambda: True)
    monkeypatch.setattr("getpass.getuser", lambda: "synthetic.user")
    monkeypatch.setattr("sys.stdin", io.StringIO(phrase + "\n"))
    journey.step("plan approve", "plan", "approve", plan_id, *SCOPE)


def test_the_whole_load_runs_from_the_command_line(
    journey: Journey, org: LoadOrgHttp, monkeypatch: pytest.MonkeyPatch
) -> None:
    journey.step("client create", "client", "create", "Example Co")
    journey.step("env create", "env", "create", *ORG, "--type", "developer")
    journey.step(
        "workspace create", "workspace", "create", "Accounts load", "--client", "Example Co"
    )
    journey.step(
        "login", "login", *ORG, "--method", "sf-cli", "--alias", "target-dev",
        "--confirm-org", TARGET_ORG,
    )  # fmt: skip
    journey.step("verify", "verify", *ORG)
    source = journey.file("accounts.csv", ROWS)
    table = journey.step("import", "import", str(source), *SCOPE)["result"]["table_id"]
    mapping = journey.tmp / "accounts-mapping.json"
    journey.step(
        "mapping import", "mapping", "import", str(journey.file("accounts.sdl", SDL)),
        "--object", "Account", "--operation", "insert", "--out", str(mapping),
    )  # fmt: skip
    journey.step("validate", "validate", str(mapping), "--kind", "mapping")
    created = journey.step(
        "plan create", "plan", "create", *ORG, *SCOPE, "--table", table, "--mapping", str(mapping)
    )["result"]
    plan_id = created["plan"]["id"]
    assert created["approved"] is False
    assert org.writes == []
    journey.step("run before approval", "run", plan_id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert org.writes == []
    _approve(journey, plan_id, created["phrase"], monkeypatch)
    ran = journey.step("run", "run", plan_id, *SCOPE)["result"]
    assert (ran["state"], ran["rows"], ran["succeeded"], ran["failed"]) == ("Succeeded", 2, 2, 0)
    assert len(org.writes) == 1
    [job] = journey.step("job list", "job", "list", *SCOPE)["result"]["jobs"]
    assert job["state"] == "Succeeded"
    journey.step("job show", "job", "show", job["id"], *SCOPE)
    journey.step("run again", "run", plan_id, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert len(org.writes) == 1


def test_approving_needs_a_person_at_a_terminal(
    journey: Journey, org: LoadOrgHttp, monkeypatch: pytest.MonkeyPatch
) -> None:
    journey.step("client create", "client", "create", "Example Co")
    journey.step("env create", "env", "create", *ORG, "--type", "developer")
    journey.step(
        "workspace create", "workspace", "create", "Accounts load", "--client", "Example Co"
    )
    journey.step(
        "login", "login", *ORG, "--method", "sf-cli", "--alias", "target-dev",
        "--confirm-org", TARGET_ORG,
    )  # fmt: skip
    table = journey.step("import", "import", str(journey.file("a.csv", ROWS)), *SCOPE)
    mapping = journey.tmp / "m.json"
    journey.step(
        "mapping import", "mapping", "import", str(journey.file("a.sdl", SDL)),
        "--object", "Account", "--operation", "insert", "--out", str(mapping),
    )  # fmt: skip
    created = journey.step(
        "plan create", "plan", "create", *ORG, *SCOPE,
        "--table", table["result"]["table_id"], "--mapping", str(mapping),
    )["result"]  # fmt: skip
    monkeypatch.setattr(TERMINAL, lambda: False)
    journey.step(
        "plan approve", "plan", "approve", created["plan"]["id"], *SCOPE,
        code=ExitCode.APPROVAL_REQUIRED,
    )  # fmt: skip
    assert org.writes == []


def test_a_wrong_org_found_later_stops_with_exit_12(
    journey: Journey, org: LoadOrgHttp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The environment was bound to one org; signing in again reaches another."""
    opener = ReadOpener()
    opener.http["target-dev"] = org
    opener.found["target-dev"] = identity(
        org_id=TARGET_ORG, user_id=TARGET_USER, verified_type=VerifiedType.DEVELOPER
    )
    monkeypatch.setattr(OPENER, lambda environ, redactor: opener)
    journey.step("client create", "client", "create", "Example Co")
    journey.step("env create", "env", "create", *ORG, "--type", "developer")
    journey.step(
        "login", "login", *ORG, "--method", "sf-cli", "--alias", "target-dev",
        "--confirm-org", TARGET_ORG,
    )  # fmt: skip
    opener.found["target-dev"] = identity(
        org_id=OTHER_ORG, user_id=TARGET_USER, verified_type=VerifiedType.DEVELOPER
    )
    doc = journey.step("verify", "verify", *ORG, code=ExitCode.IDENTITY_MISMATCH)
    assert doc["ok"] is False
    assert org.writes == []


def test_a_confirm_org_that_does_not_match_saves_nothing(
    journey: Journey, org: LoadOrgHttp
) -> None:
    journey.step("client create", "client", "create", "Example Co")
    journey.step("env create", "env", "create", *ORG, "--type", "developer")
    journey.step(
        "login", "login", *ORG, "--method", "sf-cli", "--alias", "target-dev",
        "--confirm-org", OTHER_ORG, code=ExitCode.REFUSED,
    )  # fmt: skip
    journey.step("verify before any sign-in", "verify", *ORG, code=ExitCode.REFUSED)
    assert org.writes == []


#: Runs offline commands in a fresh interpreter and prints every GUI module then loaded.
_NO_GUI_PROBE = """
import sys
from dataloaderpp.cli.main import main
for args in (["--version"], ["--json", "client", "create", "Example Co"], ["--json", "client", "list"],
             ["--json", "workspace", "create", "Q4", "--unassigned"], ["--json", "workspace", "list", "--unassigned"]):
    code = main(args)
    if code:
        raise SystemExit(f"{args} exited {code}")
print(sorted(m for m in sys.modules if m.split(".")[0] == "PySide6" or m.startswith("dataloaderpp.ui")))
"""


def test_the_command_line_never_loads_the_gui(tmp_path: Path) -> None:
    """In every job, with or without PySide6 installed: the CLI loads no Qt and no ui code."""
    env = dict(os.environ)
    env["DLPP_DATA_DIR"] = str(tmp_path / "data")
    env.pop("QT_QPA_PLATFORM", None)
    done = subprocess.run(  # noqa: S603 - the running interpreter with our own probe
        [sys.executable, "-c", _NO_GUI_PROBE],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().splitlines()[-1] == "[]"
