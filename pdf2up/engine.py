"""Pure PDF composition logic: no GUI dependencies.

Terminology
-----------
A `WorkingDocument` holds an ordered list of `PageItem`s derived from a source
PDF. Items can be real source pages or user-inserted blank pages; deleting a
page just removes its item from the list (the source file is never modified).

Composing groups consecutive items onto sheets: 1 per sheet in "1up" mode
(the page is just scaled/cropped/offset on its own sheet — useful for
editing the page list without combining pages), 2 per sheet side by side
(landscape) or stacked top/bottom (portrait) in "2up" mode, or 4 per sheet
in a 2x2 grid in "4up" mode (sheet orientation only changes the physical
paper there, not the grid shape). "2up" panes are filled left-to-right (or
top-to-bottom), so odd 1-indexed working positions land in the first pane
and even positions in the second. "4up" panes are filled in
`CompositionSettings.four_up_order` (row by row or column by column,
starting at the left or the right), so odd/even means left/right column
for row orders and top/bottom row for column orders.
In "1up" odd/even simply alternates between consecutive sheets.

A `PageItem.hidden` source page is skipped entirely during composition —
not rendered as an empty pane, but excluded from the sequence before
pairing, so the remaining (visible) pages close up and re-pair around the
gap (hiding page 2 of a 3-page document in 2up mode pairs page 1 with page
3 on one sheet, rather than leaving page 1 alone with an empty second
pane). It stays in the working list (visible, greyed out, in the page
strip) and is reversible; deleting a page (only ever done to blanks —
hiding is used for source pages instead) removes its slot outright.

`PageItem.rotation` (0/90/180/270, clockwise) rotates that item's content
independent of the source page's own orientation; `page_size_pt()` and
`max_page_size_pt()` return the post-rotation (possibly width/height
swapped) bounding box, since that's what fitting/centering/blank-sizing
need to reason about.

`CompositionSettings.page_numbers` optionally stamps a number onto each
visible item (blanks included), positioned relative to that item's rect as
drawn on the sheet, in physical mm/pt that don't scale with zoom.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

import pymupdf

PT_PER_MM = 72.0 / 25.4
PT_PER_CM = PT_PER_MM * 10.0

SheetSizeName = Literal["A4", "A3"]
Orientation = Literal["landscape", "portrait"]
Mode = Literal["1up", "2up", "4up"]
# Fill order of the 2x2 grid in "4up": rows (Z-shaped) or columns
# (N-shaped), starting at the left (ltr) or right (rtl) column.
FourUpOrder = Literal["rows_ltr", "rows_rtl", "columns_ltr", "columns_rtl"]
FOUR_UP_ORDERS: tuple[FourUpOrder, ...] = ("rows_ltr", "rows_rtl", "columns_ltr", "columns_rtl")
# Grid cell (0=top-left, 1=top-right, 2=bottom-left, 3=bottom-right) for
# positions 1..4 on a sheet.
_FOUR_UP_CELLS: dict[str, tuple[int, int, int, int]] = {
    "rows_ltr": (0, 1, 2, 3),
    "rows_rtl": (1, 0, 3, 2),
    "columns_ltr": (0, 2, 1, 3),
    "columns_rtl": (1, 3, 0, 2),
}

# ISO 216 sizes in mm, portrait (width, height).
PAPER_SIZES_MM: dict[SheetSizeName, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
}


def cm_to_pt(value_cm: float) -> float:
    return value_cm * PT_PER_CM


def sheet_size_pt(sheet_size: SheetSizeName, orientation: Orientation = "landscape") -> tuple[float, float]:
    """(width, height) in points for the given sheet size/orientation.

    "landscape" (two panes side by side) is the long side horizontal;
    "portrait" (two panes stacked top/bottom) is the plain portrait sheet.
    """
    w_mm, h_mm = PAPER_SIZES_MM[sheet_size]
    if orientation == "landscape":
        return h_mm * PT_PER_MM, w_mm * PT_PER_MM
    return w_mm * PT_PER_MM, h_mm * PT_PER_MM


def detect_source_orientation(doc: pymupdf.Document) -> Orientation:
    """Majority vote across `doc`'s pages: portrait (height >= width) or
    landscape. Ties favor portrait."""
    portrait_count = 0
    landscape_count = 0
    for page in doc:
        if page.rect.height >= page.rect.width:
            portrait_count += 1
        else:
            landscape_count += 1
    return "portrait" if portrait_count >= landscape_count else "landscape"


def default_output_orientation(source_orientation: Orientation, mode: Mode = "2up") -> Orientation:
    """The initial output-orientation toggle state for a given input
    orientation: mirror it for 2-up/4-up, since a same-orientation sheet
    would just be a smaller copy of the input rather than a useful print
    layout. 1-up has no such layout, so it keeps the input's orientation."""
    if mode == "1up":
        return source_orientation
    return "landscape" if source_orientation == "portrait" else "portrait"


