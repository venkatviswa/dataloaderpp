# Seeded random test data, not security: the cryptographic-random rule does not apply.
# ruff: noqa: S311
"""Exact-duplicate edge cases from the outside review (Dec 14), recorded against INT-017:
empty text versus null in keys and in other columns, several columns that conflict in one
group, every input row accounted for, and a large group (a local benchmark, not run by the
gate)."""

import random
import time
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter

from dataloaderpp.core.prepare import MAX_GROUP_CHOICES
from dataloaderpp.core.transforms import Operation, TransformDuplicateConflictError
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import apply_operation, conflict_groups

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)


class Run:
    def __init__(self, tmp_path: Path) -> None:
        self.source = tmp_path / "in.parquet"
        self.target = tmp_path / "out.parquet"
        self.quarantine = tmp_path / "quarantine.parquet"

    def table(self, columns: dict[str, list[Any]]) -> pl.DataFrame:
        rows = len(next(iter(columns.values())))
        types = {LINEAGE_COLUMN: pl.Int64, **dict.fromkeys(columns, pl.String)}
        frame = pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **columns}, schema=types)
        frame.write_parquet(self.source)
        self.quarantine.unlink(missing_ok=True)
        return frame

    def operation(self, **fields: Any) -> Any:
        return ADAPTER.validate_python({"op": "deduplicate_exact", **fields})

    def dedup(self, **fields: Any) -> Any:
        return apply_operation(self.source, self.target, self.quarantine, self.operation(**fields))

    def kept(self) -> list[int]:
        return pl.read_parquet(self.target)[LINEAGE_COLUMN].to_list()

    def held(self) -> list[int]:
        if not self.quarantine.exists():
            return []
        return pl.read_parquet(self.quarantine)[LINEAGE_COLUMN].to_list()


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


# Empty text versus null


def test_empty_keys_match_each_other_but_null_keys_never_do(run: Run) -> None:
    run.table({"K": ["", "", None, None, "x"], "V": ["1", "1", "1", "1", "1"]})
    result = run.dedup(keys=["K"])
    assert run.kept() == [1, 3, 4, 5]
    assert result.rows_deduplicated == 1


def test_an_empty_key_and_a_null_key_are_different_keys(run: Run) -> None:
    run.table({"K": ["", None], "V": ["1", "2"]})
    run.dedup(keys=["K"])
    assert run.kept() == [1, 2]


def test_whole_row_mode_tells_empty_from_null(run: Run) -> None:
    run.table({"A": ["", None, "", None], "B": ["1", "1", "1", "1"]})
    result = run.dedup()
    assert run.kept() == [1, 2]
    assert result.rows_deduplicated == 2


def test_empty_versus_null_outside_the_key_is_a_conflict(run: Run) -> None:
    run.table({"K": ["a", "a"], "V": ["", None]})
    with pytest.raises(TransformDuplicateConflictError):
        run.dedup(keys=["K"])
    (group,) = conflict_groups(run.source, run.operation(keys=["K"]))
    assert group.rows == (1, 2)
    assert group.columns == ("V",)


# Several conflicting columns in one group


def _three_ways(run: Run) -> None:
    run.table(
        {
            "K": ["a", "a", "a", "b"],
            "Name": ["Ann", "Ann", "Ann Co", "Bo"],
            "Phone": ["1", "2", "1", "3"],
            "City": ["Oslo", "Oslo", None, "Rome"],
        }
    )


def test_the_group_lists_every_column_that_differs_in_table_order(run: Run) -> None:
    _three_ways(run)
    (group,) = conflict_groups(run.source, run.operation(keys=["K"]))
    assert group.rows == (1, 2, 3)
    assert group.columns == ("Name", "Phone", "City")


def test_quarantine_sets_the_whole_group_aside_once(run: Run) -> None:
    _three_ways(run)
    result = run.dedup(keys=["K"], on_conflict="quarantine")
    assert run.kept() == [4]
    assert sorted(run.held()) == [1, 2, 3]
    assert result.rows_quarantined == 3


def test_keep_survivor_sets_aside_every_row_that_differs_in_any_column(run: Run) -> None:
    _three_ways(run)
    run.dedup(keys=["K"], on_conflict="keep_survivor")
    assert run.kept() == [1, 4]
    assert sorted(run.held()) == [2, 3]


def test_a_hand_pick_keeps_its_row_whatever_columns_differ(run: Run) -> None:
    _three_ways(run)
    run.dedup(keys=["K"], keep_rows=[3])
    assert run.kept() == [3, 4]
    assert sorted(run.held()) == [1, 2]


# Large groups list one row per version, not every row


