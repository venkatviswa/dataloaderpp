"""INT-140: masking strategies (SPEC §8.2, §8.3, AC-04)."""

from __future__ import annotations

import io
import json
import logging
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.privacy import (
    MASK_STEP,
    CoverageService,
    MaskingService,
    MaskKeyService,
    parse_fixtures,
    parse_policy,
)
from dataloaderpp.application.privacy.masking import (
    FixtureFileInvalidError,
    MaskCoverageRequiredError,
)
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.masking import (
    AREA_CODES,
    DEFAULT_EMAIL_DOMAIN,
    REDACTED,
    FixtureExhaustedError,
    FixtureMissingError,
    FixtureSet,
    MaskPlanIncompleteError,
    MaskRuleUnusableError,
    NamePools,
    allocate_fixtures,
    bucket,
    generalize,
    keyed_values,
    mask_plan,
    phone,
    shift_date,
    shift_offset,
    state_field,
    token_text,
)
from dataloaderpp.core.masking_keys import MaskKey, key_from_text, new_key_text
from dataloaderpp.core.models import Classification
from dataloaderpp.core.privacy_policy import (
    FieldRule,
    Granularity,
    MaskingPolicy,
    Strategy,
    check_coverage,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.fake_rows import name_pools
from dataloaderpp.engines.masking import mask_table
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.secrets import KeyringWorkspaceKeys
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

POOLS = NamePools(
    version="test",
    first_names=("Avery", "Blake", "Casey", "Drew"),
    last_names=("Stone", "Rivers", "Hale", "Moss"),
    streets=("1 Elm St", "2 Oak Ave", "3 Pine Rd"),
    cities=("Springfield", "Riverton", "Lakeside"),
    postal_codes=("10001", "20002", "30003"),
)
KEY = MaskKey(b"k" * 32, "acme-q4-qa-v1")
OTHER_KEY = MaskKey(b"j" * 32, "acme-q4-qa-v1")


def _rule(**values: Any) -> FieldRule:
    return FieldRule.model_validate({"classification": "direct_identifier"} | values)


def _fixtures(*values: str) -> FixtureSet:
    return FixtureSet(set_id="ssn-test", subtype="US SSN test values", approved=True, values=values)


# --- value by value --------------------------------------------------------------------------


def test_a_keyed_strategy_is_the_same_for_the_same_value_and_key() -> None:
    rule = _rule(strategy="synthetic_full_name")
    first = keyed_values(rule, ["Ann Lee", "Bo Chan"], KEY, POOLS)
    again = keyed_values(rule, ["Bo Chan", "Ann Lee"], KEY, POOLS)
    other = keyed_values(rule, ["Ann Lee"], OTHER_KEY, POOLS)

    assert first == again
    assert first["Ann Lee"].split(" ")[0] in POOLS.first_names
    assert first["Ann Lee"].split(" ")[1] in POOLS.last_names
    assert len(other) == 1


def test_a_different_namespace_gives_different_tokens() -> None:
    rule = _rule(strategy="deterministic_token", token_domain="member")
    rotated = MaskKey(b"k" * 32, "acme-q4-qa-v2")
    assert keyed_values(rule, ["M-1"], KEY, POOLS) != keyed_values(rule, ["M-1"], rotated, POOLS)


def test_tokens_are_long_lower_case_and_depend_on_the_token_domain() -> None:
    member = keyed_values(
        _rule(strategy="deterministic_token", token_domain="member"), ["7"], KEY, POOLS
    )
    claim = keyed_values(
        _rule(strategy="deterministic_token", token_domain="claim"), ["7"], KEY, POOLS
    )

    assert re.fullmatch(r"[a-z2-7]{24}", member["7"])
    assert member != claim
    assert token_text(b"\x00" * 32, 8) == "aaaaaaaa"


def test_emails_never_go_to_a_real_domain_by_default() -> None:
    made = keyed_values(_rule(strategy="synthetic_email"), ["ann@client.com"], KEY, POOLS)
    sink = keyed_values(
        _rule(strategy="synthetic_email", domain="qa.example.com"), ["ann@client.com"], KEY, POOLS
    )

    assert made["ann@client.com"].endswith(f"@{DEFAULT_EMAIL_DOMAIN}")
    assert "client" not in made["ann@client.com"]
    assert sink["ann@client.com"].endswith("@qa.example.com")


def test_phone_numbers_stay_in_the_fictional_range() -> None:
    for value in (f"+1 555 {n:04d}" for n in range(200)):
        digest = KEY.digest("synthetic_phone", "mask/1", value)
        made = phone(digest)
        match = re.fullmatch(r"\((\d{3})\) 555-01(\d{2})", made)
        assert match is not None
        assert match.group(1) in AREA_CODES


def test_user_names_and_other_pooled_values_come_from_the_pools() -> None:
    for strategy, pool in (
        ("synthetic_first_name", POOLS.first_names),
        ("synthetic_last_name", POOLS.last_names),
        ("synthetic_street", POOLS.streets),
        ("synthetic_city", POOLS.cities),
        ("synthetic_postal_code", POOLS.postal_codes),
    ):
        made = keyed_values(_rule(strategy=strategy), ["x", "y"], KEY, POOLS)
        assert set(made.values()) <= set(pool)
    user = keyed_values(_rule(strategy="synthetic_username"), ["ann.lee"], KEY, POOLS)["ann.lee"]
    assert re.fullmatch(r"[a-z]+\.[a-z2-7]{8}", user)


def test_fixtures_go_one_per_distinct_value_and_block_when_used_up() -> None:
    fixture = _fixtures("900-00-0001", "900-00-0002")
    given = allocate_fixtures(["111", "222", "111"], fixture, KEY, field="SSN__c")

    assert sorted(given.values()) == ["900-00-0001", "900-00-0002"]
    assert given == allocate_fixtures(["222", "111"], fixture, KEY, field="SSN__c")
    with pytest.raises(FixtureExhaustedError) as caught:
        allocate_fixtures(["111", "222", "333"], fixture, KEY, field="SSN__c")
    assert "333" not in caught.value.message
    assert "3 distinct values" in caught.value.message


def test_a_fixture_set_must_be_approved_and_not_repeat() -> None:
    with pytest.raises(ValueError, match="approved"):
        FixtureSet.model_validate(
            {"set_id": "s", "subtype": "t", "approved": False, "values": ["1"]}
        )
    with pytest.raises(ValueError, match="repeat"):
        _fixtures("1", "1")


def test_a_date_shift_keeps_the_time_and_is_never_zero() -> None:
    assert shift_date("2024-03-01", -1) == "2024-02-29"
    assert shift_date("2024-03-01T10:00:00.000Z", 2) == "2024-03-03T10:00:00.000Z"
    assert shift_date("03/01/2024", 2) is None
    assert shift_date("2024-02-30", 2) is None
    assert shift_date("9999-12-31", 2) is None
    offsets = {shift_offset(KEY.digest("d", "mask/1", str(n)), -2, 2) for n in range(200)}
    assert offsets == {-2, -1, 1, 2}


@pytest.mark.parametrize(
    ("value", "granularity", "expected"),
    [
        ("1984-07-21", Granularity.YEAR, "1984"),
        ("1984-07-21T00:00:00Z", Granularity.MONTH, "1984-07"),
        ("1984-13-01", Granularity.YEAR, None),
        ("37", Granularity.AGE_BAND_5, "35-39"),
        ("37.9", Granularity.AGE_BAND_10, "30-39"),
        ("94", Granularity.AGE_BAND_10, "90+"),
        ("-3", Granularity.AGE_BAND_5, None),
        ("abc", Granularity.AGE_BAND_5, None),
        ("22301", Granularity.ZIP3, "223"),
        ("22301-1234", Granularity.ZIP3, "223"),
        ("SW1A 1AA", Granularity.ZIP3, None),
    ],
)
def test_generalization(value: str, granularity: Granularity, expected: str | None) -> None:
    assert generalize(value, granularity) == expected


def test_buckets_give_the_lower_edge() -> None:
    assert bucket("1234.5", 1000) == "1000"
    assert bucket("-1", 100) == "-100"
    assert bucket("0.37", 0.25) == "0.25"
    assert bucket("n/a", 10) is None
    assert bucket("inf", 10) is None


def test_the_state_field_of_an_address() -> None:
    columns = ["BillingCity", "BillingStateCode", "MailingCity", "MailingState"]
    assert state_field("BillingCity", columns) == "BillingStateCode"
    assert state_field("MailingCity", columns) == "MailingState"
    assert state_field("OtherCity", columns) is None
    assert state_field("Email", columns) is None


# --- the plan --------------------------------------------------------------------------------

POLICY_TOML = """
policy_id = "crm-sandbox"
policy_version = 1
identity_namespace = "acme-q4-qa-v1"
key_ref = "workspace-keyring/qa-mask-v1"
unknown_field_action = "drop"

[objects.Contact]
identity_key = "Legacy_Key__c"

[objects.Contact.fields.Legacy_Key__c]
classification = "sensitive_identifier"
strategy = "deterministic_token"
token_domain = "member"

[objects.Contact.fields.FirstName]
classification = "direct_identifier"
strategy = "synthetic_first_name"

[objects.Contact.fields.Email]
classification = "direct_identifier"
strategy = "synthetic_email"

[objects.Contact.fields.Birthdate]
classification = "quasi_identifier"
strategy = "date_shift"
offset_days_min = -30
offset_days_max = 30

[objects.Contact.fields.SSN__c]
classification = "government_identifier"
strategy = "approved_test_fixture"
fixture_set = "ssn-test"
"""


def _policy(**changes: Any) -> MaskingPolicy:
    base = parse_policy(POLICY_TOML)
    return MaskingPolicy.model_validate(base.model_dump() | changes)


def test_the_plan_takes_the_policy_rules_and_its_defaults() -> None:
    policy = _policy()
    report = check_coverage(policy, "Contact", ["Legacy_Key__c", "FirstName", "Notes__c"])
    plan = dict(mask_plan(policy, report))

    assert plan["Legacy_Key__c"].token_domain == "member"
    assert plan["FirstName"].strategy is Strategy.SYNTHETIC_FIRST_NAME
    assert plan["Notes__c"].strategy is Strategy.DROP


def test_a_field_without_a_strategy_stops_the_plan() -> None:
    policy = _policy(unknown_field_action="block", mode="draft")
    report = check_coverage(policy, "Contact", ["FirstName", "Notes__c"])
    assert report.passed
    with pytest.raises(MaskPlanIncompleteError, match="1 outgoing field"):
        mask_plan(policy, report)


# --- the engine ------------------------------------------------------------------------------


def _table(path: Path, columns: dict[str, list[str | None]]) -> Path:
    rows = len(next(iter(columns.values())))
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1))} | columns).write_parquet(path)
    return path


