"""INT-029: `dlpp mapping import` (VAL-09, VAL-10, CLI-07, CLI-08, CLI-15)."""

import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.mapping import parse_mapping
from tests.unit._xlsx import workbook

SDL = 'Name=Name\n"Aerospace"=Industry\n'


class Cli:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.tmp = tmp_path
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, _ = self.run("--json", *args)
        assert returned == code, out
        doc: dict[str, Any] = json.loads(out)
        return doc

    def file(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(tmp_path, capsys)


def _args(source: Path, out: Path, *extra: str) -> list[str]:
    return [
        "mapping",
        "import",
        str(source),
        "--object",
        "Account",
        "--operation",
        "insert",
        "--out",
        str(out),
        *extra,
    ]


def test_an_sdl_file_becomes_a_mapping_file(cli: Cli) -> None:
    source = cli.file("accounts.sdl", SDL)
    out = cli.tmp / "mapping.json"
    code, stdout, _ = cli.run(*_args(source, out))
    assert code == ExitCode.SUCCESS
    mapping = parse_mapping(out.read_bytes())
    assert mapping.mapping_id == "account-insert"
    assert [f.target for f in mapping.fields] == ["Name", "Industry"]
    assert "2 fields" in stdout
    assert str(out) in stdout
    assert "Aerospace" not in stdout


def test_json_output(cli: Cli) -> None:
    source = cli.file("accounts.sdl", SDL + "Broken line\n")
    out = cli.tmp / "mapping.json"
    doc = cli.json(*_args(source, out, "--mapping-id", "my-map"), code=ExitCode.FINDINGS)
    assert doc["ok"] is False
    assert doc["error"] == "findings"
    assert doc["result"] == {
        "out": str(out),
        "written": True,
        "mapping_id": "my-map",
        "fields": 2,
        "skipped_rows": 0,
        "problems": [{"line": 3, "code": "line_invalid"}],
    }
    assert out.exists()


def test_problems_are_listed_by_code_and_line(cli: Cli) -> None:
    source = cli.file("accounts.sdl", "Name=Name\nPhone=Phone, Fax\n")
    code, stdout, _ = cli.run(*_args(source, cli.tmp / "m.json"))
    assert code == ExitCode.FINDINGS
    assert "line 2: columns_to_many_fields" in stdout


def test_nothing_importable_writes_nothing(cli: Cli) -> None:
    source = cli.file("accounts.sdl", "Broken\n")
    out = cli.tmp / "m.json"
    doc = cli.json(*_args(source, out), code=ExitCode.FINDINGS)
    assert doc["result"]["written"] is False
    assert doc["result"]["fields"] == 0
    assert not out.exists()


def test_an_existing_file_is_never_overwritten(cli: Cli) -> None:
    source = cli.file("accounts.sdl", SDL)
    out = cli.file("m.json", "keep me")
    doc = cli.json(*_args(source, out), code=ExitCode.REFUSED)
    assert doc["error"] == "mapping_out_exists"
    assert out.read_text(encoding="utf-8") == "keep me"


def test_export_direction(cli: Cli) -> None:
    source = cli.file("extract.sdl", "Id=account_id\n")
    out = cli.tmp / "m.json"
    code, _, _ = cli.run(*_args(source, out, "--direction", "export"))
    assert code == ExitCode.SUCCESS
    assert parse_mapping(out.read_bytes()).fields[0].source == "account_id"


def test_upsert_needs_the_external_id_field(cli: Cli) -> None:
    source = cli.file("a.sdl", "Key=Legacy_Key__c\n")
    out = cli.tmp / "m.json"
    args = _args(source, out)
    args[args.index("insert")] = "upsert"
    assert cli.json(*args, code=ExitCode.REFUSED)["error"] == "contract_invalid"
    doc = cli.json(*args, "--external-id-field", "Legacy_Key__c")
    assert doc["result"]["mapping_id"] == "account-upsert"
    assert parse_mapping(out.read_bytes()).external_id_field == "Legacy_Key__c"


def test_a_workbook_by_its_suffix(cli: Cli) -> None:
    source = workbook(
        cli.tmp / "map.xlsx",
        [
            (
                "Map",
                [
                    ["Source Column", "Target Object", "Target Field"],
                    ["Name", "Account", "Name"],
                    ["Subject", "Case", "Subject"],
                ],
            )
        ],
    )
    out = cli.tmp / "m.json"
    doc = cli.json(*_args(source, out))
    assert doc["result"]["fields"] == 1
    assert doc["result"]["skipped_rows"] == 1


def test_a_workbook_with_a_header_map_and_a_sheet(cli: Cli) -> None:
    source = workbook(
        cli.tmp / "map.xlsx",
        [("Readme", [["x"]]), ("Map", [["Col", "Fld"], ["Name", "Name"]])],
    )
    headers = cli.file("headers.json", json.dumps({"source_column": "Col", "target_field": "Fld"}))
    out = cli.tmp / "m.json"
    doc = cli.json(*_args(source, out, "--sheet", "Map", "--headers", str(headers)))
    assert doc["result"]["fields"] == 1


def test_missing_headers_refuse(cli: Cli) -> None:
    source = workbook(cli.tmp / "map.xlsx", [("Map", [["Col", "Fld"], ["Name", "Name"]])])
    doc = cli.json(*_args(source, cli.tmp / "m.json"), code=ExitCode.REFUSED)
    assert doc["error"] == "mapping_headers_missing"


def test_an_explicit_format_wins_over_the_suffix(cli: Cli) -> None:
    source = cli.file("mapping.txt", SDL)
    out = cli.tmp / "m.json"
    code, _, _ = cli.run(*_args(source, out, "--format", "sdl"))
    assert code == ExitCode.SUCCESS


def test_an_unknown_suffix_needs_a_format(cli: Cli) -> None:
    source = cli.file("mapping.txt", SDL)
    code, _, _ = cli.run(*_args(source, cli.tmp / "m.json"))
    assert code == ExitCode.USAGE


def test_a_bad_header_map_refuses(cli: Cli) -> None:
    source = workbook(cli.tmp / "map.xlsx", [("Map", [["Col", "Fld"], ["Name", "Name"]])])
    headers = cli.file("headers.json", "{not json")
    doc = cli.json(
        *_args(source, cli.tmp / "m.json", "--headers", str(headers)), code=ExitCode.REFUSED
    )
    assert doc["error"] == "contract_invalid"


def test_a_too_large_sdl_refuses(cli: Cli) -> None:
    source = cli.tmp / "big.sdl"
    source.write_bytes(b"#" * (1024 * 1024 + 1))
    doc = cli.json(*_args(source, cli.tmp / "m.json"), code=ExitCode.REFUSED)
    assert doc["error"] == "mapping_too_large"


def test_the_written_file_is_valid_for_dlpp_validate(cli: Cli) -> None:
    source = cli.file("accounts.sdl", SDL)
    out = cli.tmp / "m.json"
    cli.run(*_args(source, out))
    code, _, _ = cli.run("validate", str(out), "--kind", "mapping")
    assert code == ExitCode.SUCCESS


def test_a_file_that_appears_while_importing_is_not_replaced(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = cli.file("accounts.sdl", SDL)
    out = cli.tmp / "m.json"

    def raced(src: object, dst: object) -> None:
        raise FileExistsError

    monkeypatch.setattr("dataloaderpp.cli.commands.mapping.os.link", raced)
    doc = cli.json(*_args(source, out), code=ExitCode.REFUSED)
    assert doc["error"] == "mapping_out_exists"
    assert not out.exists()
    assert list(cli.tmp.glob(".*partial")) == []
