"""Page numbers stamped onto the composed output (WP-L2, engine only)."""

from pathlib import Path

import pytest

import pymupdf

from pdf2up.engine import (
    PT_PER_MM,
    CompositionSettings,
    OffsetXY,
    PageItem,
    PageNumberPlacement,
    PageNumberSettings,
    WorkingDocument,
    cm_to_pt,
    compose,
    mirrored,
    page_number_labels,
    pane_boxes,
)

TEST_INPUT = Path(__file__).resolve().parent.parent / "test" / "test_input.pdf"
TOL = 1.0  # pt


@pytest.fixture()
def working() -> WorkingDocument:
    doc = WorkingDocument(TEST_INPUT)
    yield doc
    doc.close()


def _settings(**pn_kwargs) -> CompositionSettings:
    pn_kwargs.setdefault("enabled", True)
    pn_kwargs.setdefault("template", "Q{n}")  # "Q" keeps labels distinct from the source's own text
    # zoom 0.5 keeps A4 pages (and their numbers) fully on a 2-up A4 sheet.
    return CompositionSettings(zoom=0.5, page_numbers=PageNumberSettings(**pn_kwargs))


def _labels_in(doc: pymupdf.Document, prefix: str = "Q") -> list[list[str]]:
    return [[w[4] for w in page.get_text("words") if w[4].startswith(prefix)] for page in doc]


def _word_bbox(page: pymupdf.Page, text: str) -> pymupdf.Rect:
    matches = [pymupdf.Rect(w[:4]) for w in page.get_text("words") if w[4] == text]
    assert len(matches) == 1, f"expected exactly one {text!r}, got {matches}"
    return matches[0]


def _expected_page_rect(settings: CompositionSettings, size_pt, pane_index: int = 0) -> pymupdf.Rect:
    x0, y0, x1, y1 = pane_boxes(settings)[pane_index]
    w, h = size_pt[0] * settings.zoom, size_pt[1] * settings.zoom
    off = settings.offset_for_position(pane_index + 1)
    left = x0 + (x1 - x0 - w) / 2 + cm_to_pt(off.x_cm)
    top = y0 + (y1 - y0 - h) / 2 + cm_to_pt(off.y_cm)
    return pymupdf.Rect(left, top, left + w, top + h)


def _assert_close(a: float, b: float) -> None:
    assert abs(a - b) <= TOL, f"{a} != {b} (tol {TOL})"


# ---- numbering -----------------------------------------------------------


def test_disabled_by_default_stamps_nothing(working: WorkingDocument):
    assert CompositionSettings().page_numbers.enabled is False
    out = compose(working, CompositionSettings(mode="1up", zoom=0.5))
    assert all(f[4] != "pnumhelv" for page in out for f in page.get_fonts())


def test_labels_start_number_first_item_and_total():
    pn = PageNumberSettings(enabled=True, start_number=5, first_item=3, template="{n}/{total}")
    assert page_number_labels(pn, 6) == [None, None, "5/8", "6/8", "7/8", "8/8"]


def test_labels_disabled_are_all_none():
    assert page_number_labels(PageNumberSettings(), 3) == [None, None, None]


def test_bad_template_falls_back_to_plain_number():
    for bad in ("{n", "{x}", "{0}", "n}"):
        pn = PageNumberSettings(enabled=True, template=bad)
        assert page_number_labels(pn, 2) == ["1", "2"]


def test_compose_numbers_each_visible_item(working: WorkingDocument):
    out = compose(working, _settings(template="Q{n}of{total}"), )
    assert _labels_in(out) == [["Q1of2", "Q2of2"]]


def test_blank_items_are_numbered(working: WorkingDocument):
    working.insert_blank_after(0)
    out = compose(working, _settings(), )
    # 2up: [p1, blank], [p2]
    assert _labels_in(out) == [["Q1", "Q2"], ["Q3"]]


def test_hidden_items_skipped_and_renumbered(working: WorkingDocument):
    working.insert_blank_after(1)  # p1, p2, blank
    working.items[1].hidden = True
    out = compose(working, _settings(template="Q{n}/{total}"))
    assert _labels_in(out) == [["Q1/2", "Q2/2"]]


def test_page_limit_keeps_full_total(working: WorkingDocument):
    out = compose(working, _settings(template="Q{n}/{total}", ), page_limit=1)
    assert _labels_in(out) == [["Q1/2"]]


def test_first_item_beyond_count_numbers_nothing(working: WorkingDocument):
    out = compose(working, _settings(first_item=5))
    assert _labels_in(out) == [[]]


# ---- placement -----------------------------------------------------------


