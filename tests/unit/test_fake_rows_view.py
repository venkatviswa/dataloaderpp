"""INT-135: the Make up rows dialog's presenter (boards 39 and 40).

Venkat said "Build it as drawn" (Dec 25) for boards 39 and 40. The boards first said
"Fills 14 fields" over a list of 15; the screen's counts come from the plan the engine
uses, so they always match the list under them.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.fake_data import FakeData, FakeDataService
from dataloaderpp.core.fake_data import FakeRequest, SkipReason, plan_fake_fields
from dataloaderpp.core.schema import (
    GlobalDescribe,
    ObjectDescribe,
    ObjectSummary,
    SchemaNotCachedError,
)
from dataloaderpp.core.workspace import WorkspaceEnvironmentMismatchError
from dataloaderpp.ui.fake_rows_view import (
    ALL_REQUIRED,
    Blocked,
    FakeRowsPresenter,
    filled_groups,
    left_out_groups,
)
from dataloaderpp.ui.mapping_view import TargetSession
from tests.unit._workbench import Workbench
from tests.unit.test_fake_data import contact, text, typed

ENV = "env-uat"


class Schema:
    """A saved schema with Contact, a Lead the global list names but whose fields aren't
    saved, a read-only object and an object with nothing to fill."""

    def __init__(self, describe: ObjectDescribe | None = None) -> None:
        self.contact = describe or contact()
        self.refreshed: list[str] = []

    def objects(self) -> GlobalDescribe:
        return GlobalDescribe(
            objects=(
                ObjectSummary(name="Contact", label="Contact", createable=True),
                ObjectSummary(name="Lead", label="Lead", createable=True),
                ObjectSummary(name="Report", label="Report", createable=False),
                ObjectSummary(name="Empty__c", label="Empty", createable=True),
            )
        )

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        if refresh:
            self.refreshed.append(object_name)
            return self.contact
        if object_name == "Contact":
            return self.contact
        if object_name == "Empty__c":
            return ObjectDescribe(
                name="Empty__c", label="Empty", fields=(typed("Id", "id", createable=False),)
            )
        raise SchemaNotCachedError

    def age(self, object_name: str) -> timedelta | None:
        return timedelta(minutes=5)


def presenter(
    schema: Schema | None = None,
    *,
    maker: FakeDataService | None = None,
    client: str = "cli-1",
) -> FakeRowsPresenter:
    session = TargetSession(schema=schema or Schema())
    return FakeRowsPresenter(
        lambda env, sign_in: session if env == ENV else None,
        maker or FakeDataService.__new__(FakeDataService),
        lambda env: client,
    )


def test_the_count_is_the_plans_own_field_list() -> None:
    preview = presenter().preview(ENV, "UAT", "Contact", required_only=False)
    plan = plan_fake_fields(contact())
    assert preview.fill_count == len(plan.columns)
    assert preview.fills_text == f"Fills {len(plan.columns)} fields"
    listed = [name for group in preview.filled for name in group.fields]
    assert sorted(listed) == sorted(column.name for column in plan.columns)
    assert preview.leave_count == len(plan.skipped)
    assert preview.leaves_text == f"Leaves out {len(plan.skipped)}"


def test_filled_fields_are_grouped_by_what_they_are_made_as() -> None:
    groups = {g.made_as: g.fields for g in filled_groups(plan_fake_fields(contact()))}
    assert groups["one made-up person per row"] == ("FirstName", "LastName")
    assert groups["unique, always @example.com"] == ("Email",)
    assert groups["555-0100 to 555-0199"] == ("Phone",)
    address = groups["one address; the postal code matches the state"]
    assert "MailingCity" in address
    assert "MailingStateCode" in address
    assert groups["unique (external ID)"] == ("Legacy_Key__c",)
    assert groups["values allowed by Active__c"] == ("Tier__c",)


def test_left_out_fields_are_grouped_by_reason_with_plain_words() -> None:
    groups = {g.reason: g for g in left_out_groups(plan_fake_fields(contact()))}
    lookups = groups[SkipReason.LOOKUP]
    assert lookups.fields == ("AccountId",)
    assert lookups.text == "Lookups (AccountId)"
    assert "sandbox seeding" in lookups.why
    assert "Full_Name__c" in groups[SkipReason.NOT_CREATEABLE].fields
    assert groups[SkipReason.NOT_CREATEABLE].text.startswith("You can't create them (Id, ")
    assert set(groups[SkipReason.FILLED_BY_CODE].fields) == {"MailingState", "MailingCountry"}


def test_every_required_field_filled_says_so() -> None:
    preview = presenter().preview(ENV, "UAT", "Contact", required_only=False)
    assert preview.required_missing == ()
    assert preview.warning == ""
    assert preview.can_make
    assert ALL_REQUIRED == "Every required field can be filled."
    assert preview.saved == "Schema saved for UAT, 5 minutes ago"


def test_a_required_lookup_is_a_warning_and_still_can_be_made() -> None:
    region = typed("Region__c", "reference", reference_to=("Region__c",), nillable=False)
    preview = presenter(Schema(contact(region))).preview(ENV, "UAT", "Contact", required_only=False)
    assert preview.required_missing == ("Region__c",)
    assert preview.warning.startswith("Region__c is required and can't be made up (lookups).")
    assert "A load of these rows would fail." in preview.warning
    assert preview.can_make


def test_only_what_a_record_needs_fills_fewer_fields() -> None:
    every = presenter().preview(ENV, "UAT", "Contact", required_only=False)
    needed = presenter().preview(ENV, "UAT", "Contact", required_only=True)
    assert needed.fill_count < every.fill_count
    assert "LastName" in [name for g in needed.filled for name in g.fields]
    assert any(g.reason is SkipReason.OPTIONAL for g in needed.left_out)


def test_objects_are_the_createable_ones_by_name() -> None:
    objects = presenter().objects(ENV, "UAT")
    assert objects.blocked is None
    assert objects.names == ("Contact", "Empty__c", "Lead")


def test_no_environment_asks_for_one() -> None:
    objects = presenter().objects(None, "")
    assert objects.blocked is Blocked.NO_ENVIRONMENT
    assert objects.title == "Pick an environment first"


def test_no_saved_schema_asks_to_connect_once() -> None:
    objects = presenter().objects("env-other", "Prod")
    assert objects.blocked is Blocked.NOT_SAVED
    assert objects.title == "Connect to Prod once first"
    assert "Nothing is read from Salesforce while rows are made." in objects.text


def test_an_object_whose_fields_arent_saved_offers_refresh_schema() -> None:
    preview = presenter().preview(ENV, "UAT", "Lead", required_only=False)
    assert preview.refresh
    assert "Lead's fields aren't saved for UAT yet" in preview.problem
    assert not preview.can_make


def test_an_object_with_nothing_to_fill_cant_be_made() -> None:
    preview = presenter().preview(ENV, "UAT", "Empty__c", required_only=False)
    assert "no field the app can fill" in preview.problem
    assert not preview.refresh
    assert not preview.can_make


def test_refresh_schema_reads_the_object_through_the_saved_sign_in() -> None:
    schema = Schema()
    words = presenter(schema).refresh_schema(ENV, "UAT", "Lead")
    assert schema.refreshed == ["Lead"]
    assert words.startswith("Saved Lead's")


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    made = Workbench(tmp_path)
    yield made
    made.close()


def test_make_stores_a_table_and_says_what_was_made(bench: Workbench) -> None:
    rows = presenter(maker=FakeDataService(bench.imports), client=bench.cid)
    made = rows.make(
        bench.ws,
        bench.cid,
        ENV,
        "Contact",
        FakeRequest(rows=25, seed=42),
        active_client=bench.cid,
    )
    assert made.rows == 25
    assert made.table_id
    filled = len(made.data.plan.columns)
    assert made.summary == f"Made 25 rows with {filled} fields filled. Nothing was loaded."
    assert made.chips == ("Made up", "25 rows", "seed 42")
    assert dict(made.facts)["Names and addresses"] == "United States"
    assert dict(made.facts)["Made with"].startswith("Faker ")
    assert made.missing_text == ""


class Maker:
    def __init__(self) -> None:
        self.calls = 0

    def make(
        self,
        workspace_id: str,
        describe: ObjectDescribe,
        request: FakeRequest,
        *,
        active_client: str | None,
    ) -> FakeData:
        self.calls += 1
        raise AssertionError("nothing should be made")


def test_an_environment_of_another_client_is_refused_before_anything_is_made() -> None:
    maker = Maker()
    session = TargetSession(schema=Schema())
    rows = FakeRowsPresenter(lambda env, sign_in: session, maker, lambda env: "cli-other")
    with pytest.raises(WorkspaceEnvironmentMismatchError):
        rows.make(
            "ws-1", "cli-1", ENV, "Contact", FakeRequest(rows=5, seed=1), active_client="cli-1"
        )
    with pytest.raises(WorkspaceEnvironmentMismatchError):
        rows.make("ws-1", None, ENV, "Contact", FakeRequest(rows=5, seed=1), active_client=None)
    assert maker.calls == 0


def test_values_never_reach_the_preview() -> None:
    """The dialog names fields and kinds; no made-up value is in its text."""
    preview = presenter(Schema(contact(text("Nickname__c", 30)))).preview(
        ENV, "UAT", "Contact", required_only=False
    )
    words = " ".join(g.made_as for g in preview.filled)
    assert "@example.com" in words  # the domain rule, not a value
    assert not any(ch.isdigit() for ch in words.replace("555-0100 to 555-0199", ""))
