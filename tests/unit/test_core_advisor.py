"""INT-041: the Load Advisor engine (§11.8, ADV-01-09, ADV-11, AC-35). Synthetic data only."""

import datetime as dt
import json
from pathlib import Path

import pytest

from dataloaderpp.core import advisor
from dataloaderpp.core.advisor import (
    MAX_SCENARIO_BYTES,
    AdviceLine,
    AdviceSource,
    LineState,
    Mode,
    Relationship,
    RelationshipSource,
    Scenario,
    ScenarioTooLargeError,
    Section,
    advise,
    load_order,
    parse_scenario,
    relationships_from_describes,
    render_markdown,
    render_text,
    scenario_sha256,
)
from dataloaderpp.core.errors import ContractError
from dataloaderpp.core.load_settings import LoadSettings
from dataloaderpp.core.lookups import LookupReport
from dataloaderpp.core.mapping import MappingFinding, MappingReport, Readiness
from dataloaderpp.core.preflight import CheckCount, PreflightReport
from dataloaderpp.core.routing import Allocation, LimitValue, OrgLimits
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "advisor"
NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)


def _scenario(name: str = "accounts-contacts.json") -> Scenario:
    return parse_scenario((FIXTURES / name).read_bytes())


def _field(
    name: str,
    *,
    refs: tuple[str, ...] = (),
    external: bool = False,
    unique: bool = False,
    createable: bool | None = True,
) -> FieldInfo:
    return FieldInfo(
        name=name,
        label=name,
        type="reference" if refs else "string",
        reference_to=refs,
        external_id=external,
        unique=unique,
        createable=createable,
    )


def _describes() -> dict[str, ObjectDescribe]:
    account = ObjectDescribe(
        name="Account",
        label="Account",
        fields=(
            _field("Id", createable=False),
            _field("Name"),
            _field("ParentId", refs=("Account",)),
            _field("Old_Ref__c", external=True),
            _field("Legacy_Key__c", external=True, unique=True),
            _field("OwnerId", refs=("User",)),
        ),
    )
    contact = ObjectDescribe(
        name="Contact",
        label="Contact",
        fields=(
            _field("Id", createable=False),
            _field("LastName"),
            _field("AccountId", refs=("Account",)),
            _field("MasterRecordId", refs=("Contact",), createable=False),
        ),
    )
    return {"account": account, "contact": contact}


def _limits(remaining: int = 112_400, maximum: int = 115_000) -> OrgLimits:
    return OrgLimits(
        values={
            Allocation.DAILY_API_REQUESTS: LimitValue(maximum=maximum, remaining=remaining),
            Allocation.DAILY_BULK_API_BATCHES: LimitValue(maximum=15_000, remaining=15_000),
        },
        read_at=NOW,
    )


def _texts(advice: advisor.Advice, section: Section) -> list[str]:
    return [line.text for line in advice.lines if line.section is section]


# The scenario file (ADV-01).


def test_scenario_reads_and_hashes() -> None:
    scenario = _scenario()
    assert [item.name for item in scenario.objects] == ["Contact", "Account"]
    assert scenario.objects[0].counted is advisor.CountSource.MEASURED
    assert scenario.objects[1].counted is advisor.CountSource.TYPED
    assert scenario.threshold == 2_000
    assert scenario.settings == LoadSettings()
    assert len(scenario_sha256(scenario)) == 64
    assert scenario_sha256(scenario) == scenario_sha256(_scenario())


@pytest.mark.parametrize(
    "data",
    [
        {"schema_version": 1, "objects": []},
        {
            "schema_version": 2,
            "objects": [{"name": "Account", "operation": "insert", "records": 1}],
        },
        {
            "schema_version": 1,
            "objects": [{"name": "Account", "operation": "insert", "records": -1}],
        },
        {
            "schema_version": 1,
            "objects": [{"name": "Acc ount", "operation": "insert", "records": 1}],
        },
        {"schema_version": 1, "objects": [{"name": "Account", "operation": "merge", "records": 1}]},
        {
            "schema_version": 1,
            "objects": [{"name": "Account", "operation": "insert", "records": 1}],
            "extra": True,
        },
        {
            "schema_version": 1,
            "objects": [
                {"name": "Account", "operation": "insert", "records": 1},
                {"name": "account", "operation": "update", "records": 1},
            ],
        },
        {
            "schema_version": 1,
            "objects": [{"name": "Account", "operation": "insert", "records": 1}],
            "relationships": [{"child": "Contact", "field": "AccountId", "parent": "Account"}],
        },
    ],
)
def test_bad_scenarios_are_refused_without_values(data: dict[str, object]) -> None:
    with pytest.raises(ContractError) as error:
        parse_scenario(json.dumps(data).encode())
    assert "Acc ount" not in error.value.message


