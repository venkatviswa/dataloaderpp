"""INT-145, CLI-03: `dlpp privacy` scans, covers, masks and gates a table, approves the
masked table and sets strict privacy, through the same services as the Mask step.

The data is made up. Output names fields and counts and never a value (CLI-08), and the
masking key never leaves the keyring.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import dataloaderpp.bootstrap as bootstrap
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.workspace import VolumeStatus
from tests.unit._workbench import Workbench
from tests.unit.test_masking_strategies import CSV, POLICY_TOML, MemoryKeyring

SCOPE = ["--workspace", "Accounts", "--client", "Northwind"]
SOURCE_VALUES = ("Ann", "Bob", "ann@client.com", "bob@client.com", "S-111-A", "S-222-B", "LM-1")
FIXTURES = """
set_id = "ssn-test"
subtype = "US SSN test values"
approved = true
values = ["900-00-0001", "900-00-0002"]
"""


class Volume:
    """The disk check, encrypted unless a test says otherwise (INT-147)."""

    def __init__(self) -> None:
        self.status = VolumeStatus.ENCRYPTED

    def check(self, folder: Path) -> VolumeStatus:
        return self.status


class Cli:
    def __init__(self, bench: Workbench, capsys: pytest.CaptureFixture[str]) -> None:
        self.bench = bench
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(bench.tmp / "data")}
        source = bench.tmp / "contacts.csv"
        source.write_bytes(CSV)
        self.table = bench.imports.import_csv(
            bench.ws, source, CsvOptions(), active_client=bench.cid
        ).table.id
        self.policy = bench.tmp / "policy.toml"
        self.policy.write_text(POLICY_TOML, encoding="utf-8")
        self.fixtures = bench.tmp / "ssn.toml"
        self.fixtures.write_text(FIXTURES, encoding="utf-8")
        self.keyring = MemoryKeyring()
        self.volume = Volume()

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, err = self.run("--json", *args)
        assert returned == code, (out, err)
        doc: dict[str, Any] = json.loads(out or err)
        return doc

    def key(self) -> None:
        self.json("privacy", "key", "create", "--policy", str(self.policy), "--client", "Northwind")

    def covered(self) -> str:
        result = self.json(
            "privacy",
            "coverage",
            self.table,
            "--policy",
            str(self.policy),
            "--object",
            "Contact",
            *SCOPE,
        )["result"]
        coverage: str = result["coverage_id"]
        return coverage

    def masked(self, coverage: str) -> str:
        result = self.json(
            "privacy",
            "mask",
            self.table,
            "--policy",
            str(self.policy),
            "--object",
            "Contact",
            "--coverage",
            coverage,
            "--fixtures",
            str(self.fixtures),
            *SCOPE,
        )["result"]
        masked: str = result["masked_table_id"]
        return masked


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    bench = Workbench(tmp_path)
    found = Cli(bench, capsys)
    monkeypatch.setattr(bootstrap, "OsKeyringStore", lambda: found.keyring)
    monkeypatch.setattr(bootstrap, "OsVolumeProbe", lambda: found.volume)
    yield found
    bench.close()


def _no_values(text: str) -> None:
    for value in SOURCE_VALUES:
        assert value not in text


def test_scan_cover_mask_gate_and_approve_from_the_command_line(cli: Cli) -> None:
    cli.key()
    scan = cli.json("privacy", "scan", cli.table, *SCOPE)["result"]
    assert scan["rows"] == 2
    assert {f["field"]: f["category"] for f in scan["flagged"]}["Email"] == "email"
    assert "evidence" not in json.dumps(scan)

    coverage = cli.json(
        "privacy",
        "coverage",
        cli.table,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--scan",
        scan["scan_id"],
        *SCOPE,
    )["result"]
    assert coverage["passed"] is True
    assert {f["field"]: f["strategy"] for f in coverage["fields"]}["Notes__c"] == "drop"

    mask = cli.json(
        "privacy",
        "mask",
        cli.table,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--coverage",
        coverage["coverage_id"],
        "--fixtures",
        str(cli.fixtures),
        *SCOPE,
    )["result"]
    assert mask["rows"] == 2
    assert mask["dropped"] == ["Notes__c"]
    assert mask["gate_state"] == "masked_unverified"
    masked = mask["masked_table_id"]
    frame = cli.bench.read(masked)
    assert "Notes__c" not in frame.columns
    assert not set(frame["Email"].to_list()) & {"ann@client.com", "bob@client.com"}

    status = cli.json("privacy", "status", masked, "--policy", str(cli.policy), *SCOPE)
    assert status["result"]["state"] == "masked_unverified"

    gate = cli.json(
        "privacy",
        "gate",
        masked,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--coverage",
        coverage["coverage_id"],
        "--fixtures",
        str(cli.fixtures),
        *SCOPE,
    )["result"]
    assert gate["state"] == "verified"
    review = [f for f in gate["findings"] if f["severity"] == "review"]
    approve = [
        "privacy",
        "approve",
        gate["gate_report_id"],
        "--policy",
        str(cli.policy),
        "--reviewer",
        "QA reviewer",
        *SCOPE,
    ]
    if review:
        refused = cli.json(*approve, code=ExitCode.REFUSED)
        assert refused["error"] == "privacy_gate_review_required"
        approve.append("--reviewed")
    approved = cli.json(*approve)["result"]
    assert approved["masked_table_id"] == masked
    assert approved["state"] == "masked_approved"

    status = cli.json("privacy", "status", masked, "--policy", str(cli.policy), *SCOPE)
    assert status["result"]["state"] == "masked_approved"


def test_the_text_output_names_fields_and_counts_never_a_value(cli: Cli) -> None:
    cli.key()
    texts = []
    for args in (
        ("privacy", "scan", cli.table, *SCOPE),
        (
            "privacy",
            "coverage",
            cli.table,
            "--policy",
            str(cli.policy),
            "--object",
            "Contact",
            *SCOPE,
        ),
    ):
        code, out, err = cli.run(*args)
        assert code == 0, err
        texts.append(out)
    coverage = cli.covered()
    code, out, err = cli.run(
        "privacy",
        "mask",
        cli.table,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--coverage",
        coverage,
        "--fixtures",
        str(cli.fixtures),
        *SCOPE,
    )
    assert code == 0, err
    texts.append(out)
    assert texts[0].startswith("Scanned 2 rows in 6 fields:")
    assert "Redacted evidence is kept in the stored scan" in texts[0]
    assert texts[2].startswith("Masked 2 rows into table ")
    assert "Run `dlpp privacy gate`" in texts[2]
    _no_values("\n".join(texts))


def test_a_field_the_policy_leaves_out_blocks_coverage_with_exit_1(cli: Cli) -> None:
    cli.policy.write_text(
        POLICY_TOML.replace('unknown_field_action = "drop"', 'unknown_field_action = "block"'),
        encoding="utf-8",
    )
    doc = cli.json(
        "privacy",
        "coverage",
        cli.table,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        *SCOPE,
        code=ExitCode.FINDINGS,
    )
    assert doc["ok"] is False
    assert doc["result"]["passed"] is False
    assert any(f["field"] == "Notes__c" for f in doc["result"]["findings"])


def test_masking_without_the_clients_key_refuses(cli: Cli) -> None:
    coverage = cli.covered()
    doc = cli.json(
        "privacy",
        "mask",
        cli.table,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--coverage",
        coverage,
        "--fixtures",
        str(cli.fixtures),
        *SCOPE,
        code=ExitCode.REFUSED,
    )
    assert doc["error"] == "privacy_mask_key_missing"


def test_a_key_is_made_once_and_never_printed(cli: Cli) -> None:
    code, out, err = cli.run(
        "privacy", "key", "create", "--policy", str(cli.policy), "--client", "Northwind"
    )
    assert code == 0, err
    assert "namespace acme-q4-qa-v1" in out
    secrets = list(cli.keyring.items.values())
    assert len(secrets) == 1
    assert secrets[0] not in out
    again = cli.json(
        "privacy",
        "key",
        "create",
        "--policy",
        str(cli.policy),
        "--client",
        "Northwind",
        code=ExitCode.REFUSED,
    )
    assert again["error"] == "privacy_mask_key_exists"


def test_a_gate_on_a_table_that_isnt_masked_refuses(cli: Cli) -> None:
    coverage = cli.covered()
    doc = cli.json(
        "privacy",
        "gate",
        cli.table,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--coverage",
        coverage,
        *SCOPE,
        code=ExitCode.REFUSED,
    )
    assert doc["error"] == "privacy_gate_input"


def test_strict_privacy_for_a_client_and_for_one_workspace(cli: Cli) -> None:
    on = cli.json("privacy", "strict", "on", "--client", "Northwind")["result"]
    assert on["strict_privacy"] is True
    assert cli.bench.registry.get_client(cli.bench.cid).strict_privacy is True

    code, out, _ = cli.run(
        "privacy", "strict", "off", "--client", "Northwind", "--workspace", "Accounts"
    )
    assert code == 0
    assert "The client's own setting is on, so the workspace stays strict." in out

    cli.json("privacy", "strict", "off", "--client", "Northwind")
    ws = cli.json("privacy", "strict", "on", "--client", "Northwind", "--workspace", "Accounts")[
        "result"
    ]
    assert ws == {
        "workspace_id": cli.bench.ws,
        "strict_privacy": True,
        "client_strict_privacy": False,
    }
    found = cli.bench.workspaces.get(cli.bench.ws, active_client=cli.bench.cid)
    assert found.strict_privacy is True


def test_strict_privacy_is_refused_on_a_disk_not_confirmed_encrypted(cli: Cli) -> None:
    """INT-147, ENC-01: unknown counts as not encrypted, and nothing is changed."""
    cli.volume.status = VolumeStatus.UNKNOWN
    doc = cli.json(
        "privacy",
        "strict",
        "on",
        "--client",
        "Northwind",
        "--workspace",
        "Accounts",
        code=ExitCode.REFUSED,
    )
    assert doc["error"] == "strict_volume_not_encrypted"
    found = cli.bench.workspaces.get(cli.bench.ws, active_client=cli.bench.cid)
    assert found.strict_privacy is False


def test_scan_labels_need_both_object_and_environment(cli: Cli) -> None:
    code, _, err = cli.run("privacy", "scan", cli.table, *SCOPE, "--object", "Contact")
    assert code == ExitCode.USAGE
    assert "--object and --env together" in err


def test_a_draft_policy_masks_and_gates_but_cannot_approve(cli: Cli) -> None:
    cli.policy.write_text('mode = "draft"\n' + POLICY_TOML, encoding="utf-8")
    cli.key()
    masked = cli.masked(cli.covered())
    gate = cli.json(
        "privacy",
        "gate",
        masked,
        "--policy",
        str(cli.policy),
        "--object",
        "Contact",
        "--coverage",
        cli.covered(),
        "--fixtures",
        str(cli.fixtures),
        *SCOPE,
    )["result"]
    assert gate["state"] == "verified"
    refused = cli.json(
        "privacy",
        "approve",
        gate["gate_report_id"],
        "--policy",
        str(cli.policy),
        "--reviewer",
        "QA reviewer",
        "--reviewed",
        *SCOPE,
        code=ExitCode.REFUSED,
    )
    assert refused["error"] == "privacy_gate_draft_policy"
    assert 'set mode = "strict_sandbox"' in refused["message"]


def test_starters_are_listed_and_copied_never_over_a_file(cli: Cli) -> None:
    listed = cli.json("privacy", "starter", "list")["result"]["starters"]
    assert [s["name"] for s in listed] == [
        "general-crm",
        "healthcare",
        "financial-services",
        "insurance",
        "public-sector",
    ]
    code, out, _ = cli.run("privacy", "starter", "list")
    assert code == 0
    assert out.startswith("5 starter policies, each a draft until you review it:")

    target = cli.bench.tmp / "health.toml"
    copied = cli.json(
        "privacy", "starter", "copy", "healthcare", str(target), "--namespace", "example-q1-v1"
    )["result"]
    assert copied["mode"] == "draft"
    assert copied["identity_namespace"] == "example-q1-v1"
    assert 'identity_namespace = "example-q1-v1"' in target.read_text(encoding="utf-8")
    before = target.read_bytes()
    again = cli.json(
        "privacy", "starter", "copy", "general-crm", str(target), code=ExitCode.REFUSED
    )
    assert again["error"] == "privacy_starter_target_exists"
    assert target.read_bytes() == before
    unknown = cli.json(
        "privacy",
        "starter",
        "copy",
        "retail",
        str(cli.bench.tmp / "r.toml"),
        code=ExitCode.USAGE,
    )
    assert unknown["error"] == "privacy_starter_not_found"
