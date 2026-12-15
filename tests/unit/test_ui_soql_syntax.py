"""INT-060: the SOQL workbench's Qt-free parts: the tokens the editor colors, the words it
offers for completion, the run's facts for the inspector, the copied text, and the token
colors in every skin. Synthetic only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.ui.query_view import QueryPresenter, QuerySession, copy_text
from dataloaderpp.ui.skins import (
    SKINS,
    SkinId,
    contrast_ratio,
    minimum_ratio,
    panel_backgrounds,
    soql_colors,
    text_pairs,
)
from dataloaderpp.ui.soql_syntax import KEYWORDS, TokenKind, completions, tokens
from tests.unit._reads_fakes import SOURCE_ORG
from tests.unit.test_soql_workbench import FakeReader, Setup
from tests.unit.test_ui_query_view import EmptySchema


def _kinds(text: str) -> list[tuple[str, TokenKind]]:
    return [(text[t.start : t.start + t.length], t.kind) for t in tokens(text)]


def test_keywords_are_found_whatever_their_case() -> None:
    found = _kinds("select Id FROM Account where Name != null ORDER BY Name limit 5")
    assert ("select", TokenKind.KEYWORD) in found
    assert ("FROM", TokenKind.KEYWORD) in found
    assert ("where", TokenKind.KEYWORD) in found
    assert ("null", TokenKind.KEYWORD) in found
    assert ("ORDER", TokenKind.KEYWORD) in found
    assert ("BY", TokenKind.KEYWORD) in found
    assert ("limit", TokenKind.KEYWORD) in found
    assert ("5", TokenKind.NUMBER) in found
    assert all(word not in {"Id", "Account", "Name"} for word, _ in found)


def test_strings_hide_what_is_inside_them() -> None:
    text = "SELECT Id FROM Account WHERE Name = 'select 5 from' AND Rating = 'Hot\\'s'"
    found = _kinds(text)
    assert ("'select 5 from'", TokenKind.STRING) in found
    assert ("'Hot\\'s'", TokenKind.STRING) in found
    assert [w for w, k in found if k is TokenKind.KEYWORD] == ["SELECT", "FROM", "WHERE", "AND"]
    assert not any(k is TokenKind.NUMBER for _, k in found)


def test_an_open_string_runs_to_the_end() -> None:
    found = _kinds("SELECT Id FROM Account WHERE Name = 'Acme")
    assert found[-1] == ("'Acme", TokenKind.STRING)


def test_date_literals_and_numbers() -> None:
    found = _kinds(
        "SELECT Id FROM Case WHERE CreatedDate = LAST_N_DAYS:30 AND Amount > 1.5"
        " AND ClosedDate < TODAY AND CreatedDate > 2026-01-01T00:00:00Z"
    )
    assert ("LAST_N_DAYS:30", TokenKind.DATE) in found
    assert ("TODAY", TokenKind.DATE) in found
    assert ("1.5", TokenKind.NUMBER) in found
    assert ("2026-01-01T00:00:00Z", TokenKind.DATE) in found


def test_numbers_inside_names_are_not_numbers() -> None:
    found = _kinds("SELECT Field1__c, Legacy_2_Key__c FROM Account")
    assert not any(k is TokenKind.NUMBER for _, k in found)


def test_completions_offer_keywords_objects_and_fields_for_a_prefix() -> None:
    words = completions("na", objects=("Account", "Name__x"), fields=("Name", "NAICS__c", "Id"))
    assert words == ("Name", "NAICS__c", "Name__x")
    assert completions("SEL", objects=(), fields=()) == ("SELECT",)
    assert completions("", objects=("Account",), fields=()) == ()
    assert completions("a", objects=("Account",), fields=("AccountId",))[:2] == (
        "AccountId",
        "Account",
    )
    assert "SELECT" in KEYWORDS


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.store.close()


def test_the_run_facts_and_safety_line(setup: Setup) -> None:
    bench = setup.bench(FakeReader(250))
    session = QuerySession(workbench=bench, schema=EmptySchema(), org_id=SOURCE_ORG)  # type: ignore[arg-type]
    presenter = QueryPresenter(lambda _env: session)
    assert presenter.facts() == ()
    presenter.set_environment("env_prod", "Northwind / Sales / PROD", production=True)
    assert presenter.safety() == ("Production", "Read-only")
    text = "SELECT Id, Name, BillingState FROM Account"
    outcome = presenter.run(text, include_deleted=False, cancelled=lambda: False)
    presenter.finished(text, outcome)
    facts = dict(presenter.facts())
    assert facts["Object"] == "Account"
    assert facts["Rows read"] == "250"
    assert facts["Query calls"] == "2"
    assert facts["Records"] == "live records only"
    assert facts["Time"].endswith(" s")
    presenter.set_environment("env_dev", "Northwind / Sales / DEV", production=False)
    assert presenter.safety() == ("Not production", "Read-only")


def test_the_safety_line_waits_for_a_session() -> None:
    presenter = QueryPresenter(lambda _env: pytest.fail("connected"))
    assert presenter.safety() == ()


def test_copy_text_is_tab_separated_with_a_header() -> None:
    text = copy_text(("Id", "Name"), [("001A", "Acme\tCo"), ("001B", None)])
    assert text == "Id\tName\n001A\tAcme Co\n001B\t\n"
    assert copy_text(("Id",), []) == ""


@pytest.mark.parametrize("skin_id", list(SkinId))
def test_token_colors_keep_contrast_on_the_editor(skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    colors = soql_colors(skin)
    assert set(colors) == set(TokenKind)
    for background in panel_backgrounds(skin):
        for kind, color in colors.items():
            assert contrast_ratio(color, background) >= minimum_ratio(skin), (kind, background)
    names = {name for name, _fg, _bg in text_pairs(skin)}
    assert {f"SOQL {kind.value}" for kind in TokenKind} <= names
