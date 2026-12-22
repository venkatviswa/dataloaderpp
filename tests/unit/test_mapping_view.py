"""INT-031: the Map page presenter, without Qt (VAL-01, VAL-02, VAL-09, mockup 06)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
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
    NO_ENVIRONMENT,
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

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        self.asked.append(object_name)
        if not self.cached:
            raise SchemaNotCachedError()
        return ACCOUNT

    def age(self, object_name: str) -> timedelta | None:
        return None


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


def test_an_uncached_object_offers_load_fields(bench: Workbench) -> None:
    """INT-078: a signed-in user is never told to sign in again."""
    presenter = _presenter(bench, Schema(cached=False))
    presenter.set_object("Account", Operation.UPSERT)
    assert presenter.objects() == ()
    assert presenter.banner() == (
        "Account's fields aren't saved on this computer yet. "
        "Load fields fetches them from Northwind sandbox, read-only."
    )
    assert "sign in" not in presenter.banner().lower()
    assert presenter.describe is None
    assert presenter.can_load_fields() is None


def test_no_environment_bound_says_to_verify_it(bench: Workbench) -> None:
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda e, s: None)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    assert presenter.banner() == (
        "Northwind sandbox isn't connected to an org yet. Connect it in the Environment Manager first."
    )
    assert presenter.can_load_fields() is None


def test_map_needs_an_org_until_the_environment_is_bound(bench: Workbench) -> None:
    """INT-108: with no environment, or one never bound, Map asks for a connected org; a
    bound one with nothing saved yet does not (Load fields fetches it)."""
    unbound = MappingPresenter(bench.mappings, Tables(bench), lambda e, s: None)
    unbound.set_workspace(bench.ws, bench.cid)
    assert unbound.needs_org
    unbound.set_environment("env-1", "Northwind sandbox")
    assert unbound.needs_org
    bound = _presenter(bench)
    bound.set_environment("env-1", "Northwind sandbox")
    assert not bound.needs_org


def test_picking_the_same_environment_again_reads_a_new_binding(bench: Workbench) -> None:
    """INT-108: after a sign-in on the Environment Manager, Map reads the environment
    again, so the card goes away without picking another environment first."""
    sessions: list[TargetSession | None] = [None]
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda e, s: sessions[-1])
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    assert presenter.needs_org
    sessions.append(TargetSession(schema=Schema()))
    presenter.set_environment("env-1", "Northwind sandbox")
    assert not presenter.needs_org


class Org:
    """INT-078: one org behind a fake target port. A signed-in session fetches and saves;
    the cache-only session reads only what was saved."""

    def __init__(self, saved: set[str] | None = None, *, bound: bool = True) -> None:
        self.saved: set[str] = set() if saved is None else saved
        self.bound = bound
        self.sign_ins = 0
        self.refreshed: list[str] = []
        self.ages: dict[str, timedelta] = {}
        self.describes: dict[str, ObjectDescribe] = {}

    def port(self, environment_id: str, sign_in: bool) -> TargetSession | None:
        if not self.bound:
            return None
        if sign_in:
            self.sign_ins += 1
            return TargetSession(schema=_Live(self), org_id="00D000000000001AAA")
        return TargetSession(schema=_Saved(self))


class _Saved:
    def __init__(self, org: Org) -> None:
        self.org = org

    def objects(self) -> GlobalDescribe:
        if "objects" not in self.org.saved:
            raise SchemaNotCachedError()
        return Schema().objects()

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        if object_name not in self.org.saved:
            raise SchemaNotCachedError()
        return self.org.describes.get(object_name, ACCOUNT)

    def age(self, object_name: str) -> timedelta | None:
        return self.org.ages.get(object_name) if object_name in self.org.saved else None


class _Live(_Saved):
    def objects(self) -> GlobalDescribe:
        self.org.saved.add("objects")
        return super().objects()

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        if refresh:
            self.org.refreshed.append(object_name)
        self.org.saved.add(object_name)
        self.org.ages[object_name] = timedelta(0)
        return super().describe(object_name)


def _org_presenter(bench: Workbench, org: Org) -> MappingPresenter:
    presenter = MappingPresenter(bench.mappings, Tables(bench), org.port)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    return presenter


def test_load_fields_fetches_the_object_and_its_list_then_reads_the_cache(
    bench: Workbench,
) -> None:
    org = Org()
    presenter = _org_presenter(bench, org)
    presenter.set_object("Account", Operation.UPSERT)
    assert org.sign_ins == 0
    words = presenter.load_fields()
    assert org.sign_ins == 1
    assert org.saved == {"objects", "Account"}
    fields = len(ACCOUNT.fields)
    assert words == f"Loaded 2 objects and Account's {fields} fields from Northwind sandbox."
    assert presenter.describe is ACCOUNT
    assert presenter.objects() == ("Account", "Contact")
    assert presenter.banner() == "Mapping to Account on Northwind sandbox, from saved fields."
    assert presenter.can_load_fields() is None
    assert presenter.fields_saved


def test_load_fields_with_no_object_lists_the_objects(bench: Workbench) -> None:
    org = Org()
    presenter = _org_presenter(bench, org)
    assert presenter.banner() == "Target: Northwind sandbox. Load fields lists its objects."
    assert presenter.load_fields() == "Loaded 2 objects from Northwind sandbox. Pick an object."
    assert org.saved == {"objects"}
    assert presenter.banner() == "Target: Northwind sandbox. Pick an object."
    assert presenter.can_load_fields() == "Pick an object to load its fields."


def test_load_fields_fetches_only_what_is_missing(bench: Workbench) -> None:
    org = Org({"objects"})
    presenter = _org_presenter(bench, org)
    presenter.set_object("Account", Operation.UPSERT)
    fields = len(ACCOUNT.fields)
    assert presenter.load_fields() == f"Loaded Account's {fields} fields from Northwind sandbox."


def test_load_fields_needs_an_environment_and_a_binding(bench: Workbench) -> None:
    presenter = MappingPresenter(bench.mappings, Tables(bench), Org().port)
    presenter.set_workspace(bench.ws, bench.cid)
    assert presenter.can_load_fields() == NO_ENVIRONMENT
    with pytest.raises(DataLoaderError, match="Connect an org to read its fields"):
        presenter.load_fields()
    unbound = _org_presenter(bench, Org(bound=False))
    with pytest.raises(DataLoaderError, match="isn't connected to an org yet"):
        unbound.load_fields()


def test_a_failed_load_leaves_the_page_as_it_was(bench: Workbench) -> None:
    class Refused(Org):
        def port(self, environment_id: str, sign_in: bool) -> TargetSession | None:
            if sign_in:
                raise DataLoaderError("The saved sign-in has expired.")
            return super().port(environment_id, sign_in)

    org = Refused()
    presenter = _org_presenter(bench, org)
    presenter.set_object("Account", Operation.UPSERT)
    with pytest.raises(DataLoaderError, match="expired"):
        presenter.load_fields()
    assert presenter.describe is None
    assert presenter.can_load_fields() is None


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
    assert (presenter.can_save() or "").startswith("Keep or change the")
    for source in waiting:
        presenter.accept(source)
    assert presenter.can_save() is None


def test_keep_all_suggestions_marks_every_one_reviewed(bench: Workbench) -> None:
    """INT-095: one press keeps every waiting suggestion, and Save turns on."""
    presenter = _ready(bench)
    assert presenter.suggestion_counts() == (0, 0)
    presenter.auto_suggest()
    waiting, high = presenter.suggestion_counts()
    assert waiting == presenter.to_review() > 0
    assert 0 <= high <= waiting
    words = presenter.keep_suggestions()
    assert words == f"Kept {waiting} suggestions. Save the mapping when it looks right."
    assert presenter.to_review() == 0
    assert presenter.unsaved
    assert presenter.can_save() is None
    assert presenter.keep_suggestions() == "No suggestions wait for review."


def test_keep_high_only_leaves_the_rest_to_review(bench: Workbench) -> None:
    """INT-095: Keep high only keeps suggestions at 95% or more and leaves the others."""
    presenter = _ready(bench)
    presenter.auto_suggest()
    rows = presenter._state.rows
    suggested = [r for r in rows if r.target and r.score is not None]
    assert len(suggested) >= 2
    suggested[0].score, suggested[1].score = 0.99, 0.6
    for row in suggested[2:]:
        row.score = 0.97
    waiting, high = presenter.suggestion_counts()
    assert (waiting, high) == (len(suggested), len(suggested) - 1)
    words = presenter.keep_suggestions(high_only=True)
    assert words.startswith(f"Kept {high} high-confidence suggestion")
    assert presenter.to_review() == 1
    assert presenter.suggestion_counts() == (1, 0)
    assert (presenter.can_save() or "") == "Keep or change the 1 suggested field first."


# -- INT-096: Refresh fields ------------------------------------------------------------


def _with_region() -> ObjectDescribe:
    region = ACCOUNT.fields[0].model_copy(
        update={"name": "Region__c", "label": "Region", "custom": True}
    )
    return ACCOUNT.model_copy(update={"fields": (*ACCOUNT.fields, region)})


def test_saved_fields_can_be_fetched_again(bench: Workbench) -> None:
    org = Org({"objects", "Account"})
    org.ages["Account"] = timedelta(days=3)
    presenter = _org_presenter(bench, org)
    presenter.set_object("Account", Operation.INSERT)
    assert presenter.fields_saved
    assert presenter.can_load_fields() is None
    assert presenter.fields_age_words() == "3 days ago"
    org.describes["Account"] = _with_region()
    words = presenter.load_fields()
    assert org.refreshed == ["Account"]
    fields = len(ACCOUNT.fields) + 1
    assert words == (
        f"Refreshed Account's {fields} fields from Northwind sandbox. 1 new: Region__c."
    )
    assert any(f.name == "Region__c" for f in presenter.describe.fields)  # type: ignore[union-attr]
    assert presenter.fields_age_words() == "just now"


def test_a_refresh_keeps_the_links(bench: Workbench) -> None:
    org = Org({"objects", "Account"})
    presenter = _org_presenter(bench, org)
    presenter.choose_table(bench.table.id)
    presenter.set_object("Account", Operation.INSERT)
    presenter.auto_suggest()
    presenter.keep_suggestions()
    before = presenter.rows
    assert presenter.load_fields() == (
        f"Refreshed Account's {len(ACCOUNT.fields)} fields from Northwind sandbox. No new fields."
    )
    assert presenter.rows == before


def test_age_words_read_plainly() -> None:
    from dataloaderpp.ui.mapping_view import age_words

    assert age_words(None) == ""
    assert age_words(timedelta(seconds=20)) == "just now"
    assert age_words(timedelta(minutes=1)) == "1 minute ago"
    assert age_words(timedelta(minutes=45)) == "45 minutes ago"
    assert age_words(timedelta(hours=5)) == "5 hours ago"
    assert age_words(timedelta(days=1)) == "1 day ago"


class _TwoObjects(Schema):
    """Account has the external ID Legacy_Key__c; Contact has none but Id."""

    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe:
        self.asked.append(object_name)
        if object_name == "Contact":
            return ACCOUNT.model_copy(
                update={
                    "name": "Contact",
                    "label": "Contact",
                    "fields": tuple(f for f in ACCOUNT.fields if not f.external_id),
                }
            )
        return ACCOUNT


def test_another_object_drops_a_match_key_it_does_not_have(bench: Workbench) -> None:
    presenter = _presenter(bench, _TwoObjects())
    presenter.choose_table(bench.table.id)
    presenter.set_object("Account", Operation.UPSERT)
    presenter.set_external_id("Legacy_Key__c")
    presenter.set_object("Contact", Operation.UPSERT)
    assert "Legacy_Key__c" not in presenter.external_id_choices()
    assert presenter.external_id is None
    presenter.set_target("Company", "Name")
    assert presenter.can_save() == "Pick the external ID field that upsert matches on."
