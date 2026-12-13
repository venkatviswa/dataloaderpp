"""INT-050, INT-010, INT-051, CLI-08: the offline commands print IDs, counts, column names and the paths the
user typed, never a record value, a fill or map value, or a recipe step's parameters, on
stdout or stderr, in text or JSON, on success or refusal."""

import json
from pathlib import Path

import pytest

from dataloaderpp.cli.main import main

PLANTED = (
    "PlantedRecordValue",
    "PlantedSecondValue",
    "PlantedRegionValue",
    "PlantedFillValue",
    "PlantedMappedValue",
    "PlantedPatternValue",
)
CSV = (
    "Id,Name,Region,Amount\n"
    "001,PlantedRecordValue,PlantedRegionValue,10\n"
    "002,PlantedSecondValue,,PlantedSecondValue\n"
)
RECIPE = {
    "schema_version": 1,
    "recipe_id": "planted",
    "name": "Planted",
    "steps": [
        {
            "id": "fill",
            "op": "fill_null",
            "version": 1,
            "columns": ["Region"],
            "value": "PlantedFillValue",
        },
        {
            "id": "map",
            "op": "map_values",
            "version": 1,
            "columns": ["Region"],
            "mapping": {"PlantedRegionValue": "PlantedMappedValue"},
        },
        {
            "id": "pattern",
            "op": "replace",
            "version": 1,
            "columns": ["Name"],
            "find": "PlantedPatternValue",
            "replace_with": "x",
        },
    ],
}
BLOCKING = RECIPE | {
    "steps": [{"id": "amount", "op": "cast", "version": 1, "columns": ["Amount"], "to": "integer"}]
}
BROKEN = RECIPE | {"name": None, "steps": [RECIPE["steps"][0] | {"value": ["PlantedFillValue"]}]}


@pytest.mark.parametrize("output", ["--json", "--text"])
def test_no_planted_value_reaches_the_terminal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], output: str
) -> None:
    env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    assert main(["client", "create", "Acme"], environ=env) == 0
    assert main(["workspace", "create", "Q4", "--client", "Acme"], environ=env) == 0
    source = tmp_path / "accounts.csv"
    source.write_text(CSV, encoding="utf-8")
    files = {}
    for name, data in (("recipe", RECIPE), ("blocking", BLOCKING), ("broken", BROKEN)):
        files[name] = tmp_path / f"{name}.json"
        files[name].write_text(json.dumps(data), encoding="utf-8")
    from tests.unit._xlsx import workbook

    book = workbook(
        tmp_path / "accounts.xlsx",
        [("Accounts", [["Id", "Name"], ["001", "PlantedRecordValue"], ["002", 1.25]])],
    )
    import polars as pl

    parquet = tmp_path / "accounts.parquet"
    pl.DataFrame({"Id": ["001"], "Name": ["PlantedRecordValue"]}).write_parquet(parquet)
    piped = tmp_path / "piped.csv"
    piped.write_text(CSV.replace(",", "|"), encoding="utf-8")
    bad_parquet = tmp_path / "bad.parquet"
    bad_parquet.write_bytes(b"PAR1PlantedRecordValue")
    capsys.readouterr()
    scope = ["--workspace", "Q4", "--client", "Acme"]

    assert main(["--json", "import", str(source), *scope], environ=env) == 0
    table = json.loads(capsys.readouterr().out)["result"]["table_id"]
    assert main(["--json", "import", str(book), *scope], environ=env) == 0
    assert main(["--json", "import", str(parquet), *scope], environ=env) == 0
    assert main(["--json", "import", str(piped), *scope], environ=env) == 0
    capsys.readouterr()
    assert main(["--json", "recipe", "run", str(files["recipe"]), table, *scope], environ=env) == 0
    cleaned = json.loads(capsys.readouterr().out)["result"]["table_id"]

    runs = [
        ["import", str(source), *scope],
        ["import", str(book), *scope],
        ["import", str(book), *scope, "--sheet-number", "4"],
        ["sheets", str(book)],
        ["import", str(parquet), *scope],
        ["import", str(bad_parquet), *scope],
        ["import", str(piped), *scope],
        ["profile", table, *scope],
        ["recipe", "run", str(files["recipe"]), table, *scope],
        ["recipe", "run", str(files["recipe"]), table, *scope, "--dry-run"],
        ["recipe", "run", str(files["blocking"]), table, *scope],
        ["validate", str(files["recipe"])],
        ["validate", str(files["broken"])],
        ["diff", table, cleaned, *scope],
        ["export", cleaned, str(tmp_path / f"out{output}.csv"), *scope],
        ["export", cleaned, str(tmp_path / f"out{output}.csv"), *scope],
    ]
    seen = []
    for argv in runs:
        main([output, *argv], environ=env)
        captured = capsys.readouterr()
        seen.append(captured.out + captured.err)
    text = "\n".join(seen)
    for planted in PLANTED:
        assert planted not in text, planted
    assert (tmp_path / f"out{output}.csv").is_file()
