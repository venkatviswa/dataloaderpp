"""INT-048, GUI-03: QAbstractItemModelTester through pytest-qt's qtmodeltester.

Every custom model in src/dataloaderpp/ui gets a test here that names its class
(tests/unit/test_gui_test_rules.py checks this). Until INT-013 and INT-014 land, the sample
models below prove the harness: inserts, removals, resets, sorting and filtering, and a
broken model that the tester catches.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt
from pytestqt.modeltest import ModelTester

from tests.gui.samples import SampleTableModel, SampleTreeModel

ROOT = Path(__file__).resolve().parents[2]
TREE = {"Acme Synthetic": ["Dev sandbox", "Production"], "Globex Synthetic": ["UAT"]}
ROWS = [("Account", 120), ("Contact", 4), ("Case", 37)]


def test_tree_passes_through_inserts_removals_and_reset(qtmodeltester: ModelTester) -> None:
    model = SampleTreeModel(TREE)
    qtmodeltester.check(model)
    client = model.index(0, 0)
    model.add(client, 1, "Partial copy")
    model.add(QModelIndex(), 2, "Initech Synthetic")
    model.remove(client, 0)
    model.remove(QModelIndex(), 1)
    model.replace({"Umbrella Synthetic": ["Scratch org"]})
    assert model.rowCount() == 1
    assert model.data(model.index(0, 0, model.index(0, 0))) == "Scratch org"


def test_filter_proxy_over_the_tree_passes_while_filtering_and_sorting(
    qtmodeltester: ModelTester,
) -> None:
    model = SampleTreeModel(TREE)
    proxy = QSortFilterProxyModel()
    proxy.setRecursiveFilteringEnabled(True)
    proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    proxy.setSourceModel(model)
    qtmodeltester.check(proxy)
    proxy.setFilterFixedString("prod")
    assert proxy.rowCount() == 1
    model.add(model.index(1, 0), 0, "Production copy")
    assert proxy.rowCount() == 2
    proxy.sort(0, Qt.SortOrder.DescendingOrder)
    assert proxy.data(proxy.index(0, 0)) == "Globex Synthetic"
    proxy.setFilterFixedString("")
    model.replace(TREE)
    assert proxy.rowCount() == 2


def test_table_passes_through_inserts_removals_reset_and_sort(
    qtmodeltester: ModelTester,
) -> None:
    model = SampleTableModel(ROWS)
    qtmodeltester.check(model)
    model.insert(0, ("Lead", 9))
    model.remove(2)
    model.sort(1, Qt.SortOrder.DescendingOrder)
    assert [model.data(model.index(r, 0)) for r in range(model.rowCount())] == [
        "Account",
        "Case",
        "Lead",
    ]
    model.replace([])
    assert model.rowCount() == 0


def test_sorting_proxy_over_the_table_passes(qtmodeltester: ModelTester) -> None:
    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(SampleTableModel(ROWS))
    qtmodeltester.check(proxy)
    proxy.sort(0)
    assert proxy.data(proxy.index(0, 0)) == "Account"
    proxy.setFilterKeyColumn(0)
    proxy.setFilterFixedString("C")
    assert proxy.rowCount() == 2


def test_a_broken_model_fails_its_test(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pytester.makepyfile(
        test_inner="""
        from tests.gui.samples import BrokenTableModel

        def test_broken(qtmodeltester):
            qtmodeltester.check(BrokenTableModel([("Account", 1)]))
        """
    )
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", f"--rootdir={pytester.path}")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*Qt modeltester errors*"])
