"""INT-043: the Load Advisor page's presenter (§11.8, ADV-01, ADV-06, ADV-08, ADV-11).
Synthetic only; no request is made."""

import datetime as dt
import json
from pathlib import Path

import pytest

from dataloaderpp.core.advisor import CountSource, LineState, Mode, Section
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.models import Operation
from dataloaderpp.core.preview import TableChoice, TableKind
from dataloaderpp.core.routing import Allocation, LimitValue, OrgLimits
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.ui.advisor_view import (
    NO_ADVICE,
    NO_TARGET,
    NOT_BOUND,
    AdvisorInputError,
    AdvisorPresenter,
    AdvisorSources,
    advice_json,
)

CREATED = dt.datetime(2026, 12, 14, 9, 30, tzinfo=dt.UTC)
SHA = "a" * 64


class FakeTables:
    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        return (
            TableChoice(
                artifact_id="art_contacts", kind=TableKind.TRANSFORMED, rows=500, created_at=CREATED
            ),
            TableChoice(
                artifact_id="art_unknown", kind=TableKind.IMPORTED, rows=None, created_at=CREATED
            ),
        )


def _mapping(mapping_id: str, obj: str, operation: str) -> Mapping:
    return Mapping.model_validate(
        {
            "mapping_id": mapping_id,
            "object": obj,
            "operation": operation,
            "fields": [{"target": "Name", "source": "name"}],
        }
    )


class FakeMappings:
    def __init__(self) -> None:
        self.saved = {
            "accounts": _mapping("accounts", "Account", "insert"),
            "contacts": _mapping("contacts", "Contact", "update"),
        }

    def mappings(self, workspace_id: str, *, active_client: str | None) -> list[MappingVersion]:
        return [
            MappingVersion(mapping_id=key, version=1, sha256=SHA, saved_at=CREATED, entries=1)
            for key in self.saved
        ]

    def load(
        self,
        workspace_id: str,
        mapping_id: str,
        version: int | None = None,
        *,
        active_client: str | None,
    ) -> tuple[MappingVersion, Mapping]:
        record = MappingVersion(
            mapping_id=mapping_id, version=1, sha256=SHA, saved_at=CREATED, entries=1
        )
        return record, self.saved[mapping_id]


class FakeDescribes:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def describe(self, object_name: str) -> ObjectDescribe:
        self.asked.append(object_name)
        fields = {
            "Account": (FieldInfo(name="Name", label="Name", type="string"),),
            "Contact": (
                FieldInfo(name="LastName", label="Last Name", type="string"),
                FieldInfo(
                    name="AccountId", label="Account", type="reference", reference_to=("Account",)
                ),
            ),
        }[object_name]
        return ObjectDescribe(name=object_name, label=object_name, fields=fields)


class FakeLimits:
    def __init__(self) -> None:
        self.reads = 0

    def read_limits(self) -> OrgLimits:
        self.reads += 1
        return OrgLimits(
            values={Allocation.DAILY_API_REQUESTS: LimitValue(maximum=115_000, remaining=112_400)},
            read_at=CREATED,
        )


class FakeSources:
    def __init__(self, *, bound: bool = True) -> None:
        self.bound = bound
        self.calls: list[tuple[str, bool]] = []
        self.describes = FakeDescribes()
        self.limits = FakeLimits()

    def __call__(self, environment_id: str, connected: bool) -> AdvisorSources | None:
        self.calls.append((environment_id, connected))
        if not self.bound:
            return None
        if connected:
            return AdvisorSources(
                describes=self.describes,
                limits=self.limits,
                snapshot=False,
                org_id="00Dsynthetic01",
            )
        return AdvisorSources(describes=self.describes, limits=None, snapshot=True)


def _presenter(sources: FakeSources | None = None) -> AdvisorPresenter:
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), sources or FakeSources())
    presenter.set_workspace("ws_1", "cl_1")
    return presenter


