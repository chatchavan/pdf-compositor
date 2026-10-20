"""Headless tests for the "Page #" tab and its wiring into the main window."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from pdf2up.engine import PageNumberPlacement, PageNumberSettings
from pdf2up.settings_store import SettingsStore
from pdf2up.ui.controls_panel import ControlsPanel
from pdf2up.ui.page_numbers_tab import PageNumbersTab

SAMPLE = Path(__file__).resolve().parent.parent / "test" / "test_input.pdf"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _custom_settings() -> PageNumberSettings:
    return PageNumberSettings(
        enabled=True,
        start_number=3,
        first_item=2,
        template="- {n} / {total} -",
        font_size_pt=12.5,
        white_box=True,
        placement_mode="odd_even",
        unified=PageNumberPlacement("top_left", 1.0, 2.0),
        odd=PageNumberPlacement("bottom_left", 5.0, -3.0),
        even=PageNumberPlacement("top_right", 7.5, 4.0),
    )


def test_tab_value_roundtrips(app):
    tab = PageNumbersTab()
    assert tab.value() == PageNumberSettings()
    tab.set_value(_custom_settings())
    assert tab.value() == _custom_settings()


def test_set_value_emits_nothing(app):
    tab = PageNumbersTab()
    hits = []
    tab.changed.connect(lambda: hits.append(1))
    tab.set_value(_custom_settings())
    assert hits == []


def test_body_disabled_until_enabled(app):
    tab = PageNumbersTab()
    assert not tab._body.isEnabled()
    tab.enabled_checkbox.setChecked(True)
    assert tab._body.isEnabled()


def test_mirror_copies_odd_to_even_with_one_signal(app):
    tab = PageNumbersTab()
    tab.set_value(_custom_settings())
    hits = []
    tab.changed.connect(lambda: hits.append(1))
    tab.mirror_button.click()
    assert tab.value().even == PageNumberPlacement("bottom_right", 5.0, -3.0)
    assert len(hits) == 1


def test_mirror_button_only_in_odd_even_mode(app):
    tab = PageNumbersTab()
    tab.show()
    tab.enabled_checkbox.setChecked(True)
    assert not tab.mirror_button.isVisible()
    tab.placement_editor.odd_even_radio.setChecked(True)
    assert tab.mirror_button.isVisible()
    tab.hide()


def test_corner_click_emits_once(app):
    tab = PageNumbersTab()
    tab.enabled_checkbox.setChecked(True)
    hits = []
    tab.changed.connect(lambda: hits.append(1))
    tab.placement_editor.unified_row.corner_picker._buttons["top_left"].click()
    assert tab.value().unified.corner == "top_left"
    assert len(hits) == 1


def test_template_change_only_on_editing_finished(app):
    tab = PageNumbersTab()
    hits = []
    tab.changed.connect(lambda: hits.append(1))
    tab.template_edit.setText("p. {n}")
    assert hits == []
    tab.template_edit.editingFinished.emit()
    tab.template_edit.editingFinished.emit()  # unchanged second time: no extra signal
    assert len(hits) == 1
    assert tab.value().template == "p. {n}"


def test_controls_panel_includes_page_numbers(app):
    panel = ControlsPanel()
    settings = panel.settings()
    settings.page_numbers = _custom_settings()
    panel.apply_settings(settings)
    assert panel.settings().page_numbers == _custom_settings()
    panel._on_reset_settings()
    assert panel.settings().page_numbers == PageNumberSettings()


def test_controls_panel_relabels_rows_in_1up(app):
    panel = ControlsPanel()
    panel.mode_combo.setCurrentText("1-up")
    assert panel.page_numbers_tab.placement_editor.odd_row.label.text() == "Odd pages"


def test_main_window_preview_save_and_undo(app, tmp_path):
    from pdf2up.ui.main_window import MainWindow
    import pymupdf

    store = SettingsStore(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    win = MainWindow(settings_store=store)
    win._load(str(SAMPLE))
    tab = win.controls.page_numbers_tab
    tab.template_edit.setText("P{n}")
    tab.template_edit.editingFinished.emit()  # disabled: still a settings change
    tab.enabled_checkbox.setChecked(True)

    assert win._composed is not None
    assert "P1" in win._composed[0].get_text()

    out = tmp_path / "out.pdf"
    win.save_to(str(out))
    with pymupdf.open(str(out)) as doc:
        assert "P1" in doc[0].get_text()

    assert store.load_last_used().page_numbers.enabled

    win._on_undo()
    assert not win.controls.settings().page_numbers.enabled
    assert "P1" not in win._composed[0].get_text()
    win.close()