@dataclass
class OffsetXY:
    x_cm: float = 0.0
    y_cm: float = 0.0


@dataclass
class CropMargins:
    """How much to trim off each edge of a source page (in cm), measured in
    the source page's own frame, i.e. before any per-item rotation."""

    left_cm: float = 0.0
    top_cm: float = 0.0
    right_cm: float = 0.0
    bottom_cm: float = 0.0

    def is_zero(self) -> bool:
        return not (self.left_cm or self.top_cm or self.right_cm or self.bottom_cm)


OffsetMode = Literal["unified", "odd_even"]
CropMode = Literal["unified", "odd_even"]
Corner = Literal["top_left", "top_right", "bottom_left", "bottom_right"]
PlacementMode = Literal["unified", "odd_even"]


@dataclass
class PageNumberPlacement:
    """Where a page number sits relative to its page's rect *as drawn on the
    sheet* (post-crop/rotation/zoom/offset). `x_mm`/`y_mm` are physical
    distances on the paper (not scaled by zoom): positive moves inward from
    `corner`, negative moves outward (outside the page)."""

    corner: Corner = "bottom_right"
    x_mm: float = 10.0
    y_mm: float = 10.0


_MIRRORED_CORNER: dict[str, Corner] = {
    "top_left": "top_right",
    "top_right": "top_left",
    "bottom_left": "bottom_right",
    "bottom_right": "bottom_left",
}


def mirrored(p: PageNumberPlacement) -> PageNumberPlacement:
    """`p` with its corner flipped left<->right, same distances (for the
    UI's "Mirror from odd" action)."""
    return PageNumberPlacement(corner=_MIRRORED_CORNER[p.corner], x_mm=p.x_mm, y_mm=p.y_mm)


@dataclass
class PageNumberSettings:
    """Page numbers stamped onto the composed output. `first_item` is the
    1-indexed position among *visible* items (blanks included) where
    numbering begins -- earlier items get no number; that item gets
    `start_number`. `template` is formatted with `n` and `total` (the last
    printed number); a malformed template falls back to plain `n`."""

    enabled: bool = False
    start_number: int = 1
    first_item: int = 1
    template: str = "{n}"
    font_size_pt: float = 10.0
    white_box: bool = False
    placement_mode: PlacementMode = "unified"
    unified: PageNumberPlacement = field(default_factory=PageNumberPlacement)
    odd: PageNumberPlacement = field(default_factory=lambda: PageNumberPlacement(corner="bottom_left"))
    even: PageNumberPlacement = field(default_factory=lambda: PageNumberPlacement(corner="bottom_right"))

    def placement_for_position(self, position_1_indexed: int) -> PageNumberPlacement:
        if self.placement_mode == "unified":
            return self.unified
        return self.odd if position_1_indexed % 2 == 1 else self.even

MIN_CROPPED_SIZE_PT = 1.0  # a crop can never shrink a page below this (per axis)


@dataclass
class CompositionSettings:
    sheet_size: SheetSizeName = "A4"
    orientation: Orientation = "landscape"
    mode: Mode = "2up"
    four_up_order: FourUpOrder = "rows_ltr"  # only used in "4up"
    zoom: float = 1.0
    gap_cm: float = 0.0
    offset_mode: OffsetMode = "unified"
    unified_offset: OffsetXY = field(default_factory=OffsetXY)
    odd_offset: OffsetXY = field(default_factory=OffsetXY)  # first pane (left, or top if portrait)
    even_offset: OffsetXY = field(default_factory=OffsetXY)  # second pane (right, or bottom if portrait)
    crop_mode: CropMode = "unified"
    unified_crop: CropMargins = field(default_factory=CropMargins)
    odd_crop: CropMargins = field(default_factory=CropMargins)  # odd working positions
    even_crop: CropMargins = field(default_factory=CropMargins)  # even working positions
    page_numbers: PageNumberSettings = field(default_factory=PageNumberSettings)
    # Blend each page onto the sheet with "Multiply", so a white page
    # background no longer hides the neighboring page it overlaps.
    remove_background: bool = False

    def offset_for_position(self, position_1_indexed: int) -> OffsetXY:
        if self.offset_mode == "unified":
            return self.unified_offset
        return self.odd_offset if position_1_indexed % 2 == 1 else self.even_offset

    def crop_for_position(self, position_1_indexed: int) -> CropMargins:
        if self.crop_mode == "unified":
            return self.unified_crop
        return self.odd_crop if position_1_indexed % 2 == 1 else self.even_crop


