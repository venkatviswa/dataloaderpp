"""INT-090: the easier step editor (PREP-01 to PREP-06, GUI-01, GUI-05). Columns are picked
from the ones that exist at the step, options read in plain words, settings that don't apply
are hidden, and the step being edited is previewed before Apply. Qt-free, over the real
recipe engine and synthetic accounts."""

from __future__ import annotations

from pathlib import Path

import pytest

from dataloaderpp.core.recipes import Recipe
from dataloaderpp.ui.prepare_view import (
    ADD_GROUPS,
    DRAFT_INCOMPLETE,
    FieldKind,
    PreparePresenter,
    columns_after,
)
from tests.unit.test_ui_prepare_view import FakePreviews, FakeRecipes, FakeRun, _content

SOURCE = ("Legacy_Id", "Name", "BillingState")


@pytest.fixture
def recipes(tmp_path: Path) -> FakeRecipes:
    return FakeRecipes(tmp_path, _content())


@pytest.fixture
def presenter(recipes: FakeRecipes) -> PreparePresenter:
    p = PreparePresenter(FakePreviews(_content()), recipes)
    p.set_workspace("ws_1", "client_1")
    return p


def _add(p: PreparePresenter, op: str, **values: object) -> str | None:
    p.add_step(op)
    for name, value in values.items():
        p.set_field(name, value)
    return p.apply()


def _spec(p: PreparePresenter, name: str):  # type: ignore[no-untyped-def]
    return {spec.name: spec for spec in p.form()}[name]


def _names(p: PreparePresenter) -> list[str]:
    return [spec.name for spec in p.form()]


# Columns at the step.


def test_columns_after_follows_the_steps_that_change_names(presenter: PreparePresenter) -> None:
    assert _add(presenter, "rename", mapping=[("Name", "AccountName")]) is None
    assert (
        _add(presenter, "split", column="Legacy_Id", into=["Prefix", "Number"], separator="-")
        is None
    )
    assert _add(presenter, "exclude", columns=["BillingState"]) is None
    assert _add(presenter, "derive_copy", column="AccountName", into="NameCopy") is None
    assert _add(presenter, "concatenate", columns=["Prefix", "Number"], into="Key") is None
    assert columns_after(SOURCE, presenter.recipe().steps) == (
        "Legacy_Id",
        "Prefix",
        "Number",
        "AccountName",
        "NameCopy",
        "Key",
    )


def test_reorder_puts_its_columns_first_and_off_steps_change_nothing(
    presenter: PreparePresenter,
) -> None:
    assert _add(presenter, "reorder", columns=["BillingState"]) is None
    assert _add(presenter, "exclude", columns=["Name"]) is None
    presenter.toggle_step(1)
    assert columns_after(SOURCE, presenter.recipe().steps) == ("BillingState", "Legacy_Id", "Name")


def test_a_new_step_picks_from_the_columns_after_every_earlier_step(
    presenter: PreparePresenter,
) -> None:
    assert _add(presenter, "rename", mapping=[("Name", "AccountName")]) is None
    presenter.add_step("trim")
    columns = _spec(presenter, "columns")
    assert columns.kind is FieldKind.COLUMNS
    assert columns.choices == ("Legacy_Id", "AccountName", "BillingState")


def test_editing_a_step_offers_the_columns_before_it(presenter: PreparePresenter) -> None:
    assert _add(presenter, "trim", columns=["Name"]) is None
    assert _add(presenter, "rename", mapping=[("Name", "AccountName")]) is None
    presenter.select_step(0)
    assert _spec(presenter, "columns").choices == SOURCE


def test_a_column_the_step_names_that_is_gone_stays_listed(presenter: PreparePresenter) -> None:
    assert _add(presenter, "trim", columns=["Name"]) is None
    assert _add(presenter, "rename", mapping=[("Name", "AccountName")]) is None
    presenter.select_step(1)
    presenter.move_step(1, 0)
    # The trim now sits after the rename, so Name is gone there, but the step keeps it.
    presenter.select_step(1)
    assert _spec(presenter, "columns").choices == (
        "Legacy_Id",
        "AccountName",
        "BillingState",
        "Name",
    )


