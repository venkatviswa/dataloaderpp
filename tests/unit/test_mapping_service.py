"""INT-031: saved mapping versions, suggestions and imports behind the Map page (VAL-01,
VAL-02, VAL-09, VAL-10, §10)."""

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import Operation, SourceColumn
from dataloaderpp.core.mapping_versions import (
    MappingVersionDamagedError,
    MappingVersionExistsError,
    MappingVersionNotFoundError,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import RegistryArchivedError
from tests.unit._workbench import ACCOUNT, Workbench, upsert_mapping
from tests.unit._xlsx import workbook


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    try:
        yield b
    finally:
        b.close()


def _folder(bench: Workbench) -> Path:
    return Path(bench.workspace.folder) / "mappings" / "account-upsert"


def test_the_first_save_is_version_1(bench: Workbench) -> None:
    saved = bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    assert (saved.mapping_id, saved.version, saved.entries) == ("account-upsert", 1, 3)
    assert sorted(path.name for path in _folder(bench).iterdir()) == ["v0001.json"]


def test_saving_the_same_content_makes_no_new_version(bench: Workbench) -> None:
    first = bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    again = bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    assert again == first
    assert [
        v.version
        for v in bench.mappings.versions(bench.ws, "account-upsert", active_client=bench.cid)
    ] == [1]


def test_a_change_makes_version_2_and_version_1_still_loads(bench: Workbench) -> None:
    bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    changed = upsert_mapping(description="Score cleared")
    second = bench.mappings.save(bench.ws, changed, active_client=bench.cid)
    assert second.version == 2
    record, mapping = bench.mappings.load(bench.ws, "account-upsert", 1, active_client=bench.cid)
    assert record.version == 1
    assert mapping.description is None
    newest, mapping = bench.mappings.load(bench.ws, "account-upsert", active_client=bench.cid)
    assert newest.version == 2
    assert mapping.description == "Score cleared"
    history = bench.mappings.versions(bench.ws, "account-upsert", active_client=bench.cid)
    assert [v.version for v in history] == [1, 2]
    assert history[0].saved_at < history[1].saved_at


def test_mappings_lists_the_newest_version_of_each(bench: Workbench) -> None:
    bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    bench.mappings.save(bench.ws, upsert_mapping(description="v2"), active_client=bench.cid)
    other = upsert_mapping(mapping_id="account-two")
    bench.mappings.save(bench.ws, other, active_client=bench.cid)
    newest = bench.mappings.mappings(bench.ws, active_client=bench.cid)
    assert [(v.mapping_id, v.version) for v in newest] == [
        ("account-two", 1),
        ("account-upsert", 2),
    ]


def test_a_saved_version_is_never_replaced(bench: Workbench) -> None:
    bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    before = (_folder(bench) / "v0001.json").read_bytes()
    with pytest.raises(MappingVersionExistsError):
        bench.files.save_mapping_version(bench.workspace.folder, "account-upsert", 1, "{}")
    assert (_folder(bench) / "v0001.json").read_bytes() == before
    assert sorted(p.name for p in _folder(bench).iterdir()) == ["v0001.json"]


def test_a_damaged_version_is_refused(bench: Workbench) -> None:
    bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)
    path = _folder(bench) / "v0001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["mapping"]["description"] = "edited by hand"
    path.chmod(0o600)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(MappingVersionDamagedError):
        bench.mappings.load(bench.ws, "account-upsert", 1, active_client=bench.cid)


def test_unknown_versions_and_ids(bench: Workbench) -> None:
    with pytest.raises(MappingVersionNotFoundError):
        bench.mappings.load(bench.ws, "account-upsert", 1, active_client=bench.cid)
    with pytest.raises(MappingVersionNotFoundError):
        bench.mappings.versions(bench.ws, "../escape", active_client=bench.cid)
    assert bench.mappings.versions(bench.ws, "nothing-yet", active_client=bench.cid) == []
    assert bench.mappings.mappings(bench.ws, active_client=bench.cid) == []


