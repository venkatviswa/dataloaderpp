"""INT-144: the Mask page (boards 41 to 43) through real widgets: scan on a worker thread,
review a field in the side panel, save it to the client's policy, mask with approved
fixtures, check with the gate, approve, and turn strict privacy on. Synthetic only; no
record value is shown and nothing is sent anywhere."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.privacy_gate import GateState
from dataloaderpp.core.privacy_policy import PolicyClassification, Strategy
from dataloaderpp.ui.mask_page import MaskPage
from tests.unit.test_masking_strategies import POLICY_TOML
from tests.unit.test_ui_mask_view import Bench


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = Bench(tmp_path)
    try:
        yield made
    finally:
        made.store.close()


def _make(qtbot: QtBot, bench: Bench, *, policy: bool = True) -> tuple[MaskPage, list[str]]:
    if policy:
        bench.services.policies.replace(bench.client.id, POLICY_TOML)
    page = MaskPage(bench.presenter())
    qtbot.addWidget(page)
    messages: list[str] = []
    page.message.connect(messages.append)
    page.resize(1280, 800)
    page.show()
    qtbot.waitExposed(page)
    return page, messages


def _find[W: QObject](page: MaskPage, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _scan(qtbot: QtBot, page: MaskPage) -> None:
    with qtbot.waitSignal(page.changed, timeout=10000):
        _find(page, QPushButton, "maskScan").click()


def _cells(table: QTableWidget) -> list[str]:
    return [
        item.text()
        for row in range(table.rowCount())
        for column in range(table.columnCount())
        if (item := table.item(row, column)) is not None
    ]


def test_the_page_opens_on_fields_with_the_table_picked(qtbot: QtBot, bench: Bench) -> None:
    page, _messages = _make(qtbot, bench)

    assert _find(page, QPushButton, "maskSegment_fields").isChecked()
    assert _find(page, QComboBox, "maskTable").count() == 1
    assert _find(page, QComboBox, "maskObject").currentText() == "Contact"
    assert not _find(page, QPushButton, "maskRun").isEnabled()
    assert "not scanned yet" in _find(page, QLabel, "maskHeader").text()


def test_a_scan_lists_fields_with_shapes_only(qtbot: QtBot, bench: Bench) -> None:
    page, messages = _make(qtbot, bench)
    _scan(qtbot, page)

    rows = _find(page, QTableWidget, "maskRows")
    text = "\n".join(_cells(rows))
    assert "SSN__c" in text
    assert "aaa@aaaaaa.aaa" in text
    for value in ("ann@client.com", "S-111-A", "1980-02-03"):
        assert value not in text
    assert any(m.startswith("Scan finished.") for m in messages)


def test_the_side_panel_saves_a_choice_to_the_policy(qtbot: QtBot, bench: Bench) -> None:
    page, messages = _make(qtbot, bench)
    _scan(qtbot, page)
    page.select_field("Email")

    assert _find(page, QLabel, "maskSideField").text() == "Email"
    evidence = _find(page, QLabel, "maskEvidence").text()
    assert not re.search(r"[0-8]", evidence)
    classification = _find(page, QComboBox, "maskClassification")
    classification.setCurrentIndex(
        classification.findData(str(PolicyClassification.DIRECT_IDENTIFIER))
    )
    strategy = _find(page, QComboBox, "maskStrategy")
    strategy.setCurrentIndex(strategy.findData(str(Strategy.DETERMINISTIC_TOKEN)))
    _find(page, QPushButton, "maskSave").click()

    assert messages[-1].startswith("Saved to the policy, now version 2")
    assert "changed by you" in "\n".join(_cells(_find(page, QTableWidget, "maskRows")))
    assert _find(page, QPushButton, "maskUndo").isEnabled()
    _find(page, QPushButton, "maskUndo").click()
    assert "changed by you" not in "\n".join(_cells(_find(page, QTableWidget, "maskRows")))


def test_mask_check_and_approve_then_strict(qtbot: QtBot, bench: Bench) -> None:
    page, _messages = _make(qtbot, bench)
    _scan(qtbot, page)
    page.show_segment("policy")
    _find(page, QPushButton, "maskCreateKey").click()
    page.pick_fixture_path = lambda: str(bench.fixtures)  # type: ignore[method-assign]
    page.show_segment("fields")
    _find(page, QPushButton, "maskAddFixtures").click()

    run = _find(page, QPushButton, "maskRun")
    assert run.isEnabled()
    with qtbot.waitSignal(page.changed, timeout=10000):
        run.click()
    assert _find(page, QLabel, "maskLastRunLines").text().startswith("Done")

    with qtbot.waitSignal(page.changed, timeout=10000):
        _find(page, QPushButton, "maskVerify").click()
    assert _find(page, QPushButton, "maskSegment_gate").isChecked()
    assert _find(page, QTableWidget, "maskChecks").rowCount() == 9

    approve = _find(page, QPushButton, "maskApproveButton")
    assert not approve.isEnabled()
    _find(page, QLineEdit, "maskReviewer").setText("QA lead")
    _find(page, QCheckBox, "maskReviewed").setChecked(True)
    assert approve.isEnabled()
    approve.click()
    assert page.presenter.gate_view().state is GateState.MASKED_APPROVED

    _find(page, QCheckBox, "maskStrictClient").setChecked(True)
    assert page.presenter.strict()[0]
    assert not _find(page, QCheckBox, "maskStrictWorkspace").isEnabled()


def test_a_starter_is_started_from_the_policy_segment(qtbot: QtBot, bench: Bench) -> None:
    page, messages = _make(qtbot, bench, policy=False)
    page.show_segment("policy")
    starters = _find(page, QTableWidget, "maskStarterRows")
    starters.selectRow(0)
    use = _find(page, QPushButton, "maskUseStarter")
    assert use.isEnabled()
    use.click()

    assert "as a draft" in messages[-1]
    assert page.presenter.policy() is not None
    assert not _find(page, QPushButton, "maskUseStarter").isEnabled()


def test_rotating_asks_first(qtbot: QtBot, bench: Bench) -> None:
    page, _messages = _make(qtbot, bench)
    page.show_segment("policy")
    _find(page, QPushButton, "maskCreateKey").click()
    box = _find(page, QObject, "maskRotateBox")
    assert not box.isVisible()  # type: ignore[attr-defined]
    _find(page, QPushButton, "maskRotate").click()
    assert box.isVisible()  # type: ignore[attr-defined]
    _find(page, QPushButton, "maskRotateNow").click()
    policy = page.presenter.policy()
    assert policy is not None
    assert policy.identity_namespace.endswith("-v2")
