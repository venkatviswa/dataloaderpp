"""INT-116: the ways a lookup can find its parent, and the Map page's Match parent by.

Parent keys come from the parent's cached describe (XREF-07, VAL-04); the pick is saved
in the mapping version like any other change. Every name and value is made up.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import Lookup, Mapping, Operation, Readiness
from dataloaderpp.core.schema import (
    FieldInfo,
    GlobalDescribe,
    ObjectDescribe,
    ObjectSummary,
    external_id_fields,
)
from dataloaderpp.engines.mapping import check_mapping
from dataloaderpp.engines.parent_keys import (
    advised_key,
    looks_like_record_ids,
    parent_key_choices,
    suggest_parent_key,
)
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.step_flow import PageFacts, Progress, Step, StepState, lead
from tests.unit._workbench import ACCOUNT, Workbench
from tests.unit.test_bulk_polymorphic_header import CASE


class Schema:
    def objects(self) -> GlobalDescribe:
        return GlobalDescribe(
            objects=(
                ObjectSummary(name="Account", label="Account", createable=True, updateable=True),
            )
        )

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        return ACCOUNT

    def age(self, object_name: str) -> timedelta | None:
        return None


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


class _Tables:
    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[()]:
        return ()


def _presenter(bench: Workbench) -> MappingPresenter:
    session = TargetSession(schema=Schema())
    presenter = MappingPresenter(bench.mappings, _Tables(), lambda env, sign_in: session)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    assert presenter.choose_table(bench.table.id) is None
    presenter.set_object("Account", Operation.UPSERT)
    presenter.set_external_id("Legacy_Key__c")
    presenter.set_target("Legacy Key", "Legacy_Key__c")
    presenter.set_target("Company", "Name")
    presenter.set_target("Parent Key", "ParentId")
    return presenter


# -- the engine --------------------------------------------------------------------------


def test_a_lookup_offers_record_id_then_external_ids_then_id_lookups() -> None:
    choices = parent_key_choices(ACCOUNT)
    assert [(c.field, c.kind) for c in choices] == [
        ("Id", "id"),
        ("Legacy_Key__c", "external_id"),
        ("Name", "id_lookup"),
    ]
    assert choices[0].label == "Record ID"
    assert [c.field for c in choices if c.advised] == ["Legacy_Key__c"]
    assert advised_key(ACCOUNT) == "Legacy_Key__c"


def test_a_polymorphic_field_lists_its_parent_objects() -> None:
    owner = CASE.field("OwnerId")
    assert owner.polymorphic
    assert tuple(owner.reference_to) == ("Group", "User")


def test_a_key_is_suggested_only_when_the_name_points_at_the_parent() -> None:
    parent = ACCOUNT.field("ParentId")
    parents = {"account": ACCOUNT}
    assert suggest_parent_key("Parent Key", parent, parents) == Lookup(
        object="Account", field="Legacy_Key__c"
    )
    assert suggest_parent_key("Legacy Key", parent, parents) is not None
    assert suggest_parent_key("Parent Id", parent, parents) is None
    assert suggest_parent_key("Fax", parent, parents) is None
    assert suggest_parent_key("Owner", CASE.field("OwnerId"), parents) is None


def test_record_ids_are_told_apart_from_keys() -> None:
    assert looks_like_record_ids(["001000000000001AAA", " 001000000000002 "]) is True
    assert looks_like_record_ids(["P-1", "001000000000001AAA"]) is False
    assert looks_like_record_ids(["", "  "]) is None


def test_mapping_checks_a_picked_parent() -> None:
    def mapping(lookup: dict[str, str], target: str = "OwnerId") -> Mapping:
        return Mapping.model_validate(
            {
                "mapping_id": "m",
                "object": "Case",
                "operation": "insert",
                "fields": [
                    {"target": "OwnerId" if target == "Subject" else "Subject", "source": "S"},
                    {"target": target, "source": "O", "lookup": lookup},
                ],
            }
        )

    good = check_mapping(mapping({"object": "User", "field": "Username"}), CASE, ["S", "O"])
    assert not [f for f in good.findings if f.code == "polymorphic_lookup"]
    wrong = check_mapping(mapping({"object": "Account", "field": "Name"}), CASE, ["S", "O"])
    assert ("parent_object_invalid", "OwnerId") in {(f.code, f.target) for f in wrong.findings}
    assert wrong.readiness is Readiness.BLOCKED
    text = check_mapping(
        mapping({"object": "Account", "field": "Name"}, target="Subject"), CASE, ["S", "O"]
    )
    assert "lookup_not_reference" in {f.code for f in text.findings}


# -- the Map page presenter ---------------------------------------------------------------


def _row(presenter: MappingPresenter, source: str) -> int:
    index = presenter.row_index(source)
    assert index is not None
    return index


def test_map_offers_the_parent_keys_on_a_lookup_row(bench: Workbench) -> None:
    presenter = _presenter(bench)
    parent = _row(presenter, "Parent Key")
    assert presenter.is_lookup_at(parent)
    assert not presenter.is_lookup_at(_row(presenter, "Company"))
    assert presenter.parent_objects_at(parent) == ("Account",)
    assert [c.field for c in presenter.parent_key_choices_at(parent)] == [
        "Id",
        "Legacy_Key__c",
        "Name",
    ]


def test_keys_in_a_lookup_column_wait_for_a_pick(bench: Workbench) -> None:
    presenter = _presenter(bench)
    parent = _row(presenter, "Parent Key")
    assert presenter.parent_words_at(parent) == "Pick how"
    assert presenter.parents_to_pick() == 1
    assert presenter.parent_words_at(_row(presenter, "Company")) == ""
    presenter.set_parent_key(parent, "Account", "Legacy_Key__c")
    assert presenter.parent_words_at(parent) == "Legacy Key (Account)"
    assert presenter.sent_header_at(parent) == "Parent.Legacy_Key__c"
    assert presenter.parents_to_pick() == 0
    assert presenter.unsaved


def test_record_id_clears_the_key(bench: Workbench) -> None:
    presenter = _presenter(bench)
    parent = _row(presenter, "Parent Key")
    presenter.set_parent_key(parent, "Account", "Legacy_Key__c")
    presenter.set_parent_key(parent, "Account", "Id")
    assert presenter.rows[parent].lookup is None
    assert presenter.parent_words_at(parent) == "Record ID"
    assert presenter.sent_header_at(parent) == "ParentId"


def test_saving_keeps_the_pick_in_the_next_version(bench: Workbench) -> None:
    presenter = _presenter(bench)
    parent = _row(presenter, "Parent Key")
    presenter.set_parent_key(parent, "Account", "Legacy_Key__c")
    assert presenter.save() == "Saved mapping v1."
    entry = next(e for e in presenter.mapping().fields if e.target == "ParentId")
    assert entry.lookup == Lookup(object="Account", field="Legacy_Key__c")
    reopened = _presenter(bench)
    reopened.open_saved(presenter.mapping_id)
    again = _row(reopened, "Parent Key")
    assert reopened.rows[again].lookup == Lookup(object="Account", field="Legacy_Key__c")
    assert reopened.parent_words_at(again) == "Legacy Key (Account)"


def test_changing_the_field_drops_the_key(bench: Workbench) -> None:
    presenter = _presenter(bench)
    parent = _row(presenter, "Parent Key")
    presenter.set_parent_key(parent, "Account", "Legacy_Key__c")
    presenter.set_row_target(parent, "Fax")
    assert presenter.rows[parent].lookup is None


def test_auto_suggest_fills_the_key_for_review(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.keep_suggestions()
    presenter.auto_suggest()
    parent = _row(presenter, "Parent Key")
    assert presenter.rows[parent].lookup == Lookup(object="Account", field="Legacy_Key__c")
    assert presenter.to_review() >= 1
    presenter.accept_row(parent)
    assert presenter.rows[parent].lookup == Lookup(object="Account", field="Legacy_Key__c")


def test_continue_waits_for_a_parent_pick() -> None:
    progress = Progress(states=tuple(StepState.DONE for _ in range(6)))
    blocked = lead(Step.MAP, progress, PageFacts(parents_to_pick=1))
    assert blocked is not None
    assert not blocked.enabled
    assert "Match parent by" in blocked.reason


def test_map_and_advisor_read_external_ids_in_one_order() -> None:
    """Map's "Advisor suggests" is the key Load Advisor links by (ADV-03): unique first."""

    def key(name: str, *, unique: bool) -> FieldInfo:
        return FieldInfo(name=name, label=name, type="string", external_id=True, unique=unique)

    parent = ACCOUNT.model_copy(
        update={"fields": [key("A_Key__c", unique=False), key("Z_Key__c", unique=True)]}
    )
    assert [f.name for f in external_id_fields(parent)] == ["Z_Key__c", "A_Key__c"]
    assert advised_key(parent) == "Z_Key__c"
