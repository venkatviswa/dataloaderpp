"""INT-050: AC-32 (offline part). The same scenario through the application services and
through `dlpp` gives byte-identical tables and exports and the same counts."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.bootstrap import offline_services
from dataloaderpp.cli.main import main
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.core.recipes import parse_recipe

CSV = (
    "Id,Name,Region,Amount,Seen\n"
    "001, Ann ,East,10,2026-01-02\n"
    "002,Bob,,20,2026-02-03\n"
    "003,Cy,West,x,\n"
    "004,Di,east,40,2026-04-05\n"
    "004,Di,east,40,2026-04-05\n"
)
RECIPE = {
    "schema_version": 1,
    "recipe_id": "parity",
    "name": "Parity",
    "steps": [
        {"id": "trim", "op": "trim", "version": 1, "columns": ["Name"]},
        {
            "id": "upper-region",
            "op": "change_case",
            "version": 1,
            "columns": ["Region"],
            "case": "upper",
        },
        {
            "id": "amount",
            "op": "cast",
            "version": 1,
            "columns": ["Amount"],
            "to": "integer",
            "on_error": "quarantine",
        },
        {
            "id": "seen",
            "op": "parse_date",
            "version": 1,
            "columns": ["Seen"],
            "formats": ["%Y-%m-%d"],
        },
        {"id": "dedup", "op": "deduplicate_exact", "version": 1},
        {"id": "hide-id", "op": "exclude_from_payload", "version": 1, "columns": ["Id"]},
    ],
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _cli(env: dict[str, str], capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    assert main(["--json", *args], environ=env) == 0
    result: dict[str, Any] = json.loads(capsys.readouterr().out)["result"]
    return result


def test_services_and_cli_agree(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "accounts.csv"
    source.write_text(CSV, encoding="utf-8")
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(RECIPE), encoding="utf-8")
    (tmp_path / "by-services").mkdir()
    (tmp_path / "by-cli").mkdir()

    # Through the services.
    with offline_services({"DLPP_DATA_DIR": str(tmp_path / "a")}) as services:
        client = services.registry.create_client("Acme")
        workspace = services.workspaces.create(client.id, "Q4").workspace
        imported = services.imports.import_csv(
            workspace.id, source, CsvOptions(), active_client=client.id
        )
        profile = services.profiles.profile(
            workspace.id, imported.table.id, ProfileOptions(), active_client=client.id
        ).profile
        run = services.recipes.run(
            workspace.id,
            imported.table.id,
            parse_recipe(recipe_file.read_bytes()),
            active_client=client.id,
        )
        diff = services.diffs.compare(
            workspace.id, imported.table.id, run.table.id, active_client=client.id
        )
        export = services.exports.export(
            workspace.id,
            run.table.id,
            str(tmp_path / "by-services" / "out.csv"),
            ExportFormat.CSV,
            active_client=client.id,
        )

    # Through the CLI.
    env = {"DLPP_DATA_DIR": str(tmp_path / "b")}
    assert main(["client", "create", "Acme"], environ=env) == 0
    assert main(["workspace", "create", "Q4", "--client", "Acme"], environ=env) == 0
    capsys.readouterr()
    scope = ["--workspace", "Q4", "--client", "Acme"]
    cli_import = _cli(env, capsys, "import", str(source), *scope)
    cli_profile = _cli(env, capsys, "profile", cli_import["table_id"], *scope)
    cli_run = _cli(env, capsys, "recipe", "run", str(recipe_file), cli_import["table_id"], *scope)
    cli_diff = _cli(env, capsys, "diff", cli_import["table_id"], cli_run["table_id"], *scope)
    cli_export = _cli(
        env, capsys, "export", cli_run["table_id"], str(tmp_path / "by-cli" / "out.csv"), *scope
    )

    assert cli_import["table_sha256"] == imported.table.sha256
    assert cli_import["rows"] == imported.rows
    assert cli_run["table_sha256"] == run.table.sha256
    assert (cli_run["rows_in"], cli_run["rows_out"]) == (run.rows_in, run.rows_out)
    assert [q["rows"] for q in cli_run["quarantines"]] == [a.row_count for _, a in run.quarantines]
    assert cli_profile["rows"] == profile.rows
    assert cli_profile["duplicate_rows"] == profile.duplicate_rows
    assert [
        (c["name"], c["inferred_type"], c["nulls"], c["distinct"]) for c in cli_profile["columns"]
    ] == [(c.name, c.inferred_type.value, c.nulls, c.distinct) for c in profile.columns]
    assert cli_diff["cells_changed_total"] == diff.cells_changed_total
    assert (cli_diff["rows_added"], cli_diff["rows_removed"]) == (
        diff.rows_added,
        diff.rows_removed,
    )
    assert cli_export["file_sha256"] == export.manifest.file_sha256
    by_services = (tmp_path / "by-services" / "out.csv").read_bytes()
    by_cli = (tmp_path / "by-cli" / "out.csv").read_bytes()
    assert by_services == by_cli
    assert _sha(by_cli) == cli_export["file_sha256"]
    assert b"Id" not in by_cli.splitlines()[0]


def test_guessed_delimiter_and_parquet_import_agree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """INT-051: the CLI's guessed import equals the service's with the delimiter it reports,
    and a Parquet import gives the same table both ways."""
    import polars as pl

    from dataloaderpp.application.imports import ImportService

    piped = tmp_path / "piped.csv"
    piped.write_text(CSV.replace(",", "|"), encoding="utf-8")
    parquet = tmp_path / "accounts.parquet"
    pl.DataFrame({"Id": ["001", "002"], "Active": [True, None]}).write_parquet(parquet)

    guess = ImportService.guess_delimiter(piped, encoding="utf-8", quote='"')
    with offline_services({"DLPP_DATA_DIR": str(tmp_path / "a")}) as services:
        client = services.registry.create_client("Acme")
        workspace = services.workspaces.create(client.id, "Q4").workspace
        csv_import = services.imports.import_csv(
            workspace.id, piped, CsvOptions(delimiter=guess.delimiter), active_client=client.id
        )
        parquet_import = services.imports.import_parquet(
            workspace.id, parquet, active_client=client.id
        )

    env = {"DLPP_DATA_DIR": str(tmp_path / "b")}
    assert main(["client", "create", "Acme"], environ=env) == 0
    assert main(["workspace", "create", "Q4", "--client", "Acme"], environ=env) == 0
    capsys.readouterr()
    scope = ["--workspace", "Q4", "--client", "Acme"]
    cli_csv = _cli(env, capsys, "import", str(piped), *scope)
    cli_parquet = _cli(env, capsys, "import", str(parquet), *scope)

    assert cli_csv["delimiter"]["used"] == guess.delimiter == "|"
    assert cli_csv["table_sha256"] == csv_import.table.sha256
    assert cli_parquet["table_sha256"] == parquet_import.table.sha256
    assert cli_parquet["columns"] == list(parquet_import.columns)