@pytest.mark.parametrize("raw", [b"not json", b"[]", b'{"a": 1, "a": 2}', b"\xff"])
def test_non_json_is_refused(raw: bytes) -> None:
    with pytest.raises(ContractError):
        parse_scenario(raw)


def test_oversized_scenario_is_refused() -> None:
    with pytest.raises(ScenarioTooLargeError):
        parse_scenario(b" " * (MAX_SCENARIO_BYTES + 1))


# Load order (ADV-02).


def _rel(child: str, field: str, parent: str) -> Relationship:
    return Relationship(child=child, field=field, parent=parent, source=RelationshipSource.DECLARED)


def test_parents_come_first_and_ties_go_by_name() -> None:
    order = load_order(
        ["Contact", "Case", "Account", "Asset"],
        [_rel("Contact", "AccountId", "Account"), _rel("Case", "ContactId", "Contact")],
    )
    assert order.order == ("Account", "Asset", "Contact", "Case")
    assert order.two_pass == ()


def test_self_lookup_needs_two_passes() -> None:
    order = load_order(["Account"], [_rel("Account", "ParentId", "Account")])
    assert order.order == ("Account",)
    assert len(order.two_pass) == 1
    assert order.two_pass[0].objects == ("Account",)
    assert order.two_pass[0].fields == ("Account.ParentId",)


def test_cycle_needs_two_passes_never_silently_ordered() -> None:
    order = load_order(
        ["B__c", "A__c", "C__c"],
        [_rel("A__c", "B__c", "B__c"), _rel("B__c", "A__c", "A__c"), _rel("C__c", "A__c", "A__c")],
    )
    assert order.order == ("A__c", "B__c", "C__c")
    assert [item.objects for item in order.two_pass] == [("A__c", "B__c")]
    assert order.two_pass[0].fields == ("A__c.B__c", "B__c.A__c")


def test_relationships_from_describe_keep_scenario_objects_and_createable_fields() -> None:
    found = relationships_from_describes(_scenario(), _describes())
    assert found == (
        Relationship(
            child="Account", field="ParentId", parent="Account", source=RelationshipSource.DESCRIBE
        ),
        Relationship(
            child="Contact", field="AccountId", parent="Account", source=RelationshipSource.DESCRIBE
        ),
    )


# Advice lines.


def test_every_line_has_a_source() -> None:
    with pytest.raises(ValueError, match="AdviceLine"):
        AdviceLine(section=Section.ORDER, state=LineState.INFO, text="x", sources=())
    line = AdviceLine(
        section=Section.ORDER,
        state=LineState.INFO,
        text="x",
        sources=(AdviceSource(id="ADV-02", input="declared"),),
    )
    assert line.citation() == "ADV-02 declared"


def test_offline_ac35_small_scenario() -> None:
    advice = advise(_scenario())
    assert advice.mode is Mode.OFFLINE
    assert all(line.sources for line in advice.lines)
    order = _texts(advice, Section.ORDER)
    assert order[0].startswith("Load Account first, then Contact")
    link = _texts(advice, Section.LINK)
    assert any("Account.Legacy_Key__c" in text for text in link)
    api = _texts(advice, Section.API)
    assert any(text.startswith("Account: REST Collections, 1 request") for text in api)
    assert any(text.startswith("Contact: REST Collections, 3 requests") for text in api)
    api_lines = [line for line in advice.lines if line.section is Section.API]
    assert any(source.id == "DEC-10" for line in api_lines for source in line.sources)
    not_checked = _texts(advice, Section.NOT_CHECKED)
    assert any("DailyApiRequests" in text and "offline" in text for text in not_checked)
    assert any("Values for Contact" in text for text in not_checked)
    assert any("Parent keys for Contact" in text for text in not_checked)
    assert any("translation" in text.lower() for text in not_checked)
    assert not any(line.state is LineState.BLOCKED for line in advice.lines)
    assert advice.blocked is False


def test_counts_say_typed_or_measured() -> None:
    advice = advise(_scenario())
    scenario_lines = _texts(advice, Section.SCENARIO)
    assert scenario_lines == ["Insert 500 Contact (measured) and insert 200 Account (typed)."]


