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


# INT-032: AC-32 (read). Every CLI-04 command gives what its service gives.


def test_connected_reads_agree_with_the_services(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataloaderpp.application.advisor import AdvisorService
    from dataloaderpp.bootstrap import connected_reads, registry_service, signin_service
    from dataloaderpp.core.advisor import parse_scenario
    from dataloaderpp.core.load_settings import LoadSettings
    from dataloaderpp.core.mapping import parse_mapping
    from dataloaderpp.engines.mapping import check_mapping
    from tests.unit._reads_fakes import FIXTURES as SHARED
    from tests.unit._reads_fakes import SOURCE_ORG, ReadOpener

    opener = ReadOpener()
    monkeypatch.setattr(
        "dataloaderpp.bootstrap.default_session_opener", lambda environ, redactor: opener
    )
    env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    for step in (
        ["client", "create", "Acme"],
        ["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"],
        ["login", "Acme", "Core", "UAT", "--method", "sf-cli", "--alias", "source-dev",
         "--confirm-org", SOURCE_ORG],
        ["workspace", "create", "Q4", "--client", "Acme"],
    ):  # fmt: skip
        assert main(step, environ=env) == 0
    capsys.readouterr()
    uat = ["Acme", "Core", "UAT"]
    leaf = _cli(env, capsys, "env", "show", *uat)["environment"]["id"]

    with registry_service(env) as registry:
        client = registry.list_clients()[0]
        families = registry.list_families(client.id)
        listed = registry.list_environments(families[0].id)
    cli_list = _cli(env, capsys, "env", "list", "Acme")
    assert [e["id"] for f in cli_list["families"] for e in f["environments"]] == [
        e.id for e in listed
    ]

    with signin_service(env) as signin:
        verified = signin.verify(signin.profile_for(leaf), confirm=lambda found: False)
    cli_verify = _cli(env, capsys, "verify", *uat)
    assert (cli_verify["org_id"], cli_verify["binding_version"]) == (
        verified.org_id,
        verified.binding_version,
    )

    source = tmp_path / "accounts.csv"
    source.write_text("Company,Legacy Key,Revenue,Internal Notes\nAcme One,K1,10,x\n", "utf-8")
    table = _cli(env, capsys, "import", str(source), "--workspace", "Q4", "--client", "Acme")
    mapping_file = SHARED / "mapping" / "account-insert.json"
    with connected_reads(env, leaf) as reads:
        describe = reads.schema.describe("Account")
        expected = check_mapping(
            parse_mapping(mapping_file.read_bytes()),
            describe,
            ["Company", "Legacy Key", "Revenue", "Internal Notes"],
        )
        assessment = reads.routing.assess(500, "Account", LoadSettings())
    cli_pull = _cli(env, capsys, "schema", "pull", *uat, "--object", "Account")
    assert cli_pull["objects"][0]["fields"] == len(describe.fields)
    code = main(
        ["--json", "mapping", "check", str(mapping_file), *uat, "--workspace", "Q4",
         "--client", "Acme", "--table", table["table_id"]],
        environ=env,
    )  # fmt: skip
    cli_check = json.loads(capsys.readouterr().out)["result"]
    assert code in (0, 1)
    assert cli_check["readiness"] == expected.readiness.value
    assert cli_check["mapped_columns"] == expected.mapped
    assert len(cli_check["findings"]) == len(expected.findings)
    cli_budget = _cli(
        env, capsys, "budget", "estimate", *uat, "--object", "Account", "--records", "500"
    )
    assert cli_budget["adapter"] == assessment.route.adapter.value
    assert cli_budget["api_requests"] == assessment.estimate.api_requests
    assert cli_budget["budget"]["state"] == assessment.budget.state.value

    scenario_file = (
        Path(__file__).resolve().parents[1] / "fixtures" / "advisor" / "accounts-contacts.json"
    )
    advice = AdvisorService().advise(parse_scenario(scenario_file.read_bytes()))
    code = main(["--json", "advise", str(scenario_file)], environ=env)
    cli_advice = json.loads(capsys.readouterr().out)["result"]
    assert code == (1 if advice.blocked else 0)
    assert cli_advice["advice"]["lines"] == advice.model_dump(mode="json")["lines"]
