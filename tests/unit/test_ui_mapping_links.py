"""INT-062: links on the Map page: one column can fill several fields, a field takes one
column, and a saved mapping keeps every link when it opens again (no Qt)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import FieldEntry, Mapping, Operation
from dataloaderpp.ui.mapping_view import NOT_MAPPED, MapStatus
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import _presenter, _ready


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def test_a_column_can_fill_two_fields(bench: Workbench) -> None:
    p = _ready(bench)
    assert p.link("Company", "Name") == "Company fills Name."
    assert p.link("Company", "Sub_Type__c") == "Company now fills 2 fields."
    assert p.targets_of("Company") == ("Name", "Sub_Type__c")
    sources = [r.source for r in p.rows]
    assert sources.count("Company") == 2
    assert sources.index("Company") + 1 == len(sources) - sources[::-1].index("Company") - 1
    assert len(p.rows) == 7


def test_the_saved_mapping_has_one_entry_per_field(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Legacy Key", "Legacy_Key__c")
    p.link("Company", "Name")
    p.link("Company", "Sub_Type__c")
    mapping = p.mapping()
    assert [(e.source, e.target) for e in mapping.fields] == [
        ("Legacy Key", "Legacy_Key__c"),
        ("Company", "Name"),
        ("Company", "Sub_Type__c"),
    ]
    assert "Company" not in mapping.excluded_sources
    readiness, lines = p.check_lines()
    assert not any("same field" in line for line in lines), (readiness, lines)


def test_a_field_takes_one_column_so_a_new_link_moves_it(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Company", "Name")
    assert p.link("Fax", "Name") == "Name now comes from Fax instead of Company."
    assert p.source_of("Name") == "Fax"
    assert p.row_status("Company") is MapStatus.EXCLUDED
    assert p.links() == (("Fax", "Name"),)


def test_linking_twice_changes_nothing(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Company", "Name")
    assert p.link("Company", "Name") == "Company already fills Name."
    assert p.links() == (("Company", "Name"),)


def test_a_link_to_a_field_the_operation_cant_fill_is_refused(bench: Workbench) -> None:
    p = _ready(bench)
    assert p.link("Company", "CreatedDate") == "CreatedDate isn't a field this operation can fill."
    assert p.link("Company", NOT_MAPPED).endswith("isn't a field this operation can fill.")
    assert p.link("Nope", "Name") == "Nope isn't a column of this table."
    assert p.links() == ()


def test_unlinking_keeps_the_column_as_excluded(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Company", "Name")
    p.link("Company", "Sub_Type__c")
    assert p.unlink("Company", "Name") == "Company no longer fills Name."
    assert p.targets_of("Company") == ("Sub_Type__c",)
    p.unlink("Company", "Sub_Type__c")
    assert p.targets_of("Company") == ()
    assert [r.source for r in p.rows].count("Company") == 1
    assert p.row_status("Company") is MapStatus.EXCLUDED
    assert p.unlink("Company", "Name") == ""


def test_a_grid_row_can_be_repointed_or_removed(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Company", "Name")
    p.link("Company", "Sub_Type__c")
    second = p.row_index("Company", "Sub_Type__c")
    assert second is not None
    p.set_row_target(second, "Region_Code__c")
    assert p.targets_of("Company") == ("Name", "Region_Code__c")
    p.set_row_target(second, NOT_MAPPED)
    assert p.targets_of("Company") == ("Name",)
    p.set_row_target(99, "Name")
    assert p.targets_of("Company") == ("Name",)


def test_choosing_a_field_another_row_fills_moves_it(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Company", "Name")
    p.set_target("Fax", "Name")
    assert p.links() == (("Fax", "Name"),)


def test_each_link_has_its_own_status_and_inspector(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Company", "Name")
    p.link("Company", "ParentId")
    first = p.row_index("Company", "Name")
    second = p.row_index("Company", "ParentId")
    assert first is not None
    assert second is not None
    assert p.status_at(first) is MapStatus.MAPPED
    assert p.status_at(second) is MapStatus.LOOKUP
    view = p.inspector_at(second)
    assert view is not None
    assert view.route == ("Company", "ParentId")
    assert p.facts_at(second)[0] == "ParentId"
    assert p.inspector_at(42) is None
    assert p.facts_at(42) == ("Details", ())


def test_accepting_one_row_leaves_the_others(bench: Workbench) -> None:
    p = _ready(bench)
    p.auto_suggest()
    index = p.row_index("Legacy Key")
    assert index is not None
    p.accept_row(index)
    assert p.status_at(index) is MapStatus.KEY
    assert MapStatus.REVIEW in {p.status_at(i) for i in range(len(p.rows))}


def test_the_summary_counts_links(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Legacy Key", "Legacy_Key__c")
    p.link("Company", "Name")
    p.link("Company", "Sub_Type__c")
    assert p.summary() == "3 mapped · 0 to review · 4 excluded · All required fields covered"


def test_a_saved_mapping_reopens_with_every_link(bench: Workbench) -> None:
    p = _ready(bench)
    p.link("Legacy Key", "Legacy_Key__c")
    p.link("Company", "Name")
    p.link("Company", "Sub_Type__c")
    p.save()
    other = _presenter(bench)
    other.choose_table(bench.table.id)
    other.open_saved("account-upsert")
    assert other.targets_of("Company") == ("Name", "Sub_Type__c")
    assert other.row_status("Fax") is MapStatus.EXCLUDED


def test_an_sdl_line_with_two_fields_keeps_both(bench: Workbench, tmp_path: Path) -> None:
    p = _ready(bench)
    imported = Mapping(
        mapping_id="account-upsert",
        object="Account",
        operation=Operation.UPSERT,
        external_id_field="Legacy_Key__c",
        fields=[
            FieldEntry(target="Legacy_Key__c", source="Legacy Key"),
            FieldEntry(target="Name", source="Company"),
            FieldEntry(target="Sub_Type__c", source="Company"),
        ],
    )
    assert p._apply(imported) == 2
    assert p.targets_of("Company") == ("Name", "Sub_Type__c")
    assert [r.note for r in p.rows if r.source == "Company"] == ["From file", "From file"]


def test_the_field_list_marks_what_the_operation_needs(bench: Workbench) -> None:
    p = _ready(bench)
    fields = {f.name: f for f in p.target_fields()}
    assert NOT_MAPPED not in fields
    assert fields["Name"].required
    assert fields["Legacy_Key__c"].required
    assert not fields["Type"].required
    assert fields["ParentId"].type == "reference"
    assert _presenter(bench).target_fields() == ()