def test_a_large_group_offers_one_row_per_version(run: Run) -> None:
    names = ["Ann"] * 300 + ["Ann Co"] * 150 + ["Ann Ltd"] * 50
    run.table({"K": ["a"] * 500, "Name": names})
    (group,) = conflict_groups(run.source, run.operation(keys=["K"]))
    assert group.rows == (1, 301, 451)
    assert (group.size, group.versions) == (500, 3)


def test_a_pick_that_is_not_the_first_of_its_version_is_still_offered(run: Run) -> None:
    run.table({"K": ["a"] * 6, "Name": ["Ann", "Ann", "Bo", "Bo", "Ann", "Bo"]})
    (group,) = conflict_groups(run.source, run.operation(keys=["K"], keep_rows=[4]))
    assert group.rows == (1, 3, 4)
    assert group.picked == 4
    run.dedup(keys=["K"], keep_rows=[4])
    assert run.kept() == [4]
    assert run.held() == [1, 2, 5]


def test_the_versions_offered_are_capped(run: Run) -> None:
    versions = MAX_GROUP_CHOICES + 20
    run.table({"K": ["a"] * versions, "Name": [f"N{i:04d}" for i in range(versions)]})
    (group,) = conflict_groups(run.source, run.operation(keys=["K"]))
    assert len(group.rows) == MAX_GROUP_CHOICES
    assert group.rows[0] == 1
    assert (group.size, group.versions) == (versions, versions)


# Every input row accounted for

SEEDS = range(25)
SETTINGS: list[dict[str, Any]] = [
    {"keys": ["K"], "on_conflict": "quarantine"},
    {"keys": ["K"], "on_conflict": "keep_survivor"},
    {"keys": ["K"], "on_conflict": "keep_survivor", "survivor": "last"},
    {"keys": ["K"], "on_conflict": "keep_survivor", "survivor": "most_complete"},
    {"keys": ["K"], "on_conflict": "quarantine", "keep_rows": [2, 5, 9]},
    {"on_conflict": "quarantine"},
    {"keys": ["K", "V"], "on_conflict": "keep_survivor"},
]


def _random_table(rng: random.Random) -> dict[str, list[Any]]:
    rows = rng.randint(1, 60)

    def cell(choices: str) -> str | None:
        roll = rng.random()
        if roll < 0.15:
            return None
        if roll < 0.25:
            return ""
        return rng.choice(choices)

    return {
        "K": [cell("abcd") for _ in range(rows)],
        "V": [cell("xy") for _ in range(rows)],
        "W": [cell("pq") for _ in range(rows)],
    }


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("setting", range(len(SETTINGS)))
def test_input_is_survivors_plus_quarantined_plus_removed_copies(
    run: Run, seed: int, setting: int
) -> None:
    frame = run.table(_random_table(random.Random(seed)))
    fields = SETTINGS[setting]
    result = run.dedup(**fields)
    kept, held = run.kept(), run.held()
    assert not set(kept) & set(held)
    assert len(kept) == len(set(kept))
    assert len(held) == len(set(held))
    removed = set(frame[LINEAGE_COLUMN].to_list()) - set(kept) - set(held)
    assert result.rows_in == frame.height
    assert result.rows_out == len(kept)
    assert result.rows_quarantined == len(held)
    assert result.rows_deduplicated == len(removed)
    assert frame.height == len(kept) + len(held) + len(removed)
    # A removed row is always an exact copy of a row that was kept.
    data = ["K", "V", "W"]
    survivors = {
        tuple(row) for row in frame.filter(pl.col(LINEAGE_COLUMN).is_in(kept)).select(data).rows()
    }
    for row in frame.filter(pl.col(LINEAGE_COLUMN).is_in(sorted(removed))).select(data).rows():
        assert tuple(row) in survivors


# A large group: a local measurement, left out of the gate.


@pytest.mark.benchmark
def test_one_group_of_a_million_rows(run: Run, capsys: pytest.CaptureFixture[str]) -> None:
    rows = 1_000_000
    names = ["Ann"] * rows
    names[-1] = "Ann Co"
    run.table({"K": ["a"] * rows, "Name": names, "Phone": ["1"] * rows})
    started = time.perf_counter()
    result = run.dedup(keys=["K"], on_conflict="keep_survivor")
    seconds = time.perf_counter() - started
    started = time.perf_counter()
    (group,) = conflict_groups(run.source, run.operation(keys=["K"]))
    listing = time.perf_counter() - started
    assert run.kept() == [1]
    assert run.held() == [rows]
    assert result.rows_deduplicated == rows - 2
    assert group.columns == ("Name",)
    assert group.rows == (1, rows)
    with capsys.disabled():
        print(
            f"\none group of {rows:,} rows: dedupe {seconds:.2f} s, conflict list {listing:.2f} s"
        )
