"""INT-041: the advisor service composes describe, limits and reports (AC-35). Synthetic only."""

import datetime as dt
import io
import json
import logging
from pathlib import Path

import pytest

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.core.advisor import LineState, Mode, Section, parse_scenario
from dataloaderpp.core.mapping import MappingFinding, MappingReport, Readiness
from dataloaderpp.core.preflight import CheckCount, PreflightReport
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.routing import Allocation, LimitValue, OrgLimits
from dataloaderpp.core.schema import (
    FieldInfo,
    ObjectDescribe,
    SchemaFetchError,
    SchemaNotCachedError,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "advisor"
NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)


class FakeDescribes:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def describe(self, object_name: str) -> ObjectDescribe:
        self.asked.append(object_name)
        fields = {
            "Account": (
                FieldInfo(name="Name", label="Name", type="string"),
                FieldInfo(
                    name="Legacy_Key__c",
                    label="Legacy Key",
                    type="string",
                    external_id=True,
                    unique=True,
                ),
            ),
            "Contact": (
                FieldInfo(name="LastName", label="Last Name", type="string"),
                FieldInfo(
                    name="AccountId", label="Account", type="reference", reference_to=("Account",)
                ),
            ),
        }[object_name]
        return ObjectDescribe(name=object_name, label=object_name, fields=fields)


class FakeLimits:
    def __init__(self, remaining: int = 112_400) -> None:
        self.remaining = remaining
        self.reads = 0

    def read_limits(self) -> OrgLimits:
        self.reads += 1
        return OrgLimits(
            values={
                Allocation.DAILY_API_REQUESTS: LimitValue(
                    maximum=115_000, remaining=self.remaining
                ),
                Allocation.DAILY_BULK_API_BATCHES: LimitValue(maximum=15_000, remaining=14_000),
            },
            read_at=NOW,
        )


class FailingDescribes:
    def describe(self, object_name: str) -> ObjectDescribe:
        raise SchemaFetchError("Salesforce answered the describe request with HTTP 503.")


def _scenario(name: str = "accounts-contacts.json"):  # type: ignore[no-untyped-def]
    return parse_scenario((FIXTURES / name).read_bytes())


def _texts(advice, section: Section) -> list[str]:  # type: ignore[no-untyped-def]
    return [line.text for line in advice.lines if line.section is section]


def _seeded() -> PreflightReport:
    return PreflightReport(
        readiness=Readiness.BLOCKED,
        mapping=MappingReport(
            readiness=Readiness.BLOCKED,
            findings=(
                MappingFinding(
                    code="required_missing", readiness=Readiness.BLOCKED, target="LastName"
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
        ),
    )


def test_offline_service_reads_nothing() -> None:
    advice = AdvisorService().advise(_scenario())
    assert advice.mode is Mode.OFFLINE
    assert any("offline" in text for text in _texts(advice, Section.NOT_CHECKED))


def test_ac35_small_scenario_connected() -> None:
    describes, limits = FakeDescribes(), FakeLimits()
    service = AdvisorService(describes=describes, limits=limits)
    scenario = _scenario().model_copy(update={"relationships": (), "external_ids": ()})
    advice = service.advise(scenario, preflight={"Contact": _seeded()})
    assert advice.mode is Mode.CONNECTED
    assert sorted(describes.asked) == ["Account", "Contact"]
    assert limits.reads == 1
    assert _texts(advice, Section.ORDER)[0].startswith("Load Account first, then Contact")
    assert any("Account.Legacy_Key__c" in t for t in _texts(advice, Section.LINK))
    api = _texts(advice, Section.API)
    assert any(t.startswith("Account: REST Collections, 1 request") for t in api)
    assert any(t.startswith("Contact: REST Collections, 3 requests") for t in api)
    blocks = _texts(advice, Section.BLOCKS)
    assert any("LastName" in t for t in blocks)
    assert any("LeadSource" in t for t in _texts(advice, Section.WARNINGS))
    cost = _texts(advice, Section.COST)
    assert cost[0] == "About 6 API requests and 0 Bulk batches in total."
    assert any("112,400 of 115,000" in t for t in cost)
    assert advice.blocked is True


def test_ac35_large_scenario_picks_bulk() -> None:
    service = AdvisorService(describes=FakeDescribes(), limits=FakeLimits())
    advice = service.advise(_scenario("contacts-30000.json"))
    api = _texts(advice, Section.API)
    contact = next(t for t in api if t.startswith("Contact:"))
    assert contact.startswith("Contact: Bulk 2.0, 1 job, 3 batches")
    assert "2,000" in contact
    assert advice.blocked is False


def test_budget_block_marks_the_advice_blocked() -> None:
    service = AdvisorService(describes=FakeDescribes(), limits=FakeLimits(remaining=50))
    advice = service.advise(_scenario())
    assert advice.blocked is True
    assert any(
        line.state is LineState.BLOCKED for line in advice.lines if line.section is Section.COST
    )


def test_describe_failure_is_not_taken_as_passed() -> None:
    with pytest.raises(SchemaFetchError):
        AdvisorService(describes=FailingDescribes()).advise(_scenario())


def test_log_carries_counts_only() -> None:
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.advisor")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        AdvisorService().advise(_scenario(), preflight={"Contact": _seeded()})
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    for name in ("Contact", "Account", "LastName", "Legacy_Key__c"):
        assert name not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert [line["event"] for line in lines] == ["advisor.advised"]
    fields = lines[0]["fields"]
    assert fields["mode"] == "offline"
    assert fields["objects"] == 2
    assert fields["blocked"] >= 1


def test_snapshot_advice_reads_cached_describes_and_no_limits() -> None:
    """INT-043: advice from the cached schema is labelled Schema snapshot, not Connected,
    and the org's allocation is listed as not checked."""
    describes = FakeDescribes()
    service = AdvisorService(describes=describes, snapshot=True)
    scenario = _scenario().model_copy(update={"relationships": (), "external_ids": ()})
    advice = service.advise(scenario)
    assert advice.mode is Mode.SNAPSHOT
    assert sorted(describes.asked) == ["Account", "Contact"]
    assert _texts(advice, Section.ORDER)[0].startswith("Load Account first, then Contact")
    assert any("not checked" in t for t in _texts(advice, Section.NOT_CHECKED))
    assert all(
        line.state is not LineState.INFO
        for line in advice.lines
        if line.section is Section.NOT_CHECKED
    )


def test_snapshot_without_describes_is_offline() -> None:
    advice = AdvisorService(snapshot=True).advise(_scenario())
    assert advice.mode is Mode.OFFLINE


class HalfCached(FakeDescribes):
    def describe(self, object_name: str) -> ObjectDescribe:
        if object_name == "Contact":
            self.asked.append(object_name)
            raise SchemaNotCachedError
        return super().describe(object_name)


def test_snapshot_names_objects_missing_from_the_cache() -> None:
    scenario = _scenario("accounts-contacts.json")
    advice = AdvisorService(describes=HalfCached(), snapshot=True).advise(scenario)
    assert advice.mode is Mode.SNAPSHOT
    missing = [line.text for line in advice.lines if "schema snapshot" in line.text]
    assert missing == ["Contact: not in the schema snapshot; connect to describe it."]


def test_connected_still_fails_on_a_missing_describe() -> None:
    scenario = _scenario("accounts-contacts.json")
    with pytest.raises(SchemaNotCachedError):
        AdvisorService(describes=HalfCached()).advise(scenario)
