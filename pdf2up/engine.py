"""Pure PDF composition logic: no GUI dependencies.

Terminology
-----------
A `WorkingDocument` holds an ordered list of `PageItem`s derived from a source
PDF. Items can be real source pages or user-inserted blank pages; deleting a
page just removes its item from the list (the source file is never modified).

Composing pairs consecutive items onto landscape sheets, two per sheet
(left pane, right pane). Because pairs are always (item[2k], item[2k+1]),
the left pane always falls on an odd 1-indexed working position and the
right pane always on an even one — so "odd/even" offset configs in the UI
are equivalent to "left pane/right pane" offset configs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pymupdf

PT_PER_MM = 72.0 / 25.4
PT_PER_CM = PT_PER_MM * 10.0

SheetSizeName = Literal["A4", "A3"]

# ISO 216 sizes in mm, portrait (width, height).
PAPER_SIZES_MM: dict[SheetSizeName, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
}


def cm_to_pt(value_cm: float) -> float:
    return value_cm * PT_PER_CM


def sheet_size_pt(sheet_size: SheetSizeName) -> tuple[float, float]:
    """Landscape (width, height) in points for the given sheet size."""
    w_mm, h_mm = PAPER_SIZES_MM[sheet_size]
    return h_mm * PT_PER_MM, w_mm * PT_PER_MM


@dataclass
class OffsetXY:
    x_cm: float = 0.0
    y_cm: float = 0.0


OffsetMode = Literal["unified", "odd_even"]


@dataclass
class CompositionSettings:
    sheet_size: SheetSizeName = "A4"
    zoom: float = 1.0
    gap_cm: float = 0.0
    offset_mode: OffsetMode = "unified"
    unified_offset: OffsetXY = field(default_factory=OffsetXY)
    odd_offset: OffsetXY = field(default_factory=OffsetXY)  # left pane
    even_offset: OffsetXY = field(default_factory=OffsetXY)  # right pane

    def offset_for_position(self, position_1_indexed: int) -> OffsetXY:
        if self.offset_mode == "unified":
            return self.unified_offset
        return self.odd_offset if position_1_indexed % 2 == 1 else self.even_offset


@dataclass
class PageItem:
    kind: Literal["source", "blank"]
    source_index: int | None = None
    blank_size_pt: tuple[float, float] | None = None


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

    def page_size_pt(self, item: PageItem) -> tuple[float, float]:
        if item.kind == "source":
            assert item.source_index is not None
            rect = self._doc[item.source_index].rect
            return rect.width, rect.height
        assert item.blank_size_pt is not None
        return item.blank_size_pt

    def delete_at(self, position: int) -> None:
        del self.items[position]

    def insert_blank_before(self, position: int) -> None:
        size = self.page_size_pt(self.items[position])
        self.items.insert(position, PageItem(kind="blank", blank_size_pt=size))

    def insert_blank_after(self, position: int) -> None:
        size = self.page_size_pt(self.items[position])
        self.items.insert(position + 1, PageItem(kind="blank", blank_size_pt=size))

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
    if item.kind != "source":
        return  # blank pane: leave the sheet empty there

    box_x0, box_y0, box_x1, box_y1 = box
    box_w = box_x1 - box_x0
    box_h = box_y1 - box_y0

    src_page = src_doc[item.source_index]
    w = src_page.rect.width * zoom
    h = src_page.rect.height * zoom

    x0 = box_x0 + (box_w - w) / 2 + cm_to_pt(offset.x_cm)
    y0 = box_y0 + (box_h - h) / 2 + cm_to_pt(offset.y_cm)
    rect = pymupdf.Rect(x0, y0, x0 + w, y0 + h)

    sheet.show_pdf_page(rect, src_doc, item.source_index, keep_proportion=True)


def compose(
    working: WorkingDocument,
    settings: CompositionSettings,
    page_limit: int | None = None,
) -> pymupdf.Document:
    """Build a new in-memory PDF with `working`'s items laid out 2-up.

    `page_limit` restricts composition to the first N working-list items
    (used for the fast 4-page preview); pass None to compose the full document.
    """
    items = working.items if page_limit is None else working.items[:page_limit]
    sheet_w, sheet_h = sheet_size_pt(settings.sheet_size)
    gap_pt = cm_to_pt(settings.gap_cm)
    half_w = (sheet_w - gap_pt) / 2

    left_box = (0.0, 0.0, half_w, sheet_h)
    right_box = (half_w + gap_pt, 0.0, sheet_w, sheet_h)

    out = pymupdf.open()
    src_doc = working._source_doc()

    for k in range(0, len(items), 2):
        left_item = items[k]
        right_item = items[k + 1] if k + 1 < len(items) else None

        sheet = out.new_page(width=sheet_w, height=sheet_h)

        left_offset = settings.offset_for_position(k + 1)
        _place_pane(sheet, src_doc, left_item, left_box, settings.zoom, left_offset)

        if right_item is not None:
            right_offset = settings.offset_for_position(k + 2)
            _place_pane(sheet, src_doc, right_item, right_box, settings.zoom, right_offset)

    return out
