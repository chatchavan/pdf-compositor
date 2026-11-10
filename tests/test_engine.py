from pathlib import Path

import pytest
from PIL import Image

import pymupdf

from pdf2up.engine import (
    CompositionSettings,
    CropMargins,
    OffsetXY,
    WorkingDocument,
    cm_to_pt,
    compose,
    default_output_orientation,
    detect_source_orientation,
    fit_zoom,
    margin_guide_box,
    pane_boxes,
    pane_size_pt,
    sheet_size_pt,
)

TEST_DIR = Path(__file__).resolve().parent.parent / "test"
TEST_INPUT = TEST_DIR / "test_input.pdf"

RENDER_DPI = 150


@pytest.fixture()
def working() -> WorkingDocument:
    doc = WorkingDocument(TEST_INPUT)
    yield doc
    doc.close()


@pytest.fixture()
def working4(tmp_path) -> WorkingDocument:
    """A 4-page document (test_input.pdf's 2 pages, duplicated) for 4-up tests."""
    src = pymupdf.open(TEST_INPUT)
    four_page = pymupdf.open()
    four_page.insert_pdf(src)
    four_page.insert_pdf(src)
    src.close()
    path = tmp_path / "four_pages.pdf"
    four_page.save(path)
    four_page.close()

    doc = WorkingDocument(path)
    yield doc
    doc.close()


@pytest.fixture()
def working3(tmp_path) -> WorkingDocument:
    """A 3-page document (test_input.pdf's page 1 twice, then page 2) for
    testing that a hidden middle page causes the others to re-pair."""
    src = pymupdf.open(TEST_INPUT)
    three_page = pymupdf.open()
    three_page.insert_pdf(src, from_page=0, to_page=0)
    three_page.insert_pdf(src, from_page=0, to_page=0)
    three_page.insert_pdf(src, from_page=1, to_page=1)
    src.close()
    path = tmp_path / "three_pages.pdf"
    three_page.save(path)
    three_page.close()

    doc = WorkingDocument(path)
    yield doc
    doc.close()


def content_bbox_pt(page, region: tuple[float, float, float, float] | None = None):
    """Bounding box (in PDF points) of non-white ink on `page`, found by
    rasterizing — `get_drawings()` reports coordinates local to embedded Form
    XObjects (as `show_pdf_page` produces), not device space, so it can't be
    used directly to check where content actually lands on the sheet."""
    clip = pymupdf_rect(page, region) if region else None
    pix = page.get_pixmap(dpi=RENDER_DPI, colorspace="gray", clip=clip)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    ink = img.point(lambda p: 255 if p < 250 else 0)
    bbox = ink.getbbox()
    if bbox is None:
        return None
    scale = 72.0 / RENDER_DPI
    x0, y0, x1, y1 = bbox
    ox = clip.x0 if clip else 0.0
    oy = clip.y0 if clip else 0.0
    return (ox + x0 * scale, oy + y0 * scale, ox + x1 * scale, oy + y1 * scale)


def pymupdf_rect(page, region):
    import pymupdf

    return pymupdf.Rect(*region)


def test_sheet_size_matches_reference_2up_pdf():
    # test/test_2up.pdf is macOS's 2-per-sheet output of test_input.pdf: A4 landscape.
    w, h = sheet_size_pt("A4")
    assert w == pytest.approx(841.8897705078125, abs=0.5)
    assert h == pytest.approx(595.2755737304688, abs=0.5)


def test_a3_is_larger_than_a4():
    a4_w, a4_h = sheet_size_pt("A4")
    a3_w, a3_h = sheet_size_pt("A3")
    assert a3_w > a4_w
    assert a3_h > a4_h


def test_compose_two_pages_yields_one_sheet(working: WorkingDocument):
    settings = CompositionSettings()
    out = compose(working, settings)
    assert out.page_count == 1
    sheet_w, sheet_h = sheet_size_pt("A4")
    rect = out[0].rect
    assert rect.width == pytest.approx(sheet_w)
    assert rect.height == pytest.approx(sheet_h)
    out.close()