@dataclass
class PageItem:
    kind: Literal["source", "blank"]
    source_index: int | None = None
    blank_size_pt: tuple[float, float] | None = None
    hidden: bool = False  # only meaningful for kind="source"; skipped entirely during composition
    rotation: int = 0  # degrees, one of 0/90/180/270 (clockwise), applied on top of the source page


# Annotation types dropped instead of flattened: icon-only notes that aren't
# meaningful once printed. Popups belong to them (or are pure UI chrome).
_SKIPPED_ANNOT_TYPES = frozenset(
    {pymupdf.PDF_ANNOT_TEXT, pymupdf.PDF_ANNOT_FILE_ATTACHMENT, pymupdf.PDF_ANNOT_POPUP}
)


def flatten_annotations(doc: pymupdf.Document) -> None:
    """Bake annotations and form-field values into `doc`'s page content, in
    place, so `show_pdf_page()` (which copies content only, not annotations)
    carries them into the composed sheets and they follow zoom/offset/
    rotation like any other content. Sticky notes, file attachments and
    annotations without the Print flag are removed first; Hidden ones are
    already skipped by `bake()`."""
    for page in doc:
        for annot in list(page.annots()):
            if annot.type[0] in _SKIPPED_ANNOT_TYPES or not annot.flags & pymupdf.PDF_ANNOT_IS_PRINT:
                page.delete_annot(annot)
    doc.bake(annots=True, widgets=True)


def _rotated_size(width: float, height: float, rotation: int) -> tuple[float, float]:
    return (height, width) if rotation % 180 == 90 else (width, height)


def crop_rect(page_rect: pymupdf.Rect, crop: CropMargins) -> pymupdf.Rect:
    """`page_rect` with `crop`'s margins trimmed off each edge. Margins are
    clamped so that at least MIN_CROPPED_SIZE_PT remains on each axis."""
    max_x = max(0.0, page_rect.width - MIN_CROPPED_SIZE_PT)
    max_y = max(0.0, page_rect.height - MIN_CROPPED_SIZE_PT)
    left = min(max(cm_to_pt(crop.left_cm), 0.0), max_x)
    right = min(max(cm_to_pt(crop.right_cm), 0.0), max_x - left)
    top = min(max(cm_to_pt(crop.top_cm), 0.0), max_y)
    bottom = min(max(cm_to_pt(crop.bottom_cm), 0.0), max_y - top)
    return pymupdf.Rect(page_rect.x0 + left, page_rect.y0 + top, page_rect.x1 - right, page_rect.y1 - bottom)


class WorkingDocument:
    """The editable page sequence built from one source PDF."""

    def __init__(self, source_path: str | Path) -> None:
        self.source_path = str(source_path)
        self._doc = pymupdf.open(self.source_path)  # in-memory only; the file is never written
        flatten_annotations(self._doc)
        self.items: list[PageItem] = self._original_items()

    def _original_items(self) -> list[PageItem]:
        return [PageItem(kind="source", source_index=i) for i in range(self._doc.page_count)]

    @property
    def source_page_count(self) -> int:
        return self._doc.page_count

    @property
    def page_count(self) -> int:
        return len(self.items)

    def source_page(self, item: PageItem) -> pymupdf.Page:
        assert item.kind == "source" and item.source_index is not None
        return self._doc[item.source_index]

    def source_page_by_index(self, source_index: int) -> pymupdf.Page:
        return self._doc[source_index]

    def detect_source_orientation(self) -> Orientation:
        return detect_source_orientation(self._doc)

    def max_page_size_pt(self, settings: CompositionSettings | None = None) -> tuple[float, float]:
        """The largest width and largest height across all currently
        *visible* items (not necessarily from the same page) — used to pick
        a default zoom that can't overlap even the biggest page. Hidden
        items are excluded since they're skipped during composition. With
        `settings`, sizes are post-crop (each item cropped by the margins
        for its position among the visible items)."""
        visible = [item for item in self.items if not item.hidden]
        if not visible:
            w_mm, h_mm = PAPER_SIZES_MM["A4"]
            return w_mm * PT_PER_MM, h_mm * PT_PER_MM
        sizes = [
            self.page_size_pt(item, settings.crop_for_position(i + 1) if settings else None)
            for i, item in enumerate(visible)
        ]
        return max(w for w, _ in sizes), max(h for _, h in sizes)

    def page_size_pt(self, item: PageItem, crop: CropMargins | None = None) -> tuple[float, float]:
        """Effective (post-crop, post-rotation) size — swapped for a 90/270
        rotation. `crop` only affects source pages (blanks have no content
        to trim)."""
        if item.kind == "source":
            assert item.source_index is not None
            rect = self._doc[item.source_index].rect
            if crop is not None:
                rect = crop_rect(rect, crop)
            w, h = rect.width, rect.height
        else:
            assert item.blank_size_pt is not None
            w, h = item.blank_size_pt
        return _rotated_size(w, h, item.rotation)

    def delete_at(self, position: int) -> None:
        del self.items[position]

    def insert_blank_before(self, position: int) -> None:
        size = self.page_size_pt(self.items[position])
        self.items.insert(position, PageItem(kind="blank", blank_size_pt=size))

    def insert_blank_after(self, position: int) -> None:
        size = self.page_size_pt(self.items[position])
        self.items.insert(position + 1, PageItem(kind="blank", blank_size_pt=size))

    def rotate_at(self, position: int, delta_degrees: int) -> None:
        """Rotate the item at `position` by `delta_degrees` (+90 = right/
        clockwise, -90 = left/counter-clockwise), normalized to [0, 360)."""
        item = self.items[position]
        item.rotation = (item.rotation + delta_degrees) % 360

    def reset(self) -> None:
        self.items = self._original_items()

    def close(self) -> None:
        self._doc.close()

    def __enter__(self) -> "WorkingDocument":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _source_doc(self) -> pymupdf.Document:
        return self._doc


