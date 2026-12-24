"""PyMuPDF <-> Qt pixmap conversion and thumbnail helpers."""

from __future__ import annotations

import pymupdf
from PySide6.QtGui import QImage, QPixmap

from pdf2up.engine import PageItem, WorkingDocument


def pymupdf_pixmap_to_qpixmap(pix: pymupdf.Pixmap) -> QPixmap:
    fmt = QImage.Format.Format_RGB888 if pix.n == 3 else QImage.Format.Format_RGBA8888_Premultiplied
    image = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()
    return QPixmap.fromImage(image)


def render_page_pixmap(working: WorkingDocument, item: PageItem, dpi: int = 72) -> pymupdf.Pixmap:
    if item.kind == "source":
        return working.source_page(item).get_pixmap(dpi=dpi)

    w_pt, h_pt = working.page_size_pt(item)
    scale = dpi / 72.0
    pix = pymupdf.Pixmap(
        pymupdf.csRGB, pymupdf.IRect(0, 0, max(1, int(w_pt * scale)), max(1, int(h_pt * scale))), False
    )
    pix.clear_with(0xFF)
    return pix


MAX_LAYER_SIDE_PX = 4000  # keeps a hugely zoomed page's live-drag image to a sane size


def render_layer(doc: pymupdf.Document, dpi: float) -> QPixmap:
    """The only page of `doc` on a transparent background, for the live
    preview. Closes `doc`."""
    page = doc[0]
    longest_px = max(page.rect.width, page.rect.height) * dpi / 72.0
    scale = dpi / 72.0 * min(1.0, MAX_LAYER_SIDE_PX / longest_px)
    pixmap = pymupdf_pixmap_to_qpixmap(page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True))
    doc.close()
    return pixmap


def render_doc_pixmaps(doc: pymupdf.Document, dpi: int = 100) -> list[pymupdf.Pixmap]:
    return [doc[i].get_pixmap(dpi=dpi) for i in range(doc.page_count)]