def test_one_column_fields_pick_from_the_same_list(presenter: PreparePresenter) -> None:
    presenter.add_step("split")
    column = _spec(presenter, "column")
    assert column.kind is FieldKind.COLUMN
    assert column.choices == SOURCE


# Options in words.


def test_the_error_choice_reads_in_words_with_notes(presenter: PreparePresenter) -> None:
    presenter.add_step("cast")
    on_error = _spec(presenter, "on_error")
    assert on_error.label == "If a value can't be converted"
    assert on_error.choices == ("block", "quarantine", "skip")
    assert on_error.choice_labels == (
        "Stop and show me",
        "Set those rows aside",
        "Drop those rows",
    )
    assert len(on_error.choice_notes) == 3
    assert all(note for note in on_error.choice_notes)


@pytest.mark.parametrize(
    ("op", "name", "labels"),
    [
        ("cast", "to", ("Text", "Whole number", "Decimal number", "True or false")),
        ("change_case", "case", ("UPPER CASE", "lower case", "Title Case")),
        ("filter_rows", "join", ("All of the conditions", "Any of the conditions")),
        ("concatenate", "nulls", ("Leave blanks out", "Make the result blank")),
        (
            "deduplicate_exact",
            "on_conflict",
            ("Stop and show me", "Set the group aside", "Keep the survivor"),
        ),
    ],
)
def test_other_choices_read_in_words(
    presenter: PreparePresenter, op: str, name: str, labels: tuple[str, ...]
) -> None:
    presenter.add_step(op)
    assert _spec(presenter, name).choice_labels == labels


def test_no_choice_shows_a_code(presenter: PreparePresenter) -> None:
    for op in (entry[1] for entries in ADD_GROUPS.values() for entry in entries):
        presenter.add_step(op)
        for spec in presenter.form():
            if spec.kind is FieldKind.CHOICE and spec.name not in {
                "decimal_separator",
                "grouping_separator",
            }:
                assert "_" not in "".join(spec.choice_labels), (op, spec.name)
                assert spec.choice_labels != spec.choices, (op, spec.name)
        presenter.cancel()


# Settings that don't apply are hidden.


def test_cast_shows_decimal_places_and_true_words_only_when_they_apply(
    presenter: PreparePresenter,
) -> None:
    presenter.add_step("cast")
    assert "scale" not in _names(presenter)
    assert "true_values" not in _names(presenter)
    presenter.set_field("to", "decimal")
    assert "scale" in _names(presenter)
    assert "true_values" not in _names(presenter)
    presenter.set_field("to", "boolean")
    assert {"true_values", "false_values"} <= set(_names(presenter))
    assert "scale" not in _names(presenter)


def test_a_hidden_setting_is_left_at_its_default(presenter: PreparePresenter) -> None:
    presenter.add_step("cast")
    presenter.set_field("columns", ["Name"])
    presenter.set_field("to", "decimal")
    presenter.set_field("scale", 4)
    presenter.set_field("to", "text")
    assert presenter.apply() is None
    assert presenter.recipe().steps[0].model_dump()["scale"] is None


def test_map_values_hides_its_error_choice_unless_unmapped_fails(
    presenter: PreparePresenter,
) -> None:
    presenter.add_step("map_values")
    assert "on_error" not in _names(presenter)
    presenter.set_field("unmapped", "error")
    assert "on_error" in _names(presenter)


def test_duplicates_hide_the_order_column_unless_it_is_used(presenter: PreparePresenter) -> None:
    presenter.add_step("deduplicate_exact")
    assert "order_by" not in _names(presenter)
    presenter.set_field("survivor", "latest_by")
    assert "order_by" in _names(presenter)


# The draft is previewed before Apply.


