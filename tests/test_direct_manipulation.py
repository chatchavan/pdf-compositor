"""Remove-page-background blending and the draggable page boxes (engine side + controls wiring)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from pdf2up.engine import (
    PT_PER_CM,
    CompositionSettings,
    CropMargins,
    OffsetXY,
    WorkingDocument,
    compose,
    drag_page_box,
    sheet_page_boxes,
)
from pdf2up.ui.controls_panel import ControlsPanel

TEST_DIR = Path(__file__).resolve().parent.parent / "test"
WHITE_BG = TEST_DIR / "example_white_background" / "1.pdf"
TEST_INPUT = TEST_DIR / "test_input.pdf"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def working():
    doc = WorkingDocument(TEST_INPUT)
    yield doc
    doc.close()


def _overlapping(**kw) -> CompositionSettings:
    return CompositionSettings(gap_cm=-6.0, **kw)


def _luma_in_overlap(settings: CompositionSettings) -> int:
    """Darkest sample in the strip where the two pages overlap."""
    with WorkingDocument(WHITE_BG) as w:
        out = compose(w, settings)
        pix = out[0].get_pixmap(dpi=36)
        out.close()
    mid = pix.width // 2
    return min(pix.pixel(x, y)[0] for x in range(mid - 20, mid + 20) for y in range(pix.height))


def test_white_background_hides_left_page_unless_removed():
    # Left page text runs into the strip the right page's white background covers.
    s = CompositionSettings(zoom=1.0, gap_cm=-8.0)
    assert _luma_in_overlap(s) > _luma_in_overlap(CompositionSettings(zoom=1.0, gap_cm=-8.0, remove_background=True))


def test_remove_background_output_is_valid_for_every_pane(working, tmp_path):
    out = compose(working, CompositionSettings(mode="4up", remove_background=True))
    path = tmp_path / "out.pdf"
    out.save(path)
    reopened = pymupdf.open(path)
    assert reopened.page_count == out.page_count
    reopened[0].get_pixmap(dpi=30)


def test_remove_background_round_trips_through_controls(app):
    panel = ControlsPanel()
    emitted = []
    panel.changed.connect(lambda: emitted.append(True))
    panel.remove_background_checkbox.setChecked(True)
    assert panel.settings().remove_background and emitted
    panel.apply_settings(CompositionSettings(remove_background=False))
    assert not panel.remove_background_checkbox.isChecked()


def test_page_boxes_match_composed_layout(working):
    settings = CompositionSettings(zoom=0.8, unified_offset=OffsetXY(0.5, -0.3))
    boxes = sheet_page_boxes(working, settings, 0)
    assert [b.position for b in boxes] == [1, 2]
    assert boxes[0].rect.width == pytest.approx(working.page_size_pt(boxes[0].item)[0] * 0.8)


def test_move_drag_changes_offset_only(working):
    s = CompositionSettings()
    box = sheet_page_boxes(working, s, 0)[0]
    new = drag_page_box(working, s, box, "move", PT_PER_CM * 2, -PT_PER_CM)
    assert new.unified_offset.x_cm == pytest.approx(2.0)
    assert new.unified_offset.y_cm == pytest.approx(-1.0)
    assert new.unified_crop.is_zero()
    assert s.unified_offset == OffsetXY()  # input untouched


def test_move_drag_edits_only_that_parity_when_odd_even(working):
    s = CompositionSettings(offset_mode="odd_even")
    second = sheet_page_boxes(working, s, 0)[1]
    new = drag_page_box(working, s, second, "move", PT_PER_CM, 0)
    assert new.even_offset.x_cm == pytest.approx(1.0)
    assert new.odd_offset == OffsetXY()


@pytest.mark.parametrize("handle", ["w", "e", "n", "s", "nw", "ne", "sw", "se"])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_crop_drag_keeps_dragged_edge_under_pointer_and_others_fixed(working, handle, rotation):
    working.items[0].rotation = rotation
    s = CompositionSettings(zoom=0.7, unified_crop=CropMargins(0.5, 0.5, 0.5, 0.5))
    box = sheet_page_boxes(working, s, 0)[0]
    dx, dy = 0.2 * PT_PER_CM, 0.15 * PT_PER_CM  # within the 0.35 cm of crop an outward drag can undo
    new = drag_page_box(working, s, box, handle, dx, dy)
    moved = sheet_page_boxes(working, new, 0)[0].rect
    r = box.rect
    assert moved.x0 == pytest.approx(r.x0 + (dx if "w" in handle else 0), abs=0.5)
    assert moved.x1 == pytest.approx(r.x1 + (dx if "e" in handle else 0), abs=0.5)
    assert moved.y0 == pytest.approx(r.y0 + (dy if "n" in handle else 0), abs=0.5)
    assert moved.y1 == pytest.approx(r.y1 + (dy if "s" in handle else 0), abs=0.5)


def test_crop_drag_outward_cannot_go_below_zero_crop(working):
    s = CompositionSettings(unified_crop=CropMargins(left_cm=0.2))
    box = sheet_page_boxes(working, s, 0)[0]
    new = drag_page_box(working, s, box, "w", -5 * PT_PER_CM, 0)
    assert new.unified_crop.left_cm == 0.0


def test_blank_page_cannot_be_cropped(working):
    working.insert_blank_before(0)
    s = CompositionSettings()
    box = sheet_page_boxes(working, s, 0)[0]
    assert not box.can_crop
    assert drag_page_box(working, s, box, "e", 50, 0) == s