def _pane_rect(
    size_pt: tuple[float, float],
    box: tuple[float, float, float, float],
    zoom: float,
    offset: OffsetXY,
) -> pymupdf.Rect:
    """The rect an item occupies on the sheet: its effective (post-crop,
    post-rotation) `size_pt` scaled by `zoom`, centered in `box`, then
    shifted by `offset`. Computed identically for source and blank items."""
    box_x0, box_y0, box_x1, box_y1 = box
    w = size_pt[0] * zoom
    h = size_pt[1] * zoom
    x0 = box_x0 + (box_x1 - box_x0 - w) / 2 + cm_to_pt(offset.x_cm)
    y0 = box_y0 + (box_y1 - box_y0 - h) / 2 + cm_to_pt(offset.y_cm)
    return pymupdf.Rect(x0, y0, x0 + w, y0 + h)


def _place_pane(
    sheet: pymupdf.Page,
    working: WorkingDocument,
    item: PageItem,
    box: tuple[float, float, float, float],
    zoom: float,
    offset: OffsetXY,
    crop: CropMargins,
    remove_background: bool = False,
) -> pymupdf.Rect:
    """Draw `item` into `box` (blank items draw nothing) and return the rect
    it occupies on the sheet -- the reference frame for its page number."""
    # `page_size_pt` is the post-crop, post-rotation size; for a source page
    # this is exactly the size of the `clip` region drawn below.
    rect = _pane_rect(working.page_size_pt(item, crop), box, zoom, offset)
    if item.kind != "source":
        return rect  # blank pane: leave the sheet empty there (hidden items never reach here -- compose() filters them out)

    src_doc = working._source_doc()
    src_page = src_doc[item.source_index]
    clip = None if crop.is_zero() else crop_rect(src_page.rect, crop)

    # `rect` must already use the *rotated* (post-rotation) dimensions —
    # show_pdf_page fits the already-rotated content into it, not the raw
    # page. PageItem.rotation is degrees *clockwise* (the intuitive/UI
    # convention); show_pdf_page's own `rotate` is counter-clockwise for
    # positive values (verified empirically), hence the negation here.
    contents_before = set(sheet.get_contents())
    form_xref = sheet.show_pdf_page(
        rect, src_doc, item.source_index, keep_proportion=True, rotate=(-item.rotation) % 360, clip=clip
    )
    if remove_background:
        _multiply_blend(sheet, form_xref, contents_before)
    return rect


MULTIPLY_GS_NAME = "pdf2upMul"


def _multiply_blend(sheet: pymupdf.Page, form_xref: int, contents_before: set[int]) -> None:
    """Make the page just drawn by `show_pdf_page` blend with "Multiply":
    white (the usual page background, whether a painted rectangle or a
    scanned image) leaves what is underneath unchanged, everything else
    darkens it like ink on transparent film. The form XObject has to be a
    transparency *group* for this: otherwise the blend mode is applied to
    each of its operators separately, and the page's own white rectangle
    (usually drawn with its own graphics state) would still paint Normal."""
    doc = sheet.parent
    doc.xref_set_key(form_xref, "Group", "<</S/Transparency/CS/DeviceRGB/I true>>")
    for xref in sheet.get_contents():
        if xref not in contents_before:  # the stream that invokes the form
            doc.update_stream(xref, b"q /" + MULTIPLY_GS_NAME.encode() + b" gs\n" + doc.xref_stream(xref) + b"\nQ\n")
    # new_page() gives each sheet an indirect /Resources dict of its own.
    kind, value = doc.xref_get_key(sheet.xref, "Resources")
    assert kind == "xref"
    doc.xref_set_key(int(value.split()[0]), "ExtGState/" + MULTIPLY_GS_NAME, "<</Type/ExtGState/BM/Multiply>>")


