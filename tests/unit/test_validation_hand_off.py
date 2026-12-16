"""INT-088: Validate hands the load on. Once no row is blocked, the clean rows are kept as a
new table (the rows set aside stay out and are listed in its manifest), with the mapping
version the checks ran against. Every name, key and value here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Readiness
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_validation_view import _presenter


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


def _set_aside_blocked(presenter: ValidationPresenter) -> None:
    while True:
        blocked = [
            i for i, line in enumerate(presenter.issues()) if line.readiness is Readiness.BLOCKED
        ]
        run = presenter.run_result
        assert run is not None
        if not run.summary.rows_blocked or not blocked:
            return
        presenter.select_issue(blocked[0])
        presenter.exclude_issue()


def test_nothing_is_handed_on_before_the_checks_run(bench: Workbench) -> None:
    presenter = _presenter(bench)
    with pytest.raises(DataLoaderError, match="Run the checks first"):
        presenter.hand_off()


def test_blocked_rows_keep_the_load_at_validate(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    with pytest.raises(DataLoaderError, match="4 rows are blocked"):
        presenter.hand_off()


def test_the_clean_rows_go_on_with_the_checked_mapping_version(bench: Workbench) -> None:
    presenter = _presenter(bench)
    presenter.run()
    _set_aside_blocked(presenter)
    run = presenter.run_result
    assert run is not None
    assert run.summary.rows_blocked == 0
    handed = presenter.hand_off()
    assert handed.table.id != bench.table.id  # a new table, kept from the run
    assert handed.table.row_count == 2
    assert handed.excluded == 4
    assert handed.mapping.mapping_id == "account-upsert"
    assert handed.version == run.summary.mapping_version == 1