def test_a_new_step_is_previewed_before_apply(presenter: PreparePresenter) -> None:
    presenter.add_step("change_case")
    presenter.set_field("columns", ["BillingState"])
    presenter.set_field("case", "upper")
    presenter.preview_draft()
    assert presenter.preview_title() == "Preview of step 1, not applied yet"
    assert presenter.preview_columns() == ("Row", "BillingState before", "BillingState after")
    assert presenter.preview_counts()[0] == "4 rows changed"
    assert presenter.steps() == []


def test_an_unfinished_step_says_how_to_see_the_preview(presenter: PreparePresenter) -> None:
    presenter.add_step("trim")
    presenter.preview_draft()
    assert presenter.preview_error() == DRAFT_INCOMPLETE
    assert presenter.preview_rows() == []


def test_editing_a_step_previews_the_change_in_place(presenter: PreparePresenter) -> None:
    assert _add(presenter, "change_case", columns=["BillingState"], case="upper") is None
    assert _add(presenter, "trim", columns=["Name"]) is None
    presenter.select_step(0)
    assert presenter.preview_title() == "Preview: step 1"
    presenter.set_field("case", "title")
    presenter.preview_draft()
    assert presenter.preview_title() == "Preview of step 1, not applied yet"
    cells = {row.cells[2] for row in presenter.preview_rows()}
    assert "▲ Virginia" not in cells
    assert "▲ Va" in cells
    presenter.cancel()
    assert presenter.preview_title() == "Preview: step 1"
    assert "▲ VA" in {row.cells[2] for row in presenter.preview_rows()}


# Buttons.


def test_delete_shows_only_for_a_saved_step_and_add_names_itself(
    presenter: PreparePresenter,
) -> None:
    presenter.add_step("trim")
    assert not presenter.can_delete()
    assert presenter.apply_label() == "Add step"
    presenter.set_field("columns", ["Name"])
    assert presenter.apply() is None
    assert presenter.can_delete()
    assert presenter.apply_label() == "Apply"


# The Add step menu and a column's suggestions.


def test_every_add_step_entry_has_a_description() -> None:
    from dataloaderpp.ui.prepare_view import ADD_STEP_HELP

    for entries in ADD_GROUPS.values():
        for _, op in entries:
            assert ADD_STEP_HELP[op], op


def test_add_step_search_matches_names_and_descriptions(presenter: PreparePresenter) -> None:
    found = presenter.add_menu("spaces")
    ops = {op for _, entries in found for _, op, _ in entries}
    assert {"trim", "collapse_whitespace"} <= ops
    assert "rename" not in ops
    assert presenter.add_menu("") == presenter.add_menu("  ")
    assert sum(len(entries) for _, entries in presenter.add_menu("")) == sum(
        len(entries) for entries in ADD_GROUPS.values()
    )
    assert presenter.add_menu("zzz") == []


def test_a_column_header_offers_steps_for_that_column(presenter: PreparePresenter) -> None:
    assert presenter.header_column(1) == "Legacy_Id"
    assert _add(presenter, "trim", columns=["Name"]) is None
    assert presenter.header_column(1) == "Name"
    assert presenter.header_column(2) == "Name"
    assert presenter.header_column(0) is None
    suggestions = presenter.column_suggestions("Name")
    ops = [op for _, op in suggestions]
    assert ops[:2] == ["trim", "change_case"]
    assert "filter_rows" in ops
    presenter.add_step("filter_rows", "Name")
    assert _spec(presenter, "conditions").value == [("Name", "equals", "")]


# Dropping rows asks first.


def test_replay_asks_before_a_recipe_drops_rows(
    presenter: PreparePresenter, recipes: FakeRecipes
) -> None:
    assert _add(presenter, "cast", columns=["Name"], to="integer", on_error="skip") is None
    assert presenter.replay_drops_rows()
    seen: list[bool] = []

    def run(
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        *,
        active_client: str | None,
        authorize_skip: bool = False,
    ) -> FakeRun:
        seen.append(authorize_skip)
        return FakeRun(rows_out=4, rows_quarantined=0)

    recipes.run = run  # type: ignore[method-assign]
    presenter.replay(allow_drop=True)
    assert seen == [True]