def _two_objects(presenter: AdvisorPresenter) -> None:
    presenter.set_name(0, "Contact")
    presenter.set_records(0, 500)
    index = presenter.add_row()
    presenter.set_name(index, "Account")
    presenter.set_records(index, 200)


def test_starts_with_one_blank_row_offline_and_no_advice() -> None:
    presenter = _presenter()
    assert len(presenter.rows) == 1
    assert presenter.mode is Mode.OFFLINE
    assert presenter.target_text == NO_TARGET
    assert presenter.summary == NO_ADVICE
    assert presenter.advice is None


def test_offline_advice_reads_nothing_and_says_so() -> None:
    sources = FakeSources()
    presenter = _presenter(sources)
    _two_objects(presenter)
    view = presenter.advise_now()
    assert sources.calls == []
    assert view.mode_text == "Offline"
    assert view.heading.startswith("Insert")
    assert "into" not in view.heading
    assert view.not_checked
    assert all(row.state_text == "Not checked" for row in view.not_checked)


def test_a_target_defaults_to_the_schema_snapshot() -> None:
    sources = FakeSources()
    presenter = _presenter(sources)
    presenter.set_environment("env_uat", "Northwind / Sales / UAT")
    _two_objects(presenter)
    assert presenter.snapshot
    assert presenter.mode is Mode.SNAPSHOT
    assert not presenter.needs_sign_in
    view = presenter.advise_now()
    assert sources.calls == [("env_uat", False)]
    assert sources.limits.reads == 0
    assert view.mode_text == "Schema snapshot"
    assert "into Northwind" in view.heading
    order = [row.text for row in view.rows if row.section == "Load order"]
    assert order
    assert order[0].startswith("Load Account first, then Contact")


def test_turning_the_snapshot_off_signs_in_and_reads_limits() -> None:
    sources = FakeSources()
    presenter = _presenter(sources)
    presenter.set_environment("env_uat", "UAT")
    presenter.set_snapshot(False)
    _two_objects(presenter)
    assert presenter.needs_sign_in
    view = presenter.advise_now()
    assert sources.calls == [("env_uat", True)]
    assert sources.limits.reads == 1
    assert view.mode_text == "Connected"
    assert "(00Dsynthetic01)" in view.heading


def test_an_unbound_target_says_to_connect_first() -> None:
    presenter = _presenter(FakeSources(bound=False))
    presenter.set_environment("env_new", "New")
    _two_objects(presenter)
    with pytest.raises(AdvisorInputError, match="no saved sign-in"):
        presenter.advise_now()
    assert NOT_BOUND.startswith("This environment")


def test_counts_are_typed_or_measured_with_the_table_named() -> None:
    presenter = _presenter()
    _two_objects(presenter)
    choices = presenter.table_choices()
    assert [artifact for artifact, _label in choices] == ["art_contacts"]
    presenter.count_from_table(0, "art_contacts")
    row = presenter.rows[0]
    assert row.counted is CountSource.MEASURED
    assert row.records == 500
    assert row.counted_text == "measured"
    assert "Contact count measured from" in presenter.counts_line
    assert "Account count typed by you" in presenter.counts_line
    presenter.set_records(0, 7)
    assert presenter.rows[0].counted is CountSource.TYPED
    assert presenter.rows[0].table is None


def test_a_table_without_a_row_count_is_refused() -> None:
    presenter = _presenter()
    with pytest.raises(AdvisorInputError, match="no row count"):
        presenter.count_from_table(0, "art_unknown")


def test_saved_mappings_fill_rows_once_each() -> None:
    presenter = _presenter()
    assert presenter.use_saved_mappings() == 2
    names = [(row.name, row.operation) for row in presenter.rows]
    assert names == [("Account", Operation.INSERT), ("Contact", Operation.UPDATE)]
    assert presenter.use_saved_mappings() == 0


