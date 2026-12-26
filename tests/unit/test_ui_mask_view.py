"""The Mask page's presenter (INT-144): scan, review, mask, check and approve."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.privacy import (
    MASK_STEP,
    ClientPolicyService,
    CoverageService,
    DetectionService,
    MaskingService,
    MaskKeyService,
    PrivacyGateService,
)
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.privacy_gate import GateState
from dataloaderpp.core.privacy_policy import (
    PolicyClassification,
    PolicyInvalidError,
    PolicyMode,
    Strategy,
)
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.privacy_policies import PolicyFolder
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.secrets import KeyringWorkspaceKeys
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore
from dataloaderpp.ui.mask_view import (
    NO_POLICY,
    NO_TABLE_MADE,
    STARTER_OFF,
    MaskPresenter,
    MaskServices,
    strategy_choices,
)
from tests.unit.test_masking_strategies import CSV, POLICY_TOML, POOLS, MemoryKeyring

FIXTURES = """
set_id = "ssn-test"
subtype = "US SSN test values"
approved = true
values = ["900-00-0001", "900-00-0002"]
"""


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Bench:
    def __init__(self, tmp: Path, csv: bytes = CSV) -> None:
        self.tmp = tmp
        self.store = SqliteRegistry.open(tmp / "data" / "registry.sqlite")
        clock = Clock()
        registry = RegistryService(self.store, now=clock)
        files = FileWorkspaceStore(tmp / "data", keys=KeyringWorkspaceKeys(MemoryKeyring()))
        workspaces = WorkspaceService(self.store, registry, files, Volume(), now=clock)
        keys = MaskKeyService(MemoryKeyring())
        self.services = MaskServices(
            workspaces=workspaces,
            registry=registry,
            detection=DetectionService(workspaces, files, now=clock),
            coverage=CoverageService(workspaces, files, now=clock),
            masking=MaskingService(workspaces, files, keys, pools=lambda: POOLS, now=clock),
            gate=PrivacyGateService(workspaces, files, pools=lambda: POOLS, now=clock),
            policies=ClientPolicyService(PolicyFolder(tmp / "data")),
            keys=keys,
        )
        self.client = registry.create_client("Acme")
        self.workspace = workspaces.create(self.client.id, "Q4").workspace
        source = tmp / "contacts.csv"
        source.write_bytes(csv)
        self.table = (
            ImportService(workspaces, files, now=clock)
            .import_csv(self.workspace.id, source, CsvOptions(), active_client=self.client.id)
            .table
        )
        self.fixtures = tmp / "ssn.toml"
        self.fixtures.write_text(FIXTURES, encoding="utf-8")

    def presenter(self) -> MaskPresenter:
        page = MaskPresenter(self.services)
        page.show_workspace(self.workspace.id, self.client.id)
        return page

    def with_policy(self) -> MaskPresenter:
        self.services.policies.replace(self.client.id, POLICY_TOML)
        return self.presenter()

    def masked(self) -> list[str]:
        return [
            a.id
            for a in self.services.workspaces.list_artifacts(
                self.workspace.id, active_client=self.client.id
            )
            if a.step_version == MASK_STEP
        ]


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = Bench(tmp_path)
    try:
        yield made
    finally:
        made.store.close()


def _all_text(page: MaskPresenter) -> str:
    parts = [page.header(), page.coverage_line(), page.warning(), page.kept_line()]
    for row in page.rows():
        parts += [row.field, row.found, row.evidence, row.classification, row.strategy]
        detail = page.detail(row.field)
        assert detail is not None
        parts += [detail.found_as, detail.matched, *detail.evidence, *detail.findings]
    return "\n".join(parts)


def test_without_a_policy_the_page_says_to_start_from_a_starter(bench: Bench) -> None:
    page = bench.presenter()

    assert page.policy_line() == NO_POLICY
    assert page.source_id == bench.table.id
    assert page.tables()[0].label.endswith("2 rows")
    assert page.header().endswith("not scanned yet")
    assert page.can_run() == (False, NO_POLICY)
    assert all(row.state == STARTER_OFF for row in page.starters())


def test_a_starter_becomes_the_clients_policy_and_stays_off_until_reviewed(bench: Bench) -> None:
    page = bench.presenter()
    policy = page.start_policy("general-crm")

    assert policy.mode is PolicyMode.DRAFT
    assert page.object_name in policy.objects
    rows = {row.name: row.state for row in page.starters()}
    assert rows["general-crm"] == f"In use · {STARTER_OFF}"
    assert rows["healthcare"] == STARTER_OFF


def test_the_scan_shows_shapes_and_never_a_value(bench: Bench) -> None:
    page = bench.with_policy()
    page.scan()

    assert page.scanned
    text = _all_text(page)
    for value in ("111", "222", "ann@client.com", "Ann", "1980"):
        assert value not in text
    fields = {row.field for row in page.rows()}
    assert {"SSN__c", "Email", "FirstName"} <= fields
    assert page.coverage_line().endswith("fields covered")
    assert page.header().endswith("every value scanned")


def test_a_field_choice_goes_into_the_policy_and_undo_puts_it_back(bench: Bench) -> None:
    page = bench.with_policy()
    page.scan()
    before = bench.services.policies.require(bench.client.id).policy_version

    page.set_rule("Notes__c", PolicyClassification.UNSTRUCTURED_SENSITIVE, Strategy.REDACT)
    row = next(r for r in page.rows() if r.field == "Notes__c")
    assert row.changed
    assert row.strategy == "Replace with [REDACTED]"
    after = bench.services.policies.require(bench.client.id)
    assert after.policy_version == before + 1

    page.undo("Notes__c")
    rules = bench.services.policies.require(bench.client.id).rules_for("Contact")
    assert rules is not None
    assert rules.rule_for("Notes__c") is None


def test_a_token_choice_gets_a_default_domain(bench: Bench) -> None:
    page = bench.with_policy()
    page.scan()
    policy = page.set_rule(
        "Email", PolicyClassification.DIRECT_IDENTIFIER, Strategy.DETERMINISTIC_TOKEN
    )

    rules = policy.rules_for("Contact")
    assert rules is not None
    found = rules.rule_for("Email")
    assert found is not None
    assert found[1].token_domain == "email"


def test_masking_waits_for_a_key_then_the_gate_checks_and_approves(bench: Bench) -> None:
    page = bench.with_policy()
    page.scan()
    ok, reason = page.can_run()
    assert not ok
    assert "masking key" in reason

    page.create_key()
    page.add_fixtures(bench.fixtures)
    assert page.run() is not None
    lines = page.run_lines()
    assert lines[0] == "Done"
    assert "2 rows" in lines[2]
    assert page.masked_id is not None

    page.verify()
    view = page.gate_view()
    assert view.state is GateState.VERIFIED
    assert len(view.checks) == 9
    assert view.can_approve
    page.approve("QA lead", reviewed=True)
    assert page.gate_view().state is GateState.MASKED_APPROVED


def test_a_run_that_cannot_finish_makes_no_table(bench: Bench) -> None:
    page = bench.with_policy()
    page.scan()
    page.create_key()

    assert page.run() is None
    assert page.run_lines()[0] == "Failed"
    assert NO_TABLE_MADE in page.run_lines()[1]
    assert bench.masked() == []


def test_strict_privacy_can_be_set_for_the_client_or_one_workspace(bench: Bench) -> None:
    page = bench.with_policy()
    assert page.strict() == (False, False)

    page.set_workspace_strict(True)
    assert page.strict() == (False, True)
    assert "workspace only" in page.strict_line()

    page.set_client_strict(True)
    assert page.strict()[0]
    assert "every workspace" in page.strict_line()


def test_rotating_the_key_moves_the_policy_to_a_new_namespace(bench: Bench) -> None:
    page = bench.with_policy()
    page.create_key()
    rotated = page.rotate_key()

    assert rotated.identity_namespace == "acme-q4-qa-v2"
    assert page.has_key()


def test_free_text_only_offers_drop_empty_or_redact() -> None:
    allowed = {s for s, _ in strategy_choices(PolicyClassification.UNSTRUCTURED_SENSITIVE)}
    assert allowed == {Strategy.DROP, Strategy.NULL, Strategy.REDACT}
    sensitive = {s for s, _ in strategy_choices(PolicyClassification.DIRECT_IDENTIFIER)}
    assert Strategy.KEEP not in sensitive


def test_an_unknown_object_or_missing_table_is_refused(bench: Bench) -> None:
    page = MaskPresenter(bench.services)
    with pytest.raises(PolicyInvalidError):
        page.scan()


#: Made-up SSN-shaped values in the 900 area, which is never issued.
DASHED_SSN = (
    b"Legacy_Key__c,FirstName,SSN__c\n"
    b"LM-1,Ann,900-12-3456\n"
    b"LM-2,Bob,900-65-4321\n"
    b"LM-3,Cy,900-11-2233\n"
)


def test_ssn_evidence_hides_every_digit(tmp_path: Path) -> None:
    """Venkat's pick (Dec 26): SSN samples show no digits at all, not even the last four."""
    made = Bench(tmp_path, DASHED_SSN)
    try:
        page = made.with_policy()
        page.scan()
        detail = page.detail("SSN__c")
        assert detail is not None
        assert detail.evidence
        assert all(sample == "999-99-9999" for sample in detail.evidence)
        text = _all_text(page) + " ".join(detail.evidence)
        for digit in "012345678":
            assert digit not in "".join(detail.evidence), digit
        for value in ("3456", "4321", "2233", "900-"):
            assert value not in text
    finally:
        made.store.close()


def test_a_masking_error_worded_as_a_clause_reads_as_a_sentence_before_no_table() -> None:
    """Hand test finding, Dec 26: masking errors are clauses ("masked values would be cut
    in 1 field(s): Phone"), so the failure line ran into "No table was made."."""
    from dataloaderpp.ui.mask_view import _sentence

    assert _sentence("masked values would be cut in 1 field(s): Phone") == (
        "Masked values would be cut in 1 field(s): Phone."
    )
    assert _sentence("The key is missing.") == "The key is missing."
