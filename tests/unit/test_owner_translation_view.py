"""INT-118: owner translation on the Map page presenter, without Qt (board 06). Owners
given as emails are matched to the org's users by Check owners; the counts, the default
owner and the words Validate builds on. Every name, email and ID here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.mapping import Operation
from dataloaderpp.core.preview import TableChoice, TableKind
from dataloaderpp.ui.mapping_view import (
    OWNER_MATCH_WORDS,
    MappingPresenter,
    MapStatus,
    TargetSession,
)
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Schema
from tests.unit.test_user_match import ANN1, BOB, JANE, OLD, QUEUE, USERS, FakeReader

OWNERS = (
    b"Name,Owner Email\n"
    b"Alder Works,jane@northwind.example\n"
    b"Birch Supply,jane@northwind.example\n"
    b"Cedar Mills,bob@northwind.example\n"
    b"Dune Farms,ann@northwind.example\n"
    b"Elm Goods,old@northwind.example\n"
    b"Fir Trading,nobody@northwind.example\n"
    b"Gale Ltd,\n"
)
ORG = "00DDn0000000TgtAAA"


class OwnerTables:
    def __init__(self, artifact_id: str) -> None:
        self.artifact_id = artifact_id

    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        return (
            TableChoice(
                artifact_id=self.artifact_id,
                kind=TableKind.IMPORTED,
                rows=7,
                created_at=datetime(2026, 12, 19, tzinfo=UTC),
            ),
        )


class Bench(Workbench):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        source = tmp_path / "owners.csv"
        source.write_bytes(OWNERS)
        self.owners = self.imports.import_csv(
            self.ws, source, CsvOptions(), active_client=self.cid
        ).table
        self.reader = FakeReader(USERS)
        self.signed_in: list[bool] = []


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = Bench(tmp_path)
    yield made
    made.close()


def _presenter(bench: Bench, *, references: bool = True) -> MappingPresenter:
    def target(environment_id: str, sign_in: bool) -> TargetSession:
        bench.signed_in.append(sign_in)
        return TargetSession(
            schema=Schema(),
            org_id=ORG if sign_in else "",
            references=bench.reader if sign_in and references else None,
        )

    presenter = MappingPresenter(bench.mappings, OwnerTables(bench.owners.id), target)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    assert presenter.choose_table(bench.owners.id) is None
    presenter.set_object("Account", Operation.INSERT)
    presenter.link("Name", "Name")
    presenter.link("Owner Email", "OwnerId")
    return presenter


def _owner_row(presenter: MappingPresenter) -> int:
    index = presenter.row_index("Owner Email", "OwnerId")
    assert index is not None
    return index


def test_an_owner_lookup_offers_record_id_and_the_three_user_keys(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    assert presenter.is_owner_at(index)
    assert not presenter.is_owner_at(presenter.row_index("Name", "Name") or 0)
    assert OWNER_MATCH_WORDS == ("Record ID", "Email", "Username", "Federation ID")
    assert presenter.owner_match_at(index) is None
    # Emails don't look like record IDs, so the row asks how to match.
    assert presenter.parent_words_at(index) == "Pick how"


def test_matching_owners_by_email_marks_the_row_as_a_translation(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    assert presenter.owner_match_at(index) == "email"
    assert presenter.parent_words_at(index) == "Email (User)"
    assert presenter.status_at(index) is MapStatus.TRANSLATION
    assert presenter.unsaved
    entry = next(e for e in presenter.mapping().fields if e.target == "OwnerId")
    assert entry.match_user_by == "email"
    presenter.set_owner_match(index, None)
    entry = next(e for e in presenter.mapping().fields if e.target == "OwnerId")
    assert entry.match_user_by is None


def test_before_check_owners_the_panel_says_nothing_was_read(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.heading == "Translation: User.Email"
    assert view.checked == ""
    assert "Check owners" in view.hint
    assert view.lines == ()
    assert bench.reader.queries == []


def test_check_owners_reads_users_and_counts_like_the_board(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    message = presenter.check_owners_at(index)
    assert True in bench.signed_in
    assert {query.object_name for query in bench.reader.queries} == {"User"}
    assert message == "Matched 2 of 5 owners' emails to one active user in Northwind sandbox."
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.lines == (
        ("Matched one user", "3 rows"),
        ("Matched 2+ users", "1 value"),
        ("No active user", "1 value"),
        ("No user found", "1 value"),
    )
    assert view.chip == "1 ambiguous, 1 inactive, 1 not found"
    assert view.checked.startswith("User list read from Northwind sandbox at ")
    assert view.checked.endswith("Rows that still don't resolve are blocked in Validate.")
    assert view.unresolved == 3
    assert presenter.owners_to_resolve() == 3


def test_the_unmatched_values_list_their_rows_and_never_a_user_id(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    presenter.check_owners_at(index)
    assert presenter.unmatched_at(index) == (
        ("ann@northwind.example", "Matches 2+ users", 1),
        ("nobody@northwind.example", "No user found", 1),
        ("old@northwind.example", "Only an inactive user", 1),
    )
    view = presenter.owner_view_at(index)
    assert view is not None
    shown = " ".join(
        [view.heading, view.chip, view.checked, view.hint]
        + [f"{label} {value}" for label, value in view.lines]
        + [" ".join(map(str, row)) for row in presenter.unmatched_at(index)]
    )
    for user_id in (JANE, BOB, ANN1, OLD, QUEUE):
        assert user_id not in shown


def test_unmatched_owners_block_until_a_default_owner_is_picked(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    presenter.check_owners_at(index)
    assert presenter.default_owner_choice() == ("block", "")
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.blocks
    presenter.set_default_owner("user", "jane@northwind.example")
    assert presenter.mapping().default_owner == "user:jane@northwind.example"
    # The table was built for no default owner, so owners need checking again.
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.checked == ""
    presenter.check_owners_at(index)
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.lines[0] == ("Matched one user", "3 rows")
    assert ("Go to the default user", "3 rows") in view.lines
    assert not view.blocks
    assert presenter.owners_to_resolve() == 0


def test_a_default_queue_and_back_to_blocking(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    presenter.set_default_owner("queue", "Support_Tier1")
    assert presenter.default_owner_choice() == ("queue", "Support_Tier1")
    presenter.check_owners_at(index)
    view = presenter.owner_view_at(index)
    assert view is not None
    assert ("Go to the default queue", "3 rows") in view.lines
    presenter.set_default_owner("block", "")
    assert presenter.mapping().default_owner is None


def test_a_bad_default_owner_is_refused_with_plain_words(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    presenter.set_default_owner("user", "old@northwind.example")
    with pytest.raises(DataLoaderError, match="inactive"):
        presenter.check_owners_at(index)
    with pytest.raises(DataLoaderError, match="username or queue name"):
        presenter.set_default_owner("user", "two words")


def test_check_owners_needs_a_signed_in_org_and_a_saved_table(bench: Bench) -> None:
    presenter = _presenter(bench, references=False)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    with pytest.raises(DataLoaderError, match="Sign in"):
        presenter.check_owners_at(index)
    plain = _presenter(bench)
    with pytest.raises(DataLoaderError, match="Match owner by"):
        plain.check_owners_at(_owner_row(plain))


def test_saved_and_reopened_mapping_keeps_the_match_and_its_counts(bench: Bench) -> None:
    presenter = _presenter(bench)
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    presenter.set_default_owner("queue", "Support_Tier1")
    presenter.check_owners_at(index)
    presenter.save()
    again = _presenter(bench)
    again.open_saved(presenter.mapping_id)
    reopened = _owner_row(again)
    assert again.owner_match_at(reopened) == "email"
    assert again.default_owner_choice() == ("queue", "Support_Tier1")
    view = again.owner_view_at(reopened)
    assert view is not None
    assert view.checked.startswith("User list read from ")
    assert ("Go to the default queue", "3 rows") in view.lines


def test_owner_counts_from_one_org_do_not_show_for_another(bench: Bench) -> None:
    other = "00DDn0000000OthAAA"

    def target(environment_id: str, sign_in: bool) -> TargetSession:
        org = ORG if environment_id == "env-1" else other
        return TargetSession(
            schema=Schema(),
            org_id=org if sign_in or environment_id != "env-1" else "",
            references=bench.reader if sign_in else None,
        )

    presenter = MappingPresenter(bench.mappings, OwnerTables(bench.owners.id), target)
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    assert presenter.choose_table(bench.owners.id) is None
    presenter.set_object("Account", Operation.INSERT)
    presenter.link("Owner Email", "OwnerId")
    index = _owner_row(presenter)
    presenter.set_owner_match(index, "email")
    presenter.check_owners_at(index)
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.lines
    presenter.set_environment("env-2", "Contoso sandbox")
    view = presenter.owner_view_at(index)
    assert view is not None
    assert view.lines == ()
    assert view.checked == ""