@pytest.mark.parametrize("corner", ["top_left", "top_right", "bottom_left", "bottom_right"])
def test_each_corner_position(working: WorkingDocument, corner):
    settings = _settings(unified=PageNumberPlacement(corner=corner, x_mm=12.0, y_mm=7.0), font_size_pt=14.0)
    settings.mode = "1up"
    settings.orientation = "portrait"
    settings.zoom = 0.5
    out = compose(working, settings)
    page_rect = _expected_page_rect(settings, working.page_size_pt(working.items[0]))
    bbox = _word_bbox(out[0], "Q1")
    dx, dy = 12.0 * PT_PER_MM, 7.0 * PT_PER_MM
    if corner.endswith("left"):
        _assert_close(bbox.x0, page_rect.x0 + dx)
    else:
        _assert_close(bbox.x1, page_rect.x1 - dx)
    if corner.startswith("top"):
        _assert_close(bbox.y0, page_rect.y0 + dy)
    else:
        _assert_close(bbox.y1, page_rect.y1 - dy)
    _assert_close(bbox.height, 14.0 * (1.075 + 0.299))


def test_negative_offset_lands_outside_the_page(working: WorkingDocument):
    settings = _settings(unified=PageNumberPlacement(corner="bottom_right", x_mm=-5.0, y_mm=-5.0))
    settings.mode = "1up"
    settings.orientation = "portrait"
    settings.zoom = 0.5
    out = compose(working, settings)
    page_rect = _expected_page_rect(settings, working.page_size_pt(working.items[0]))
    bbox = _word_bbox(out[0], "Q1")
    assert bbox.x0 > page_rect.x1 and bbox.y0 > page_rect.y1
    _assert_close(bbox.x1, page_rect.x1 + 5.0 * PT_PER_MM)
    _assert_close(bbox.y1, page_rect.y1 + 5.0 * PT_PER_MM)


def test_zoom_does_not_scale_distance_or_font(working: WorkingDocument):
    results = []
    for zoom in (0.3, 0.6):
        settings = _settings(unified=PageNumberPlacement(corner="top_left", x_mm=10.0, y_mm=10.0))
        settings.mode = "1up"
        settings.orientation = "portrait"
        settings.zoom = zoom
        out = compose(working, settings)
        page_rect = _expected_page_rect(settings, working.page_size_pt(working.items[0]))
        bbox = _word_bbox(out[0], "Q1")
        results.append((bbox.x0 - page_rect.x0, bbox.y0 - page_rect.y0, bbox.height))
    for a, b in zip(results[0], results[1]):
        _assert_close(a, b)
    _assert_close(results[0][0], 10.0 * PT_PER_MM)


def test_offset_moves_the_reference_rect(working: WorkingDocument):
    settings = _settings(unified=PageNumberPlacement(corner="top_left", x_mm=0.0, y_mm=0.0))
    settings.mode = "1up"
    settings.orientation = "portrait"
    settings.zoom = 0.5
    settings.unified_offset = OffsetXY(x_cm=2.0, y_cm=-1.0)
    out = compose(working, settings)
    page_rect = _expected_page_rect(settings, working.page_size_pt(working.items[0]))
    bbox = _word_bbox(out[0], "Q1")
    _assert_close(bbox.x0, page_rect.x0)
    _assert_close(bbox.y0, page_rect.y0)


def test_rotation_uses_rotated_bbox_and_text_stays_upright(working: WorkingDocument):
    working.rotate_at(0, 90)
    settings = _settings(unified=PageNumberPlacement(corner="bottom_right", x_mm=5.0, y_mm=5.0))
    settings.mode = "1up"
    settings.orientation = "landscape"
    settings.zoom = 0.5
    out = compose(working, settings)
    size = working.page_size_pt(working.items[0])
    assert size[0] > size[1]  # rotated portrait page is landscape-shaped
    page_rect = _expected_page_rect(settings, size)
    bbox = _word_bbox(out[0], "Q1")
    _assert_close(bbox.x1, page_rect.x1 - 5.0 * PT_PER_MM)
    _assert_close(bbox.y1, page_rect.y1 - 5.0 * PT_PER_MM)
    line = out[0].get_text("dict")["blocks"]
    dirs = [l["dir"] for b in line if b["type"] == 0 for l in b["lines"] if any(s["text"] == "Q1" for s in l["spans"])]
    assert dirs and all(d == (1.0, 0.0) for d in dirs)


def test_blank_item_reference_rect_matches_a_source_page_rect(working: WorkingDocument):
    working.insert_blank_after(0)  # same size as page 1
    settings = _settings(unified=PageNumberPlacement(corner="top_left", x_mm=3.0, y_mm=3.0))
    settings.mode = "1up"
    settings.orientation = "portrait"
    settings.zoom = 0.5
    out = compose(working, settings)
    a = _word_bbox(out[0], "Q1")
    b = _word_bbox(out[1], "Q2")
    _assert_close(a.x0, b.x0)
    _assert_close(a.y0, b.y0)


