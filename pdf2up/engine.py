"""Pure PDF composition logic: no GUI dependencies.

Terminology
-----------
A `WorkingDocument` holds an ordered list of `PageItem`s derived from a source
PDF. Items can be real source pages or user-inserted blank pages; deleting a
page just removes its item from the list (the source file is never modified).

Composing groups consecutive items onto sheets: 2 per sheet side by side
(landscape) or stacked top/bottom (portrait) in "2up" mode, or 4 per sheet
in a 2x2 grid in "4up" mode (sheet orientation only changes the physical
paper there, not the grid shape). Panes are filled in row-major order, so
odd 1-indexed working positions always land in the left column (both modes)
and even positions in the right column — "odd/even" offset configs in the
UI are equivalent to "left column/right column" offset configs.

A `PageItem.hidden` source page composes as an empty pane (like a blank)
but stays in the sequence and is reversible; deleting a page (only ever
done to blanks — hiding is used for source pages instead) removes its slot.

`PageItem.rotation` (0/90/180/270, clockwise) rotates that item's content
independent of the source page's own orientation; `page_size_pt()` and
`max_page_size_pt()` return the post-rotation (possibly width/height
swapped) bounding box, since that's what fitting/centering/blank-sizing
need to reason about.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pymupdf

PT_PER_MM = 72.0 / 25.4
PT_PER_CM = PT_PER_MM * 10.0

SheetSizeName = Literal["A4", "A3"]
Orientation = Literal["landscape", "portrait"]
Mode = Literal["2up", "4up"]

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


def default_output_orientation(source_orientation: Orientation) -> Orientation:
    """The initial output-orientation toggle state for a given input
    orientation: mirror it, since a same-orientation 2-up sheet would just
    be a smaller copy of the input rather than a useful print layout."""
    return "landscape" if source_orientation == "portrait" else "portrait"


@dataclass
class OffsetXY:
    x_cm: float = 0.0
    y_cm: float = 0.0


OffsetMode = Literal["unified", "odd_even"]


@dataclass
class CompositionSettings:
    sheet_size: SheetSizeName = "A4"
    orientation: Orientation = "landscape"
    mode: Mode = "2up"
    zoom: float = 1.0
    gap_cm: float = 0.0
    offset_mode: OffsetMode = "unified"
    unified_offset: OffsetXY = field(default_factory=OffsetXY)
    odd_offset: OffsetXY = field(default_factory=OffsetXY)  # first pane (left, or top if portrait)
    even_offset: OffsetXY = field(default_factory=OffsetXY)  # second pane (right, or bottom if portrait)

    def offset_for_position(self, position_1_indexed: int) -> OffsetXY:
        if self.offset_mode == "unified":
            return self.unified_offset
        return self.odd_offset if position_1_indexed % 2 == 1 else self.even_offset


@dataclass
class PageItem:
    kind: Literal["source", "blank"]
    source_index: int | None = None
    blank_size_pt: tuple[float, float] | None = None
    hidden: bool = False  # only meaningful for kind="source"; composes as an empty pane
    rotation: int = 0  # degrees, one of 0/90/180/270 (clockwise), applied on top of the source page


def _rotated_size(width: float, height: float, rotation: int) -> tuple[float, float]:
    return (height, width) if rotation % 180 == 90 else (width, height)


class WorkingDocument:
    """The editable page sequence built from one source PDF."""

    def __init__(self, source_path: str | Path) -> None:
        self.source_path = str(source_path)
        self._doc = pymupdf.open(self.source_path)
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

    def max_page_size_pt(self) -> tuple[float, float]:
        """The largest width and largest height across all current items
        (not necessarily from the same page) — used to pick a default zoom
        that can't overlap even the biggest page."""
        if not self.items:
            w_mm, h_mm = PAPER_SIZES_MM["A4"]
            return w_mm * PT_PER_MM, h_mm * PT_PER_MM
        sizes = [self.page_size_pt(item) for item in self.items]
        return max(w for w, _ in sizes), max(h for _, h in sizes)

    def page_size_pt(self, item: PageItem) -> tuple[float, float]:
        """Effective (post-rotation) size — swapped for a 90/270 rotation."""
        if item.kind == "source":
            assert item.source_index is not None
            rect = self._doc[item.source_index].rect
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


