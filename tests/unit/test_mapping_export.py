"""INT-117: a saved mapping leaves its workspace as a mapping file or a Data Loader ``.sdl``
(VAL-09, VAL-10, QL-07). Every column, key and constant here is made up."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.cli.exit_codes import ExitCode
from dataloaderpp.cli.main import main
from dataloaderpp.core.mapping import Mapping, Operation, parse_mapping
from dataloaderpp.core.mapping_import import Direction, ImportOptions, MappingOutExistsError
from dataloaderpp.engines.sdl_export import ExportFormat, export_sdl, left_out_words
from dataloaderpp.engines.sdl_import import parse_sdl
from tests.unit._workbench import ACCOUNT, Workbench, upsert_mapping
from tests.unit.test_bulk_polymorphic_header import CASE


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _insert(fields: list[dict[str, object]], **extra: object) -> Mapping:
    return Mapping.model_validate(
        {"mapping_id": "account-insert", "object": "Account", "operation": "insert"}
        | {"fields": fields}
        | extra
    )


KIDS = _insert(
    [
        {"target": "Name", "source": "Company"},
        {
            "target": "ParentId",
            "source": "Parent Key",
            "lookup": {"object": "Account", "field": "Legacy_Key__c"},
        },
        {"target": "Type", "constant": "Partner"},
        {"target": "Tier__c", "constant": "Partner"},
    ]
)


def _reimport(text: str, mapping: Mapping, describe: object) -> Mapping:
    options = ImportOptions(
        mapping_id=mapping.mapping_id,
        object=mapping.object,
        operation=mapping.operation,
        external_id_field=mapping.external_id_field,
        direction=Direction.IMPORT,
    )
    done = parse_sdl(text.encode("latin-1"), options, describe=describe)  # type: ignore[arg-type]
    assert done.problems == ()
    assert done.mapping is not None
    return done.mapping


def _pairs(mapping: Mapping) -> set[tuple[object, ...]]:
    return {(f.target, f.source, f.constant, f.lookup) for f in mapping.fields}


def test_a_saved_version_exports_as_a_mapping_file_that_reads_back_the_same(
    bench: Workbench,
) -> None:
    saved = bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    done = bench.mappings.export(
        bench.ws, saved.mapping_id, saved.version, ExportFormat.JSON, active_client=bench.cid
    )
    assert done.version == 1
    assert done.left_out == ()
    assert parse_mapping(done.text) == upsert_mapping()


def test_sdl_writes_one_line_per_column_and_lookups_by_key_in_relationship_form() -> None:
    done = export_sdl(KIDS, ACCOUNT)
    lines = [line for line in done.text.splitlines() if not line.startswith("#")]
    assert lines == [
        "Company=Name",
        "Parent\\ Key=Parent:Legacy_Key__c",
        '"Partner"=Type,Tier__c',
    ]
    assert done.left_out == ()
    assert done.guessed == ()
    assert _pairs(_reimport(done.text, KIDS, ACCOUNT)) == _pairs(KIDS)


def test_a_polymorphic_lookup_names_its_object_in_the_sdl() -> None:
    case = Mapping.model_validate(
        {
            "mapping_id": "case-insert",
            "object": "Case",
            "operation": "insert",
            "fields": [
                {"target": "Subject", "source": "Subject"},
                {
                    "target": "OwnerId",
                    "source": "Owner",
                    "lookup": {"object": "User", "field": "Username"},
                },
            ],
        }
    )
    done = export_sdl(case, CASE)
    assert "Owner=User:Owner.Username" in done.text.splitlines()
    assert _pairs(_reimport(done.text, case, CASE)) == _pairs(case)


def test_without_fields_the_relationship_is_taken_from_the_field_name() -> None:
    mapping = _insert(
        [
            {
                "target": "ParentId",
                "source": "Parent Key",
                "lookup": {"object": "Account", "field": "Legacy_Key__c"},
            },
            {
                "target": "Primary_Contact__c",
                "source": "Contact Key",
                "lookup": {"object": "Contact", "field": "Contact_Key__c"},
            },
        ]
    )
    done = export_sdl(mapping, None)
    lines = [line for line in done.text.splitlines() if not line.startswith("#")]
    assert lines == [
        "Parent\\ Key=Parent:Legacy_Key__c",
        "Contact\\ Key=Primary_Contact__r:Contact_Key__c",
    ]
    assert done.guessed == ("ParentId", "Primary_Contact__c")


def test_what_sdl_cannot_carry_is_named_before_writing() -> None:
    mapping = Mapping.model_validate(
        {
            "mapping_id": "account-upsert",
            "object": "Account",
            "operation": "upsert",
            "external_id_field": "Legacy_Key__c",
            "description": "Made-up accounts",
            "fields": [
                {"target": "Legacy_Key__c", "source": "Legacy Key"},
                {"target": "Account_Number__c", "source": "Legacy Key"},
                {"target": "Name", "source": "Company"},
                {"target": "Region_Code__c", "source": "Region", "clear": True},
                {"target": "Type", "constant": "--"},
            ],
        }
    )
    done = export_sdl(mapping, ACCOUNT)
    assert [(item.code, item.target) for item in done.left_out] == [
        ("upsert_key", "Legacy_Key__c"),
        ("description", None),
        ("second_field", "Account_Number__c"),
        ("clear", "Region_Code__c"),
        ("constant_unwritable", "Type"),
    ]
    lines = [line for line in done.text.splitlines() if not line.startswith("#")]
    assert lines == ["Legacy\\ Key=Legacy_Key__c", "Company=Name", "Region=Region_Code__c"]


def test_owners_matched_by_email_are_left_out_of_the_sdl() -> None:
    mapping = _insert(
        [
            {"target": "Name", "source": "Company"},
            {"target": "OwnerId", "source": "Owner Email", "match_user_by": "email"},
        ]
    )
    done = export_sdl(mapping, ACCOUNT)
    assert [(item.code, item.target) for item in done.left_out] == [("user_match", "OwnerId")]
    lines = [line for line in done.text.splitlines() if not line.startswith("#")]
    assert lines == ["Company=Name"]
    assert "Data Loader" in left_out_words(done.left_out[0])


def test_odd_column_names_survive_the_round_trip() -> None:
    names = ["Größe = Size: #1", "!Bang", '"Quoted"', "tab\there", "Ends with space ", "Logo 🏷"]
    mapping = _insert(
        [
            {"target": target, "source": name}
            for name, target in zip(names, ACCOUNT_TEXT, strict=True)
        ]
        + [{"target": "Description__c", "constant": 'He said "hi"\\ok\nnext line ü'}]
    )
    done = export_sdl(mapping, None)
    assert done.text.isascii()
    assert _pairs(_reimport(done.text, mapping, None)) == _pairs(mapping)


ACCOUNT_TEXT = ["Name", "Type", "Sub_Type__c", "Tier__c", "Region_Code__c", "Account_Number__c"]


def test_an_exported_mapping_names_no_org_user_or_instance(bench: Workbench) -> None:
    saved = bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    for fmt in ExportFormat:
        text = bench.mappings.export(
            bench.ws, saved.mapping_id, saved.version, fmt, active_client=bench.cid
        ).text
        lowered = text.lower()
        for word in ("00d", "005", "org", "user", "instance", "salesforce.com", "http"):
            assert word not in lowered, (fmt, word)
    keys = set(json.loads(bench.mappings.export(
        bench.ws, saved.mapping_id, 1, ExportFormat.JSON, active_client=bench.cid
    ).text))  # fmt: skip
    assert keys <= {
        "schema_version",
        "mapping_id",
        "description",
        "object",
        "operation",
        "external_id_field",
        "fields",
        "excluded_sources",
        "fingerprints",
    }


def test_writing_an_export_never_replaces_a_file_unless_asked(
    bench: Workbench, tmp_path: Path
) -> None:
    out = tmp_path / "out.mapping.json"
    bench.mappings.write_export(out, "first\n")
    with pytest.raises(MappingOutExistsError):
        bench.mappings.write_export(out, "second\n")
    bench.mappings.write_export(out, "third\n", replace=True)
    assert out.read_text(encoding="utf-8") == "third\n"
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".")) == []


# -- the CLI ---------------------------------------------------------------------------


def _cli_bench(tmp_path: Path) -> tuple[dict[str, str], str]:
    """A data folder with one client, workspace and saved mapping, made through the
    services the CLI reads."""
    data = tmp_path / "data"
    env = {"DLPP_DATA_DIR": str(data)}
    bench = Workbench(tmp_path)
    try:
        bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
        bench.mappings.save(bench.ws, upsert_mapping(description="Second"), active_client=bench.cid)
        return env, bench.ws
    finally:
        bench.close()


def test_cli_exports_a_version_as_json_or_sdl(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env, ws = _cli_bench(tmp_path)
    scope = ["--workspace", ws, "--client", "Northwind"]
    out = tmp_path / "accounts.mapping.json"
    assert (
        main(
            [
                "--json",
                "mapping",
                "export",
                "account-upsert",
                *scope,
                "--version",
                "1",
                "--out",
                str(out),
            ],
            environ=env,
        )
        == ExitCode.SUCCESS
    )
    result = json.loads(capsys.readouterr().out)["result"]
    assert (result["format"], result["version"], result["fields"]) == ("json", 1, 3)
    assert parse_mapping(out.read_text(encoding="utf-8")).description is None

    sdl = tmp_path / "accounts.sdl"
    code = main(["mapping", "export", "account-upsert", *scope, "--out", str(sdl)], environ=env)
    assert code == ExitCode.FINDINGS  # the upsert key and description stay behind
    text = capsys.readouterr().out
    assert "upsert key" in text
    assert "Company=Name" in sdl.read_text(encoding="latin-1").splitlines()

    again = main(["mapping", "export", "account-upsert", *scope, "--out", str(sdl)], environ=env)
    assert again != ExitCode.SUCCESS
    capsys.readouterr()


def test_cli_export_operation_is_read_from_the_saved_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env, ws = _cli_bench(tmp_path)
    out = tmp_path / "v2.mapping.json"
    main(["mapping", "export", "account-upsert", "--workspace", ws, "--client", "Northwind",
          "--out", str(out)], environ=env)  # fmt: skip
    capsys.readouterr()
    mapping = parse_mapping(out.read_text(encoding="utf-8"))
    assert (mapping.operation, mapping.description) == (Operation.UPSERT, "Second")
