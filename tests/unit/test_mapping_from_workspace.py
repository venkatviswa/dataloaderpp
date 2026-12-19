"""INT-117: Open saved mapping reaches the client's other workspaces, and Map exports the
open version (VAL-09, VAL-10). Every name and value is made up."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Lookup, Operation, parse_mapping
from dataloaderpp.engines.sdl_export import ExportFormat
from dataloaderpp.ui.mapping_view import MappingPresenter
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_parent_key_choices import _presenter


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _other(bench: Workbench, name: str = "Accounts copy") -> str:
    return bench.workspaces.create(bench.client.id, name).workspace.id


def test_the_service_lists_the_clients_other_workspaces_only(bench: Workbench) -> None:
    copy = _other(bench)
    bench.mappings.save(copy, upsert_mapping(), active_client=bench.cid)
    bench.mappings.save(bench.ws, upsert_mapping(mapping_id="here"), active_client=bench.cid)
    stranger = bench.registry.create_client("Contoso")
    theirs = bench.workspaces.create(stranger.id, "Theirs").workspace.id
    bench.mappings.save(theirs, upsert_mapping(mapping_id="theirs"), active_client=stranger.id)
    found = bench.mappings.client_mappings(bench.ws, active_client=bench.cid)
    assert [(ws.id, version.mapping_id, version.version) for ws, version in found] == [
        (copy, "account-upsert", 1)
    ]


def test_open_saved_lists_other_workspaces_after_this_ones(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.save()
    copy = _other(bench, "Accounts Dec")
    bench.mappings.save(copy, upsert_mapping(), active_client=bench.cid)
    labels = [label for _value, label in presenter.saved()]
    assert labels == [
        "account-upsert · v1 · 3 fields",
        "From Accounts Dec: account-upsert · v1 · 3 fields",
    ]


def test_a_mapping_from_another_workspace_opens_as_a_copy(bench: Workbench) -> None:
    copy = _other(bench, "Accounts Dec")
    kids = upsert_mapping(
        fields=[
            {"target": "Legacy_Key__c", "source": "Legacy Key"},
            {"target": "Name", "source": "Company"},
            {
                "target": "ParentId",
                "source": "Parent Key",
                "lookup": {"object": "Account", "field": "Legacy_Key__c"},
            },
            {"target": "Account_Number__c", "source": "Old Number"},
        ],
        excluded_sources=[],
    )
    bench.mappings.save(copy, kids, active_client=bench.cid)
    presenter = _presenter(bench)
    value = next(value for value, label in presenter.saved() if label.startswith("From "))
    words = presenter.open_saved(value)
    assert (
        words
        == "Copied account-upsert v1 from Accounts Dec (3 of 4 columns here). Review, then save."
    )
    targets = {r.source: (r.target, r.lookup) for r in presenter.rows if r.target}
    assert targets == {
        "Legacy Key": ("Legacy_Key__c", None),
        "Company": ("Name", None),
        "Parent Key": ("ParentId", Lookup(object="Account", field="Legacy_Key__c")),
    }
    assert presenter.unsaved
    assert presenter.save() == "Saved mapping v1."
    assert [v.version for v in bench.mappings.versions(copy, "account-upsert", active_client=bench.cid)] == [1]  # fmt: skip
    here = bench.mappings.versions(bench.ws, "account-upsert", active_client=bench.cid)
    assert [v.version for v in here] == [1]


def test_a_copy_becomes_the_next_version_when_this_workspace_has_one(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.save()
    copy = _other(bench, "Accounts Dec")
    bench.mappings.save(copy, upsert_mapping(description="theirs"), active_client=bench.cid)
    value = next(value for value, label in presenter.saved() if label.startswith("From "))
    presenter.open_saved(value)
    assert presenter.save_label() == "Save mapping v2"


def _saved_presenter(bench: Workbench) -> MappingPresenter:
    presenter = _presenter(bench)
    presenter.set_target("Parent Key", None)
    presenter.save()
    return presenter


def test_export_waits_for_a_saved_version(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.can_export() == "Save the mapping first: Export writes a saved version."
    presenter.save()
    assert presenter.can_export() is None
    presenter.set_target("Score", "Rating_Score__c")
    assert presenter.can_export() == "Save the mapping first: Export writes a saved version."


def test_map_exports_the_open_version(bench: Workbench, tmp_path: Path) -> None:
    presenter = _saved_presenter(bench)
    draft = presenter.export_draft(ExportFormat.JSON)
    assert draft.left_out_words == ()
    out = tmp_path / "accounts.mapping.json"
    assert presenter.finish_export(out, draft) == "Exported mapping v1 to accounts.mapping.json."
    assert parse_mapping(out.read_text(encoding="utf-8")).operation is Operation.UPSERT
    assert presenter.default_export_name(ExportFormat.SDL) == "account-upsert-v1.sdl"


def test_an_sdl_export_names_what_it_leaves_out(bench: Workbench) -> None:
    presenter = _saved_presenter(bench)
    draft = presenter.export_draft(ExportFormat.SDL)
    assert draft.left_out_words == (
        "The upsert key, Legacy_Key__c: Data Loader asks for it when the load starts.",
    )


def test_import_reads_a_mapping_file(bench: Workbench, tmp_path: Path) -> None:
    path = tmp_path / "kids.mapping.json"
    path.write_text(json.dumps(upsert_mapping().model_dump(mode="json")), encoding="utf-8")
    presenter = _presenter(bench)
    presenter.set_object("Account", Operation.INSERT)
    words = presenter.import_file(str(path))
    assert words == "Imported 3 mapped columns. Review, then save."
    assert presenter.mapping().operation is Operation.UPSERT


def test_opening_an_unknown_choice_says_so(bench: Workbench) -> None:
    presenter = _presenter(bench)
    with pytest.raises(DataLoaderError):
        presenter.open_saved("other:nope:account-upsert")