def test_bulk_scenario_cites_the_threshold_and_bulk_cost() -> None:
    advice = advise(_scenario("contacts-30000.json"))
    api = _texts(advice, Section.API)
    contact = next(text for text in api if text.startswith("Contact:"))
    assert contact.startswith("Contact: Bulk 2.0, 1 job, 3 batches")
    assert "above 2,000" in contact
    cost = _texts(advice, Section.COST)
    # Account upsert 1,200 -> 6 requests; Contact 1 Bulk job -> 16 requests; 1 describe each.
    assert cost[0] == "About 24 API requests and 3 Bulk batches in total."


def test_connected_uses_describe_and_limits() -> None:
    scenario = _scenario()
    scenario = scenario.model_copy(update={"relationships": (), "external_ids": ()})
    advice = advise(scenario, describes=_describes(), limits=_limits())
    assert advice.mode is Mode.CONNECTED
    order = [line for line in advice.lines if line.section is Section.ORDER]
    assert order[0].text.startswith("Load Account first, then Contact")
    assert order[0].sources[0].input == "describe Contact"
    assert any("Account.ParentId" in line.text and "two passes" in line.text for line in order)
    link = _texts(advice, Section.LINK)
    assert any("Account.Legacy_Key__c" in text and "unique" in text for text in link)
    cost = _texts(advice, Section.COST)
    assert any("112,400 of 115,000" in text for text in cost)
    assert not any("DailyApiRequests" in t for t in _texts(advice, Section.NOT_CHECKED))


def test_connected_parent_without_external_id_says_what_that_means() -> None:
    describes = _describes()
    describes["account"] = describes["account"].model_copy(
        update={"fields": tuple(f for f in describes["account"].fields if not f.external_id)}
    )
    advice = advise(_scenario().model_copy(update={"external_ids": ()}), describes=describes)
    link = _texts(advice, Section.LINK)
    text = next(t for t in link if "Account" in t)
    assert "no external ID" in text
    assert "query" in text
    assert "source record IDs" in text


def test_offline_without_declared_external_id_is_not_checked() -> None:
    advice = advise(_scenario().model_copy(update={"external_ids": ()}))
    assert any("External ID on Account" in t for t in _texts(advice, Section.NOT_CHECKED))


def test_seeded_blockers_from_preflight_and_mapping() -> None:
    report = PreflightReport(
        readiness=Readiness.BLOCKED,
        mapping=MappingReport(
            readiness=Readiness.BLOCKED,
            findings=(
                MappingFinding(
                    code="required_missing", readiness=Readiness.BLOCKED, target="LastName"
                ),
                MappingFinding(
                    code="unmapped_source", readiness=Readiness.WARNING, source="Secret Column Name"
                ),
            ),
        ),
        rows=500,
        rows_ready=485,
        rows_warning=3,
        rows_blocked=12,
        counts=(
            CheckCount(
                code="picklist_value_invalid",
                field="LeadSource",
                readiness=Readiness.WARNING,
                rows=3,
            ),
            CheckCount(code="key_blank", field="Email", readiness=Readiness.BLOCKED, rows=12),
        ),
    )
    lookups = advisor_lookup_report()
    advice = advise(_scenario(), preflight={"Contact": report}, lookups={"contact": lookups})
    blocks = [line for line in advice.lines if line.section is Section.BLOCKS]
    texts = [line.text for line in blocks]
    assert any("LastName" in t and "required" in t for t in texts)
    assert any("12 rows" in t and "Email" in t for t in texts)
    assert any("12 contacts" in t.lower() or "12 rows" in t for t in texts)
    assert any(source.id == "VAL-04" for line in blocks for source in line.sources)
    warns = _texts(advice, Section.WARNINGS)
    assert any("LeadSource" in t and "3 rows" in t for t in warns)
    assert all("Secret Column Name" not in line.text for line in advice.lines)
    assert advice.blocked is True
    assert not any("Values for Contact" in t for t in _texts(advice, Section.NOT_CHECKED))


def advisor_lookup_report() -> LookupReport:
    return LookupReport(
        readiness=Readiness.BLOCKED,
        rows=500,
        rows_ready=488,
        rows_blocked=12,
        fields=1,
        queries=3,
        counts=(
            CheckCount(
                code="lookup_not_found", field="AccountId", readiness=Readiness.BLOCKED, rows=12
            ),
        ),
    )


