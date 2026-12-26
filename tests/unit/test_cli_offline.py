"""INT-050: the offline commands (CLI-02, CLI-07, CLI-15): `dlpp import`, `profile`,
`recipe run`, `validate`, `diff` and `export`, in text and `--json`."""

import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.bootstrap import workspace_services
from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES

CSV = "Id,Name,Region,Amount\n001, Ann ,East,10\n002,Bob,,20\n003,Cy,West,x\n"
SCOPE = ["--workspace", "Q4", "--client", "Acme"]

CLEAN = {
    "schema_version": 1,
    "recipe_id": "accounts-clean",
    "name": "Accounts clean",
    "steps": [
        {"id": "trim-names", "op": "trim", "version": 1, "columns": ["Name"]},
        {
            "id": "fill-region",
            "op": "fill_null",
            "version": 1,
            "columns": ["Region"],
            "value": "None",
        },
    ],
}


def _recipe(tmp_path: Path, data: dict[str, Any], name: str = "recipe.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _cast(on_error: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "recipe_id": "cast-amount",
        "name": "Cast amount",
        "steps": [
            {
                "id": "amount-number",
                "op": "cast",
                "version": 1,
                "columns": ["Amount"],
                "to": "integer",
                "on_error": on_error,
            }
        ],
    }


class Cli:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.tmp = tmp_path
        self.capsys = capsys
        self.env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
        assert main(["client", "create", "Acme"], environ=self.env) == 0
        assert main(["client", "create", "Globex"], environ=self.env) == 0
        assert main(["workspace", "create", "Q4", "--client", "Acme"], environ=self.env) == 0
        self.csv = tmp_path / "accounts.csv"
        self.csv.write_text(CSV, encoding="utf-8")
        capsys.readouterr()

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(list(args), environ=self.env)
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def json(self, *args: str, code: int = 0) -> dict[str, Any]:
        returned, out, _ = self.run("--json", *args)
        assert returned == code, out
        doc: dict[str, Any] = json.loads(out)
        return doc

    def result(self, *args: str) -> dict[str, Any]:
        doc = self.json(*args)
        assert doc["ok"] is True
        result: dict[str, Any] = doc["result"]
        return result

    def imported(self) -> dict[str, Any]:
        return self.result("import", str(self.csv), *SCOPE, "--skip-malformed")

    def artifacts(self) -> int:
        with workspace_services(self.env) as (registry, workspaces):
            client = next(c for c in registry.list_clients() if c.display_name == "Acme")
            (workspace,) = workspaces.list(client.id)
            return len(workspaces.list_artifacts(workspace.id, active_client=client.id))


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(tmp_path, capsys)


# import


def test_import_in_json(cli: Cli) -> None:
    result = cli.imported()
    assert result["rows"] == 3
    assert result["columns"] == ["Id", "Name", "Region", "Amount"]
    assert result["table_id"].startswith("art_")
    assert result["source_id"].startswith("art_")
    assert result["dataset_id"]
    assert len(result["table_sha256"]) == 64
    assert result["rejected"] == []
    assert result["format"] == "csv"


def test_import_in_text(cli: Cli) -> None:
    code, out, _ = cli.run("import", str(cli.csv), *SCOPE)
    assert code == 0
    assert "3 rows" in out
    assert "4 columns" in out
    assert "art_" in out


def test_import_options_are_passed_on(cli: Cli, tmp_path: Path) -> None:
    semi = tmp_path / "semi.csv"
    semi.write_text("1;Ann\n2;Bob\n", encoding="utf-8")
    result = cli.result("import", str(semi), *SCOPE, "--delimiter", ";", "--no-header")
    assert result["rows"] == 2
    assert len(result["columns"]) == 2


def test_import_cp1252(cli: Cli, tmp_path: Path) -> None:
    source = tmp_path / "excel.csv"
    source.write_bytes("Name;Price\n\u201cAnn\u201d;\u20ac5\n".encode("cp1252"))
    result = cli.result("import", str(source), *SCOPE, "--encoding", "cp1252")
    assert result["rows"] == 1
    assert result["delimiter"]["used"] == ";"
    code, _, err = cli.run("import", str(source), *SCOPE)
    assert code == ExitCode.REFUSED
    assert "cp1252" in err


def test_encoding_help_lists_cp1252(cli: Cli) -> None:
    code, out, _ = cli.run("import", "--help")
    assert code == 0
    assert "cp1252" in out


