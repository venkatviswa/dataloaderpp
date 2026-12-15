"""INT-031: the Map page presenter, without Qt (VAL-01, VAL-02, VAL-09, mockup 06)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Operation, Readiness
from dataloaderpp.core.preview import TableChoice, TableKind
from dataloaderpp.core.schema import (
    GlobalDescribe,
    ObjectDescribe,
    ObjectSummary,
    SchemaNotCachedError,
)
from dataloaderpp.ui.mapping_view import (
    NOT_MAPPED,
    MappingPresenter,
    TargetSession,
    mapping_id_for,
)
from tests.unit._workbench import ACCOUNT, Workbench


class Schema:
    def __init__(self, cached: bool = True) -> None:
        self.cached = cached
        self.asked: list[str] = []

    def objects(self) -> GlobalDescribe:
        if not self.cached:
            raise SchemaNotCachedError()
        return GlobalDescribe(
            objects=(
                ObjectSummary(name="Account", label="Account", createable=True, updateable=True),
                ObjectSummary(name="Report", label="Report", createable=False, updateable=False),
                ObjectSummary(name="Contact", label="Contact", createable=True, updateable=True),
            )
        )

    def describe(self, object_name: str) -> ObjectDescribe:
        self.asked.append(object_name)
        if not self.cached:
            raise SchemaNotCachedError()
        return ACCOUNT


class Tables:
    def __init__(self, bench: Workbench) -> None:
        self.bench = bench

    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        return (
            TableChoice(
                artifact_id=self.bench.table.id,
                kind=TableKind.IMPORTED,
                rows=6,
                created_at=datetime(2026, 12, 15, tzinfo=UTC),
            ),
        )


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _presenter(bench: Workbench, schema: Schema | None = None) -> MappingPresenter:
    session = TargetSession(schema=schema or Schema())
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: session)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    return presenter


def _ready(bench: Workbench) -> MappingPresenter:
    presenter = _presenter(bench)
    assert presenter.choose_table(bench.table.id) is None
    presenter.set_object("Account", Operation.UPSERT)
    presenter.set_external_id("Legacy_Key__c")
    return presenter


def test_without_a_workspace_the_page_says_what_to_open(bench: Workbench) -> None:
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda e, s: None)
    assert presenter.banner() == "Open a workspace to map one of its tables."
    assert presenter.tables() == []
    assert presenter.can_save() == "Open a workspace to map one of its tables."


def test_choosing_a_table_lists_every_column_as_not_mapped(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.tables()[0][0] == bench.table.id
    presenter.choose_table(bench.table.id)
    assert [r.source for r in presenter.rows] == [
        "Legacy Key",
        "Company",
        "Score",
        "Tier",
        "Parent Key",
        "Fax",
    ]
    assert all(r.target is None for r in presenter.rows)
    assert presenter.chips() == "0 of 6 columns mapped · 0 suggested, to review"


def test_objects_list_only_writable_cached_objects(bench: Workbench) -> None:
    assert _presenter(bench).objects() == ("Account", "Contact")


def test_an_uncached_object_asks_for_a_sign_in(bench: Workbench) -> None:
    presenter = _presenter(bench, Schema(cached=False))
    presenter.set_object("Account", Operation.UPSERT)
    assert presenter.objects() == ()
    assert "isn't cached yet" in presenter.banner()
    assert presenter.describe is None


def test_no_environment_bound_says_sign_in_once(bench: Workbench) -> None:
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda e, s: None)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    assert "Sign in once" in presenter.banner()


def test_auto_suggest_proposes_and_marks_each_for_review(bench: Workbench) -> None:
    presenter = _ready(bench)
    message = presenter.auto_suggest()
    assert "Review each one" in message
    rows = {r.source: r for r in presenter.rows}
    assert rows["Tier"].target == "Tier__c"
    assert rows["Tier"].note == "Suggested: review it"
    assert rows["Tier"].confidence.endswith("%")
    assert presenter.auto_suggest() == "No new suggestions."


def test_a_chosen_field_replaces_the_suggestion(bench: Workbench) -> None:
    presenter = _ready(bench)
    presenter.set_target("Company", "Name")
    row = next(r for r in presenter.rows if r.source == "Company")
    assert (row.target, row.match, row.confidence) == ("Name", "Chosen by you", "")
    presenter.set_target("Company", NOT_MAPPED)
    assert next(r for r in presenter.rows if r.source == "Company").target is None


def test_target_choices_follow_the_operation(bench: Workbench) -> None:
    presenter = _ready(bench)
    choices = presenter.target_choices()
    assert choices[0] == NOT_MAPPED
    assert "Account_Number__c" not in choices
    assert "Name" in choices
    assert presenter.external_id_choices() == ("Id", "Legacy_Key__c")


def test_save_keeps_a_new_version_only_when_changed(bench: Workbench) -> None:
    presenter = _ready(bench)
    assert presenter.save_label() == "Save mapping v1"
    presenter.set_target("Legacy Key", "Legacy_Key__c")
    presenter.set_target("Company", "Name")
    assert presenter.save() == "Saved mapping v1."
    assert presenter.status() == "Mapping v1"
    assert presenter.save_label() == "Saved v1"
    presenter.set_target("Score", "Rating_Score__c")
    assert presenter.status() == "Mapping v2 unsaved"
    assert presenter.save() == "Saved mapping v2."
    assert presenter.mapping_id == mapping_id_for("Account", Operation.UPSERT)


def test_save_says_why_it_is_off(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.choose_table(bench.table.id)
    presenter.set_object("Account", Operation.UPSERT)
    assert presenter.can_save() == "Pick the external ID field that upsert matches on."
    presenter.set_external_id("Legacy_Key__c")
    assert presenter.can_save() == "Map at least one column first."
    with pytest.raises(DataLoaderError):
        presenter.save()


def test_check_lines_show_findings_in_words(bench: Workbench) -> None:
    presenter = _ready(bench)
    presenter.set_target("Company", "Name")
    readiness, lines = presenter.check_lines()
    assert readiness is Readiness.BLOCKED
    assert any("The upsert key has no column" in line for line in lines)


def test_a_saved_mapping_opens_into_the_grid(bench: Workbench) -> None:
    presenter = _ready(bench)
    presenter.set_target("Legacy Key", "Legacy_Key__c")
    presenter.set_target("Company", "Name")
    presenter.save()
    other = _presenter(bench)
    other.choose_table(bench.table.id)
    assert other.saved()[0][1].startswith("account-upsert · v1")
    assert other.open_saved("account-upsert") == "Opened account-upsert v1."
    assert next(r for r in other.rows if r.source == "Company").target == "Name"
    assert other.external_id == "Legacy_Key__c"


def test_field_facts_describe_the_mapped_field(bench: Workbench) -> None:
    presenter = _ready(bench)
    presenter.set_target("Company", "Name")
    heading, facts = presenter.field_facts("Company")
    assert heading == "Name"
    assert ("Required", "Yes") in facts
    assert presenter.field_facts("Fax") == ("Fax", (("Target", NOT_MAPPED),))


def test_an_sdl_import_fills_the_grid_unsaved(bench: Workbench, tmp_path: Path) -> None:
    presenter = _ready(bench)
    sdl = tmp_path / "accounts.sdl"
    sdl.write_text("Legacy\\ Key=Legacy_Key__c\nCompany=Name\nNope=Missing__c\n")
    message = presenter.import_file(str(sdl))
    assert message.startswith("Imported 2 mapped columns")
    assert presenter.status() == "Mapping not saved yet"
    assert next(r for r in presenter.rows if r.source == "Company").note == "From file"


def test_import_needs_an_object_first(bench: Workbench, tmp_path: Path) -> None:
    presenter = _presenter(bench)
    presenter.choose_table(bench.table.id)
    with pytest.raises(DataLoaderError, match="Pick the target object"):
        presenter.import_file(str(tmp_path / "x.sdl"))


def test_save_waits_until_every_suggestion_is_reviewed(bench: Workbench) -> None:
    presenter = _ready(bench)
    presenter.auto_suggest()
    waiting = [r.source for r in presenter.rows if r.note == "Suggested: review it"]
    assert waiting
    assert (presenter.can_save() or "").startswith("Accept or change the")
    for source in waiting:
        presenter.accept(source)
    assert presenter.can_save() is None