def test_odd_even_placement_follows_visible_parity(working: WorkingDocument):
    working.insert_blank_before(0)  # blank, p1, p2
    working.items[1].hidden = True  # visible: blank (odd), p2 (even)
    settings = _settings(
        placement_mode="odd_even",
        odd=PageNumberPlacement(corner="top_left", x_mm=0.0, y_mm=0.0),
        even=PageNumberPlacement(corner="bottom_right", x_mm=0.0, y_mm=0.0),
    )
    out = compose(working, settings)
    r1 = _expected_page_rect(settings, working.page_size_pt(working.items[0]), 0)
    r2 = _expected_page_rect(settings, working.page_size_pt(working.items[2]), 1)
    q1, q2 = _word_bbox(out[0], "Q1"), _word_bbox(out[0], "Q2")
    _assert_close(q1.x0, r1.x0)
    _assert_close(q1.y0, r1.y0)
    _assert_close(q2.x1, r2.x1)
    _assert_close(q2.y1, r2.y1)


def test_placement_for_position():
    pn = PageNumberSettings()
    assert pn.placement_for_position(1) is pn.unified
    assert pn.placement_for_position(2) is pn.unified
    pn.placement_mode = "odd_even"
    assert pn.placement_for_position(1) is pn.odd
    assert pn.placement_for_position(2) is pn.even
    assert pn.odd.corner == "bottom_left" and pn.even.corner == "bottom_right"


def test_mirrored_flips_left_right_only():
    assert mirrored(PageNumberPlacement("top_left", 3.0, 4.0)) == PageNumberPlacement("top_right", 3.0, 4.0)
    assert mirrored(PageNumberPlacement("bottom_right", -1.0, 2.0)) == PageNumberPlacement("bottom_left", -1.0, 2.0)
    original = PageNumberPlacement("bottom_left")
    mirrored(original)
    assert original.corner == "bottom_left"


# ---- white box & font ----------------------------------------------------


def _white_fills(page: pymupdf.Page) -> list[pymupdf.Rect]:
    # Drawings directly on the sheet (not inside the embedded source XObject)
    # are in sheet coordinates.
    return [d["rect"] for d in page.get_drawings() if d.get("fill") == (1.0, 1.0, 1.0)]


def _box_fills_around(page: pymupdf.Page, bbox: pymupdf.Rect) -> list[pymupdf.Rect]:
    # Excludes the source page's own full-page white background.
    return [r for r in _white_fills(page) if r.contains(bbox) and r.width < bbox.width + 10 * PT_PER_MM]


def test_white_box_drawn_behind_text(working: WorkingDocument):
    out_plain = compose(working, _settings())
    assert not _box_fills_around(out_plain[0], _word_bbox(out_plain[0], "Q1"))

    out_box = compose(working, _settings(white_box=True))
    bbox = _word_bbox(out_box[0], "Q1")
    fills = _box_fills_around(out_box[0], bbox)
    assert len(fills) == 1
    _assert_close(fills[0].x1 - bbox.x1, 1.0 * PT_PER_MM)
    _assert_close(bbox.y0 - fills[0].y0, 1.0 * PT_PER_MM)
    # The text is drawn on top of the box: its glyphs still show up dark.
    pix = out_box[0].get_pixmap(dpi=150, colorspace="gray", clip=bbox)
    assert min(pix.samples) < 100


def test_number_font_does_not_clash_with_embedded_helvetica(tmp_path):
    src = pymupdf.open()
    page = src.new_page()
    page.insert_text((72, 100), "SOURCETEXT", fontname="helv", fontsize=20)
    path = tmp_path / "helv_source.pdf"
    src.save(path)
    src.close()

    with WorkingDocument(path) as working:
        out = compose(working, _settings(template="Q{n}"))
        reopened = pymupdf.open("pdf", out.tobytes())
    sheet = reopened[0]
    spans = [s for b in sheet.get_text("dict")["blocks"] if b["type"] == 0 for l in b["lines"] for s in l["spans"]]
    by_text = {s["text"]: s["font"] for s in spans}
    assert by_text["SOURCETEXT"] == "Helvetica"
    assert by_text["Q1"] in ("NimbusSans-Regular", "Nimbus Sans Regular", "Helvetica")
    fonts = sheet.get_fonts(full=True)
    pn_fonts = [f for f in fonts if f[4] == "pnumhelv"]
    assert len(pn_fonts) == 1
    assert pn_fonts[0][1] != "n/a"  # embedded, not a base-14 reference a reader must substitute
