"""INT-018: the Prepare page presenter (PREP-01 to PREP-06, GUI-01, GUI-05). Every rule the page
shows lives here, tested without Qt over the real recipe engine and synthetic accounts."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from dataloaderpp.application.preview import TablePreview, preview_table
from dataloaderpp.core.prepare import MAX_GROUP_CHOICES, ConflictGroup, StepDiff, TableSample
from dataloaderpp.core.preview import TableChoice, TableKind
from dataloaderpp.core.recipes import MAX_RECIPE_BYTES, Recipe, parse_recipe, step_operation
from dataloaderpp.core.transforms import OPERATION_NAMES
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.prepare import table_sample
from dataloaderpp.engines.recipes import apply_recipe, preview_step
from dataloaderpp.engines.transforms import conflict_groups
from dataloaderpp.ui.prepare_view import (
    ADD_GROUPS,
    CHANGED,
    FLAGGED,
    NO_TABLE,
    SPACES_NOTE,
    FieldKind,
    PreparePresenter,
    group_label,
    visible_spaces,
)

CREATED = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
ACCOUNTS = {
    LINEAGE_COLUMN: [1, 2, 3, 4, 5, 6],
    "Legacy_Id": ["NW-1", "NW-1", "NW-2", "NW-3", "NW-4", "NW-4"],
    "Name": [" Ann", "Ann Co", "Bo ", "Cy", "Di", "Di"],
    "BillingState": ["va", "va", "Virginia", "Delware", "MD", "MD"],
}


def _content() -> bytes:
    buffer = io.BytesIO()
    pl.DataFrame(ACCOUNTS).write_parquet(buffer)
    return buffer.getvalue()


class FakePreviews:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        return (
            TableChoice(artifact_id="art_t", kind=TableKind.IMPORTED, rows=6, created_at=CREATED),
        )

    def open(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> TablePreview:
        return preview_table(artifact_id, self.content, None)


@dataclass
class FakeTable:
    id: str


@dataclass
class FakeRun:
    rows_out: int
    rows_quarantined: int
    #: The table the run made (INT-079).
    table: FakeTable = field(default_factory=lambda: FakeTable("art_prepared"))


@dataclass
class FakeRecipes:
    tmp: Path
    content: bytes
    saved: dict[str, Recipe] = field(default_factory=dict)
    runs: list[Recipe] = field(default_factory=list)

    def _source(self) -> Path:
        path = self.tmp / "table.parquet"
        path.write_bytes(self.content)
        return path

    def list(self, workspace_id: str, *, active_client: str | None) -> list[Recipe]:
        return list(self.saved.values())

    def save(self, workspace_id: str, recipe: Recipe, *, active_client: str | None) -> str:
        self.saved[recipe.recipe_id] = recipe
        return "0" * 64

    def preview_step(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        step_id: str,
        *,
        active_client: str | None,
    ) -> StepDiff:
        return preview_step(self._source(), self.tmp / "w", recipe, step_id, rows=1000)

    def sample_table(
        self, workspace_id: str, table_id: str, *, active_client: str | None
    ) -> TableSample:
        return table_sample(self._source(), rows=1000)

    def conflict_groups(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        step_id: str,
        *,
        active_client: str | None,
    ) -> tuple[ConflictGroup, ...]:
        index = [s.id for s in recipe.steps].index(step_id)
        step = recipe.steps[index]
        if step.op != "deduplicate_exact":
            return ()
        before = recipe.model_copy(update={"steps": recipe.steps[:index]})
        source = self._source()
        if before.steps:
            source = apply_recipe(source, self.tmp / "b", before).table
        return conflict_groups(source, step_operation(step))  # type: ignore[arg-type]

    def run(
        self, workspace_id: str, table_id: str, recipe: Recipe, *, active_client: str | None
    ) -> FakeRun:
        self.runs.append(recipe)
        return FakeRun(rows_out=4, rows_quarantined=1)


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


def test_no_workspace_shows_the_note(recipes: FakeRecipes) -> None:
    p = PreparePresenter(FakePreviews(_content()), recipes)
    assert p.empty_text() == NO_TABLE
    assert p.steps() == []


def test_a_new_recipe_starts_empty_and_names_its_table(presenter: PreparePresenter) -> None:
    (label,) = presenter.table_labels()
    assert label.startswith("Imported table · 6 rows · 2026-12-")
    assert presenter.recipe_title() == "New recipe · applied steps"
    assert presenter.steps() == []
    assert not presenter.can_save()


def test_add_groups_follow_the_mockup() -> None:
    assert list(ADD_GROUPS) == ["Text", "Columns", "Rows", "Values"]
    offered = {op for ops in ADD_GROUPS.values() for _, op in ops}
    assert {"trim", "rename", "exclude", "cast", "fill_null", "filter_rows"} <= offered
    assert {"deduplicate_exact", "map_values", "parse_date", "parse_decimal"} <= offered
    assert offered <= set(OPERATION_NAMES)


def test_every_step_type_has_a_form(presenter: PreparePresenter) -> None:
    for op in OPERATION_NAMES:
        presenter.add_step(op)
        kinds = {spec.kind for spec in presenter.form()}
        assert kinds <= set(FieldKind), op
        hidden = {"id", "op", "version", "enabled", "keep_rows"}
        assert all(spec.name not in hidden for spec in presenter.form())
        presenter.cancel()


def test_a_value_map_form_and_apply(presenter: PreparePresenter) -> None:
    presenter.add_step("map_values")
    specs = {spec.name: spec for spec in presenter.form()}
    assert specs["columns"].kind is FieldKind.COLUMNS
    assert specs["mapping"].kind is FieldKind.MAP
    assert specs["unmapped"].kind is FieldKind.CHOICE
    assert specs["unmapped"].choices == ("keep", "null", "error")
    assert presenter.editor_title() == "Add step: value map"
    presenter.set_field("columns", ["BillingState"])
    presenter.set_field("mapping", [("va", "VA"), ("Virginia", "VA")])
    assert presenter.apply() is None
    assert [row.text for row in presenter.steps()] == ["1 Map values: BillingState · 2 values"]
    assert presenter.editor_title() == "Edit step 1: value map"


def test_an_invalid_step_says_why_and_is_not_added(presenter: PreparePresenter) -> None:
    presenter.add_step("trim")
    message = presenter.apply()
    assert message == "Check the step's settings: columns needs at least one column."
    assert presenter.steps() == []


def test_preview_text_and_rows(presenter: PreparePresenter) -> None:
    assert _add(presenter, "trim", columns=["Name"]) is None
    assert (
        _add(
            presenter, "map_values", columns=["BillingState"], mapping=[("va", "VA"), ("MD", "MD")]
        )
        is None
    )
    presenter.select_step(1)
    assert presenter.preview_title() == "Preview: step 2"
    assert presenter.preview_counts() == ("2 rows changed", "0 errors", "2 left alone")
    assert presenter.sample_note() == "On the first 6 rows of the table (the preview sample)"
    assert presenter.preview_columns() == ("Row", "BillingState before", "BillingState after")
    rows = presenter.preview_rows()
    assert [r.cells for r in rows] == [
        ("1", "va", f"{CHANGED} VA"),
        ("2", "va", f"{CHANGED} VA"),
        ("3", "Virginia", f"{FLAGGED} Virginia (no map)"),
        ("4", "Delware", f"{FLAGGED} Delware (no map)"),
    ]
    presenter.set_changed_only(False)
    assert len(presenter.preview_rows()) == 6


def test_switching_a_step_off_moves_and_undo(presenter: PreparePresenter) -> None:
    _add(presenter, "trim", columns=["Name"])
    _add(presenter, "change_case", columns=["Name"], case="upper")
    presenter.toggle_step(0)
    assert [r.text for r in presenter.steps()] == [
        "1 Trim spaces: Name (off)",
        "2 Change case: Name",
    ]
    assert not presenter.steps()[0].enabled
    presenter.move_step(1, 0)
    assert [r.text.split(" ", 1)[1] for r in presenter.steps()] == [
        "Change case: Name",
        "Trim spaces: Name (off)",
    ]
    presenter.undo()
    assert presenter.steps()[0].text == "1 Trim spaces: Name (off)"
    presenter.undo()
    assert presenter.steps()[0].enabled
    presenter.redo()
    assert not presenter.steps()[0].enabled
    assert presenter.can_undo()
    assert presenter.can_redo()


def test_the_last_step_on_cannot_be_switched_off(presenter: PreparePresenter) -> None:
    _add(presenter, "trim", columns=["Name"])
    assert presenter.toggle_step(0) == "At least one step has to stay on."
    assert presenter.steps()[0].enabled


def test_delete_a_step(presenter: PreparePresenter) -> None:
    _add(presenter, "trim", columns=["Name"])
    _add(presenter, "exclude", columns=["Name"])
    presenter.select_step(0)
    presenter.delete_step()
    assert [r.text for r in presenter.steps()] == ["1 Exclude columns: Name"]


def test_duplicate_groups_need_a_survivor_before_the_step_turns_on(
    presenter: PreparePresenter,
) -> None:
    _add(presenter, "trim", columns=["Name"])
    _add(presenter, "deduplicate_exact", keys=["Legacy_Id"])
    rows = presenter.steps()
    assert rows[1].warning == "⚠ 1 group needs a survivor"
    assert not rows[1].enabled
    groups = presenter.groups()
    assert [(g.label, g.columns, g.choices) for g in groups] == [
        ("Group of row 1", "Name differs", ("Choose…", "Keep row 1", "Keep row 2"))
    ]
    assert presenter.groups_note() == (
        "Groups with conflicting values are never dropped silently. "
        "The step stays off until each group has a survivor."
    )
    presenter.pick_survivor(1, 2)
    rows = presenter.steps()
    assert rows[1].warning == ""
    assert rows[1].enabled
    assert presenter.recipe().steps[1].keep_rows == (2,)  # type: ignore[union-attr]


def test_save_replay_and_export(presenter: PreparePresenter, recipes: FakeRecipes) -> None:
    presenter.set_recipe_name("Account cleanup")
    _add(presenter, "trim", columns=["Name"])
    assert presenter.can_save()
    assert presenter.save() == "Saved the recipe Account cleanup."
    assert list(recipes.saved) == ["account-cleanup"]
    assert presenter.replay() == "Replayed every step: 4 rows in the new table, 1 set aside."
    assert len(recipes.runs) == 1
    exported = json.loads(presenter.export_text())
    assert exported["recipe_id"] == "account-cleanup"
    assert presenter.export_name() == "account-cleanup.json"
    assert parse_recipe(presenter.export_text()) == presenter.recipe()


def test_a_saved_recipe_can_be_opened(presenter: PreparePresenter, recipes: FakeRecipes) -> None:
    presenter.set_recipe_name("Account cleanup")
    _add(presenter, "trim", columns=["Name"])
    presenter.save()
    p = PreparePresenter(FakePreviews(_content()), recipes)
    p.set_workspace("ws_1", "client_1")
    assert p.recipe_labels() == ["New recipe", "Account cleanup"]
    p.choose_recipe(1)
    assert [r.text for r in p.steps()] == ["1 Trim spaces: Name"]


def test_fix_step_and_exclude_from_the_data_page(presenter: PreparePresenter) -> None:
    presenter.open_table("art_t")
    presenter.add_fix_step("Name")
    assert presenter.editor_title() == "Add step: trim spaces"
    assert {s.name: s.value for s in presenter.form()}["columns"] == ["Name"]
    presenter.cancel()
    presenter.exclude_column("Name")
    assert [r.text for r in presenter.steps()] == ["1 Exclude columns: Name"]


def test_a_large_group_says_how_many_rows_and_versions_it_has() -> None:
    """Outside review (Dec 14): a group lists one row per version, so its label gives the
    counts the choices leave out."""
    small = ConflictGroup(group_row=1, rows=(1, 2), columns=("Name",), size=2, versions=2)
    assert group_label(small) == "Group of row 1"
    copies = ConflictGroup(group_row=1, rows=(1, 9), columns=("Name",), size=500, versions=2)
    assert group_label(copies) == "Group of row 1: 500 rows, 2 versions"
    many = ConflictGroup(
        group_row=3,
        rows=tuple(range(3, 3 + MAX_GROUP_CHOICES)),
        columns=("Name",),
        size=1_200,
        versions=150,
    )
    assert (
        group_label(many)
        == f"Group of row 3: 1,200 rows, 150 versions, first {MAX_GROUP_CHOICES} shown"
    )


# Import recipe (added to INT-018 on Dec 14 at Venkat's request)

SHARED = {
    "schema_version": 1,
    "recipe_id": "shared-cleanup",
    "name": "Shared cleanup",
    "steps": [
        {"id": "trim-name", "op": "trim", "columns": ["Name"]},
        {"id": "dedupe", "op": "deduplicate_exact", "keys": ["Legacy_Id"], "enabled": False},
    ],
}


def _file(data: object) -> bytes:
    return json.dumps(data).encode()


def test_an_imported_recipe_is_checked_saved_and_opened(
    presenter: PreparePresenter, recipes: FakeRecipes
) -> None:
    assert presenter.can_import()
    assert presenter.import_recipe(_file(SHARED)) == "Imported the recipe Shared cleanup: 2 steps."
    assert list(recipes.saved) == ["shared-cleanup"]
    assert presenter.recipe_name() == "Shared cleanup"
    assert presenter.recipe_labels()[presenter.recipe_index] == "Shared cleanup"
    assert [r.text for r in presenter.steps()] == [
        "1 Trim spaces: Name",
        "2 Exact duplicates: Legacy_Id (off)",
    ]
    assert presenter.recipe().steps == parse_recipe(_file(SHARED)).steps


def test_importing_needs_an_open_workspace(recipes: FakeRecipes) -> None:
    p = PreparePresenter(FakePreviews(_content()), recipes)
    assert not p.can_import()
    assert p.import_recipe(_file(SHARED)) == "Open a workspace before importing a recipe."
    assert recipes.saved == {}


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (b"not json", "Recipe failed validation"),
        (b"[1, 2]", "Recipe failed validation"),
        (
            _file({**SHARED, "steps": [{"id": "x", "op": "run_shell", "command": "rm"}]}),
            "Recipe failed validation",
        ),
        (
            _file({**SHARED, "steps": [{"id": "x", "op": "trim", "columns": ["__dlpp_pick"]}]}),
            "Recipe failed validation",
        ),
        (b"{" + b" " * (MAX_RECIPE_BYTES + 1) + b"}", "at most"),
    ],
)
def test_a_file_that_is_not_a_usable_recipe_is_refused_and_nothing_is_saved(
    presenter: PreparePresenter, recipes: FakeRecipes, raw: bytes, reason: str
) -> None:
    message = presenter.import_recipe(raw)
    assert message.startswith("Couldn't import that file: ")
    assert reason in message
    assert "run_shell" not in message
    assert "__dlpp_pick" not in message
    assert recipes.saved == {}
    assert presenter.steps() == []


def test_importing_the_same_recipe_again_opens_the_saved_one(
    presenter: PreparePresenter, recipes: FakeRecipes
) -> None:
    presenter.import_recipe(_file(SHARED))
    assert presenter.import_recipe(_file(SHARED)) == (
        "This workspace already has the recipe Shared cleanup; opened it."
    )
    assert list(recipes.saved) == ["shared-cleanup"]


def test_a_different_recipe_with_the_same_name_is_kept_beside_it(
    presenter: PreparePresenter, recipes: FakeRecipes
) -> None:
    presenter.import_recipe(_file(SHARED))
    other = {
        **SHARED,
        "steps": [{"id": "upper", "op": "change_case", "columns": ["Name"], "case": "upper"}],
    }
    assert presenter.import_recipe(_file(other)) == (
        "Imported the recipe Shared cleanup (imported): 1 step. "
        "A different recipe named Shared cleanup was already here."
    )
    assert sorted(recipes.saved) == ["shared-cleanup", "shared-cleanup-imported"]
    assert presenter.import_recipe(
        _file({**other, "steps": [{"id": "t", "op": "trim", "columns": ["Phone"]}]})
    ).startswith("Imported the recipe Shared cleanup (imported 2): 1 step.")


def test_with_no_steps_the_preview_shows_the_tables_rows(presenter: PreparePresenter) -> None:
    """INT-076 (Venkat's hand check): no empty box before the first step."""
    assert presenter.preview_title() == "Preview: the table before any step"
    assert presenter.preview_columns() == ("Row", "Legacy_Id", "Name", "BillingState")
    rows = presenter.preview_rows()
    assert len(rows) == 6
    assert rows[0].cells == ("1", "NW-1", " Ann", "va")
    assert not rows[0].changed
    assert rows[0].changed_cells == ()
    assert presenter.preview_counts() == ("", "", "")
    assert presenter.sample_note() == "The first 6 rows of the table (the preview sample)"
    assert not presenter.changed_only_available()
    assert presenter.changed_only_text() == ""
    assert presenter.spaces_note() == ""
    assert _add(presenter, "trim", columns=["Name"]) is None
    assert presenter.preview_title() == "Preview: step 1"
    assert presenter.changed_only_available()
    assert presenter.changed_only_text() == "Showing changed rows only"


def test_a_trim_shows_the_spaces_it_removed(presenter: PreparePresenter) -> None:
    """INT-076 (Venkat's hand check): 'east ' and 'east' must not look the same."""
    assert _add(presenter, "trim", columns=["Name"]) is None
    assert presenter.preview_counts()[0] == "2 rows changed"
    assert [r.cells for r in presenter.preview_rows()] == [
        ("1", "·Ann", f"{CHANGED} Ann"),
        ("3", "Bo·", f"{CHANGED} Bo"),
    ]
    assert presenter.spaces_note() == SPACES_NOTE
    presenter.set_changed_only(False)
    assert presenter.preview_rows()[1].cells == ("2", "Ann Co", "Ann Co")


def test_a_change_that_is_more_than_spaces_is_not_marked(presenter: PreparePresenter) -> None:
    assert _add(presenter, "change_case", columns=["Name"], case="upper") is None
    rows = presenter.preview_rows()
    assert rows[0].cells == ("1", " Ann", f"{CHANGED}  ANN")
    assert rows[1].cells == ("2", "Ann Co", f"{CHANGED} ANN CO")
    assert presenter.spaces_note() == ""


def test_visible_spaces_marks_spaces_and_tabs() -> None:
    assert visible_spaces(" a\tb  c ") == "·a→b··c·"
    assert visible_spaces("plain") == "plain"
    assert visible_spaces(" Account 1 ") == "·Account 1·"
    assert visible_spaces("   ") == "···"


def test_continue_to_map_takes_the_table_shown_before_a_replay(
    presenter: PreparePresenter,
) -> None:
    """INT-079: Continue to Map carries the table shown until Replay all makes a new one."""
    assert presenter.map_table_id() == "art_t"
    assert presenter.map_note() == (
        "Opens Map with the table shown. Replay all first to map the prepared rows."
    )


def test_continue_to_map_takes_the_table_replay_all_made(presenter: PreparePresenter) -> None:
    _add(presenter, "trim", columns=["Name"])
    presenter.replay()
    assert presenter.map_table_id() == "art_prepared"
    assert presenter.map_note() == "Opens Map with the table Replay all just made."


def test_a_step_changed_after_the_replay_goes_back_to_the_table_shown(
    presenter: PreparePresenter,
) -> None:
    _add(presenter, "trim", columns=["Name"])
    presenter.replay()
    _add(presenter, "trim", columns=["BillingState"])
    assert presenter.map_table_id() == "art_t"


def test_continue_to_map_needs_a_table(recipes: FakeRecipes) -> None:
    presenter = PreparePresenter(FakePreviews(_content()), recipes)
    assert presenter.map_table_id() is None
    assert presenter.map_note() == NO_TABLE
