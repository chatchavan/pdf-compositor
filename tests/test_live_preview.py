"""Live dragging: the moving page images must look like the composed sheet,
and nothing is composed until release."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QRectF, QSettings
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

import pdf2up.ui.main_window as mw
from pdf2up.engine import (
    CompositionSettings,
    CropMargins,
    OffsetXY,
    PageNumberSettings,
    WorkingDocument,
    compose,
    sheet_count,
)
from pdf2up.settings_store import SettingsStore

SAMPLE = Path(__file__).resolve().parent.parent / "test" / "example_white_background" / "2.pdf"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    """Seven distinguishable pages."""
    path = tmp_path_factory.mktemp("live") / "seven.pdf"
    with pymupdf.open(SAMPLE) as src, pymupdf.open() as doc:
        for i in range(7):
            doc.insert_pdf(src, from_page=0, to_page=0)
            doc[i].insert_text((80, 200), f"PAGE {i}", fontsize=60, color=(1, 0, 0))
        doc.save(path)
    return path


@pytest.fixture()
def win(app, tmp_path, pdf):
    w = mw.MainWindow(SettingsStore(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)))
    w.show()
    w._load(str(pdf))
    app.processEvents()
    yield w
    w.close()


def _apply(win, settings: CompositionSettings) -> None:
    win.controls.apply_settings(settings)
    win._last_settings = win.controls.settings()
    win._recompose(reset_view=False)


def _scene_image(win) -> QImage:
    """The sheet as shown, without boxes and guides."""
    win.preview.set_page_boxes([])
    win.preview.set_sheet_outline(None)
    rect = QRectF(win.preview.pixmap_item.pixmap().rect())
    image = QImage(rect.size().toSize(), QImage.Format.Format_RGB32)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    win.preview.scene.render(painter, rect, rect)
    painter.end()
    return image


def _difference(a: QImage, b: QImage) -> float:
    """Mean gray difference (0-255) after shrinking, which evens out
    antialiasing and sub-pixel shifts."""
    from PySide6.QtCore import Qt

    small = [
        i.scaled(100, 70, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        for i in (a, b)
    ]
    total = 0
    for y in range(70):
        for x in range(100):
            ca, cb = small[0].pixelColor(x, y), small[1].pixelColor(x, y)
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
    return total / (100 * 70 * 3)


def test_single_sheet_equals_that_page_of_the_full_output(pdf):
    s = CompositionSettings(offset_mode="odd_even", even_offset=OffsetXY(1, 1), page_numbers=PageNumberSettings(enabled=True))
    with WorkingDocument(pdf) as w:
        w.items[1].hidden = True
        for mode in ("1up", "2up", "4up"):
            s.mode = mode
            full = compose(w, s)
            assert sheet_count(w, s) == full.page_count
            for i in range(full.page_count):
                one = compose(w, s, sheet_index=i)
                assert one.page_count == 1
                assert one[0].get_pixmap(dpi=40).samples == full[i].get_pixmap(dpi=40).samples


@pytest.mark.parametrize("handle", ["move", "se", "w"])
@pytest.mark.parametrize(
    "settings",
    [
        CompositionSettings(zoom=0.7),
        CompositionSettings(zoom=0.7, page_numbers=PageNumberSettings(enabled=True, white_box=True)),
        CompositionSettings(zoom=0.9, gap_cm=-3, remove_background=True),
        CompositionSettings(zoom=0.6, unified_crop=CropMargins(1, 2, 3, 0.5)),
        CompositionSettings(zoom=0.5, mode="4up", offset_mode="odd_even", odd_offset=OffsetXY(1, 0)),
    ],
    ids=["plain", "numbers", "multiply", "crop", "4up"],
)
def test_live_sheet_looks_like_the_composed_one(win, settings, handle):
    win.working.items[1].rotation = 90
    _apply(win, settings)
    before = _scene_image(win)
    win.preview.box_drag_started.emit(1, handle)
    # Inward for the crop handles: outward is a no-op on an uncropped page.
    win.preview.box_dragged.emit(60.0 if handle == "w" else -60.0, -45.0)
    assert win._live is not None
    live = _scene_image(win)
    win.preview.box_drag_finished.emit()
    assert win._live is None
    final = _scene_image(win)
    # Sub-pixel text rendering differs a little; a misplaced page differs far more.
    assert _difference(live, final) < 0.8
    assert _difference(live, final) < _difference(before, final) / 2


def test_drag_composes_only_on_release_and_is_one_undo_step(win, monkeypatch):
    calls = []
    real = mw.compose
    monkeypatch.setattr(mw, "compose", lambda *a, **k: calls.append(k) or real(*a, **k))
    start = win.controls.settings()
    win.preview.box_drag_started.emit(0, "move")
    for i in range(1, 10):
        win.preview.box_dragged.emit(5.0 * i, 3.0 * i)
    assert calls == []
    win.preview.box_drag_finished.emit()
    assert calls == [{"sheet_index": 0}]
    assert win.controls.settings() != start
    win._on_undo()
    assert win.controls.settings() == start
    assert not win.undo_manager.can_undo


def test_click_without_moving_changes_nothing(win, monkeypatch):
    monkeypatch.setattr(mw, "compose", lambda *a, **k: pytest.fail("composed"))
    win.preview.box_drag_started.emit(0, "move")
    win.preview.box_drag_finished.emit()
    assert not win.undo_manager.can_undo


def test_slider_drag_is_live_and_one_undo_step(win, monkeypatch):
    calls = []
    real = mw.compose
    monkeypatch.setattr(mw, "compose", lambda *a, **k: calls.append(k) or real(*a, **k))
    slider = win.controls.zoom_slider
    start = slider.value()
    slider.sliderPressed.emit()
    slider.setValue(start - 10)
    slider.setValue(start - 20)
    live = _scene_image(win)
    assert calls == []
    slider.sliderReleased.emit()
    assert len(calls) == 1
    assert _difference(live, _scene_image(win)) < 0.8  # rescaled image vs. rendered at the new zoom
    win._on_undo()
    assert slider.value() == start


def test_save_after_a_change_on_a_later_sheet_has_all_sheets(win, tmp_path):
    win._on_next_sheet()
    win.preview.box_drag_started.emit(0, "move")
    win.preview.box_dragged.emit(40.0, 0.0)
    win.preview.box_drag_finished.emit()
    out = tmp_path / "out.pdf"
    win.save_to(str(out))
    with pymupdf.open(out) as saved, compose(win.working, win.controls.settings()) as expected:
        assert saved.page_count == expected.page_count == 4
        for a, b in zip(saved, expected):
            assert a.get_pixmap(dpi=30).samples == b.get_pixmap(dpi=30).samples
