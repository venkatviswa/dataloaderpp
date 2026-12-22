"""INT-118: owners given as emails go from Map's Check owners, through Validate and the
plan, to the IDs the load sends. Fake readers and sinks stand in for Salesforce; every
name, email and ID here is made up."""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.application.mappings import UserMatchNotSetError
from dataloaderpp.application.routing import RoutingService
from dataloaderpp.application.validation import TargetChecks
from dataloaderpp.core.journal import JobNotSendableError, JobRecord, SendRefusal
from dataloaderpp.core.load_settings import Adapter
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.quick_load import QuickCheck
from dataloaderpp.core.xref import DEFAULT_OWNER_SETTING, DefaultOwnerNotAllowedError, XrefStatus
from tests.unit._workbench import ACCOUNT
from tests.unit.test_quick_load_service import NOW
from tests.unit.test_send_service import SendSetup, committed, sinks
from tests.unit.test_user_match import BOB, JANE, USERS, FakeReader

OWNERS = (
    b"Name,Owner Email\n"
    b"Alder Works,jane@northwind.example\n"
    b"Birch Supply,BOB@northwind.example\n"
    b"Cedar Mills,nobody@northwind.example\n"
)
MATCHED = (
    b"Name,Owner Email\nAlder Works,jane@northwind.example\nBirch Supply, Jane@Northwind.example\n"
)


class NoRecords:
    """A record finder that finds nothing; this mapping has no lookups by key."""

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        return []


class OwnerSetup(SendSetup):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.reader = FakeReader(USERS)

    def mapping(self, default_owner: str | None = None) -> Mapping:
        return Mapping.model_validate(
            {
                "mapping_id": "owners",
                "object": "Account",
                "operation": "insert",
                "fields": [
                    {"source": "Name", "target": "Name"},
                    {"source": "Owner Email", "target": "OwnerId", "match_user_by": "email"},
                ],
                "default_owner": default_owner,
            }
        )

    def imported(self, content: bytes) -> str:
        path = self.tmp / "owners.csv"
        path.write_bytes(content)
        target = self.target()
        self.quick.target(self.ws, target, ACCOUNT, active_client=self.cid, bound=self.bound)
        return self.quick.import_file(self.ws, path, active_client=self.cid).id

    def check_owners(self, table_id: str, mapping: Mapping) -> None:
        self.quick.save_mapping(self.ws, mapping, active_client=self.cid)
        self.mappings.check_owners(
            self.ws,
            table_id,
            mapping,
            "OwnerId",
            self.reader,
            org_id=self.bound.org_id,
            active_client=self.cid,
        )

    @staticmethod
    def reader_finder() -> NoRecords:
        return NoRecords()

    def quick_check(self, table_id: str, preferred: Adapter | None = None) -> QuickCheck:
        return self.quick.check(
            self.ws,
            table_id,
            "owners",
            ACCOUNT,
            RoutingService(None, clock=lambda: NOW),
            AdvisorService(),
            active_client=self.cid,
            preferred=preferred,
        )

    def started_owners(
        self, mapping: Mapping, content: bytes = MATCHED, preferred: Adapter | None = None
    ) -> JobRecord:
        table_id = self.imported(content)
        self.check_owners(table_id, mapping)
        check = self.quick_check(table_id, preferred)
        assert check.ready, check.blocking_reasons
        request = self.quick.request(table_id, self.target(), mapping, check, self.bound)
        view = self.quick.draft_plan(self.ws, request, check, active_client=self.cid)
        self.quick.approve(
            self.ws, view.plan.id, typed=view.phrase, approved_by="venkat", active_client=self.cid
        )
        job = self.quick.start(self.ws, view.plan.id, request, active_client=self.cid)
        self.requests[job.header.id] = request
        return job


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[OwnerSetup]:
    made = OwnerSetup(tmp_path)
    yield made
    made.close()


def test_check_owners_saves_a_table_in_the_workspace(setup: OwnerSetup) -> None:
    table_id = setup.imported(OWNERS)
    mapping = setup.mapping()
    setup.check_owners(table_id, mapping)
    [saved] = setup.mappings.user_matches(setup.ws, active_client=setup.cid)
    found = {entry.key: entry.status for entry in saved.entries}
    assert found == {
        "jane@northwind.example": XrefStatus.MATCHED,
        "bob@northwind.example": XrefStatus.MATCHED,
        "nobody@northwind.example": XrefStatus.MISSING,
    }
    folder = Path(setup.workspace.folder) / "user-matches"
    [file] = list(folder.iterdir())
    assert file.name == f"{saved.version}.json"
    if os.name == "posix":  # owner-only modes are POSIX
        assert oct(folder.stat().st_mode & 0o777) == "0o700"
        assert oct(file.stat().st_mode & 0o777) == "0o600"
    # The same table again is kept, not written twice.
    setup.check_owners(table_id, mapping)
    assert len(list(folder.iterdir())) == 1