# ---- page numbers -------------------------------------------------------

# Registered under a unique resource name: inserting text with the base-14
# name "helv" on a sheet that already embeds a source page (show_pdf_page)
# can resolve to a "helv" font resource found inside that page's XObject,
# making readers substitute a font. A uniquely named, embedded copy of
# MuPDF's Helvetica (Nimbus Sans) avoids that clash.
PAGE_NUMBER_FONT_NAME = "pnumhelv"
PAGE_NUMBER_BOX_PADDING_MM = 1.0

_page_number_font: pymupdf.Font | None = None


def _pn_font() -> pymupdf.Font:
    global _page_number_font
    if _page_number_font is None:
        _page_number_font = pymupdf.Font("helv")
    return _page_number_font


def format_page_number(template: str, n: int, total: int) -> str:
    """`template.format(n=..., total=...)`, or `str(n)` if the template is
    malformed (bad braces, unknown field, ...)."""
    try:
        return template.format(n=n, total=total)
    except (ValueError, KeyError, IndexError, AttributeError, TypeError):
        return str(n)


def page_number_labels(pn: PageNumberSettings, visible_count: int) -> list[str | None]:
    """The label for each visible position (index 0 = position 1), or None
    for positions before `pn.first_item` (and for all when disabled)."""
    if not pn.enabled:
        return [None] * visible_count
    first = max(1, pn.first_item)
    numbered = max(0, visible_count - first + 1)
    total = pn.start_number + numbered - 1
    labels: list[str | None] = []
    for pos in range(1, visible_count + 1):
        if pos < first:
            labels.append(None)
        else:
            labels.append(format_page_number(pn.template, pn.start_number + (pos - first), total))
    return labels


def page_number_text_rect(
    page_rect: pymupdf.Rect, placement: PageNumberPlacement, text: str, font_size_pt: float
) -> pymupdf.Rect:
    """The tight (ascender-to-descender) bounding box of `text` placed per
    `placement` relative to `page_rect`: the box's corner matching
    `placement.corner` sits `x_mm`/`y_mm` inward from that page corner."""
    font = _pn_font()
    width = font.text_length(text, fontsize=font_size_pt)
    height = (font.ascender - font.descender) * font_size_pt
    dx = placement.x_mm * PT_PER_MM
    dy = placement.y_mm * PT_PER_MM
    if placement.corner.endswith("left"):
        x0 = page_rect.x0 + dx
    else:
        x0 = page_rect.x1 - dx - width
    if placement.corner.startswith("top"):
        y0 = page_rect.y0 + dy
    else:
        y0 = page_rect.y1 - dy - height
    return pymupdf.Rect(x0, y0, x0 + width, y0 + height)


def _stamp_page_number(
    sheet: pymupdf.Page, page_rect: pymupdf.Rect, placement: PageNumberPlacement, text: str, pn: PageNumberSettings
) -> None:
    if not text:
        return
    box = page_number_text_rect(page_rect, placement, text, pn.font_size_pt)
    if pn.white_box:
        pad = PAGE_NUMBER_BOX_PADDING_MM * PT_PER_MM
        bg = pymupdf.Rect(box.x0 - pad, box.y0 - pad, box.x1 + pad, box.y1 + pad)
        sheet.draw_rect(bg, color=None, fill=(1, 1, 1), width=0, overlay=True)
    font = _pn_font()
    sheet.insert_font(fontname=PAGE_NUMBER_FONT_NAME, fontbuffer=font.buffer)
    baseline = box.y0 + font.ascender * pn.font_size_pt
    sheet.insert_text(
        (box.x0, baseline), text, fontname=PAGE_NUMBER_FONT_NAME, fontsize=pn.font_size_pt, color=(0, 0, 0)
    )