def _mask(
    tmp_path: Path,
    columns: dict[str, list[str | None]],
    plan: list[tuple[str, FieldRule]],
    *,
    identity: str | None = None,
    fixtures: dict[str, FixtureSet] | None = None,
) -> tuple[pl.DataFrame, Any]:
    source = _table(tmp_path / "in.parquet", columns)
    target = tmp_path / "out.parquet"
    rows, fields, dropped = mask_table(
        source,
        target,
        plan,
        KEY,
        POOLS,
        fixtures or {},
        identity_column=identity,
        object_name="Contact",
    )
    frame = pl.read_parquet(target)
    assert frame.height == rows
    return frame, (fields, dropped)


def test_the_engine_masks_every_field_and_keeps_empties(tmp_path: Path) -> None:
    frame, (fields, dropped) = _mask(
        tmp_path,
        {
            "FirstName": ["Ann", "Bo", "Ann", None, ""],
            "Email": ["ann@client.com", None, "ann@client.com", "x@client.com", "  "],
            "Notes": ["call me", "secret", None, "x", "y"],
            "Title": ["CEO", "CFO", None, "VP", "VP"],
            "Status": ["A", "B", "C", "D", "E"],
        },
        [
            ("FirstName", _rule(strategy="synthetic_first_name")),
            ("Email", _rule(strategy="synthetic_email")),
            ("Notes", _rule(classification="unstructured_sensitive", strategy="drop")),
            ("Title", _rule(strategy="redact")),
            ("Status", _rule(classification="non_sensitive", strategy="keep")),
        ],
    )

    assert frame.columns == [LINEAGE_COLUMN, "FirstName", "Email", "Title", "Status"]
    names = frame["FirstName"].to_list()
    assert names[0] == names[2] != "Ann"
    assert names[3] is None
    assert names[4] == ""
    emails = frame["Email"].to_list()
    assert emails[0] == emails[2]
    assert all(e.endswith("@example.invalid") for e in (emails[0], emails[3]))
    assert emails[1] is None
    assert emails[4] == "  "
    assert frame["Title"].to_list() == [REDACTED, REDACTED, None, REDACTED, REDACTED]
    assert frame["Status"].to_list() == ["A", "B", "C", "D", "E"]
    assert dropped == ("Notes",)
    assert {f.field: f.values_in for f in fields}["Email"] == 3