def test_check_owners_needs_a_field_set_to_match(setup: OwnerSetup) -> None:
    table_id = setup.imported(OWNERS)
    with pytest.raises(UserMatchNotSetError):
        setup.mappings.check_owners(
            setup.ws,
            table_id,
            setup.mapping(),
            "Name",
            setup.reader,
            org_id=setup.bound.org_id,
            active_client=setup.cid,
        )


def test_validate_blocks_owners_that_did_not_match(setup: OwnerSetup) -> None:
    table_id = setup.imported(OWNERS)
    setup.check_owners(table_id, setup.mapping())
    run = setup.validation.run(setup.ws, table_id, "owners", ACCOUNT, active_client=setup.cid)
    assert run.rows_with("xref_missing", "OwnerId") == [3]
    assert run.summary.rows_blocked == 1
    # An email is not checked as an 18-character ID.
    assert run.rows_with("too_long") == []


def test_validate_leaves_owners_unchecked_until_owners_are_checked(setup: OwnerSetup) -> None:
    table_id = setup.imported(OWNERS)
    setup.quick.save_mapping(setup.ws, setup.mapping(), active_client=setup.cid)
    run = setup.validation.run(setup.ws, table_id, "owners", ACCOUNT, active_client=setup.cid)
    assert run.rows_with("xref_unchecked", "OwnerId") == [1, 2, 3]


def test_validate_ignores_tables_for_another_org(setup: OwnerSetup) -> None:
    table_id = setup.imported(OWNERS)
    setup.check_owners(table_id, setup.mapping())
    other = TargetChecks(finder=setup.reader_finder(), org_id="00D5g00000OTHER")
    run = setup.validation.run(
        setup.ws, table_id, "owners", ACCOUNT, active_client=setup.cid, target=other
    )
    assert run.rows_with("xref_unchecked", "OwnerId") == [1, 2, 3]


def test_default_owner_takes_unmatched_rows_as_a_warning(setup: OwnerSetup) -> None:
    table_id = setup.imported(OWNERS)
    setup.check_owners(table_id, setup.mapping("user:jane@northwind.example"))
    run = setup.validation.run(setup.ws, table_id, "owners", ACCOUNT, active_client=setup.cid)
    assert run.rows_with("xref_default_owner", "OwnerId") == [3]
    assert run.summary.rows_blocked == 0
    assert run.summary.rows_warning == 1


def test_a_queue_cannot_own_rows_of_an_object_whose_owners_are_users_only(
    setup: OwnerSetup,
) -> None:
    table_id = setup.imported(OWNERS)
    setup.check_owners(table_id, setup.mapping("queue:Support_Tier1"))
    with pytest.raises(DefaultOwnerNotAllowedError):
        setup.validation.run(setup.ws, table_id, "owners", ACCOUNT, active_client=setup.cid)


def test_the_plan_freezes_the_owner_tables_and_default_owner(setup: OwnerSetup) -> None:
    job = setup.started_owners(setup.mapping("user:jane@northwind.example"))
    plan = setup.sender.plan_of(setup.ws, job.header.id, active_client=setup.cid)
    [saved] = setup.mappings.user_matches(setup.ws, active_client=setup.cid)
    assert plan.translation_version == saved.version
    assert (DEFAULT_OWNER_SETTING, "user:jane@northwind.example") in plan.settings


def test_collections_send_carries_user_ids_not_emails(setup: OwnerSetup) -> None:
    job = setup.started_owners(setup.mapping())
    fake = sinks((committed(1), committed(2)))
    result = setup.send(job, ACCOUNT, fake)
    assert result.succeeded == 2
    [(_, request)] = fake.collections.sent
    assert request.body is not None
    assert f'"OwnerId":"{JANE}"'.encode() in request.body
    assert b"northwind.example" not in request.body


def test_bulk_send_carries_user_ids_not_emails(setup: OwnerSetup) -> None:
    content = b"Name,Owner Email\nAlder Works,jane@northwind.example\nBirch Supply,bob@northwind.example\n"
    job = setup.started_owners(setup.mapping(), content, preferred=Adapter.BULK2)
    fake = sinks()
    setup.send(job, ACCOUNT, fake)
    [data] = fake.bulk.uploaded
    assert JANE.encode() in data
    assert BOB.encode() in data
    assert b"northwind.example" not in data
    assert data.splitlines()[0].endswith(b"OwnerId")


def test_send_is_refused_when_the_approved_owner_tables_are_gone(setup: OwnerSetup) -> None:
    job = setup.started_owners(setup.mapping())
    folder = Path(setup.workspace.folder) / "user-matches"
    for file in list(folder.iterdir()):
        file.unlink()
    with pytest.raises(JobNotSendableError) as refused:
        setup.send(job, ACCOUNT, sinks((committed(1), committed(2))))
    assert refused.value.reason is SendRefusal.OWNERS_CHANGED