def test_an_archived_workspace_saves_nothing(bench: Workbench) -> None:
    bench.workspaces.archive(bench.ws, active_client=bench.cid)
    with pytest.raises(RegistryArchivedError):
        bench.mappings.save(bench.ws, upsert_mapping(), active_client=bench.cid)


def test_suggestions_are_proposals_by_name_and_label() -> None:
    columns = [
        SourceColumn(name="Legacy Key"),
        SourceColumn(name="Rating Score"),
        SourceColumn(name="Fax"),
    ]
    found = {s.source: (s.target, s.reason) for s in bench_suggest(columns)}
    assert found["Legacy Key"] == ("Legacy_Key__c", "api_name")
    assert found["Rating Score"][0] == "Rating_Score__c"
    assert "Fax" not in found


def bench_suggest(columns: list[SourceColumn]) -> list:  # type: ignore[type-arg]
    from dataloaderpp.application.mappings import MappingService

    return MappingService.suggest(columns, ACCOUNT, Operation.UPSERT)


def test_check_reports_a_missing_required_field() -> None:
    from dataloaderpp.application.mappings import MappingService

    mapping = upsert_mapping(
        fields=[{"target": "Legacy_Key__c", "source": "Legacy Key"}],
        excluded_sources=[],
        operation="insert",
        external_id_field=None,
    )
    report = MappingService.check(mapping, ACCOUNT, ["Legacy Key", "Company"])
    assert "required_missing" in {f.code for f in report.findings}
    assert report.unmapped == 1


def test_import_sdl_is_a_proposal_with_problems_listed(bench: Workbench) -> None:
    done = bench.mappings.import_sdl(
        b'Company=Name\n"Partner"=Type\nBroken line\n',
        mapping_id="account-insert",
        object_name="Account",
        operation=Operation.INSERT,
    )
    assert done.mapping is not None
    assert [(e.target, e.source, e.constant) for e in done.mapping.fields] == [
        ("Name", "Company", None),
        ("Type", None, "Partner"),
    ]
    assert [p.line for p in done.problems] == [3]
    assert bench.mappings.mappings(bench.ws, active_client=bench.cid) == []


def test_import_sheet_reads_the_template(bench: Workbench, tmp_path: Path) -> None:
    from dataloaderpp.core.mapping_import import TEMPLATE_HEADERS

    path = workbook(
        tmp_path / "map.xlsx",
        [
            (
                "Mapping",
                [list(TEMPLATE_HEADERS), ["Company", "Account", "Name", None, None, None, None]],
            )
        ],
    )
    done = bench.mappings.import_sheet(
        path, mapping_id="account-insert", object_name="Account", operation=Operation.INSERT
    )
    assert done.mapping is not None
    assert [(e.target, e.source) for e in done.mapping.fields] == [("Name", "Company")]


def test_the_log_has_no_mapping_id_column_or_constant(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("tests.mappings.redaction")
    configure_logging(stream, Redactor(), logger=logger)
    bench = Workbench(tmp_path, logger=logger)
    try:
        mapping = upsert_mapping(
            fields=[
                {"target": "Legacy_Key__c", "source": "Legacy Key"},
                {"target": "Name", "constant": "Northwind Secret"},
            ]
        )
        bench.mappings.save(bench.ws, mapping, active_client=bench.cid)
    finally:
        bench.close()
    text = stream.getvalue()
    assert "mapping.saved" in text
    for word in ("account-upsert", "Legacy Key", "Northwind Secret", "Legacy_Key__c"):
        assert word not in text


def test_columns_reads_the_table_header_without_app_columns(bench: Workbench) -> None:
    columns = bench.mappings.columns(bench.ws, bench.table.id, active_client=bench.cid)
    assert columns == ("Legacy Key", "Company", "Score", "Tier", "Parent Key", "Fax")