def test_nothing_of_the_source_survives_a_masked_field(tmp_path: Path) -> None:
    source = ["Ann Lee", "ann.lee@client.com", "Riverbend"]
    frame, _ = _mask(
        tmp_path,
        {"Name": [source[0]], "Email": [source[1]], "City": [source[2]]},
        [
            ("Name", _rule(strategy="synthetic_full_name")),
            ("Email", _rule(strategy="synthetic_email")),
            ("City", _rule(classification="quasi_identifier", strategy="synthetic_city")),
        ],
    )
    written = " ".join(str(v) for v in frame.row(0))
    for word in ("Ann", "Lee", "client", "Riverbend"):
        assert word not in written


def test_a_date_shift_moves_each_person_by_one_offset(tmp_path: Path) -> None:
    rule = _rule(
        classification="quasi_identifier",
        strategy="date_shift",
        offset_days_min=-30,
        offset_days_max=30,
    )
    frame, (fields, _) = _mask(
        tmp_path,
        {
            "Key": ["m1", "m1", "m2", None, "m3"],
            "Admit": ["2024-01-10", "2024-02-01", "2024-01-10", "2024-01-10", "soon"],
            "Discharge": ["2024-01-15", "2024-02-05T08:00:00Z", "2024-01-12", None, None],
        },
        [
            ("Key", _rule(classification="non_sensitive", strategy="keep")),
            ("Admit", rule),
            ("Discharge", rule),
        ],
        identity="Key",
    )
    admit = [date.fromisoformat(v[:10]) for v in frame["Admit"].to_list()[:3]]
    discharge = [date.fromisoformat(v[:10]) for v in frame["Discharge"].to_list()[:3]]

    first = admit[0] - date(2024, 1, 10)
    assert first != timedelta(0)
    assert admit[1] - date(2024, 2, 1) == first
    assert discharge[0] - date(2024, 1, 15) == first
    assert discharge[0] - admit[0] == timedelta(days=5)
    assert frame["Discharge"].to_list()[1].endswith("T08:00:00Z")
    assert frame["Admit"].to_list()[4] is None
    stats = {f.field: f for f in fields}
    assert stats["Admit"].shift_scope == "entity"
    assert stats["Admit"].unreadable == 1