def _place_pane(
    sheet: pymupdf.Page,
    src_doc: pymupdf.Document,
    item: PageItem,
    box: tuple[float, float, float, float],
    zoom: float,
    offset: OffsetXY,
) -> None:
    if item.kind != "source" or item.hidden:
        return  # blank or hidden pane: leave the sheet empty there

    box_x0, box_y0, box_x1, box_y1 = box
    box_w = box_x1 - box_x0
    box_h = box_y1 - box_y0

    src_page = src_doc[item.source_index]
    eff_w, eff_h = _rotated_size(src_page.rect.width, src_page.rect.height, item.rotation)
    w = eff_w * zoom
    h = eff_h * zoom

    x0 = box_x0 + (box_w - w) / 2 + cm_to_pt(offset.x_cm)
    y0 = box_y0 + (box_h - h) / 2 + cm_to_pt(offset.y_cm)
    rect = pymupdf.Rect(x0, y0, x0 + w, y0 + h)

    # `rect` must already use the *rotated* (post-rotation) dimensions —
    # show_pdf_page fits the already-rotated content into it, not the raw
    # page. PageItem.rotation is degrees *clockwise* (the intuitive/UI
    # convention); show_pdf_page's own `rotate` is counter-clockwise for
    # positive values (verified empirically), hence the negation here.
    sheet.show_pdf_page(
        rect, src_doc, item.source_index, keep_proportion=True, rotate=(-item.rotation) % 360
    )


def pane_boxes(settings: CompositionSettings) -> list[tuple[float, float, float, float]]:
    """The pane rects for one sheet, in the row-major fill order panes are
    assigned to (position 1, 2, 3, ...): 2 panes for "2up" (side by side for
    landscape, stacked for portrait), or a 2x2 grid of 4 for "4up"
    (orientation only changes the sheet's own physical dimensions there)."""
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)
    gap_pt = cm_to_pt(settings.gap_cm)

    if settings.mode == "4up":
        col_w = (sheet_w - gap_pt) / 2
        row_h = (sheet_h - gap_pt) / 2
        return [
            (0.0, 0.0, col_w, row_h),
            (col_w + gap_pt, 0.0, sheet_w, row_h),
            (0.0, row_h + gap_pt, col_w, sheet_h),
            (col_w + gap_pt, row_h + gap_pt, sheet_w, sheet_h),
        ]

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


def margin_guide_boxes(settings: CompositionSettings, margin_mm: float = 8.0) -> list[tuple[float, float, float, float]]:
    """Each pane box inset by `margin_mm` on every side — a print-safe-margin
    guide for the on-screen preview only; never drawn into the composed PDF
    itself."""
    margin_pt = margin_mm * PT_PER_MM
    return [(x0 + margin_pt, y0 + margin_pt, x1 - margin_pt, y1 - margin_pt) for x0, y0, x1, y1 in pane_boxes(settings)]


def fit_zoom(working: WorkingDocument, settings: CompositionSettings) -> float:
    """The largest zoom factor that keeps every current page within its
    pane box (no overlap into neighboring panes), for use as a sane default
    instead of a literal 100%."""
    pane_w, pane_h = pane_size_pt(settings)
    src_w, src_h = working.max_page_size_pt()
    if src_w <= 0 or src_h <= 0:
        return 1.0
    return min(pane_w / src_w, pane_h / src_h)


def compose(
    working: WorkingDocument,
    settings: CompositionSettings,
    page_limit: int | None = None,
) -> pymupdf.Document:
    """Build a new in-memory PDF with `working`'s items laid out 2-up or 4-up.

    `page_limit` restricts composition to the first N working-list items
    (used for the fast 4-page preview); pass None to compose the full document.
    """
    items = working.items if page_limit is None else working.items[:page_limit]
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size, settings.orientation)
    boxes = pane_boxes(settings)
    panes_per_sheet = len(boxes)

    out = pymupdf.open()
    src_doc = working._source_doc()

    for k in range(0, len(items), panes_per_sheet):
        chunk = items[k : k + panes_per_sheet]
        sheet = out.new_page(width=sheet_w, height=sheet_h)
        for i, item in enumerate(chunk):
            offset = settings.offset_for_position(k + i + 1)
            _place_pane(sheet, src_doc, item, boxes[i], settings.zoom, offset)

    return out
