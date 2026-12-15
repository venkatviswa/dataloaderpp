"""INT-059: what the redesigned Prepare page draws, without Qt: the step card's summary,
which preview cells to tint, and the colors of the warning card and the changed cell in
every skin (GUI-05)."""

from __future__ import annotations

from pathlib import Path

import pytest

from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.skins import (
    SKINS,
    SkinId,
    changed_cell_color,
    contrast_ratio,
    minimum_ratio,
    text_pairs,
    warning_card_color,
)
from tests.unit.test_ui_prepare_view import FakePreviews, FakeRecipes, _add, _content


@pytest.fixture
def presenter(tmp_path: Path) -> PreparePresenter:
    p = PreparePresenter(FakePreviews(_content()), FakeRecipes(tmp_path, _content()))
    p.set_workspace("ws_1", "client_1")
    return p


def test_a_step_row_carries_its_summary_without_number_or_off(
    presenter: PreparePresenter,
) -> None:
    _add(presenter, "trim", columns=["Name"])
    _add(presenter, "exclude", columns=["Legacy_Id"])
    presenter.toggle_step(0)
    first, second = presenter.steps()
    assert first.text == "1 Trim spaces: Name (off)"
    assert first.summary == "Trim spaces: Name"
    assert second.summary == "Exclude columns: Legacy_Id"
    assert second.number == 2


def test_preview_rows_say_which_after_cells_changed_or_are_flagged(
    presenter: PreparePresenter,
) -> None:
    _add(presenter, "map_values", columns=["BillingState"], mapping=[("va", "VA")])
    rows = presenter.preview_rows()
    assert rows[0].changed_cells == (2,)
    assert rows[0].flagged_cells == ()
    flagged = next(r for r in rows if r.cells[1] == "Virginia")
    assert flagged.changed_cells == ()
    assert flagged.flagged_cells == (2,)


def test_untouched_rows_tint_nothing(presenter: PreparePresenter) -> None:
    _add(presenter, "trim", columns=["Name"])
    presenter.set_changed_only(False)
    untouched = [r for r in presenter.preview_rows() if not r.changed]
    assert untouched
    assert all(r.changed_cells == () and r.flagged_cells == () for r in untouched)


@pytest.mark.parametrize("skin_id", list(SkinId), ids=lambda s: s.value)
def test_the_warning_card_and_changed_cell_keep_text_readable(skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    need = minimum_ratio(skin)
    assert contrast_ratio(skin.tokens.text, warning_card_color(skin)) >= need
    assert contrast_ratio(skin.tokens.text, changed_cell_color(skin)) >= need
    names = {name for name, _fg, _bg in text_pairs(skin)}
    assert {"text on the warning card", "text on a changed cell"} <= names


@pytest.mark.parametrize("skin_id", list(SkinId), ids=lambda s: s.value)
def test_the_tints_differ_from_the_panel(skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    panel = skin.tokens.panel
    assert warning_card_color(skin) != panel
    assert changed_cell_color(skin) != panel
    assert warning_card_color(skin) != changed_cell_color(skin)