def test_without_an_identity_key_one_offset_covers_the_object(tmp_path: Path) -> None:
    rule = _rule(
        classification="quasi_identifier",
        strategy="date_shift",
        offset_days_min=1,
        offset_days_max=400,
    )
    frame, (fields, _) = _mask(
        tmp_path,
        {"Admit": ["2024-01-10", "2023-05-02", "13/13/2024"]},
        [("Admit", rule)],
    )
    moved = frame["Admit"].to_list()
    first = date.fromisoformat(moved[0]) - date(2024, 1, 10)
    assert date.fromisoformat(moved[1]) - date(2023, 5, 2) == first
    assert moved[2] is None
    assert fields[0].shift_scope == "object"
    assert fields[0].unreadable == 1


def test_generalize_bucket_and_state(tmp_path: Path) -> None:
    frame, (fields, _) = _mask(
        tmp_path,
        {
            "Age__c": ["37", "93", "?"],
            "Income__c": ["51234", "999", "-"],
            "BillingCity": ["Leesburg", "Austin", ""],
            "BillingStateCode": ["VA", "TX", "CA"],
        },
        [
            (
                "Age__c",
                _rule(
                    classification="quasi_identifier",
                    strategy="generalize",
                    granularity="age_band_10",
                ),
            ),
            (
                "Income__c",
                _rule(classification="financial_identifier", strategy="bucket", bucket_size=10000),
            ),
            (
                "BillingCity",
                _rule(
                    classification="quasi_identifier", strategy="generalize", granularity="state"
                ),
            ),
            ("BillingStateCode", _rule(classification="non_sensitive", strategy="keep")),
        ],
    )
    assert frame["Age__c"].to_list() == ["30-39", "90+", None]
    assert frame["Income__c"].to_list() == ["50000", "0", None]
    assert frame["BillingCity"].to_list() == ["VA", "TX", ""]
    assert {f.field: f.unreadable for f in fields} == {
        "Age__c": 1,
        "Income__c": 1,
        "BillingCity": 0,
        "BillingStateCode": 0,
    }


