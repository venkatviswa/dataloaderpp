"""INT-135: `dlpp fake` makes up rows for one object from the schema saved on this
computer and stores them as a workspace table. Nothing is sent to any org and nothing is
loaded. The describe is synthetic."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

import dataloaderpp.bootstrap as bootstrap
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.registry import ExpectedType
from dataloaderpp.core.schema import ObjectDescribe, SchemaNotCachedError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from tests.unit._workbench import Workbench
from tests.unit.test_fake_data import contact, typed

SCOPE = ["--workspace", "Accounts", "--client", "Northwind"]


class Cli:
    def __init__(self, bench: Workbench, capsys: pytest.CaptureFixture[str]) -> None:
        self.bench = bench
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(bench.tmp / "data")}
        family = bench.registry.create_family(bench.cid, "Sales")
        self.environment = bench.registry.create_environment(family.id, "UAT", ExpectedType.SANDBOX)
        self.describes: dict[str, ObjectDescribe] = {"contact": contact()}
        self.bound = True
        self.asked: list[str] = []

    def describe(self, name: str) -> ObjectDescribe:
        self.asked.append(name)
        try:
            return self.describes[name.lower()]
        except KeyError:
            raise SchemaNotCachedError from None

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, err = self.run("--json", *args)
        assert returned == code, (out, err)
        doc: dict[str, Any] = json.loads(out or err)
        return doc

    def fake(self, *args: str, code: int = 0) -> dict[str, Any]:
        return self.json("fake", "Contact", self.environment.id, *SCOPE, *args, code=code)

    def tables(self) -> int:
        return len(
            self.bench.workspaces.list_artifacts(self.bench.ws, active_client=self.bench.cid)
        )

    def table(self, artifact_id: str) -> pl.DataFrame:
        return self.bench.read(artifact_id).drop(LINEAGE_COLUMN)


@pytest.fixture
def cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Cli]:
    bench = Workbench(tmp_path)
    found = Cli(bench, capsys)

    def cached(environ: object, environment_id: str) -> object:
        assert environment_id == found.environment.id
        return SimpleNamespace(describe=found.describe) if found.bound else None

    monkeypatch.setattr(bootstrap, "cached_schema", cached)
    yield found
    bench.close()


def test_fake_stores_a_table_and_the_same_seed_makes_it_again(cli: Cli) -> None:
    before = cli.tables()
    first = cli.fake("--rows", "250", "--seed", "7")
    result = first["result"]
    assert first["ok"] is True
    assert result["rows"] == 250
    assert result["seed"] == 7
    assert result["locale"] == "en_US"
    assert result["object"] == "Contact"
    assert result["required_missing"] == []
    assert {"field": "Email", "kind": "email"} in result["filled"]
    assert {"field": "AccountId", "reason": "lookup", "required": False} in result["skipped"]
    assert cli.tables() == before + 2  # the CSV copy and its table
    again = cli.fake("--rows", "250", "--seed", "7")["result"]
    table = cli.table(result["table_artifact_id"])
    assert table.height == 250
    assert table.equals(cli.table(again["table_artifact_id"]))
    assert table["Email"].str.ends_with("@example.com").all()
    other = cli.fake("--rows", "250", "--seed", "8")["result"]
    assert not table.equals(cli.table(other["table_artifact_id"]))


def test_the_output_names_fields_but_holds_no_value(cli: Cli) -> None:
    code, out, _ = cli.run("fake", "Contact", cli.environment.id, *SCOPE, "--rows", "20")
    assert code == 0
    assert out.startswith("Made 20 rows for Contact in table ")
    assert "Nothing was loaded." in out
    doc = cli.fake("--rows", "20", "--seed", "3")
    values = cli.table(doc["result"]["table_artifact_id"])
    text = out + json.dumps(doc)
    for value in values["Email"].to_list() + values["LastName"].to_list():
        assert value not in text


def test_a_seed_is_drawn_and_printed_when_left_out(cli: Cli) -> None:
    result = cli.fake("--rows", "5")["result"]
    assert isinstance(result["seed"], int)
    assert 0 <= result["seed"] <= 2**31 - 1


def test_required_only_and_another_locale(cli: Cli) -> None:
    result = cli.fake("--rows", "5", "--seed", "1", "--required-only", "--locale", "de_DE")[
        "result"
    ]
    assert result["filled"] == [{"field": "LastName", "kind": "last_name"}]
    assert result["locale"] == "de_DE"


def test_a_required_field_left_empty_stores_the_table_and_exits_1(cli: Cli) -> None:
    cli.describes["contact"] = contact(
        typed("Region__c", "reference", nillable=False, reference_to=("Region__c",), custom=True)
    )
    before = cli.tables()
    doc = cli.fake("--rows", "5", "--seed", "1", code=ExitCode.FINDINGS)
    assert doc["ok"] is False
    assert doc["result"]["required_missing"] == ["Region__c"]
    assert cli.tables() == before + 2
    code, out, _ = cli.run("fake", "Contact", cli.environment.id, *SCOPE, "--rows", "5")
    assert code == ExitCode.FINDINGS
    assert "would fail: Region__c" in out


def test_an_object_not_saved_on_this_computer_is_refused_and_nothing_stored(cli: Cli) -> None:
    before = cli.tables()
    code, out, err = cli.run("--json", "fake", "Lead", cli.environment.id, *SCOPE, "--rows", "5")
    assert code != 0
    assert "schema_not_cached" in out + err
    assert "dlpp schema pull" in out + err
    assert cli.asked == ["Lead"]
    assert cli.tables() == before


def test_an_environment_never_connected_is_refused(cli: Cli) -> None:
    cli.bound = False
    before = cli.tables()
    code, out, err = cli.run("--json", "fake", "Contact", cli.environment.id, *SCOPE, "--rows", "5")
    assert code != 0
    assert "schema_not_cached" in out + err
    assert cli.tables() == before


@pytest.mark.parametrize("rows", ["0", "50001"])
def test_rows_outside_the_limits_are_refused(cli: Cli, rows: str) -> None:
    before = cli.tables()
    code, _, _ = cli.run("fake", "Contact", cli.environment.id, *SCOPE, "--rows", rows)
    assert code != 0
    assert cli.tables() == before
    assert cli.asked == []


def test_an_unknown_locale_is_refused_before_anything_is_read(cli: Cli) -> None:
    code, out, err = cli.run(
        "--json", "fake", "Contact", cli.environment.id, *SCOPE, "--rows", "5", "--locale", "xx"
    )
    assert code == ExitCode.USAGE
    assert "fake_data_request_invalid" in out + err
    assert cli.asked == []


def test_an_object_with_nothing_to_fill_is_refused_and_nothing_stored(cli: Cli) -> None:
    cli.describes["contact"] = ObjectDescribe(
        name="Contact", label="Contact", fields=(typed("Id", "id", createable=False),)
    )
    before = cli.tables()
    code, out, err = cli.run("--json", "fake", "Contact", cli.environment.id, *SCOPE, "--rows", "5")
    assert code == ExitCode.REFUSED
    assert "fake_data_nothing_to_fill" in out + err
    assert cli.tables() == before