def test_lookup_queries_are_counted_in_the_cost() -> None:
    plain = advise(_scenario())
    with_lookups = advise(_scenario(), lookups={"Contact": advisor_lookup_report()})
    assert _texts(plain, Section.COST)[0].startswith("About 6 API requests")
    assert _texts(with_lookups, Section.COST)[0].startswith("About 9 API requests")


def test_bulk_gaps_show_as_warnings() -> None:
    scenario = _scenario("contacts-30000.json")
    scenario = scenario.model_copy(update={"settings": LoadSettings(duplicate_header=True)})
    advice = advise(scenario)
    warns = [line for line in advice.lines if line.section is Section.WARNINGS]
    assert any("duplicate" in line.text.lower() for line in warns)
    assert any(source.id == "LDS-02" for line in warns for source in line.sources)


def test_budget_blocked_is_a_blocker() -> None:
    advice = advise(_scenario(), describes=_describes(), limits=_limits(remaining=100))
    assert advice.blocked is True
    assert any(
        line.state is LineState.BLOCKED for line in advice.lines if line.section is Section.COST
    )


def test_advice_is_deterministic_and_renders() -> None:
    first = advise(_scenario(), describes=_describes(), limits=_limits())
    second = advise(_scenario(), describes=_describes(), limits=_limits())
    assert first == second
    text = render_text(first)
    assert text.splitlines()[0].startswith("Scenario:")
    assert "[ADV-02 describe Contact]" in text
    markdown = render_markdown(first)
    assert markdown.startswith("# Load advice")
    assert "## Load order" in markdown
    assert "`ADV-02`" in markdown
    data = first.model_dump(mode="json")
    assert data["mode"] == "connected"
    assert data["scenario_sha256"] == scenario_sha256(_scenario())
    assert all(line["sources"] for line in data["lines"])
    assert "planning aid" in text


def test_snapshot_advice_uses_describes_and_says_limits_were_not_read() -> None:
    """INT-043: cached describes give the order and links; nothing was read from the org,
    so the advice is a Schema snapshot and the allocation is not checked."""
    scenario = _scenario().model_copy(update={"relationships": (), "external_ids": ()})
    advice = advise(scenario, describes=_describes(), snapshot=True)
    assert advice.mode is Mode.SNAPSHOT
    order = [line for line in advice.lines if line.section is Section.ORDER]
    assert order[0].text.startswith("Load Account first, then Contact")
    assert any("not checked (offline)" in text for text in _texts(advice, Section.NOT_CHECKED))
    assert "Mode: snapshot" in render_text(advice)


def test_snapshot_needs_describes_to_mean_anything() -> None:
    advice = advise(_scenario(), snapshot=True)
    assert advice.mode is Mode.OFFLINE


def test_snapshot_and_limits_together_are_refused() -> None:
    with pytest.raises(ValueError, match="snapshot"):
        advise(_scenario(), describes=_describes(), limits=_limits(), snapshot=True)


# INT-124: hints from how a Bulk job ran


def _ran(**fields: object) -> advisor.JobDiagnostics:
    return advisor.JobDiagnostics.model_validate(fields)


def test_many_retries_suggests_smaller_parts() -> None:
    hints = advisor.job_hints(_ran(retries=12, total_processing_ms=1000, apex_processing_ms=100))
    assert [h.id for h in hints] == ["JOB-RETRIES"]
    assert "smaller parts" in hints[0].text
    assert "record locks" in hints[0].text


def test_mostly_automation_time_names_automation() -> None:
    hints = advisor.job_hints(_ran(retries=0, total_processing_ms=1000, apex_processing_ms=700))
    assert [h.id for h in hints] == ["JOB-AUTOMATION"]
    assert "triggers, flows or other automation" in hints[0].text


def test_both_hints_can_fire_together() -> None:
    hints = advisor.job_hints(_ran(retries=10, total_processing_ms=1000, apex_processing_ms=501))
    assert [h.id for h in hints] == ["JOB-RETRIES", "JOB-AUTOMATION"]


@pytest.mark.parametrize(
    "fields",
    [
        {"retries": 9, "total_processing_ms": 1000, "apex_processing_ms": 500},
        {},
        {"retries": None, "apex_processing_ms": 900},
        {"total_processing_ms": 0, "apex_processing_ms": 0},
    ],
)
def test_no_hint_below_the_thresholds_or_without_numbers(fields: dict[str, object]) -> None:
    assert advisor.job_hints(_ran(**fields)) == ()
