"""Load settings contract (INT-034, LDS-01, 02, 03, 04, 05, 08, §11.5)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.load_settings import (
    SETTINGS_PREFIX,
    Adapter,
    Assignment,
    ColumnDelimiter,
    DateOrder,
    LineEnding,
    LoadSettings,
    LoadSettingsInvalidError,
    adapter_gaps,
    bulk_job_properties,
    collections_headers,
)
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.models import ExecutionPlan

RULE = "01Q000000000001AAA"


def _settings(**values: Any) -> LoadSettings:
    return parse_contract(LoadSettings, values)


def _mapping(object_name: str, operation: str, **extra: Any) -> Mapping:
    fields = [{"target": "Id", "source": "Id"}]
    return Mapping.model_validate(
        {"mapping_id": "m", "object": object_name, "operation": operation, "fields": fields} | extra
    )


def test_defaults_are_the_safe_choices() -> None:
    settings = LoadSettings()
    assert settings.assignment is Assignment.NONE
    assert settings.assignment_rule_id is None
    assert settings.duplicate_header is False
    assert settings.all_or_none is False
    assert settings.insert_nulls is False
    assert settings.source_time_zone is None
    assert settings.date_order is DateOrder.YMD
    assert settings.column_delimiter is ColumnDelimiter.COMMA
    assert settings.line_ending is LineEnding.LF
    assert settings.collections_batch_size == 200
    assert settings.bulk_records_per_job == 1_000_000
    assert settings.bulk_bytes_per_job == 100_000_000


def test_a_named_rule_needs_its_id_and_only_then() -> None:
    assert _settings(assignment="rule", assignment_rule_id=RULE).assignment_rule_id == RULE
    with pytest.raises(ContractError):
        _settings(assignment="rule")
    with pytest.raises(ContractError):
        _settings(assignment="active", assignment_rule_id=RULE)
    with pytest.raises(ContractError):
        _settings(assignment="rule", assignment_rule_id="001000000000001AAA")


def test_duplicate_options_need_the_header() -> None:
    assert _settings(duplicate_header=True, allow_save=True).allow_save is True
    for option in ("allow_save", "include_record_details", "run_as_current_user"):
        with pytest.raises(ContractError):
            _settings(**{option: True})


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("collections_batch_size", 0),
        ("collections_batch_size", 201),
        ("bulk_records_per_job", 0),
        ("bulk_bytes_per_job", 63),
        ("bulk_bytes_per_job", 100_000_001),
    ],
)
def test_sizes_stay_inside_documented_limits(name: str, bad: int) -> None:
    with pytest.raises(ContractError):
        _settings(**{name: bad})


@pytest.mark.parametrize(
    "zone", ["UTC", "Europe/London", "America/Argentina/Buenos_Aires", "Etc/GMT+5"]
)
def test_zone_names_look_like_iana_names(zone: str) -> None:
    assert _settings(source_time_zone=zone).source_time_zone == zone


@pytest.mark.parametrize("zone", ["", "local", "../etc", "Europe/London; rm", "+05:00"])
def test_zone_names_that_are_not_iana_names_are_refused(zone: str) -> None:
    with pytest.raises(ContractError):
        _settings(source_time_zone=zone)


def test_every_setting_goes_into_the_plan_defaults_included() -> None:
    pairs = LoadSettings().to_plan_settings()
    names = [name for name, _ in pairs]
    assert all(name.startswith(SETTINGS_PREFIX) for name in names)
    assert len(names) == len(set(names)) == len(LoadSettings.model_fields)
    assert dict(pairs)["load.assignment"] == "none"
    assert dict(pairs)["load.assignment_rule_id"] == ""
    assert dict(pairs)["load.insert_nulls"] == "false"
    assert dict(pairs)["load.collections_batch_size"] == "200"


def test_plan_settings_round_trip() -> None:
    settings = _settings(
        assignment="rule",
        assignment_rule_id=RULE,
        duplicate_header=True,
        include_record_details=True,
        all_or_none=True,
        insert_nulls=True,
        source_time_zone="Europe/London",
        date_order="dmy",
        column_delimiter="PIPE",
        line_ending="CRLF",
        collections_batch_size=50,
        bulk_records_per_job=10,
        bulk_bytes_per_job=1000,
    )
    other = (("router.adapter", "bulk2"),)
    assert LoadSettings.from_plan_settings(settings.to_plan_settings() + other) == settings
    assert LoadSettings.from_plan_settings(LoadSettings().to_plan_settings()) == LoadSettings()


def test_reading_back_refuses_missing_unknown_or_invalid_keys() -> None:
    pairs = dict(LoadSettings().to_plan_settings())
    missing = [(k, v) for k, v in pairs.items() if k != "load.insert_nulls"]
    with pytest.raises(LoadSettingsInvalidError):
        LoadSettings.from_plan_settings(missing)
    with pytest.raises(LoadSettingsInvalidError):
        LoadSettings.from_plan_settings([*pairs.items(), ("load.serial", "true")])
    bad = pairs | {"load.collections_batch_size": "999"}
    with pytest.raises(LoadSettingsInvalidError) as error:
        LoadSettings.from_plan_settings(bad.items())
    assert "999" not in error.value.message


def test_a_changed_setting_changes_the_plan_hash() -> None:
    def plan(settings: LoadSettings) -> ExecutionPlan:
        return ExecutionPlan(
            id="pln_" + "0" * 32,
            artifact_id="art_" + "0" * 32,
            artifact_sha256="a" * 64,
            mapping_sha256="b" * 64,
            target_org_id="00D000000000001AAA",
            target_environment_id="env_" + "0" * 32,
            target_binding_id="bnd_" + "0" * 32,
            target_profile_id="prf_" + "0" * 32,
            operation="insert",
            api_version="62.0",
            settings=settings.to_plan_settings(),
            policy_version="1",
            created_at=dt.datetime(2026, 12, 13, tzinfo=dt.UTC),
        )

    base = plan(LoadSettings()).plan_hash
    assert plan(_settings(insert_nulls=True)).plan_hash != base
    assert plan(_settings(assignment="active")).plan_hash != base


def test_assignment_header_is_always_sent() -> None:
    assert dict(collections_headers(LoadSettings())) == {"Sforce-Auto-Assign": "FALSE"}
    assert dict(collections_headers(_settings(assignment="active")))["Sforce-Auto-Assign"] == "TRUE"
    named = _settings(assignment="rule", assignment_rule_id=RULE)
    assert dict(collections_headers(named))["Sforce-Auto-Assign"] == RULE


def test_duplicate_rule_header_only_when_asked() -> None:
    headers = dict(collections_headers(_settings(duplicate_header=True, allow_save=True)))
    assert headers["Sforce-Duplicate-Rule-Header"] == (
        "allowSave=true; includeRecordDetails=false; runAsCurrentUser=false"
    )


def test_bulk_job_properties() -> None:
    props = bulk_job_properties(_mapping("Account", "insert"), LoadSettings())
    assert props == {
        "object": "Account",
        "operation": "insert",
        "contentType": "CSV",
        "columnDelimiter": "COMMA",
        "lineEnding": "LF",
    }
    upsert = _mapping("Account", "upsert", external_id_field="Code__c")
    tuned = _settings(column_delimiter="TAB", line_ending="CRLF")
    props = bulk_job_properties(upsert, tuned)
    assert props["externalIdFieldName"] == "Code__c"
    assert props["columnDelimiter"] == "TAB"
    assert props["lineEnding"] == "CRLF"


def test_bulk_assignment_rule_only_for_case_and_lead() -> None:
    named = _settings(assignment="rule", assignment_rule_id=RULE)
    assert bulk_job_properties(_mapping("Case", "insert"), named)["assignmentRuleId"] == RULE
    assert bulk_job_properties(_mapping("lead", "update"), named)["assignmentRuleId"] == RULE
    assert "assignmentRuleId" not in bulk_job_properties(_mapping("Account", "insert"), named)
    assert "assignmentRuleId" not in bulk_job_properties(_mapping("Case", "insert"), LoadSettings())


def test_gaps_on_bulk_only() -> None:
    risky = _settings(duplicate_header=True, assignment="active")
    assert adapter_gaps(risky, Adapter.COLLECTIONS, "Case") == ()
    codes = {gap.code for gap in adapter_gaps(risky, Adapter.BULK2, "Case")}
    assert codes == {"duplicate_rules_not_on_bulk", "assignment_active_not_on_bulk"}
    named = _settings(assignment="rule", assignment_rule_id=RULE)
    assert [g.code for g in adapter_gaps(named, Adapter.BULK2, "Account")] == [
        "assignment_rule_object_not_on_bulk"
    ]
    assert adapter_gaps(named, Adapter.BULK2, "Lead") == ()
    assert adapter_gaps(LoadSettings(), Adapter.BULK2, "Account") == ()


def test_summary_lines_say_each_choice_in_plain_words() -> None:
    lines = LoadSettings().summary_lines()
    text = "\n".join(lines)
    assert "Assignment rules: not run" in text
    assert "Blank values: no change" in text
    assert "Times without a zone: refused" in text
    assert "Dates: year-month-day only" in text
    zoned = "\n".join(
        _settings(
            source_time_zone="Europe/London", date_order="dmy", insert_nulls=True
        ).summary_lines()
    )
    assert "Europe/London" in zoned
    assert "day-first" in zoned
    assert "marked to clear" in zoned
