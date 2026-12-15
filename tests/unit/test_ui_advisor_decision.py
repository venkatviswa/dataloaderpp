"""INT-065: the Advisor's decision summary and recommendation cards (§11.8, ADV-02, ADV-04,
BUD-02). Qt-free; synthetic only, no request is made."""

import datetime as dt
import re

from dataloaderpp.core.advisor import Section, advise
from dataloaderpp.core.models import Operation
from dataloaderpp.core.routing import Allocation, LimitValue, OrgLimits
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe
from dataloaderpp.ui.advisor_view import AdvisorPresenter, DecisionView
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables

READ_AT = dt.datetime(2026, 12, 14, 9, 30, tzinfo=dt.UTC)


def _presenter(rows: list[tuple[str, int, Operation]]) -> AdvisorPresenter:
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
    presenter.set_workspace("ws_1", "cl_1")
    for index, (name, records, operation) in enumerate(rows):
        if index:
            presenter.add_row()
        presenter.set_name(index, name)
        presenter.set_records(index, records)
        presenter.set_operation(index, operation)
    return presenter


def _three() -> AdvisorPresenter:
    return _presenter(
        [
            ("Opportunity", 900, Operation.INSERT),
            ("Contact", 48_000, Operation.UPSERT),
            ("Account", 12_000, Operation.UPSERT),
        ]
    )


def _decision(presenter: AdvisorPresenter) -> DecisionView:
    view = presenter.advise_now()
    assert view.decision is not None
    return view.decision


def _cost_total(presenter: AdvisorPresenter) -> tuple[int, int]:
    advice = presenter.advice
    assert advice is not None
    line = next(line for line in advice.lines if line.section is Section.COST)
    found = re.match(r"About ([\d,]+) API requests and ([\d,]+) Bulk batches", line.text)
    assert found is not None
    return int(found[1].replace(",", "")), int(found[2].replace(",", ""))


def _self_lookup_advice(presenter: AdvisorPresenter) -> None:
    """Account points at itself and Contact at Account, with almost no requests left."""
    describes = {
        "Account": ObjectDescribe(
            name="Account",
            label="Account",
            fields=(
                FieldInfo(name="Name", label="Name", type="string"),
                FieldInfo(
                    name="ParentId", label="Parent", type="reference", reference_to=("Account",)
                ),
            ),
        ),
        "Contact": ObjectDescribe(
            name="Contact",
            label="Contact",
            fields=(
                FieldInfo(
                    name="AccountId", label="Account", type="reference", reference_to=("Account",)
                ),
            ),
        ),
    }
    limits = OrgLimits(
        values={Allocation.DAILY_API_REQUESTS: LimitValue(maximum=15_000, remaining=20)},
        read_at=READ_AT,
    )
    presenter.show((advise(presenter.scenario(), describes=describes, limits=limits), None))


def test_no_advice_means_no_decision() -> None:
    presenter = _three()
    assert presenter.view is None


def test_offline_order_follows_the_api_lines_and_says_any_order() -> None:
    decision = _decision(_three())
    assert decision.order == ("Account", "Contact", "Opportunity")
    assert decision.order_note == "any order"
    assert decision.order_text == "Account → Contact → Opportunity"


def test_each_object_gets_its_api_and_its_counts() -> None:
    decision = _decision(_three())
    by_name = {choice.name: choice for choice in decision.choices}
    assert [choice.step for choice in decision.choices] == [1, 2, 3]
    assert by_name["Account"].api == "Bulk 2.0"
    assert by_name["Account"].operation == "Upsert"
    assert by_name["Account"].records == 12_000
    assert by_name["Account"].jobs == 1
    assert by_name["Opportunity"].api == "REST Collections"
    assert by_name["Opportunity"].jobs == 0
    assert by_name["Opportunity"].batches == 0
    assert all(choice.requests > 0 for choice in decision.choices)
    assert by_name["Contact"].rules == ("ADV-04", "DEC-10", "BUD-02")
    assert decision.api_text == (
        "Account: Bulk 2.0 · Contact: Bulk 2.0 · Opportunity: REST Collections"
    )