def test_default_offset_centers_content_in_each_half(working: WorkingDocument):
    # zoom=0.6 keeps the (larger) source page within its half-sheet box, so the
    # bbox reflects placement rather than overflow into the neighboring pane.
    settings = CompositionSettings(zoom=0.6, gap_cm=0.0)
    out = compose(working, settings)
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    x0, y0, x1, y1 = content_bbox_pt(out[0], (0, 0, half_w, sheet_h))
    left_margin = x0
    right_margin = half_w - x1
    assert left_margin == pytest.approx(right_margin, abs=1.5)
    out.close()


def test_gap_pushes_right_pane_further_right(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")

    def right_box_x0(gap_cm):
        half_w = (sheet_w - cm_to_pt(gap_cm)) / 2
        return half_w + cm_to_pt(gap_cm)

    def right_pane_x0(doc, gap_cm):
        # Clip a narrow window starting just before the right box's own
        # (gap-dependent) left edge, so left-pane content can't bleed in.
        box_x0 = right_box_x0(gap_cm)
        bbox = content_bbox_pt(doc[0], (box_x0 - 5, 0, sheet_w, sheet_h))
        return bbox[0]

    no_gap = compose(working, CompositionSettings(zoom=0.6, gap_cm=0.0))
    with_gap = compose(working, CompositionSettings(zoom=0.6, gap_cm=2.0))

    # Adding a gap shifts the right box's start right by `gap`, but each half
    # also narrows by `gap`/2 to keep the sheet width fixed; since content is
    # centered in its (now narrower) half, the net visible shift is ~gap/2.
    assert right_pane_x0(with_gap, 2.0) > right_pane_x0(no_gap, 0.0) + cm_to_pt(0.3)
    no_gap.close()
    with_gap.close()


def test_zoom_scales_content(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    small = compose(working, CompositionSettings(zoom=0.5))
    large = compose(working, CompositionSettings(zoom=1.0))

    def content_width(doc):
        x0, _, x1, _ = content_bbox_pt(doc[0], (0, 0, half_w, sheet_h))
        return x1 - x0

    assert content_width(large) > content_width(small)
    small.close()
    large.close()


def test_unified_offset_applies_to_both_panes(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    settings = CompositionSettings(zoom=0.6, unified_offset=OffsetXY(x_cm=1.0, y_cm=0.5))
    baseline = compose(working, CompositionSettings(zoom=0.6))
    shifted = compose(working, settings)

    b_x0, b_y0, _, _ = content_bbox_pt(baseline[0], (0, 0, half_w, sheet_h))
    s_x0, s_y0, _, _ = content_bbox_pt(shifted[0], (0, 0, half_w, sheet_h))

    assert s_x0 == pytest.approx(b_x0 + cm_to_pt(1.0), abs=1.0)
    assert s_y0 == pytest.approx(b_y0 + cm_to_pt(0.5), abs=1.0)
    baseline.close()
    shifted.close()


def test_odd_even_offset_mode_applies_independently(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    settings = CompositionSettings(
        zoom=0.6,
        offset_mode="odd_even",
        odd_offset=OffsetXY(x_cm=1.0),
        even_offset=OffsetXY(x_cm=-1.0),
    )
    out = compose(working, settings)
    baseline = compose(working, CompositionSettings(zoom=0.6))

    left_x0, _, _, _ = content_bbox_pt(out[0], (0, 0, half_w, sheet_h))
    _, _, right_x1, _ = content_bbox_pt(out[0], (half_w, 0, sheet_w, sheet_h))
    b_left_x0, _, _, _ = content_bbox_pt(baseline[0], (0, 0, half_w, sheet_h))
    _, _, b_right_x1, _ = content_bbox_pt(baseline[0], (half_w, 0, sheet_w, sheet_h))

    assert left_x0 == pytest.approx(b_left_x0 + cm_to_pt(1.0), abs=1.0)
    assert right_x1 == pytest.approx(b_right_x1 - cm_to_pt(1.0), abs=1.0)
    out.close()
    baseline.close()


def test_delete_page_reduces_count(working: WorkingDocument):
    assert working.page_count == 2
    working.delete_at(0)
    assert working.page_count == 1


def test_insert_blank_before_and_after(working: WorkingDocument):
    working.insert_blank_before(0)
    assert working.page_count == 3
    assert working.items[0].kind == "blank"

    working.insert_blank_after(2)
    assert working.page_count == 4
    assert working.items[3].kind == "blank"


def test_reset_restores_original_sequence(working: WorkingDocument):
    working.delete_at(0)
    working.insert_blank_after(0)
    working.reset()
    assert working.page_count == 2
    assert all(item.kind == "source" for item in working.items)


def test_blank_page_leaves_its_half_empty(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    working.insert_blank_before(0)  # sequence: blank, page0, page1
    out = compose(working, CompositionSettings(zoom=0.6), page_limit=2)

    left_bbox = content_bbox_pt(out[0], (0, 0, half_w, sheet_h))
    right_bbox = content_bbox_pt(out[0], (half_w, 0, sheet_w, sheet_h))
    assert left_bbox is None
    assert right_bbox is not None
    out.close()


def test_page_limit_restricts_composed_pages(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    out_full = compose(working, CompositionSettings(zoom=0.6))
    out_limited = compose(working, CompositionSettings(zoom=0.6), page_limit=1)
    assert out_full.page_count == 1
    assert out_limited.page_count == 1  # only one item -> still one sheet, right pane empty

    right_bbox = content_bbox_pt(out_limited[0], (half_w, 0, sheet_w, sheet_h))
    assert right_bbox is None
    out_full.close()
    out_limited.close()


def test_portrait_sheet_size_is_not_rotated():
    landscape_w, landscape_h = sheet_size_pt("A4", "landscape")
    portrait_w, portrait_h = sheet_size_pt("A4", "portrait")
    assert landscape_w == pytest.approx(portrait_h)
    assert landscape_h == pytest.approx(portrait_w)
    assert portrait_h > portrait_w  # tall, like a plain A4 sheet


def test_detect_source_orientation_portrait_input():
    doc = pymupdf.open(TEST_INPUT)
    assert detect_source_orientation(doc) == "portrait"
    doc.close()


def test_default_output_orientation_mirrors_input():
    assert default_output_orientation("portrait") == "landscape"
    assert default_output_orientation("landscape") == "portrait"


def test_portrait_orientation_stacks_panes_top_and_bottom(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4", "portrait")
    half_h = sheet_h / 2

    out = compose(working, CompositionSettings(orientation="portrait", zoom=0.6))
    rect = out[0].rect
    assert rect.width == pytest.approx(sheet_w)
    assert rect.height == pytest.approx(sheet_h)

    top_bbox = content_bbox_pt(out[0], (0, 0, sheet_w, half_h))
    bottom_bbox = content_bbox_pt(out[0], (0, half_h, sheet_w, sheet_h))
    assert top_bbox is not None
    assert bottom_bbox is not None
    out.close()


def test_portrait_gap_separates_top_and_bottom_panes(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4", "portrait")

    def bottom_box_y0(gap_cm):
        half_h = (sheet_h - cm_to_pt(gap_cm)) / 2
        return half_h + cm_to_pt(gap_cm)

    def bottom_pane_y0(doc, gap_cm):
        box_y0 = bottom_box_y0(gap_cm)
        bbox = content_bbox_pt(doc[0], (0, box_y0 - 5, sheet_w, sheet_h))
        return bbox[1]

    no_gap = compose(working, CompositionSettings(orientation="portrait", zoom=0.6, gap_cm=0.0))
    with_gap = compose(working, CompositionSettings(orientation="portrait", zoom=0.6, gap_cm=2.0))

    assert bottom_pane_y0(with_gap, 2.0) > bottom_pane_y0(no_gap, 0.0) + cm_to_pt(0.3)
    no_gap.close()
    with_gap.close()


def test_4up_packs_four_items_per_sheet(working4: WorkingDocument):
    out = compose(working4, CompositionSettings(mode="4up", zoom=0.4))
    assert out.page_count == 1  # 4 items, 4 panes/sheet -> exactly one sheet
    out.close()


def test_4up_fills_all_four_quadrants(working4: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4", "landscape")
    mid_x, mid_y = sheet_w / 2, sheet_h / 2
    quadrants = [
        (0, 0, mid_x, mid_y),
        (mid_x, 0, sheet_w, mid_y),
        (0, mid_y, mid_x, sheet_h),
        (mid_x, mid_y, sheet_w, sheet_h),
    ]

    out = compose(working4, CompositionSettings(mode="4up", zoom=0.4))
    for region in quadrants:
        assert content_bbox_pt(out[0], region) is not None
    out.close()


def test_4up_five_items_uses_two_sheets(working4: WorkingDocument):
    working4.insert_blank_after(3)  # 5 items now
    out = compose(working4, CompositionSettings(mode="4up", zoom=0.4))
    assert out.page_count == 2
    out.close()


def test_pane_size_shrinks_from_2up_to_4up():
    # Landscape 2up only splits the sheet's width (side-by-side panes);
    # 4up splits both dimensions (a 2x2 grid), so its panes are smaller in
    # area (and strictly shorter) even though the width happens to match.
    two_up_w, two_up_h = pane_size_pt(CompositionSettings(mode="2up"))
    four_up_w, four_up_h = pane_size_pt(CompositionSettings(mode="4up"))
    assert four_up_w * four_up_h < two_up_w * two_up_h
    assert four_up_h < two_up_h


def test_hidden_page_is_skipped_not_left_as_an_empty_pane(working: WorkingDocument):
    """Hiding one of a 2-page document's pages should collapse the output
    to a single-pane sheet (the remaining page moves into the first pane),
    not a sheet with one empty pane."""
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    working.items[0].hidden = True
    out = compose(working, CompositionSettings(zoom=0.6))
    assert out.page_count == 1

    left_bbox = content_bbox_pt(out[0], (0, 0, half_w, sheet_h))
    right_bbox = content_bbox_pt(out[0], (half_w, 0, sheet_w, sheet_h))
    assert left_bbox is not None  # the remaining (originally 2nd) page moved into pane 1
    assert right_bbox is None
    out.close()


def test_hiding_a_middle_page_re_pairs_the_others(working3: WorkingDocument):
    """3 pages, hide page 2 -> 2up output should pair page 1 with page 3 on
    a single sheet, not page 1 alone (with page 3 orphaned onto a 2nd sheet)."""
    assert working3.page_count == 3
    working3.items[1].hidden = True  # hide the middle page

    out = compose(working3, CompositionSettings(zoom=0.6))
    assert out.page_count == 1  # pages 1 and 3 paired onto one sheet, not two

    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2
    left_bbox = content_bbox_pt(out[0], (0, 0, half_w, sheet_h))
    right_bbox = content_bbox_pt(out[0], (half_w, 0, sheet_w, sheet_h))
    assert left_bbox is not None  # page 1
    assert right_bbox is not None  # page 3, re-paired into the 2nd pane
    out.close()


def test_max_page_size_pt_excludes_hidden_items(working: WorkingDocument):
    working.items[0].rotation = 90  # would otherwise change the max via this item
    working.items[0].hidden = True
    rotated_hidden_size = working.max_page_size_pt()

    working.items[0].hidden = False
    rotated_visible_size = working.max_page_size_pt()

    assert rotated_hidden_size != rotated_visible_size


def test_fit_zoom_keeps_content_within_its_pane(working: WorkingDocument):
    settings = CompositionSettings()  # default zoom=1.0 would overflow A4-in-half-A4-landscape
    zoom = fit_zoom(working, settings)
    pane_w, pane_h = pane_size_pt(settings)
    src_w, src_h = working.max_page_size_pt()
    assert zoom * src_w <= pane_w + 0.01
    assert zoom * src_h <= pane_h + 0.01

    out = compose(working, CompositionSettings(zoom=zoom))
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2
    left_bbox = content_bbox_pt(out[0], (0, 0, half_w, sheet_h))
    right_bbox = content_bbox_pt(out[0], (half_w, 0, sheet_w, sheet_h))
    # a fitting zoom should not let either pane's content cross the midline
    assert left_bbox[2] <= half_w + 1.0
    assert right_bbox[0] >= half_w - 1.0
    out.close()


def test_fit_zoom_falls_back_for_empty_document(working: WorkingDocument):
    working.items = []  # simulate a document with no (visible) pages
    zoom = fit_zoom(working, CompositionSettings())
    assert zoom > 0


def test_page_size_pt_swaps_dimensions_for_90_and_270(working: WorkingDocument):
    item = working.items[0]
    w0, h0 = working.page_size_pt(item)

    item.rotation = 90
    w90, h90 = working.page_size_pt(item)
    assert (w90, h90) == (h0, w0)

    item.rotation = 270
    w270, h270 = working.page_size_pt(item)
    assert (w270, h270) == (h0, w0)

    item.rotation = 180
    w180, h180 = working.page_size_pt(item)
    assert (w180, h180) == (w0, h0)


def test_rotate_at_accumulates_and_normalizes(working: WorkingDocument):
    working.rotate_at(0, 90)
    assert working.items[0].rotation == 90
    working.rotate_at(0, 90)
    assert working.items[0].rotation == 180
    working.rotate_at(0, -90)
    assert working.items[0].rotation == 90
    working.rotate_at(0, -180)
    assert working.items[0].rotation == 270  # (90 - 180) % 360


def test_rotated_page_composes_with_swapped_aspect_ratio(working: WorkingDocument):
    """A rotated page's placed content should have a swapped aspect ratio
    (within the same pane box), confirming _place_pane feeds show_pdf_page
    a rect sized for the *rotated* content, not the raw page."""
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2

    out_upright = compose(working, CompositionSettings(zoom=0.6))
    upright_bbox = content_bbox_pt(out_upright[0], (0, 0, half_w, sheet_h))
    out_upright.close()

    working.items[0].rotation = 90
    out_rotated = compose(working, CompositionSettings(zoom=0.6))
    rotated_bbox = content_bbox_pt(out_rotated[0], (0, 0, half_w, sheet_h))
    out_rotated.close()

    upright_w, upright_h = upright_bbox[2] - upright_bbox[0], upright_bbox[3] - upright_bbox[1]
    rotated_w, rotated_h = rotated_bbox[2] - rotated_bbox[0], rotated_bbox[3] - rotated_bbox[1]

    # rotated content should be noticeably wider (and shorter) than upright,
    # since the source page is portrait (taller than wide)
    assert rotated_w > upright_w
    assert rotated_h < upright_h


def test_insert_blank_matches_rotated_selected_page_dimensions(working: WorkingDocument):
    working.items[0].rotation = 90
    rotated_w, rotated_h = working.page_size_pt(working.items[0])

    working.insert_blank_before(0)
    blank = working.items[0]
    assert blank.kind == "blank"
    assert working.page_size_pt(blank) == (rotated_w, rotated_h)


def test_max_page_size_pt_reflects_rotation(working: WorkingDocument):
    unrotated_w, unrotated_h = working.max_page_size_pt()
    working.items[0].rotation = 90
    rotated_w, rotated_h = working.max_page_size_pt()
    # rotating the (portrait) first page swaps its contribution, so the
    # max height across items should now come from a wider/shorter page
    assert rotated_h != unrotated_h or rotated_w != unrotated_w


def test_margin_guide_box_is_inset_from_the_whole_sheet_not_per_pane():
    """The print-safe-margin guide is calculated on the output (composite)
    sheet as a whole -- one box, not one per pane."""
    settings = CompositionSettings()
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)
    margin_pt = 8.0 * (72.0 / 25.4)

    gx0, gy0, gx1, gy1 = margin_guide_box(settings, margin_mm=8.0)
    assert gx0 == pytest.approx(margin_pt)
    assert gy0 == pytest.approx(margin_pt)
    assert gx1 == pytest.approx(sheet_w - margin_pt)
    assert gy1 == pytest.approx(sheet_h - margin_pt)


def test_margin_guide_box_is_a_single_box_regardless_of_mode():
    # 4up has 4 panes, but still exactly one whole-sheet margin guide.
    box_2up = margin_guide_box(CompositionSettings(mode="2up"))
    box_4up = margin_guide_box(CompositionSettings(mode="4up"))
    assert isinstance(box_2up, tuple) and len(box_2up) == 4
    assert isinstance(box_4up, tuple) and len(box_4up) == 4
    assert box_2up == box_4up  # same sheet size/orientation -> same guide box


def _annotated_pdf(path: Path) -> None:
    """A page with a red rect, a sticky note, a no-Print rect and a form field."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    rect = page.add_rect_annot(pymupdf.Rect(100, 100, 200, 150))
    rect.set_colors(stroke=(1, 0, 0), fill=(1, 0, 0))
    rect.update()
    page.add_text_annot((300, 100), "note")
    hidden_print = page.add_rect_annot(pymupdf.Rect(100, 300, 200, 350))
    hidden_print.set_colors(stroke=(0, 0, 1), fill=(0, 0, 1))
    hidden_print.set_flags(0)
    hidden_print.update()
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "t"
    widget.field_value = "form"
    widget.rect = pymupdf.Rect(100, 500, 250, 530)
    page.add_widget(widget)
    doc.save(path)
    doc.close()


def test_annotations_flattened_into_composed_output(tmp_path):
    path = tmp_path / "annotated.pdf"
    _annotated_pdf(path)
    with WorkingDocument(path) as working:
        out = compose(working, CompositionSettings(zoom=1.0, gap_cm=0.0))
    page = out[0]
    assert not list(page.annots())  # flattened into content, not live annots

    pix = page.get_pixmap(dpi=72)
    box = pane_size_pt(CompositionSettings(zoom=1.0, gap_cm=0.0))
    sheet_w, sheet_h = sheet_size_pt("A4", "landscape")
    x0 = (box[0] - 612) / 2
    y0 = (sheet_h - 792) / 2

    def px(x, y):
        return pix.pixel(int(x0 + x), int(y0 + y))

    assert px(150, 125) == (255, 0, 0)  # red rect annotation baked in
    assert px(150, 325)[0] > 200 and px(150, 325)[2] > 200  # no-Print rect (blue) removed
    assert px(320, 110) == (255, 255, 255)  # sticky note icon removed
    assert min(px(x, 515)[0] for x in range(105, 245)) < 128  # form field text drawn


def test_source_file_not_modified_by_flattening(tmp_path):
    path = tmp_path / "annotated.pdf"
    _annotated_pdf(path)
    before = path.read_bytes()
    with WorkingDocument(path):
        pass
    assert path.read_bytes() == before
    with pymupdf.open(path) as doc:
        assert len(list(doc[0].annots())) == 3


def _content_width_pt(doc: pymupdf.Document, pane: tuple[float, float, float, float]) -> float:
    x0, _, x1, _ = content_bbox_pt(doc[0], pane)
    return x1 - x0


def test_unified_crop_trims_content_in_every_pane(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2
    left_pane, right_pane = (0, 0, half_w, sheet_h), (half_w, 0, sheet_w, sheet_h)

    baseline = compose(working, CompositionSettings(zoom=0.6))
    cropped = compose(
        working, CompositionSettings(zoom=0.6, unified_crop=CropMargins(left_cm=1.0, right_cm=1.0))
    )
    expected_loss = 2 * cm_to_pt(1.0) * 0.6  # both margins, scaled by zoom

    for pane in (left_pane, right_pane):
        assert _content_width_pt(cropped, pane) < _content_width_pt(baseline, pane) - expected_loss * 0.5
    baseline.close()
    cropped.close()


def test_odd_even_crop_applies_independently(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2
    left_pane, right_pane = (0, 0, half_w, sheet_h), (half_w, 0, sheet_w, sheet_h)

    baseline = compose(working, CompositionSettings(zoom=0.6))
    settings = CompositionSettings(
        zoom=0.6, crop_mode="odd_even", odd_crop=CropMargins(left_cm=2.0), even_crop=CropMargins()
    )
    cropped = compose(working, settings)

    assert _content_width_pt(cropped, left_pane) < _content_width_pt(baseline, left_pane) - 5
    assert _content_width_pt(cropped, right_pane) == pytest.approx(
        _content_width_pt(baseline, right_pane), abs=1.0
    )
    baseline.close()
    cropped.close()


def test_crop_follows_visible_position_when_page_is_hidden(working3: WorkingDocument):
    # Hiding page 2 re-pairs page 3 into the "even" slot, so it takes the even crop.
    working3.items[1].hidden = True
    sheet_w, sheet_h = sheet_size_pt("A4")
    half_w = sheet_w / 2
    right_pane = (half_w, 0, sheet_w, sheet_h)

    baseline = compose(working3, CompositionSettings(zoom=0.6))
    cropped = compose(
        working3, CompositionSettings(zoom=0.6, crop_mode="odd_even", even_crop=CropMargins(left_cm=2.0))
    )
    assert _content_width_pt(cropped, right_pane) < _content_width_pt(baseline, right_pane) - 5
    baseline.close()
    cropped.close()


def test_crop_is_clamped_so_a_page_never_vanishes(working: WorkingDocument):
    settings = CompositionSettings(
        zoom=0.6, unified_crop=CropMargins(left_cm=100.0, right_cm=100.0, top_cm=100.0, bottom_cm=100.0)
    )
    out = compose(working, settings)  # must not raise
    assert out.page_count == 1
    out.close()


def test_fit_zoom_grows_when_cropping_the_largest_page(working: WorkingDocument):
    plain = fit_zoom(working, CompositionSettings())
    cropped = fit_zoom(working, CompositionSettings(unified_crop=CropMargins(left_cm=2.0, right_cm=2.0)))
    assert cropped >= plain


def test_1up_puts_each_page_on_its_own_sheet_filling_the_pane(working: WorkingDocument):
    settings = CompositionSettings(mode="1up", orientation="portrait")
    assert pane_boxes(settings) == [(0.0, 0.0, *sheet_size_pt("A4", "portrait"))]
    out = compose(working, settings)
    assert out.page_count == working.page_count
    sheet_w, sheet_h = sheet_size_pt("A4", "portrait")
    assert out[0].rect.width == pytest.approx(sheet_w)
    assert out[0].rect.height == pytest.approx(sheet_h)
    out.close()


def test_1up_ignores_gap(working: WorkingDocument):
    assert pane_boxes(CompositionSettings(mode="1up", gap_cm=3.0)) == pane_boxes(CompositionSettings(mode="1up"))


def test_1up_skips_hidden_pages(working3: WorkingDocument):
    working3.items[1].hidden = True
    out = compose(working3, CompositionSettings(mode="1up"))
    assert out.page_count == 2
    out.close()


def test_1up_odd_even_offset_alternates_between_sheets(working: WorkingDocument):
    sheet_w, sheet_h = sheet_size_pt("A4")
    pane = (0, 0, sheet_w, sheet_h)
    base = compose(working, CompositionSettings(mode="1up", zoom=0.6))
    out = compose(
        working,
        CompositionSettings(mode="1up", zoom=0.6, offset_mode="odd_even", odd_offset=OffsetXY(x_cm=1.0)),
    )
    assert content_bbox_pt(out[0], pane)[0] == pytest.approx(content_bbox_pt(base[0], pane)[0] + cm_to_pt(1.0), abs=1.0)
    assert content_bbox_pt(out[1], pane)[0] == pytest.approx(content_bbox_pt(base[1], pane)[0], abs=1.0)
    base.close()
    out.close()


def test_default_output_orientation_keeps_input_for_1up():
    assert default_output_orientation("portrait", "1up") == "portrait"
    assert default_output_orientation("landscape", "1up") == "landscape"
    assert default_output_orientation("portrait", "4up") == "landscape"


def test_negative_gap_pulls_panes_toward_center():
    sheet_w, _ = sheet_size_pt("A4")
    (l0, _, l1, _), (r0, _, r1, _) = pane_boxes(CompositionSettings(gap_cm=-2.0))
    # The panes overlap by |gap| around the center line, so each one's center
    # sits |gap|/4 closer to the middle than with no gap.
    assert l1 - r0 == pytest.approx(cm_to_pt(2.0))
    assert (l0 + l1) / 2 == pytest.approx(sheet_w / 4 + cm_to_pt(0.5))
    assert (r0 + r1) / 2 == pytest.approx(3 * sheet_w / 4 - cm_to_pt(0.5))


def test_fit_zoom_ignores_negative_gap(working: WorkingDocument):
    assert fit_zoom(working, CompositionSettings(gap_cm=-3.0)) == pytest.approx(
        fit_zoom(working, CompositionSettings(gap_cm=0.0))
    )


@pytest.mark.parametrize(
    "order, expected_cells",
    [
        ("rows_ltr", ["TL", "TR", "BL", "BR"]),
        ("rows_rtl", ["TR", "TL", "BR", "BL"]),
        ("columns_ltr", ["TL", "BL", "TR", "BR"]),
        ("columns_rtl", ["TR", "BR", "TL", "BL"]),
    ],
)
def test_four_up_order_fills_grid_cells(order, expected_cells):
    settings = CompositionSettings(mode="4up", four_up_order=order, gap_cm=1.0)
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)

    def cell(box):
        x0, y0, _, _ = box
        return ("T" if y0 < sheet_h / 2 else "B") + ("L" if x0 < sheet_w / 2 else "R")

    assert [cell(b) for b in pane_boxes(settings)] == expected_cells


def test_four_up_order_ignored_outside_4up():
    for mode in ("1up", "2up"):
        assert pane_boxes(CompositionSettings(mode=mode, four_up_order="columns_rtl")) == pane_boxes(
            CompositionSettings(mode=mode)
        )
