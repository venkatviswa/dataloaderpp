"""INT-116: Quick Load's Match parent by on a lookup row. Every name and value is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import Lookup, Operation
from dataloaderpp.ui.quick_load_view import QuickLoadPresenter
from tests.unit.test_ui_quick_load_view import Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def _mapped(setup: Setup) -> QuickLoadPresenter:
    made = setup.presenter()
    assert made.choose_target("Account", Operation.INSERT, None)
    made.imported(made.import_job(setup.clean)())
    made.set_field("Notes", "ParentId")
    return made


def _lookup(made: QuickLoadPresenter, source: str) -> Lookup | None:
    mapping = made._s.mapping
    assert mapping is not None
    return next(e.lookup for e in mapping.fields if e.source == source)


def test_a_lookup_row_offers_record_id_and_the_parents_keys(setup: Setup) -> None:
    made = _mapped(setup)
    assert made.parent_choices("Notes") == (
        ("Record ID", "Id"),
        ("Account: Legacy Key · Advisor suggests", "Account.Legacy_Key__c"),
        ("Account: Name", "Account.Name"),
    )
    assert made.parent_choices("Name") == ()
    rows = {row.source: row for row in made.map_rows()}
    assert rows["Notes"].parent == "Record ID"
    assert rows["Name"].parent == ""


def test_the_pick_is_saved_with_the_mapping(setup: Setup) -> None:
    made = _mapped(setup)
    made.set_parent_key("Notes", "Account.Legacy_Key__c")
    assert _lookup(made, "Notes") == Lookup(object="Account", field="Legacy_Key__c")
    assert {row.source: row for row in made.map_rows()}["Notes"].parent == ("Account: Legacy Key")
    assert made.parent_value("Notes") == "Account.Legacy_Key__c"
    made.save_mapping()
    saved = setup.quick.newest_version(
        setup.ws, made._s.mapping.mapping_id, active_client=setup.cid
    )
    assert saved == made.mapping_version


def test_record_id_and_a_new_field_clear_the_key(setup: Setup) -> None:
    made = _mapped(setup)
    made.set_parent_key("Notes", "Account.Legacy_Key__c")
    made.set_field("Notes", "ParentId")
    assert _lookup(made, "Notes") is not None
    made.set_parent_key("Notes", "Id")
    assert _lookup(made, "Notes") is None
    made.set_parent_key("Notes", "Account.Legacy_Key__c")
    made.set_field("Notes", "Description")
    assert _lookup(made, "Notes") is None