def test_state_without_a_state_field_stops_before_writing(tmp_path: Path) -> None:
    target = tmp_path / "out.parquet"
    with pytest.raises(MaskRuleUnusableError, match="no state field"):
        mask_table(
            _table(tmp_path / "in.parquet", {"MailingCity": ["X"]}),
            target,
            [
                (
                    "MailingCity",
                    _rule(
                        classification="quasi_identifier",
                        strategy="generalize",
                        granularity="state",
                    ),
                )
            ],
            KEY,
            POOLS,
            {},
            identity_column=None,
            object_name="Contact",
        )
    assert not target.exists()


def test_fixtures_in_the_engine(tmp_path: Path) -> None:
    rule = _rule(
        classification="government_identifier",
        strategy="approved_test_fixture",
        fixture_set="ssn-test",
    )
    frame, (fields, _) = _mask(
        tmp_path,
        {"SSN__c": ["111", "222", "111", None]},
        [("SSN__c", rule)],
        fixtures={"ssn-test": _fixtures("900-00-0001", "900-00-0002", "900-00-0003")},
    )
    values = frame["SSN__c"].to_list()
    assert values[0] == values[2]
    assert {values[0], values[1]} <= {"900-00-0001", "900-00-0002", "900-00-0003"}
    assert values[3] is None
    assert fields[0].fixtures_used == 2
    with pytest.raises(FixtureMissingError):
        _mask(tmp_path, {"SSN__c": ["1"]}, [("SSN__c", rule)])
    with pytest.raises(FixtureExhaustedError):
        _mask(
            tmp_path,
            {"SSN__c": ["1", "2"]},
            [("SSN__c", rule)],
            fixtures={"ssn-test": _fixtures("9")},
        )


def test_every_outgoing_field_needs_one_rule(tmp_path: Path) -> None:
    with pytest.raises(MaskPlanIncompleteError):
        _mask(tmp_path, {"A": ["1"], "B": ["2"]}, [("A", _rule(strategy="null"))])
    with pytest.raises(MaskPlanIncompleteError):
        _mask(
            tmp_path, {"A": ["1"]}, [("A", _rule(strategy="null")), ("Z", _rule(strategy="null"))]
        )


def test_the_real_pools_are_made_up_and_stable() -> None:
    first = name_pools()
    assert first == name_pools()
    assert first.version.startswith("faker-")
    assert len(first.first_names) > 100
    assert len(set(first.postal_codes)) == len(first.postal_codes)


# --- fixture files ---------------------------------------------------------------------------


def test_fixture_files_are_toml_and_errors_hide_values() -> None:
    fixture = parse_fixtures(
        'set_id = "ssn-test"\nsubtype = "US SSN test values"\napproved = true\n'
        'values = ["900-00-0001", "900-00-0002"]\n'
    )
    assert fixture.values == ("900-00-0001", "900-00-0002")
    with pytest.raises(FixtureFileInvalidError, match="line"):
        parse_fixtures("values = [")
    with pytest.raises(FixtureFileInvalidError) as caught:
        parse_fixtures(
            'set_id = "s"\nsubtype = "t"\napproved = true\nvalues = ["900-12-3456", "900-12-3456"]\n'
        )
    assert "900-12-3456" not in caught.value.message


# --- the service -----------------------------------------------------------------------------