def pane_boxes(settings: CompositionSettings) -> list[tuple[float, float, float, float]]:
    """The pane rects for one sheet, in the fill order panes are assigned
    to (position 1, 2, 3, ...): 1 pane (the whole sheet) for "1up",
    2 panes for "2up" (side by side for
    landscape, stacked for portrait), or a 2x2 grid of 4 for "4up" in
    `settings.four_up_order` (orientation only changes the sheet's own
    physical dimensions there)."""
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)

    if settings.mode == "1up":
        return [(0.0, 0.0, sheet_w, sheet_h)]  # no gap: nothing to separate

    gap_pt = cm_to_pt(settings.gap_cm)

    if settings.mode == "4up":
        col_w = (sheet_w - gap_pt) / 2
        row_h = (sheet_h - gap_pt) / 2
        cells = [
            (0.0, 0.0, col_w, row_h),
            (col_w + gap_pt, 0.0, sheet_w, row_h),
            (0.0, row_h + gap_pt, col_w, sheet_h),
            (col_w + gap_pt, row_h + gap_pt, sheet_w, sheet_h),
        ]
        order = _FOUR_UP_CELLS.get(settings.four_up_order, _FOUR_UP_CELLS["rows_ltr"])
        return [cells[i] for i in order]

    if settings.orientation == "landscape":
        half_w = (sheet_w - gap_pt) / 2
        return [(0.0, 0.0, half_w, sheet_h), (half_w + gap_pt, 0.0, sheet_w, sheet_h)]

    half_h = (sheet_h - gap_pt) / 2
    return [(0.0, 0.0, sheet_w, half_h), (0.0, half_h + gap_pt, sheet_w, sheet_h)]


def pane_size_pt(settings: CompositionSettings) -> tuple[float, float]:
    """(width, height) of a single pane box — all panes in a sheet are the
    same size, so the first is representative."""
    x0, y0, x1, y1 = pane_boxes(settings)[0]
    return x1 - x0, y1 - y0


def sheet_outline_box(settings: CompositionSettings) -> tuple[float, float, float, float]:
    """The full extent of the composed output sheet -- an always-on preview
    aid (distinct from the opt-in print-safe margin guide) so that zooming
    or panning the *preview* is never mistaken for the *content* zoom
    slider changing what actually ends up on the printed page. Preview-only;
    never drawn into the composed PDF itself."""
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)
    return (0.0, 0.0, sheet_w, sheet_h)


def margin_guide_box(settings: CompositionSettings, margin_mm: float = 8.0) -> tuple[float, float, float, float]:
    """The single print-safe-margin guide: the whole *output* (composite)
    sheet inset by `margin_mm` on every side — not per-pane. Preview-only;
    never drawn into the composed PDF itself."""
    margin_pt = margin_mm * PT_PER_MM
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)
    return (margin_pt, margin_pt, sheet_w - margin_pt, sheet_h - margin_pt)


def fit_zoom(working: WorkingDocument, settings: CompositionSettings) -> float:
    """The largest zoom factor that keeps every current page within its
    pane box (no overlap into neighboring panes), for use as a sane default
    instead of a literal 100%. A negative gap is ignored here: it widens the
    panes so the pages can overlap toward the center, which is a deliberate
    choice the fitted zoom shouldn't grow to fill."""
    pane_w, pane_h = pane_size_pt(replace(settings, gap_cm=max(settings.gap_cm, 0.0)))
    src_w, src_h = working.max_page_size_pt(settings)
    if src_w <= 0 or src_h <= 0:
        return 1.0
    return min(pane_w / src_w, pane_h / src_h)


# ---- direct manipulation (preview boxes) ----------------------------------

BoxHandle = Literal["move", "n", "s", "e", "w", "ne", "nw", "se", "sw"]
OFFSET_LIMIT_CM = 10.0  # matches the Offset tab's range
CROP_LIMIT_CM = 15.0  # matches the Crop tab's range


@dataclass
class PageBox:
    """One page as drawn on a sheet, for the preview's draggable boxes.
    `position` is the 1-indexed position among the visible items (what
    odd/even and the per-position offset/crop are keyed on); `rect` is in
    sheet points."""

    position: int
    item: PageItem
    rect: pymupdf.Rect

    @property
    def can_crop(self) -> bool:
        return self.item.kind == "source"


def sheet_page_boxes(working: WorkingDocument, settings: CompositionSettings, sheet_index: int) -> list[PageBox]:
    """Where each page of sheet `sheet_index` lands -- the same rects
    `compose` draws into."""
    items = [item for item in working.items if not item.hidden]
    boxes = pane_boxes(settings)
    first = sheet_index * len(boxes)
    result: list[PageBox] = []
    for i, item in enumerate(items[first : first + len(boxes)]):
        position = first + i + 1
        crop = settings.crop_for_position(position)
        offset = settings.offset_for_position(position)
        rect = _pane_rect(working.page_size_pt(item, crop), boxes[i], settings.zoom, offset)
        result.append(PageBox(position=position, item=item, rect=rect))
    return result


