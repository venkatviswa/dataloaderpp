"""INT-150: the Waterfall and Reasons radio buttons on "Where rows went" (boards 47 to 49)."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QFocusEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QRadioButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.drop_off_chart import SMALLEST, WaterfallChart
from dataloaderpp.ui.drop_off_panel import REASON_MINIMUM, DropBar, DropOffPanel
from dataloaderpp.ui.drop_off_view import drop_off_view
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.unit.test_drop_off_charts import _board


def find[W: QWidget](parent: QWidget, kind: type[W], name: str) -> W:
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _panel(qtbot: QtBot) -> DropOffPanel:
    panel = DropOffPanel()
    qtbot.addWidget(panel)
    panel.resize(1100, 820)
    panel.show_view(drop_off_view(_board()), "")
    panel.show()
    qtbot.waitExposed(panel)
    return panel


def test_it_opens_on_the_waterfall(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    assert find(panel, QRadioButton, "dropOffWaterfallMode").isChecked()
    assert panel.chart.isVisible()
    assert not find(panel, QLabel, "dropOffStageLine").isVisible()
    assert panel.groups_heading.text() == "Why the 1,800 rows left, by stage"
    assert find(panel, QLabel, "dropOffGroup_3").text() == "Load \u00b7 800 rows"


def test_a_drop_too_small_to_see_is_drawn_at_the_smallest_size(qtbot: QtBot) -> None:
    chart = _panel(qtbot).chart
    assert chart.drawn_small(1)
    assert chart.bar_rect(1).height() == SMALLEST
    assert not chart.drawn_small(3)
    assert chart.bar_rect(3).height() > chart.bar_rect(2).height()
    assert not chart.drawn_small(0)


def test_clicking_a_column_outlines_it_and_marks_its_groups(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    chart = panel.chart
    validate = chart.bar_rect(3).center().toPoint()
    with qtbot.waitSignal(chart.stageSelected) as picked:
        qtbot.mouseClick(chart, Qt.MouseButton.LeftButton, pos=validate)
    assert picked.args == [2]
    assert chart.selected() == 3
    assert panel.marked_groups() == (2,)
    qtbot.keyClick(chart, Qt.Key.Key_Right)
    assert chart.selected() == 4
    assert panel.marked_groups() == (3,)
    qtbot.keyClick(chart, Qt.Key.Key_Escape)
    assert chart.selected() is None
    assert panel.marked_groups() == ()


def test_tab_walks_the_stages_then_leaves_the_chart(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    chart = panel.chart
    # Tab from the radio buttons into the chart picks its first stage.
    QApplication.sendEvent(chart, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    assert chart.selected() == chart.stages()[0]
    for expected in chart.stages()[1:]:
        assert chart.focusNextPrevChild(True)
        assert chart.selected() == expected
    chart.focusNextPrevChild(True)
    assert chart.selected() is None


def test_reasons_replace_the_groups_with_one_ranked_list(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    panel.reasons_mode.setChecked(True)
    assert panel.reasons_shown()
    assert not panel.chart.isVisible()
    line = find(panel, QLabel, "dropOffStageLine")
    assert line.isVisible()
    assert line.text().startswith("100,000 read")
    assert panel.groups_heading.text() == "Why 1,800 rows didn't reach Salesforce, largest first"
    assert panel.scale.text().startswith("8 reasons")
    assert panel.findChild(QLabel, "dropOffGroup_0") is None
    assert find(panel, QLabel, "dropOffCount_r1").text() == "500"
    assert find(panel, QLabel, "dropOffStage_r1").text() == "Load"
    assert find(panel, QLabel, "dropOffCount_r8").text() == "12"
    assert find(panel, QPushButton, "dropOffAction_r1").text() == "Review in Advisor"
    assert find(panel, QLabel, "dropOffKept_r3").text() == "Not kept"
    first = find(panel, DropBar, "dropOffBar_r1")
    assert first.share() == 1.0
    assert first.danger()
    assert first.accessibleName().startswith("500 rows, Failed at Salesforce")
    assert len(panel.bars()) == 8


def test_a_reason_button_goes_where_the_group_button_does(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    panel.reasons_mode.setChecked(True)
    with qtbot.waitSignal(panel.actionRequested) as asked:
        find(panel, QPushButton, "dropOffAction_r2").click()
    assert asked.args == ["validate"]


def test_the_choice_stays_when_the_job_is_shown_again(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    panel.reasons_mode.setChecked(True)
    panel.show_view(drop_off_view(_board()), "")
    assert panel.reasons_shown()
    assert panel.findChild(QLabel, "dropOffGroup_0") is None
    panel.waterfall_mode.setChecked(True)
    group = find(panel, QLabel, "dropOffGroup_0")
    qtbot.waitUntil(group.isVisible)


def test_high_contrast_also_hatches_salesforce_failures(qtbot: QtBot) -> None:
    panel = _panel(qtbot)
    contrast = GridColors.for_skin(SKINS[SkinId.HIGH_CONTRAST])
    assert contrast.contrast
    assert not GridColors.for_skin(SKINS[SkinId.STANDARD]).contrast
    panel.set_colors(contrast)
    image = panel.chart.grab().toImage()
    load = panel.chart.bar_rect(4).toRect()
    colors = {
        image.pixelColor(x, y).name()
        for x in range(load.left() + 4, load.right() - 4)
        for y in range(load.top() + 4, load.top() + 30)
    }
    assert len(colors) > 1, "the Load bar should be hatched, not one flat color"


def test_the_smallest_reason_bar_is_never_under_three_pixels() -> None:
    assert REASON_MINIMUM == 3


def test_with_nothing_lost_the_chart_has_no_stage_to_pick(qtbot: QtBot) -> None:
    from dataloaderpp.core.drop_off import Stage, StageStep, build_trace

    trace = build_trace(
        "art_" + "a" * 32,
        [
            StageStep(stage=Stage.VALIDATE, rows_in=4, rows_out=4),
            StageStep(stage=Stage.LOAD, rows_in=4, rows_out=4),
        ],
    )
    chart = WaterfallChart()
    qtbot.addWidget(chart)
    view = drop_off_view(trace)
    chart.set_columns(view.waterfall, view.lost, view.waterfall_spoken)
    chart.resize(800, 300)
    chart.show()
    assert chart.stages() == (1, 2)
    assert not chart.drawn_small(1)
    chart.grab()


def test_a_stage_that_lost_no_rows_labels_its_zero_in_the_muted_color(qtbot: QtBot) -> None:
    chart = _panel(qtbot).chart
    colors = GridColors.for_skin(SKINS[SkinId.STANDARD])
    chart.set_colors(colors)
    column = replace(chart.columns()[1], lost=0)
    assert column.lost_text == "0"
    assert chart._text_color(column) == QColor(colors.muted)
    assert chart._text_color(chart.columns()[1]) == QColor(colors.warning)