def test_malformed_lines_refuse_unless_skipped(cli: Cli, tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text('Id,Name\n1,Ann\n2,"Bob\n3,Cy\n', encoding="utf-8")
    doc = cli.json("import", str(bad), *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "csv_malformed"
    result = cli.result("import", str(bad), *SCOPE, "--skip-malformed")
    assert result["rejected"]
    assert all(set(r) == {"line", "reason"} for r in result["rejected"])


@pytest.mark.parametrize(
    ("delimiter", "name"),
    [("|", "pipe"), ("\t", "tab"), (";", "semicolon"), ("~", "tilde"), ("^", "caret")],
)
def test_import_guesses_the_delimiter(cli: Cli, tmp_path: Path, delimiter: str, name: str) -> None:
    source = tmp_path / "guess.csv"
    source.write_text(f"Id{delimiter}Name\n001{delimiter}Ann\n002{delimiter}Bo\n", encoding="utf-8")
    result = cli.result("import", str(source), *SCOPE)
    assert result["columns"] == ["Id", "Name"]
    assert result["delimiter"] == {"used": delimiter, "guessed": True, "consistent": True}
    code, out, _ = cli.run("import", str(source), *SCOPE)
    assert code == 0
    assert f"Delimiter: {name}, guessed from the first 3 lines; --delimiter changes it" in out


def test_comma_file_is_guessed_as_comma(cli: Cli) -> None:
    result = cli.result("import", str(cli.csv), *SCOPE, "--skip-malformed")
    assert result["delimiter"] == {"used": ",", "guessed": True, "consistent": True}
    code, out, _ = cli.run("import", str(cli.csv), *SCOPE, "--delimiter", "auto")
    assert code == 0
    assert "Delimiter: comma, guessed" in out


def test_typed_delimiter_overrides_the_guess(cli: Cli, tmp_path: Path) -> None:
    source = tmp_path / "pipes.csv"
    source.write_text("Id|Name\n001|Ann\n", encoding="utf-8")
    result = cli.result("import", str(source), *SCOPE, "--delimiter", ",")
    assert result["columns"] == ["Id|Name"]
    assert result["delimiter"] == {"used": ",", "guessed": False, "consistent": None}
    code, out, _ = cli.run("import", str(source), *SCOPE, "--delimiter", "#")
    assert code == 0
    assert "Delimiter: #" in out
    assert "guessed" not in out


def test_disagreeing_lines_are_reported(cli: Cli, tmp_path: Path) -> None:
    source = tmp_path / "ragged.csv"
    source.write_text("a|b|c\n1|2|3\n4|5\n", encoding="utf-8")
    doc = cli.json("import", str(source), *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "csv_malformed"
    result = cli.result("import", str(source), *SCOPE, "--skip-malformed")
    assert result["delimiter"] == {"used": "|", "guessed": True, "consistent": False}
    code, out, _ = cli.run("import", str(source), *SCOPE, "--skip-malformed")
    assert code == 0
    assert "lines split differently; check the table or give --delimiter" in out


def _parquet(tmp_path: Path, name: str = "accounts.parquet") -> Path:
    import polars as pl

    path = tmp_path / name
    pl.DataFrame({"Id": ["001", "002"], "Amount": [1.5, None]}).write_parquet(path)
    return path


def test_import_a_parquet_file(cli: Cli, tmp_path: Path) -> None:
    result = cli.result("import", str(_parquet(tmp_path)), *SCOPE)
    assert result["format"] == "parquet"
    assert result["rows"] == 2
    assert result["columns"] == ["Id", "Amount"]
    assert result["rejected"] == []
    assert "delimiter" not in result
    assert cli.artifacts() == 2
    code, out, _ = cli.run("import", str(_parquet(tmp_path, "A.PARQUET")), *SCOPE)
    assert code == 0
    assert "Imported 2 rows and 2 columns as table art_" in out


@pytest.mark.parametrize(
    ("option", "message"),
    [
        (["--delimiter", ";"], "CSV files only"),
        (["--skip-malformed"], "CSV files only"),
        (["--sheet", "S"], "workbooks only"),
        (["--no-header"], "--no-header doesn't apply to Parquet files"),
    ],
)
def test_options_with_a_parquet_file_are_refused(
    cli: Cli, tmp_path: Path, option: list[str], message: str
) -> None:
    code, _, err = cli.run("import", str(_parquet(tmp_path)), *SCOPE, *option)
    assert code == ExitCode.USAGE
    assert message in err
    assert cli.artifacts() == 0


def test_a_bad_parquet_file_is_refused(cli: Cli, tmp_path: Path) -> None:
    bad = tmp_path / "bad.parquet"
    bad.write_bytes(b"PAR1 nothing here")
    doc = cli.json("import", str(bad), *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "parquet_invalid"
    assert cli.artifacts() == 0


def _book(tmp_path: Path, name: str = "book.xlsx") -> Path:
    from tests.unit._xlsx import workbook

    return workbook(
        tmp_path / name,
        [("Notes", [["Note"], ["n"]]), ("Accounts", [["Id", "Name"], ["001", "Ann"]])],
        hidden=["Notes"],
    )


@pytest.mark.parametrize("suffix", [".xlsx", ".xlsm"])
def test_import_a_workbook_in_json(cli: Cli, tmp_path: Path, suffix: str) -> None:
    result = cli.result("import", str(_book(tmp_path, f"book{suffix}")), *SCOPE)
    assert result["format"] == "xlsx"
    assert result["sheet"] == {"number": 2, "name": "Accounts"}
    assert result["rows"] == 1
    assert result["columns"] == ["Id", "Name"]
    assert result["rejected"] == []
    assert cli.artifacts() == 2


def test_import_a_workbook_in_text_with_sheet_options(cli: Cli, tmp_path: Path) -> None:
    book = _book(tmp_path)
    code, out, _ = cli.run("import", str(book), *SCOPE, "--sheet", "Notes")
    assert code == 0
    assert "1 row" in out
    assert "sheet 1" in out
    result = cli.result("import", str(book), *SCOPE, "--sheet-number", "2", "--no-header")
    assert result["rows"] == 2
    assert result["columns"] == ["column0", "column1"]


def test_missing_sheet_is_refused(cli: Cli, tmp_path: Path) -> None:
    doc = cli.json(
        "import", str(_book(tmp_path)), *SCOPE, "--sheet-number", "5", code=ExitCode.REFUSED
    )
    assert doc["error"] == "xlsx_sheet_not_found"
    assert "Accounts" not in json.dumps(doc)
    assert cli.artifacts() == 0


def test_old_excel_files_are_refused(cli: Cli, tmp_path: Path) -> None:
    book = tmp_path / "book.xls"
    book.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(512))
    code, _, err = cli.run("import", str(book), *SCOPE)
    assert code == ExitCode.USAGE
    assert ".xlsx" in err
    assert cli.artifacts() == 0


@pytest.mark.parametrize(
    "option",
    [["--delimiter", ";"], ["--quote", "'"], ["--encoding", "latin-1"], ["--skip-malformed"]],
)
def test_csv_options_with_a_workbook_are_refused(
    cli: Cli, tmp_path: Path, option: list[str]
) -> None:
    code, _, err = cli.run("import", str(_book(tmp_path)), *SCOPE, *option)
    assert code == ExitCode.USAGE
    assert "CSV files only" in err
    assert cli.artifacts() == 0


@pytest.mark.parametrize("option", [["--sheet", "Accounts"], ["--sheet-number", "1"]])
def test_sheet_options_with_a_csv_are_refused(cli: Cli, option: list[str]) -> None:
    code, _, err = cli.run("import", str(cli.csv), *SCOPE, *option)
    assert code == ExitCode.USAGE
    assert "workbooks only" in err
    assert cli.artifacts() == 0


def test_sheet_name_and_number_together_are_refused(cli: Cli, tmp_path: Path) -> None:
    code, _, err = cli.run(
        "import", str(_book(tmp_path)), *SCOPE, "--sheet", "Accounts", "--sheet-number", "2"
    )
    assert code == ExitCode.USAGE
    assert "--sheet" in err


def test_sheets_lists_a_workbook(cli: Cli, tmp_path: Path) -> None:
    result = cli.result("sheets", str(_book(tmp_path)))
    assert result["sheets"] == [
        {"number": 1, "name": "Notes", "visible": False},
        {"number": 2, "name": "Accounts", "visible": True},
    ]
    code, out, _ = cli.run("sheets", str(_book(tmp_path)))
    assert code == 0
    assert "1  Notes (hidden)" in out
    assert "2  Accounts" in out
    assert cli.artifacts() == 0


def test_sheets_refuses_a_file_that_is_not_a_workbook(cli: Cli) -> None:
    doc = cli.json("sheets", str(cli.csv), code=ExitCode.REFUSED)
    assert doc["error"] == "xlsx_invalid"


@pytest.mark.parametrize(
    "scope",
    [
        [],
        ["--workspace", "Q4"],
        ["--client", "Acme"],
        ["--workspace", "Q4", "--client", "Acme", "--unassigned"],
    ],
)
def test_every_data_command_needs_one_scope(cli: Cli, scope: list[str]) -> None:
    code, _, _ = cli.run("import", str(cli.csv), *scope)
    assert code == ExitCode.USAGE


def test_a_workspace_by_id_and_of_another_client(cli: Cli) -> None:
    with workspace_services(cli.env) as (registry, workspaces):
        client = next(c for c in registry.list_clients() if c.display_name == "Acme")
        (workspace,) = workspaces.list(client.id)
    assert cli.result("import", str(cli.csv), "--workspace", workspace.id, "--client", "Acme")
    doc = cli.json(
        "import",
        str(cli.csv),
        "--workspace",
        workspace.id,
        "--client",
        "Globex",
        code=ExitCode.REFUSED,
    )
    assert doc["ok"] is False


def test_a_missing_file_is_a_usage_error(cli: Cli, tmp_path: Path) -> None:
    code, _, _ = cli.run("import", str(tmp_path / "missing.csv"), *SCOPE)
    assert code == ExitCode.USAGE


# profile


def test_profile_shows_counts_and_no_values(cli: Cli) -> None:
    table = cli.imported()["table_id"]
    result = cli.result("profile", table, *SCOPE)
    assert result["table_id"] == table
    assert result["profile_id"].startswith("art_")
    assert result["rows"] == 3
    assert result["method"] == {"kind": "exact", "sample_size": None}
    names = [c["name"] for c in result["columns"]]
    assert names == ["Id", "Name", "Region", "Amount"]
    region = result["columns"][2]
    assert region["nulls"] == 1
    assert set(region) == {
        "name",
        "position",
        "inferred_type",
        "type_share",
        "nulls",
        "blanks",
        "distinct",
        "duplicates",
        "min_length",
        "max_length",
        "mean_length",
        "flags",
    }


def test_profile_text_and_a_non_table(cli: Cli) -> None:
    imported = cli.imported()
    code, out, _ = cli.run("profile", imported["table_id"], *SCOPE, "--sample-rows", "1000")
    assert code == 0
    assert "Region" in out
    doc = cli.json("profile", imported["source_id"], *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "profile_not_a_table"


# recipe run


def test_recipe_run_makes_a_new_table(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    result = cli.result("recipe", "run", str(_recipe(tmp_path, CLEAN)), table, *SCOPE)
    assert result["table_id"] != table
    assert result["recipe_id"] == "accounts-clean"
    assert len(result["recipe_sha256"]) == 64
    assert len(result["table_sha256"]) == 64
    assert (result["rows_in"], result["rows_out"]) == (3, 3)
    assert [s["step_id"] for s in result["steps"]] == ["trim-names", "fill-region"]
    assert result["steps"][0]["cells_changed"] == 1
    assert result["quarantines"] == []


def test_recipe_run_reports_quarantines_by_step(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    path = _recipe(tmp_path, _cast("quarantine"))
    result = cli.result("recipe", "run", str(path), table, *SCOPE)
    assert result["rows_out"] == 2
    (held,) = result["quarantines"]
    assert held["step_id"] == "amount-number"
    assert held["rows"] == 1
    assert held["artifact_id"].startswith("art_")


def test_a_blocked_recipe_exits_10(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    path = _recipe(tmp_path, _cast("block"))
    doc = cli.json("recipe", "run", str(path), table, *SCOPE, code=ExitCode.VALIDATION_BLOCKED)
    assert doc["error"] == "recipe_blocked"


def test_skip_needs_allow_skip(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    path = _recipe(tmp_path, _cast("skip"))
    doc = cli.json("recipe", "run", str(path), table, *SCOPE, code=ExitCode.APPROVAL_REQUIRED)
    assert doc["error"] == "transform_skip_not_authorized"
    result = cli.result("recipe", "run", str(path), table, *SCOPE, "--allow-skip")
    assert result["steps"][0]["rows_skipped"] == 1


def test_a_dry_run_stores_nothing(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    before = cli.artifacts()
    result = cli.result("recipe", "run", str(_recipe(tmp_path, CLEAN)), table, *SCOPE, "--dry-run")
    assert result["dry_run"] is True
    assert result["sample_rows"] == 3
    assert result["rows_out"] == 3
    assert "table_id" not in result
    assert cli.artifacts() == before


def test_recipe_run_text_and_bad_files(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    code, out, _ = cli.run("recipe", "run", str(_recipe(tmp_path, CLEAN)), table, *SCOPE)
    assert code == 0
    assert "trim-names" in out
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    doc = cli.json("recipe", "run", str(bad), table, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "contract_invalid"
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (MAX_RECIPE_BYTES + 1))
    doc = cli.json("recipe", "run", str(big), table, *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "recipe_too_large"


# validate


def test_validate_a_good_recipe(cli: Cli, tmp_path: Path) -> None:
    result = cli.result("validate", str(_recipe(tmp_path, CLEAN)))
    assert result == {
        "kind": "recipe",
        "valid": True,
        "recipe_id": "accounts-clean",
        "steps": 2,
        "sha256": result["sha256"],
        "problems": [],
    }
    code, out, _ = cli.run("validate", str(_recipe(tmp_path, CLEAN)), "--kind", "recipe")
    assert code == 0
    assert "valid" in out.lower()


def test_validate_a_bad_recipe_exits_1(cli: Cli, tmp_path: Path) -> None:
    bad = json.loads(json.dumps(CLEAN))
    del bad["name"]
    doc = cli.json("validate", str(_recipe(tmp_path, bad)), code=ExitCode.FINDINGS)
    assert doc["ok"] is False
    assert doc["exit_code"] == 1
    assert doc["error"] == "findings"
    assert doc["result"]["valid"] is False
    assert {"loc": ["name"], "type": "missing"} in doc["result"]["problems"]
    code, out, _ = cli.run("validate", str(_recipe(tmp_path, bad)))
    assert code == ExitCode.FINDINGS
    assert "name" in out


def test_validate_refuses_a_huge_file_and_an_unknown_kind(cli: Cli, tmp_path: Path) -> None:
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (MAX_RECIPE_BYTES + 1))
    assert cli.run("validate", str(big))[0] == ExitCode.REFUSED
    assert (
        cli.run("validate", str(_recipe(tmp_path, CLEAN)), "--kind", "policy")[0] == ExitCode.USAGE
    )


MAPPINGS = Path(__file__).resolve().parents[1] / "fixtures" / "mapping"


def test_validate_a_good_mapping(cli: Cli) -> None:
    result = cli.result("validate", str(MAPPINGS / "account-insert.json"), "--kind", "mapping")
    assert result == {
        "kind": "mapping",
        "valid": True,
        "mapping_id": "account-insert",
        "fields": 4,
        "sha256": result["sha256"],
        "problems": [],
    }
    code, out, _ = cli.run("validate", str(MAPPINGS / "account-upsert.json"), "--kind", "mapping")
    assert code == 0
    assert "Valid mapping account-upsert: 3 fields" in out


def test_validate_a_bad_mapping_exits_1_without_values(cli: Cli) -> None:
    path = str(MAPPINGS / "bad-mapping.json")
    doc = cli.json("validate", path, "--kind", "mapping", code=ExitCode.FINDINGS)
    assert doc["result"]["valid"] is False
    assert {"loc": ["operation"], "type": "enum"} in doc["result"]["problems"]
    assert {"loc": ["<extra>"], "type": "extra_forbidden"} in doc["result"]["problems"]
    code, out, err = cli.run("validate", path, "--kind", "mapping")
    assert code == ExitCode.FINDINGS
    assert "merge" not in out + err
    assert "surprise" not in out + err
    assert "Not a valid mapping" in out


def test_validate_a_recipe_as_a_mapping_reports_problems(cli: Cli, tmp_path: Path) -> None:
    doc = cli.json(
        "validate", str(_recipe(tmp_path, CLEAN)), "--kind", "mapping", code=ExitCode.FINDINGS
    )
    assert doc["result"]["kind"] == "mapping"
    assert {"loc": ["mapping_id"], "type": "missing"} in doc["result"]["problems"]


def test_validate_refuses_a_huge_mapping(cli: Cli, tmp_path: Path) -> None:
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (1024 * 1024 + 1))
    doc = cli.json("validate", str(big), "--kind", "mapping", code=ExitCode.REFUSED)
    assert doc["error"] == "mapping_too_large"


def test_validate_translation_overrides(cli: Cli, tmp_path: Path) -> None:
    """INT-030: the overrides file has its own kind (CLI-15)."""
    path = tmp_path / "overrides.json"
    body = {
        "version": 1,
        "overrides": [{"reference_type": "user", "source_key": "a@x.example", "action": "exclude"}],
    }
    path.write_text(json.dumps(body), encoding="utf-8")
    result = cli.result("validate", str(path), "--kind", "xref-overrides")
    assert result == {
        "kind": "xref-overrides",
        "valid": True,
        "overrides": 1,
        "sha256": result["sha256"],
        "problems": [],
    }
    code, out, _ = cli.run("validate", str(path), "--kind", "xref-overrides")
    assert code == 0
    assert "Valid translation overrides: 1 override" in out
    body["overrides"][0]["action"] = "merge"
    path.write_text(json.dumps(body), encoding="utf-8")
    code, out, err = cli.run("validate", str(path), "--kind", "xref-overrides")
    assert code == ExitCode.FINDINGS
    assert "a@x.example" not in out + err


# diff


def test_diff_two_tables(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    cleaned = cli.result("recipe", "run", str(_recipe(tmp_path, CLEAN)), table, *SCOPE)["table_id"]
    result = cli.result("diff", table, cleaned, *SCOPE)
    assert result["first_id"] == table
    assert result["second_id"] == cleaned
    assert result["rows_matched"] == 3
    assert result["cells_changed"] == [
        {"column": "Name", "cells": 1},
        {"column": "Region", "cells": 1},
    ]
    assert result["cells_changed_total"] == 2
    assert result["identical"] is False
    code, out, _ = cli.run("diff", table, table, *SCOPE)
    assert code == 0
    assert "identical" in out.lower()


def test_diff_refuses_a_non_table(cli: Cli) -> None:
    imported = cli.imported()
    doc = cli.json(
        "diff", imported["source_id"], imported["table_id"], *SCOPE, code=ExitCode.REFUSED
    )
    assert doc["error"] == "diff_not_a_table"


# export


def test_export_csv(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    target = tmp_path / "out.csv"
    result = cli.result("export", table, str(target), *SCOPE)
    assert Path(result["path"]) == target
    assert Path(result["manifest_path"]).is_file()
    assert result["format"] == "csv"
    assert (result["rows"], result["columns"], result["columns_excluded"]) == (3, 4, 0)
    assert result["warnings"] == ["unmasked"]
    assert len(result["file_sha256"]) == 64
    assert target.read_text(encoding="utf-8").startswith("Id,Name,Region,Amount\n")


def test_export_refuses_an_existing_file_unless_overwrite(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    target = tmp_path / "out.csv"
    cli.result("export", table, str(target), *SCOPE)
    doc = cli.json("export", table, str(target), *SCOPE, code=ExitCode.REFUSED)
    assert doc["error"] == "export_target_exists"
    assert cli.result("export", table, str(target), *SCOPE, "--overwrite")


def test_export_parquet_by_option_and_text_warning(cli: Cli, tmp_path: Path) -> None:
    table = cli.imported()["table_id"]
    target = tmp_path / "out.data"
    code, out, err = cli.run("export", table, str(target), *SCOPE, "--format", "parquet")
    assert code == 0
    assert target.read_bytes()[:4] == b"PAR1"
    assert "3 rows" in out
    assert "masked" in err.lower()
    assert "0.2.0" not in err  # INT-081: the warning names the release that masks, not an old one
    assert "approved at its privacy gate" in err


def test_text_counts_read_naturally(cli: Cli, tmp_path: Path) -> None:
    one = tmp_path / "one.csv"
    one.write_text("Id\n1\n", encoding="utf-8")
    code, out, _ = cli.run("import", str(one), *SCOPE)
    assert code == 0
    assert "Imported 1 row and 1 column as table" in out


def test_bad_csv_options_and_an_unknown_export_name_are_usage_errors(
    cli: Cli, tmp_path: Path
) -> None:
    code, _, err = cli.run("import", str(cli.csv), *SCOPE, "--delimiter", ";;")
    assert code == ExitCode.USAGE
    assert "--delimiter" in err
    assert cli.run("import", str(cli.csv), *SCOPE, "--encoding", "ebcdic")[0] == ExitCode.USAGE
    table = cli.imported()["table_id"]
    code, _, err = cli.run("export", table, str(tmp_path / "out.txt"), *SCOPE)
    assert code == ExitCode.USAGE
    assert "--format" in err
    assert not (tmp_path / "out.txt").exists()
