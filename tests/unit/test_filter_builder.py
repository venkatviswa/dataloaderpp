"""INT-091: the filter builder (PREP-03, PREP-06). New condition tests in words, Ignore
case, a count per condition on the preview sample, and the condition cards the Prepare
editor shows. Old recipes with the null and pattern tests run as before."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from dataloaderpp.core.recipes import parse_recipe
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.ui.prepare_view import (
    CONDITION_TESTS,
    PreparePresenter,
    condition_rows,
)
from tests.unit.test_transforms_engine import Run, _op
from tests.unit.test_ui_prepare_view import FakePreviews, FakeRecipes, _content

VALUES = {"A": ["Acme Corp", "  ", None, "acme ltd", "Beta", "ACME"]}


@pytest.fixture
def run(tmp_path: Path) -> Run:
    r = Run(tmp_path)
    r.table(VALUES)
    return r


def _kept(run: Run, *conditions: dict[str, Any], **step: Any) -> list[int]:
    run.apply("filter_rows", conditions=list(conditions), **step)
    return run.col(LINEAGE_COLUMN)


@pytest.mark.parametrize(
    ("test", "value", "rows"),
    [
        ("is_blank", None, [2, 3]),
        ("not_blank", None, [1, 4, 5, 6]),
        ("contains", "cme", [1, 4]),
        ("not_contains", "cme", [2, 5, 6]),
        ("starts_with", "Acme", [1]),
        ("ends_with", "Corp", [1]),
        ("is_one_of", "Beta, ACME ,Gamma", [5, 6]),
    ],
)
def test_each_new_test_keeps_the_right_rows(
    run: Run, test: str, value: str | None, rows: list[int]
) -> None:
    condition: dict[str, Any] = {"column": "A", "test": test}
    if value is not None:
        condition["value"] = value
    assert _kept(run, condition) == rows


@pytest.mark.parametrize(
    ("test", "value", "rows"),
    [
        ("equals", "acme", [6]),
        ("contains", "ACME", [1, 4, 6]),
        ("starts_with", "acme", [1, 4, 6]),
        ("is_one_of", "beta,acme", [5, 6]),
        ("matches", "^acme", [1, 4, 6]),
        ("not_equals", "acme", [1, 2, 4, 5]),
    ],
)
def test_ignore_case(run: Run, test: str, value: str, rows: list[int]) -> None:
    assert _kept(run, {"column": "A", "test": test, "value": value}, ignore_case=True) == rows


def test_case_counts_by_default(run: Run) -> None:
    assert _kept(run, {"column": "A", "test": "contains", "value": "ACME"}) == [6]


def test_remove_rows_with_any_condition(run: Run) -> None:
    rows = _kept(
        run,
        {"column": "A", "test": "is_blank"},
        {"column": "A", "test": "equals", "value": "Beta"},
        join="any",
        keep=False,
    )
    assert rows == [1, 4, 6]


@pytest.mark.parametrize(
    "condition",
    [
        {"column": "A", "test": "is_blank", "value": "x"},
        {"column": "A", "test": "contains"},
        {"column": "A", "test": "is_one_of", "value": " , "},
        {"column": "A", "test": "between", "value": "1"},
    ],
)
def test_conditions_that_do_not_fit_are_refused(condition: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _op("filter_rows", conditions=[condition])


def test_old_tests_run_as_before(run: Run) -> None:
    assert _kept(run, {"column": "A", "test": "is_null"}) == [3]
    assert _kept(run, {"column": "A", "test": "not_matches", "value": "^A"}) == [2, 4, 5]


def test_a_recipe_without_ignore_case_still_parses() -> None:
    recipe = parse_recipe(
        b'{"schema_version": 1, "recipe_id": "r", "name": "r", "steps": [{"id": "f-1", '
        b'"op": "filter_rows", "conditions": [{"column": "A", "test": "equals", '
        b'"value": "x"}]}]}'
    )
    assert recipe.steps[0].model_dump()["ignore_case"] is False


# The preview and the editor.


@pytest.fixture
def presenter(tmp_path: Path) -> PreparePresenter:
    p = PreparePresenter(FakePreviews(_content()), FakeRecipes(tmp_path, _content()))
    p.set_workspace("ws_1", "client_1")
    return p


def test_the_preview_counts_each_condition(presenter: PreparePresenter) -> None:
    presenter.add_step("filter_rows")
    presenter.set_field(
        "conditions",
        [("BillingState", "equals", "va"), ("Name", "contains", "Di")],
    )
    presenter.set_field("join", "any")
    presenter.preview_draft()
    assert presenter.condition_counts() == ("2 of 6 sample rows", "2 of 6 sample rows")
    assert presenter.filter_total() == "Keeps 4 of 6 sample rows"
    presenter.set_field("keep", False)
    presenter.preview_draft()
    assert presenter.filter_total() == "Removes 4 of 6 sample rows"


def test_the_editor_offers_the_tests_in_words(presenter: PreparePresenter) -> None:
    assert [words for _, words, _ in CONDITION_TESTS] == [
        "is",
        "is not",
        "contains",
        "doesn't contain",
        "starts with",
        "ends with",
        "is one of",
        "is blank",
        "is not blank",
        "matches a pattern",
        "doesn't match the pattern",
    ]
    takes_value = {test: needs for test, _, needs in CONDITION_TESTS}
    assert not takes_value["is_blank"]
    assert takes_value["is_one_of"]


def test_old_null_tests_show_only_when_a_step_uses_them(presenter: PreparePresenter) -> None:
    rows = condition_rows([("Name", "is_null", "")])
    assert ("is_null", "is empty (null only)") in rows
    assert all(test != "is_null" for test, _ in condition_rows([("Name", "equals", "x")]))


def test_ignore_case_and_keep_are_in_the_form(presenter: PreparePresenter) -> None:
    presenter.add_step("filter_rows")
    names = [spec.name for spec in presenter.form()]
    assert names == ["keep", "join", "conditions", "ignore_case"]
    labels = {spec.name: spec for spec in presenter.form()}
    assert labels["keep"].label == "Rows that match"
    assert labels["keep"].choice_labels == ("Keep", "Remove")
    assert labels["ignore_case"].label == "Ignore case"
