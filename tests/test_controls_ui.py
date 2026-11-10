"""Headless tests for the zoom/gap number fields in the controls panel."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from pdf2up.engine import CompositionSettings
from pdf2up.ui.controls_panel import ControlsPanel


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_number_fields_drive_settings(app):
    panel = ControlsPanel()
    emitted = []
    panel.changed.connect(lambda: emitted.append(True))
    panel.zoom_spin.setValue(137)
    panel.gap_spin.setValue(-1.5)
    assert panel.zoom_slider.value() == 137
    assert panel.settings().zoom == pytest.approx(1.37)
    assert panel.settings().gap_cm == pytest.approx(-1.5)
    assert len(emitted) == 2


def test_sliders_and_apply_settings_update_number_fields(app):
    panel = ControlsPanel()
    panel.gap_slider.setValue(-23)
    assert panel.gap_spin.value() == pytest.approx(-2.3)
    panel.apply_settings(CompositionSettings(zoom=0.8, gap_cm=-0.4))
    assert panel.zoom_spin.value() == 80
    assert panel.gap_spin.value() == pytest.approx(-0.4)


def test_page_order_picker_is_4up_only_and_round_trips(app):
    panel = ControlsPanel()
    assert panel.page_order_picker.isHidden()
    panel.apply_settings(CompositionSettings(mode="4up", four_up_order="columns_rtl"))
    assert not panel.page_order_picker.isHidden()
    assert panel.settings().four_up_order == "columns_rtl"
    assert panel.offset_editor.odd_row._layout.labelForField(panel.offset_editor.odd_row.x_spin).text().startswith("Top row")

    emitted = []
    panel.changed.connect(lambda: emitted.append(True))
    panel.page_order_picker.buttons["rows_rtl"].click()
    assert panel.settings().four_up_order == "rows_rtl"
    assert len(emitted) == 1

    panel.reset_settings_button.click()
    assert panel.settings().four_up_order == "rows_ltr"