# Which source-page margin a sheet edge trims, per clockwise item rotation
# (a page rotated 90 degrees clockwise has its source bottom on the left).
_SHEET_EDGE_TO_SOURCE_SIDE: dict[int, dict[str, str]] = {
    0: {"left": "left", "right": "right", "top": "top", "bottom": "bottom"},
    90: {"left": "bottom", "right": "top", "top": "left", "bottom": "right"},
    180: {"left": "right", "right": "left", "top": "bottom", "bottom": "top"},
    270: {"left": "top", "right": "bottom", "top": "right", "bottom": "left"},
}


def drag_page_box(
    working: WorkingDocument,
    settings: CompositionSettings,
    box: PageBox,
    handle: BoxHandle,
    dx_pt: float,
    dy_pt: float,
) -> CompositionSettings:
    """`settings` (as they were when the drag began, with `box` as then
    drawn) after dragging `box` by (`dx_pt`, `dy_pt`) sheet points.

    "move" shifts the page's offset. An edge/corner handle crops the page
    so that the dragged edge follows the pointer while the opposite edges
    stay put -- since a page is centered in its pane, that needs an offset
    correction on top of the crop change. Crop and offset are edited for
    the box's position only if the settings are per odd/even, otherwise
    for all pages alike (that is what "same for all pages" means)."""
    new = copy.deepcopy(settings)
    offset = new.offset_for_position(box.position)
    crop = new.crop_for_position(box.position)

    if handle == "move":
        offset.x_cm = _clamp(offset.x_cm + dx_pt / PT_PER_CM, -OFFSET_LIMIT_CM, OFFSET_LIMIT_CM)
        offset.y_cm = _clamp(offset.y_cm + dy_pt / PT_PER_CM, -OFFSET_LIMIT_CM, OFFSET_LIMIT_CM)
        return new
    if not box.can_crop:
        return new

    src = working.source_page(box.item).rect
    side_map = _SHEET_EDGE_TO_SOURCE_SIDE[box.item.rotation % 360]
    # Inward travel of each dragged edge, in sheet points.
    inward = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
    if "w" in handle:
        inward["left"] = dx_pt
    if "e" in handle:
        inward["right"] = -dx_pt
    if "n" in handle:
        inward["top"] = dy_pt
    if "s" in handle:
        inward["bottom"] = -dy_pt

    margins = {"left": crop.left_cm, "right": crop.right_cm, "top": crop.top_cm, "bottom": crop.bottom_cm}
    actual = {edge: 0.0 for edge in inward}
    for edge, travel_pt in inward.items():
        if not travel_pt:
            continue
        side = side_map[edge]
        old_cm = margins[side]
        opposite = margins[{"left": "right", "right": "left", "top": "bottom", "bottom": "top"}[side]]
        extent_pt = src.width if side in ("left", "right") else src.height
        limit = min(CROP_LIMIT_CM, max(0.0, (extent_pt - MIN_CROPPED_SIZE_PT) / PT_PER_CM - opposite))
        new_cm = _clamp(old_cm + travel_pt / settings.zoom / PT_PER_CM, 0.0, limit)
        margins[side] = new_cm
        actual[edge] = (new_cm - old_cm) * PT_PER_CM * settings.zoom
    crop.left_cm, crop.right_cm = margins["left"], margins["right"]
    crop.top_cm, crop.bottom_cm = margins["top"], margins["bottom"]

    # Re-center: keep every edge that wasn't dragged where it was.
    new_rect = pymupdf.Rect(
        box.rect.x0 + actual["left"],
        box.rect.y0 + actual["top"],
        box.rect.x1 - actual["right"],
        box.rect.y1 - actual["bottom"],
    )
    pane = pane_boxes(settings)[(box.position - 1) % len(pane_boxes(settings))]
    base_x0 = pane[0] + (pane[2] - pane[0] - new_rect.width) / 2
    base_y0 = pane[1] + (pane[3] - pane[1] - new_rect.height) / 2
    offset.x_cm = _clamp((new_rect.x0 - base_x0) / PT_PER_CM, -OFFSET_LIMIT_CM, OFFSET_LIMIT_CM)
    offset.y_cm = _clamp((new_rect.y0 - base_y0) / PT_PER_CM, -OFFSET_LIMIT_CM, OFFSET_LIMIT_CM)
    return new


