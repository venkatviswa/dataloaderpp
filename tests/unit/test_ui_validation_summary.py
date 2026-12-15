"""INT-063: what the redesigned Validate page shows, without Qt: shares, the quality bar,
issue states and tones, the offending column and the verdict line."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.mapping import Readiness
from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.validation_view import (
    IssueLine,
    ValidationPresenter,
    share_words,
    verdict,
)
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


def _presenter(bench: Workbench) -> ValidationPresenter:
    session = TargetSession(schema=Schema())
    presenter = ValidationPresenter(
        bench.validation,
        bench.mappings,
        Tables(bench),
        lambda env, sign_in: session,
        bench.exports,
    )
    presenter.set_workspace(bench.ws, bench.cid)
    presenter.set_environment("env-1", "Northwind sandbox")
    presenter.tables()
    presenter.choose(bench.table.id, "account-upsert")
    return presenter


@pytest.mark.parametrize(
    ("count", "total", "words"),
    [
        (0, 6, "0% of rows"),
        (6, 6, "100% of rows"),
        (4, 6, "66.7% of rows"),
        (1, 5000, "<0.1% of rows"),
        (4999, 5000, ">99.9% of rows"),
        (143, 5000, "2.9% of rows"),
        (0, 0, ""),
    ],
)
def test_a_share_is_worded_without_claiming_all_or_none_wrongly(
    count: int, total: int, words: str
) -> None:
    assert share_words(count, total) == words


def test_tiles_carry_their_share_and_the_shares_cover_the_rows(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.distribution() == ()
    presenter.run()
    tiles = {tile.label: tile for tile in presenter.tiles()}
    assert tiles["Blocked"].share == "66.7% of rows"
    assert tiles["Ready locally"].share == "33.3% of rows"
    assert tiles["Warning"].share == "0% of rows"
    assert [tile.chip for tile in presenter.tiles()] == ["success", "warning", "danger", "neutral"]


def test_the_quality_bar_runs_ready_warning_blocked_unknown(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    segments = presenter.distribution()
    assert [tone for tone, _share in segments] == ["success", "warning", "danger", "neutral"]
    shares = [share for _tone, share in segments]
    assert shares[0] == pytest.approx(2 / 6)
    assert shares[2] == pytest.approx(4 / 6)
    assert sum(shares) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("readiness", "state", "tone"),
    [
        (Readiness.BLOCKED, "Blocked", "danger"),
        (Readiness.WARNING, "Warning", "warning"),
        (Readiness.UNKNOWN, "Not checked", "neutral"),
    ],
)
def test_each_issue_says_its_state_and_takes_its_tone(
    readiness: Readiness, state: str, tone: str
) -> None:
    line = IssueLine("too_long", "Name", readiness, 3)
    assert line.state == state
    assert line.tone == tone
    assert line.count == "3 rows"
    assert IssueLine("too_long", "Name", readiness, 1).count == "1 row"


def test_the_detail_names_the_column_with_the_offending_values(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    lines = presenter.issues()
    detail = presenter.select_issue(next(i for i, l_ in enumerate(lines) if l_.code == "too_long"))
    assert detail is not None
    assert detail.tone == "danger"
    assert [detail.headers[i] for i in detail.flagged] == ["Company"]
    assert "Row" not in [detail.headers[i] for i in detail.flagged]
    key = presenter.select_issue(
        next(i for i, l_ in enumerate(lines) if l_.code == "duplicate_key")
    )
    assert key is not None
    assert [key.headers[i] for i in key.flagged] == ["Legacy Key"]


@pytest.mark.parametrize(
    ("counts", "words", "tone"),
    [
        ((6, 2, 0, 4, 0), "4 of 6 rows blocked", "danger"),
        ((6, 4, 2, 0, 0), "2 of 6 rows with a warning", "warning"),
        ((6, 5, 0, 0, 1), "1 of 6 rows not checked", "neutral"),
        ((6, 6, 0, 0, 0), "All 6 rows ready locally", "success"),
        ((0, 0, 0, 0, 0), "No rows to check", "neutral"),
    ],
)
def test_the_verdict_names_the_worst_state(
    counts: tuple[int, int, int, int, int], words: str, tone: str
) -> None:
    assert verdict(*counts) == (words, tone)


def test_the_presenter_gives_the_verdict_after_a_run(bench: Workbench) -> None:
    presenter = _presenter(bench)
    assert presenter.verdict() == ("", "neutral")
    presenter.run()
    assert presenter.verdict() == ("4 of 6 rows blocked", "danger")
