"""INT-062: the Map page's statuses, summary line and inspector words (no Qt)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import Operation
from dataloaderpp.ui.mapping_view import (
    NOT_MAPPED,
    STATUS_TONES,
    InspectorView,
    MappingPresenter,
    MapStatus,
    confidence_words,
)
from dataloaderpp.ui.skins import SKINS, chip_colors, contrast_ratio
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import _presenter, _ready


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _suggested(bench: Workbench) -> MappingPresenter:
    presenter = _ready(bench)
    presenter.auto_suggest()
    return presenter


def test_every_status_has_a_chip_tone() -> None:
    assert set(STATUS_TONES) == set(MapStatus)
    assert STATUS_TONES[MapStatus.REVIEW] == "warning"
    assert STATUS_TONES[MapStatus.MAPPED] == "success"
    assert STATUS_TONES[MapStatus.EXCLUDED] == "neutral"
    assert STATUS_TONES[MapStatus.LOOKUP] == "info"
    assert STATUS_TONES[MapStatus.KEY] == "info"


@pytest.mark.parametrize(
    ("score", "words"),
    [
        (None, ""),
        (1.0, "High · 100%"),
        (0.95, "High · 95%"),
        (0.949, "Medium · 95%"),
        (0.8, "Medium · 80%"),
        (0.79, "Low · 79%"),
    ],
)
def test_confidence_in_words(score: float | None, words: str) -> None:
    assert confidence_words(score) == words


def test_statuses_follow_each_row(bench: Workbench) -> None:
    presenter = _suggested(bench)
    assert presenter.row_status("Legacy Key") is MapStatus.REVIEW
    assert presenter.row_status("Company") is MapStatus.EXCLUDED
    presenter.accept("Legacy Key")
    assert presenter.row_status("Legacy Key") is MapStatus.KEY
    presenter.set_target("Company", "Name")
    assert presenter.row_status("Company") is MapStatus.MAPPED
    presenter.set_target("Parent Key", "ParentId")
    assert presenter.row_status("Parent Key") is MapStatus.LOOKUP
    presenter.set_target("Company", NOT_MAPPED)
    assert presenter.row_status("Company") is MapStatus.EXCLUDED


def test_the_key_is_only_a_key_for_upsert(bench: Workbench) -> None:
    presenter = _suggested(bench)
    presenter.accept("Legacy Key")
    presenter.set_object("Account", Operation.INSERT)
    assert presenter.row_status("Legacy Key") is MapStatus.MAPPED


def test_the_summary_counts_and_names_a_missing_required_field(bench: Workbench) -> None:
    presenter = _suggested(bench)
    assert presenter.summary() == "0 mapped · 2 to review · 4 excluded · Name has no column"
    presenter.accept("Legacy Key")
    presenter.accept("Tier")
    presenter.set_target("Company", "Name")
    assert (
        presenter.summary() == "3 mapped · 0 to review · 3 excluded · All required fields covered"
    )


def test_the_summary_counts_the_upsert_key_as_required(bench: Workbench) -> None:
    presenter = _ready(bench)
    assert presenter.summary().endswith("2 required fields have no column")


def test_update_needs_only_the_id(bench: Workbench) -> None:
    presenter = _ready(bench)
    presenter.set_object("Account", Operation.UPDATE)
    assert presenter.summary().endswith("Id has no column")


def test_without_metadata_the_summary_counts_only(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.choose_table(bench.table.id)
    assert presenter.summary() == "0 mapped · 0 to review · 6 excluded"


def test_the_inspector_for_a_suggestion(bench: Workbench) -> None:
    view = _suggested(bench).inspector("Tier")
    assert isinstance(view, InspectorView)
    assert view.status is MapStatus.REVIEW
    assert view.tone == "warning"
    assert view.heading == "Tier__c"
    assert view.route == ("Tier", "Tier__c")
    assert view.matched == "API name · High · 100%"
    assert "Save waits" in view.kind


def test_the_inspector_for_the_key_a_lookup_and_an_excluded_column(bench: Workbench) -> None:
    presenter = _suggested(bench)
    presenter.accept("Legacy Key")
    key = presenter.inspector("Legacy Key")
    assert (key.status, key.matched) == (MapStatus.KEY, "Reviewed")
    assert "matches existing records" in key.kind
    presenter.set_target("Parent Key", "ParentId")
    lookup = presenter.inspector("Parent Key")
    assert (lookup.status, lookup.matched) == (MapStatus.LOOKUP, "Chosen by you")
    assert "Account" in lookup.kind
    fax = presenter.inspector("Fax")
    assert fax.status is MapStatus.EXCLUDED
    assert (fax.heading, fax.route, fax.matched) == ("Fax", ("Fax", NOT_MAPPED), "")
    assert "left out of the load" in fax.kind


def test_the_inspector_for_an_unknown_column_is_empty(bench: Workbench) -> None:
    assert _suggested(bench).inspector("Nope") is None


@pytest.mark.parametrize("skin", list(SKINS.values()), ids=lambda s: s.id.value)
def test_the_warning_chip_keeps_its_contrast(skin: object) -> None:
    fg, bg = chip_colors(skin, "warning")  # type: ignore[arg-type]
    assert contrast_ratio(fg, bg) >= 4.5
    assert chip_colors(skin, "warning") != chip_colors(skin, "neutral")  # type: ignore[arg-type]