def test_saved_mappings_need_a_workspace() -> None:
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
    with pytest.raises(AdvisorInputError, match="workspace"):
        presenter.use_saved_mappings()
    assert presenter.table_choices() == []


@pytest.mark.parametrize(
    ("name", "message"),
    [("", "at least one object"), ("Not an object!", "isn't an object API name")],
)
def test_bad_rows_are_explained(name: str, message: str) -> None:
    presenter = _presenter()
    presenter.set_name(0, name)
    if not name:
        presenter.set_records(0, 0)
    with pytest.raises(AdvisorInputError, match=message):
        presenter.scenario()


def test_a_count_without_a_name_and_duplicates_are_refused() -> None:
    presenter = _presenter()
    presenter.set_records(0, 5)
    with pytest.raises(AdvisorInputError, match="object API name"):
        presenter.scenario()
    presenter.set_name(0, "Account")
    index = presenter.add_row()
    presenter.set_name(index, "account")
    with pytest.raises(AdvisorInputError, match="once"):
        presenter.scenario()


def test_removing_the_last_row_leaves_a_blank_one() -> None:
    presenter = _presenter()
    presenter.set_name(0, "Account")
    presenter.remove_row(0)
    assert len(presenter.rows) == 1
    assert presenter.rows[0].name == ""


def test_any_change_clears_the_advice() -> None:
    presenter = _presenter()
    _two_objects(presenter)
    presenter.advise_now()
    assert presenter.advice is not None
    presenter.set_operation(0, Operation.UPSERT)
    assert presenter.advice is None
    presenter.advise_now()
    presenter.set_environment("env_uat", "UAT")
    assert presenter.view is None


def test_summary_counts_blocks_and_warnings() -> None:
    presenter = _presenter()
    _two_objects(presenter)
    presenter.advise_now()
    advice = presenter.advice
    assert advice is not None
    states = [line.state for line in advice.lines]
    summary = presenter.summary
    if LineState.BLOCKED in states:
        assert "block" in summary
    elif LineState.WARNING in states:
        assert "warning" in summary
    else:
        assert summary == "No blocks or warnings in what was checked."


def test_exports_match_the_cli_and_leave_no_values(tmp_path: Path) -> None:
    presenter = _presenter()
    with pytest.raises(AdvisorInputError):
        presenter.export_text("markdown")
    _two_objects(presenter)
    presenter.advise_now()
    advice = presenter.advice
    assert advice is not None
    markdown = presenter.export_text("markdown")
    assert markdown.startswith("# Load advice")
    data = json.loads(presenter.export_text("json"))
    assert data == json.loads(advice_json(advice))
    assert data["mode"] == "offline"
    message = presenter.export("json", tmp_path / "load-advice.json")
    assert message == "Saved the advice to load-advice.json."
    assert (tmp_path / "load-advice.json").read_text(encoding="utf-8").endswith("\n")
    with pytest.raises(AdvisorInputError, match="Unknown export"):
        presenter.export_text("xml")


def test_the_job_captures_the_scenario_before_it_runs() -> None:
    presenter = _presenter()
    _two_objects(presenter)
    job = presenter.advice_job()
    presenter.set_name(0, "Lead")
    advice, org = job()
    assert org is None
    scenario_line = next(line for line in advice.lines if line.section is Section.SCENARIO)
    assert "Contact" in scenario_line.text
    assert "Lead" not in scenario_line.text


def test_a_new_workspace_keeps_typed_rows_and_drops_measured_ones() -> None:
    presenter = _presenter()
    _two_objects(presenter)
    presenter.count_from_table(0, "art_contacts")
    presenter.set_workspace("ws_2", "cl_1")
    assert [row.name for row in presenter.rows] == ["Account"]


def test_rows_are_capped() -> None:
    presenter = _presenter()
    for _ in range(49):
        presenter.add_row()
    with pytest.raises(AdvisorInputError, match="at most 50"):
        presenter.add_row()
