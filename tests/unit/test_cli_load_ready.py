"""INT-149: `dlpp export --load-ready` checks a table against a saved mapping, offline, with
the org's saved schema, and writes only its ready rows as the CSV a load would send, with a
manifest beside it. Every name, key and value here is made up."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import dataloaderpp.bootstrap as bootstrap
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.exports import DATA_LOADER_NOTE
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.core.workspace import VolumeStatus
from tests.unit._workbench import Workbench
from tests.unit.test_load_ready import DESCRIBE, ROWS, _mapping
from tests.unit.test_masking_strategies import MemoryKeyring

SCOPE = ["--workspace", "Accounts", "--client", "Northwind"]


class Cli:
    def __init__(self, bench: Workbench, capsys: pytest.CaptureFixture[str]) -> None:
        self.bench = bench
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(bench.tmp / "data")}
        family = bench.registry.create_family(bench.cid, "Sales")
        self.environment = bench.registry.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
        self.bound = True
        source = bench.tmp / "people.csv"
        source.write_bytes(ROWS)
        self.table = bench.imports.import_csv(
            bench.ws, source, CsvOptions(), active_client=bench.cid
        ).table.id
        bench.mappings.save(bench.ws, _mapping(), active_client=bench.cid)
        self.out = bench.tmp / "out"
        self.out.mkdir()

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def args(self, *extra: str, table: str | None = None) -> list[str]:
        return [
            "export",
            table or self.table,
            str(self.out / "contacts.csv"),
            *SCOPE,
            "--load-ready",
            "--mapping",
            "contacts",
            "--env",
            self.environment.id,
            *extra,
        ]


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    bench = Workbench(tmp_path)
    found = Cli(bench, capsys)

    def cached(environ: object, environment_id: str) -> object:
        assert environment_id == found.environment.id
        return SimpleNamespace(describe=lambda name: DESCRIBE) if found.bound else None

    monkeypatch.setattr(bootstrap, "cached_schema", cached)
    yield found
    bench.close()


def test_writes_the_ready_rows_and_says_what_was_left_out(cli: Cli) -> None:
    code, out, err = cli.run(*cli.args())
    assert code == ExitCode.SUCCESS, err
    assert "Checked against mapping contacts version 1, Contact insert" in out
    assert f"Wrote 3 rows to {cli.out / 'contacts.csv'}" in out
    assert f"Left out 1 row that can't load, listed in {cli.out / 'contacts.manifest.json'}" in out
    assert "Use Bulk API" in out
    assert "real values" in err
    rows = list(csv.reader(io.StringIO((cli.out / "contacts.csv").read_text(encoding="utf-8"))))
    assert rows[0] == ["Legacy_Key__c", "FirstName", "Email", "ReportsTo.Legacy_Key__c"]
    assert len(rows) == 4
    assert "not-an-email" not in out + err


def test_json_carries_the_counts_and_the_data_loader_note(cli: Cli) -> None:
    code, out, err = cli.run("--json", *cli.args())
    assert code == ExitCode.SUCCESS, err
    result: dict[str, Any] = json.loads(out)["result"]
    assert result["load_ready"] is True
    assert result["rows"] == 3
    assert result["rows_left_out"] == 1
    assert result["data_loader_note"] == DATA_LOADER_NOTE
    assert result["warnings"] == ["unmasked"]


def test_every_row_blocked_exits_validation_blocked_with_nothing_written(cli: Cli) -> None:
    source = cli.bench.tmp / "bad.csv"
    source.write_bytes(b"Legacy_Key__c,FirstName,Email,Boss\nLR-7,Al,nope,\n")
    bad = cli.bench.imports.import_csv(
        cli.bench.ws, source, CsvOptions(), active_client=cli.bench.cid
    ).table.id
    code, _out, err = cli.run(*cli.args(table=bad))
    assert code == ExitCode.VALIDATION_BLOCKED
    assert "nothing ready to load" in err
    assert list(cli.out.iterdir()) == []


def test_a_schema_not_saved_is_refused(cli: Cli) -> None:
    cli.bound = False
    code, _, _ = cli.run(*cli.args())
    assert code == ExitCode.REFUSED
    assert list(cli.out.iterdir()) == []


@pytest.mark.parametrize(
    ("extra", "words"),
    [
        (["--format", "parquet"], "A load-ready file is CSV."),
    ],
)
def test_bad_combinations_are_usage_errors(cli: Cli, extra: list[str], words: str) -> None:
    code, _, err = cli.run(*cli.args(*extra))
    assert code == ExitCode.USAGE
    assert words in err


def test_load_ready_options_need_each_other(cli: Cli) -> None:
    target = str(cli.out / "plain.csv")
    code, _, err = cli.run("export", cli.table, target, *SCOPE, "--load-ready")
    assert code == ExitCode.USAGE
    assert "--load-ready needs --mapping and --env." in err
    code, _, err = cli.run("export", cli.table, target, *SCOPE, "--mapping", "contacts")
    assert code == ExitCode.USAGE
    assert "go with --load-ready" in err


class Encrypted:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


def test_a_strict_workspace_refuses_export_and_load_ready_of_an_unmasked_table(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INT-151: in a strict workspace `dlpp export` refuses a table that isn't an approved
    masked table, plain or load-ready, exits 11 and writes nothing."""
    monkeypatch.setattr(bootstrap, "OsVolumeProbe", Encrypted)
    keyring = MemoryKeyring()
    monkeypatch.setattr(bootstrap, "OsKeyringStore", lambda: keyring)
    assert cli.run("privacy", "strict", "on", *SCOPE[2:])[0] == 0
    plain = ["export", cli.table, str(cli.out / "plain.csv"), *SCOPE]
    for args in (plain, cli.args()):
        code, _, err = cli.run(*args)
        assert code == ExitCode.PRIVACY_GATE_BLOCKED, err
        assert "only an approved masked table can leave it" in err
    assert list(cli.out.iterdir()) == []
