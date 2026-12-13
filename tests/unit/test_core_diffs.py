"""INT-050: diff contracts (CLI-02). A diff holds counts and column names, never values."""

import pytest

from dataloaderpp.core.diffs import ColumnChange, DiffLineageError, DiffNotATableError, TableDiff
from dataloaderpp.core.errors import ContractError, parse_contract


def _diff(**overrides: object) -> TableDiff:
    data: dict[str, object] = {
        "rows_a": 3,
        "rows_b": 4,
        "rows_matched": 2,
        "rows_added": 2,
        "rows_removed": 1,
        "columns_added": ["Email"],
        "columns_removed": ["Fax"],
        "columns_retyped": ["Amount"],
        "cells_changed": [{"column": "Name", "cells": 2}, {"column": "Amount", "cells": 1}],
    }
    return parse_contract(TableDiff, data | overrides)


def test_a_diff_validates_and_totals_its_changed_cells() -> None:
    diff = _diff()
    assert diff.cells_changed_total == 3
    assert diff.cells_changed[0] == ColumnChange(column="Name", cells=2)
    assert not diff.identical


def test_an_identical_diff_has_nothing_to_report() -> None:
    diff = _diff(
        rows_b=3,
        rows_matched=3,
        rows_added=0,
        rows_removed=0,
        columns_added=[],
        columns_removed=[],
        columns_retyped=[],
        cells_changed=[],
    )
    assert diff.identical
    assert diff.cells_changed_total == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"rows_removed": 2},  # rows_a != matched + removed
        {"rows_added": 1},  # rows_b != matched + added
        {"cells_changed": [{"column": "Name", "cells": 0}]},
        {"cells_changed": [{"column": "Name", "cells": 1}, {"column": "Name", "cells": 1}]},
        {"rows_a": -1},
    ],
)
def test_inconsistent_diffs_are_refused(overrides: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        _diff(**overrides)


def test_errors_carry_codes_and_no_values() -> None:
    assert DiffNotATableError().code == "diff_not_a_table"
    assert DiffLineageError().code == "diff_lineage"
    assert "import" in DiffNotATableError().message