def test_the_total_matches_the_cost_line() -> None:
    presenter = _three()
    decision = _decision(presenter)
    assert (decision.requests, decision.batches) == _cost_total(presenter)
    assert decision.calls_text == (
        f"About {decision.requests:,} requests · {decision.batches:,} Bulk batches"
    )


def test_a_clean_load_has_no_blocks_and_no_warning_categories() -> None:
    decision = _decision(_three())
    assert decision.blocking == 0
    assert decision.warning_kinds == ()
    assert decision.warnings_text == "None"


def test_parents_first_two_passes_blocks_and_warning_categories() -> None:
    presenter = _presenter(
        [("Contact", 500, Operation.INSERT), ("Account", 300_000, Operation.UPSERT)]
    )
    _self_lookup_advice(presenter)
    view = presenter.view
    assert view is not None
    decision = view.decision
    assert decision is not None
    assert decision.order == ("Account", "Contact")
    assert decision.order_note == "two passes"
    assert decision.blocking == 1
    assert decision.warning_kinds == ("Two-pass load", "Parent links")
    assert decision.warnings_text == "Two-pass load, Parent links"
    assert (decision.requests, decision.batches) == _cost_total(presenter)


def test_parents_first_without_two_passes() -> None:
    presenter = _presenter([("Contact", 500, Operation.INSERT), ("Account", 200, Operation.INSERT)])
    presenter.set_environment("env_uat", "UAT")
    decision = _decision(presenter)
    assert decision.order == ("Account", "Contact")
    assert decision.order_note == "parents first"


def test_one_object_is_its_own_order() -> None:
    decision = _decision(_presenter([("Account", 10, Operation.INSERT)]))
    assert decision.order_note == "one object"
    assert decision.order_text == "Account"


def test_three_cards_hold_each_line_once() -> None:
    presenter = _presenter(
        [("Contact", 500, Operation.INSERT), ("Account", 300_000, Operation.UPSERT)]
    )
    _self_lookup_advice(presenter)
    view = presenter.view
    assert view is not None
    keys = [card.key for card in view.cards]
    assert keys == ["order", "api", "risks"]
    assert [card.number for card in view.cards] == ["01", "02", "03"]
    assert [card.title for card in view.cards] == [
        "Load order",
        "API recommendation",
        "Risks",
    ]
    order, api, risks = view.cards
    assert all(row.section in ("Load order", "Parent links") for row in order.rows)
    assert all(row.tone == "neutral" for row in order.rows + api.rows)
    assert {row.section for row in api.rows} == {"API choice", "API cost"}
    assert [row.tone for row in risks.rows][:1] == ["danger"]
    assert {row.tone for row in risks.rows[1:]} == {"warning"}
    total = len(order.rows) + len(api.rows) + len(risks.rows)
    assert total == len(view.rows)
    assert order.chip == "2 objects · two passes"
    assert order.tone == "warning"
    assert risks.chip == "1 block · 3 warnings"
    assert risks.tone == "danger"
    assert api.tone == "danger"


def test_a_clean_load_shows_clear_risks() -> None:
    view = _three().advise_now()
    order, api, risks = view.cards
    assert order.chip == "3 objects · any order"
    assert order.tone == "info"
    assert api.chip.startswith("About ")
    assert api.tone == "info"
    assert risks.rows == ()
    assert risks.chip == "Clear"
    assert risks.tone == "success"


def test_each_row_carries_its_rule_ids() -> None:
    view = _three().advise_now()
    for row in (*view.rows, *view.not_checked):
        assert row.rules
        assert all(re.fullmatch(r"[A-Z]{3}-\d{2}", rule) for rule in row.rules)
        assert row.citation.startswith(row.rules[0])