def sheet_count(working: WorkingDocument, settings: CompositionSettings) -> int:
    """How many sheets `compose` produces, without composing them."""
    visible = sum(1 for item in working.items if not item.hidden)
    return -(-visible // len(pane_boxes(settings)))


# ---- layers for the live preview -------------------------------------------
#
# While something is dragged, the preview moves ready-made images of the pages
# and their numbers instead of recomposing. These are the pieces it needs.


def full_page_rect(working: WorkingDocument, settings: CompositionSettings, box: PageBox) -> pymupdf.Rect:
    """Where the *uncropped* page of `box` would lie on the sheet; `box.rect`
    is the part of it that the crop leaves visible."""
    if box.item.kind != "source":
        return pymupdf.Rect(box.rect)
    src = working.source_page(box.item).rect
    kept = crop_rect(src, settings.crop_for_position(box.position))
    trimmed = {
        "left": kept.x0 - src.x0,
        "right": src.x1 - kept.x1,
        "top": kept.y0 - src.y0,
        "bottom": src.y1 - kept.y1,
    }
    side_map = _SHEET_EDGE_TO_SOURCE_SIDE[box.item.rotation % 360]
    grow = {edge: trimmed[side] * settings.zoom for edge, side in side_map.items()}
    r = box.rect
    return pymupdf.Rect(r.x0 - grow["left"], r.y0 - grow["top"], r.x1 + grow["right"], r.y1 + grow["bottom"])


def page_layer_doc(working: WorkingDocument, item: PageItem) -> pymupdf.Document:
    """A one-page document with just `item`, uncropped, rotated, at 100%."""
    w, h = working.page_size_pt(item)
    doc = pymupdf.open()
    page = doc.new_page(width=w, height=h)
    _place_pane(page, working, item, (0.0, 0.0, w, h), 1.0, OffsetXY(), CropMargins())
    return doc


def number_layer_rect(page_rect: pymupdf.Rect, position: int, text: str, pn: PageNumberSettings) -> pymupdf.Rect:
    """The area on the sheet that the page number (with its white box) covers."""
    box = page_number_text_rect(page_rect, pn.placement_for_position(position), text, pn.font_size_pt)
    pad = PAGE_NUMBER_BOX_PADDING_MM * PT_PER_MM
    return pymupdf.Rect(box.x0 - pad, box.y0 - pad, box.x1 + pad, box.y1 + pad)


def number_layer_doc(page_rect: pymupdf.Rect, position: int, text: str, pn: PageNumberSettings) -> pymupdf.Document:
    """A one-page document showing exactly the `number_layer_rect` area."""
    area = number_layer_rect(page_rect, position, text, pn)
    doc = pymupdf.open()
    page = doc.new_page(width=area.width, height=area.height)
    shifted = page_rect + (-area.x0, -area.y0, -area.x0, -area.y0)
    _stamp_page_number(page, shifted, pn.placement_for_position(position), text, pn)
    return doc


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def compose(
    working: WorkingDocument,
    settings: CompositionSettings,
    page_limit: int | None = None,
    sheet_index: int | None = None,
) -> pymupdf.Document:
    """Build a new in-memory PDF with `working`'s *visible* items laid out
    1-up, 2-up or 4-up. Hidden items are skipped before pairing, so the remaining
    pages close up and re-pair around the gap (hiding page 2 of 3 in 2up
    mode pairs page 1 with page 3, rather than leaving page 1 alone).

    `page_limit` restricts composition to the first N visible items (used
    for a fast preview); pass None to compose the full document.
    `sheet_index` composes only that sheet (a one-page document, identical
    to that page of the full output), so its cost doesn't depend on how long
    the document is.
    """
    items = [item for item in working.items if not item.hidden]
    # Numbered over *all* visible items, so {total} and the numbers in a
    # page-limited preview match the full output.
    labels = page_number_labels(settings.page_numbers, len(items))
    if page_limit is not None:
        items = items[:page_limit]
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)
    boxes = pane_boxes(settings)
    panes_per_sheet = len(boxes)

    out = pymupdf.open()
    pn = settings.page_numbers

    starts = range(0, len(items), panes_per_sheet)
    if sheet_index is not None:
        starts = starts[sheet_index : sheet_index + 1]
    for k in starts:
        chunk = items[k : k + panes_per_sheet]
        sheet = out.new_page(width=sheet_w, height=sheet_h)
        rects: list[pymupdf.Rect] = []
        for i, item in enumerate(chunk):
            offset = settings.offset_for_position(k + i + 1)
            crop = settings.crop_for_position(k + i + 1)
            rects.append(
                _place_pane(sheet, working, item, boxes[i], settings.zoom, offset, crop, settings.remove_background)
            )
        # Stamped after every pane is placed, so numbers sit on top of content.
        for i, rect in enumerate(rects):
            label = labels[k + i]
            if label is not None:
                _stamp_page_number(sheet, rect, pn.placement_for_position(k + i + 1), label, pn)

    return out
