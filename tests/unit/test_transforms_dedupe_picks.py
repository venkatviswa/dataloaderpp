"""INT-018: survivors picked by hand for conflicting duplicate groups, and the list of
those groups for the Prepare screen (PREP-04)."""

from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import TypeAdapter, ValidationError

from dataloaderpp.core.transforms import (
    DeduplicateExact,
    Operation,
    TransformDuplicateConflictError,
)
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import (
    MAX_CONFLICT_GROUPS,
    REASON_COLUMN,
    apply_operation,
    conflict_groups,
)

ADAPTER: TypeAdapter[Operation] = TypeAdapter(Operation)

# Rows 1-3 share K=a and differ in Name (a conflict); 4-5 share K=b and are identical;
# 6-7 share K=c and differ in Name and Phone; 8 is alone.
TABLE = {
    "K": ["a", "a", "a", "b", "b", "c", "c", "d"],
    "Name": ["Ann", "Ann Co", "Ann", "Bo", "Bo", "Cy", "Cy Ltd", "Di"],
    "Phone": ["1", "1", "1", "2", "2", "3", "4", "5"],
}


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "in.parquet"
    rows = len(TABLE["K"])
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, rows + 1)), **TABLE}).write_parquet(path)
    return path


def _run(source: Path, tmp_path: Path, **fields: Any) -> tuple[list[int], pl.DataFrame | None]:
    operation = ADAPTER.validate_python({"op": "deduplicate_exact", "keys": ["K"], **fields})
    target, quarantine = tmp_path / "out.parquet", tmp_path / "q.parquet"
    apply_operation(source, target, quarantine, operation)
    held = pl.read_parquet(quarantine) if quarantine.exists() else None
    return pl.read_parquet(target)[LINEAGE_COLUMN].to_list(), held


def test_keep_rows_must_be_positive_and_unique() -> None:
    with pytest.raises(ValidationError):
        DeduplicateExact(keys=("K",), keep_rows=(0,))
    with pytest.raises(ValidationError):
        DeduplicateExact(keys=("K",), keep_rows=(2, 2))


def test_block_passes_when_every_conflicting_group_has_a_pick(source: Path, tmp_path: Path) -> None:
    with pytest.raises(TransformDuplicateConflictError):
        _run(source, tmp_path, keep_rows=[2])
    kept, held = _run(source, tmp_path, keep_rows=[2, 7])
    assert kept == [2, 4, 7, 8]
    assert held is not None
    assert sorted(held[LINEAGE_COLUMN].to_list()) == [1, 3, 6]
    assert set(held[REASON_COLUMN].to_list()) == {"duplicate_not_survivor"}


def test_unpicked_groups_follow_on_conflict(source: Path, tmp_path: Path) -> None:
    kept, held = _run(source, tmp_path, keep_rows=[2], on_conflict="quarantine")
    assert kept == [2, 4, 8]
    assert held is not None
    assert sorted(held[LINEAGE_COLUMN].to_list()) == [1, 3, 6, 7]


def test_a_pick_outside_any_conflict_changes_nothing(source: Path, tmp_path: Path) -> None:
    plain, _ = _run(source, tmp_path, on_conflict="keep_survivor")
    picked, _ = _run(source, tmp_path, on_conflict="keep_survivor", keep_rows=[5, 8, 99])
    assert picked == plain


def test_two_picks_in_one_group_keep_the_earlier(source: Path, tmp_path: Path) -> None:
    kept, _ = _run(source, tmp_path, keep_rows=[3, 2, 6])
    assert kept == [2, 4, 6, 8]


def test_conflict_groups_lists_groups_rows_and_differing_columns(source: Path) -> None:
    operation = DeduplicateExact(keys=("K",))
    groups = conflict_groups(source, operation)
    # Rows 1 and 3 are the same version, so the group offers 1 and 2 (outside review).
    assert [(g.group_row, g.rows, g.columns, g.size, g.versions) for g in groups] == [
        (1, (1, 2), ("Name",), 3, 2),
        (6, (6, 7), ("Name", "Phone"), 2, 2),
    ]


def test_conflict_groups_marks_a_hand_picked_row(source: Path) -> None:
    groups = conflict_groups(source, DeduplicateExact(keys=("K",), keep_rows=(7,)))
    assert [g.picked for g in groups] == [None, 7]


def test_conflict_groups_stops_at_the_limit(tmp_path: Path) -> None:
    path = tmp_path / "many.parquet"
    rows = (MAX_CONFLICT_GROUPS + 5) * 2
    pl.DataFrame(
        {
            LINEAGE_COLUMN: list(range(1, rows + 1)),
            "K": [str(n // 2) for n in range(rows)],
            "V": [str(n) for n in range(rows)],
        }
    ).write_parquet(path)
    assert len(conflict_groups(path, DeduplicateExact(keys=("K",)))) == MAX_CONFLICT_GROUPS