CSV = (
    b"Legacy_Key__c,FirstName,Email,Birthdate,SSN__c,Notes__c\n"
    b"LM-1,Ann,ann@client.com,1980-02-03,S-111-A,call later\n"
    b"LM-2,Bob,bob@client.com,1975-11-30,S-222-B,\n"
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class MemoryKeyring:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def put(self, ref: Any, value: str) -> None:
        self.items[(ref.service, ref.account)] = value

    def get(self, ref: Any) -> str | None:
        return self.items.get((ref.service, ref.account))

    def delete(self, ref: Any) -> bool:
        return self.items.pop((ref.service, ref.account), None) is not None


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        registry = RegistryService(self.registry_store, now=clock)
        store = FileWorkspaceStore(tmp_path / "data", keys=KeyringWorkspaceKeys(MemoryKeyring()))
        self.store = store
        self.workspaces = WorkspaceService(
            self.registry_store, registry, store, Volume(), now=clock
        )
        self.stream = io.StringIO()
        self.logger = logging.getLogger(f"test.masking.{id(self)}")
        configure_logging(self.stream, Redactor(), logger=self.logger)
        self.keys = MaskKeyService(MemoryKeyring())
        self.coverage = CoverageService(self.workspaces, store, now=clock)
        self.masking = MaskingService(
            self.workspaces, store, self.keys, pools=lambda: POOLS, now=clock, logger=self.logger
        )
        self.client = registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "contacts.csv"
        source.write_bytes(CSV)
        self.table = (
            ImportService(self.workspaces, store, now=clock)
            .import_csv(self.workspace.id, source, CsvOptions(), active_client=self.client.id)
            .table
        )
        self.policy = _policy()
        self.keys.create(self.client.id, self.policy)
        self.fixtures = {"ssn-test": _fixtures("900-00-0001", "900-00-0002")}

    def covered(self, policy: MaskingPolicy | None = None) -> str:
        self.coverage.check(
            self.workspace.id,
            self.table.id,
            policy or self.policy,
            "Contact",
            active_client=self.client.id,
        )
        found = [
            a
            for a in self.workspaces.list_artifacts(self.workspace.id, active_client=self.client.id)
            if a.step_version == "privacy-coverage/1"
        ]
        return found[-1].id

    def masked_frame(self, artifact_id: str) -> pl.DataFrame:
        path = self.workspaces.artifact_path(
            self.workspace.id, artifact_id, active_client=self.client.id
        )
        return pl.read_parquet(path)


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def test_the_service_keeps_a_masked_table_and_logs_counts_only(setup: Setup) -> None:
    run = setup.masking.run(
        setup.workspace.id,
        setup.table.id,
        setup.policy,
        "Contact",
        coverage_artifact_id=setup.covered(),
        fixtures=setup.fixtures,
        active_client=setup.client.id,
    )

    assert run.table.step_version == MASK_STEP
    assert is_table(run.table.step_version)
    assert run.table.classification is Classification.DERIVED_RESTRICTED
    assert run.table.parent_id == setup.table.id
    assert run.summary.rows == 2
    assert run.summary.dropped == ("Notes__c",)
    assert run.summary.pools_version == "test"
    frame = setup.masked_frame(run.table.id)
    assert "Notes__c" not in frame.columns
    assert set(frame["SSN__c"].to_list()) == {"900-00-0001", "900-00-0002"}
    text = frame.write_csv() + setup.stream.getvalue()
    for word in ("LM-1", "Ann", "client.com", "1980-02-03", "S-111-A", "call later"):
        assert word not in text
    events = [json.loads(line) for line in setup.stream.getvalue().splitlines()]
    applied = [e for e in events if e["event"] == "privacy.mask.applied"]
    assert applied[0]["fields"]["rows"] == 2
    assert applied[0]["fields"]["dropped"] == 1


def test_the_service_needs_a_passing_coverage_check_of_the_same_policy(setup: Setup) -> None:
    covered = setup.covered()
    changed = _policy(policy_version=2)
    with pytest.raises(MaskCoverageRequiredError, match="policy changed"):
        setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            changed,
            "Contact",
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )
    with pytest.raises(MaskCoverageRequiredError, match="another object"):
        setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            setup.policy,
            "Lead",
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )
    with pytest.raises(MaskCoverageRequiredError, match="wasn't found"):
        setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            setup.policy,
            "Contact",
            coverage_artifact_id=setup.table.id,
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )
    blocking = _policy(unknown_field_action="block")
    with pytest.raises(MaskCoverageRequiredError, match="blocking"):
        setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            blocking,
            "Contact",
            coverage_artifact_id=setup.covered(blocking),
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )


def test_a_used_up_fixture_set_leaves_no_masked_table(setup: Setup) -> None:
    before = len(setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id))
    covered = setup.covered()
    with pytest.raises(FixtureExhaustedError):
        setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            setup.policy,
            "Contact",
            coverage_artifact_id=covered,
            fixtures={"ssn-test": _fixtures("9")},
            active_client=setup.client.id,
        )
    after = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert len(after) == before + 1
    assert not any(a.step_version == MASK_STEP for a in after)


def test_the_same_run_twice_gives_the_same_table(setup: Setup) -> None:
    covered = setup.covered()
    runs = [
        setup.masking.run(
            setup.workspace.id,
            setup.table.id,
            setup.policy,
            "Contact",
            coverage_artifact_id=covered,
            fixtures=setup.fixtures,
            active_client=setup.client.id,
        )
        for _ in range(2)
    ]
    assert runs[0].table.sha256 == runs[1].table.sha256
    assert runs[0].table.id != runs[1].table.id


def test_a_key_made_from_text_round_trips() -> None:
    text = new_key_text()
    assert key_from_text(text, "n").digest("d", "v", "x") == key_from_text(text, "n").digest(
        "d", "v", "x"
    )
