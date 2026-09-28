"""Native macOS print panel via PDFKit.

`PDFDocument.printOperationForPrintInfo_scalingMode_autoRotate_` is the
same mechanism Preview.app's own print command uses, so the resulting
`NSPrintPanel` shows the real page-thumbnail preview sidebar
(`NSPrintPanelShowsPreview`, already on by default for it) instead of the
single blank/generic preview Qt's own `QPrintDialog` produces on macOS.

PyObjC/AppKit only, no Qt -- mirrors `pdf2up/ui/sf_symbols.py`. PDFKit has
no pre-built `pyobjc-framework-*` wheel (pyobjc only ships bindings for a
subset of Apple's frameworks), so it's loaded dynamically via
`objc.loadBundle` instead, which works for any system framework already
on the Mac.
"""

from __future__ import annotations

import objc
from AppKit import NSLandscapeOrientation, NSPortraitOrientation, NSPrintInfo

objc.loadBundle("PDFKit", globals(), bundle_path="/System/Library/Frameworks/PDFKit.framework")

_PDF_DISPLAY_BOX_MEDIA_BOX = 0
_PDF_PRINT_PAGE_SCALE_NONE = 0  # our pages are already exactly sheet-sized -- no print-time scaling wanted


def print_pdf_bytes(pdf_bytes: bytes) -> bool:
    """Shows the native print panel (with PDFKit's page-thumbnail preview)
    for `pdf_bytes` and prints it if the user confirms. Returns whether
    the user actually went through with it (False on cancel)."""
    document = PDFDocument.alloc().initWithData_(pdf_bytes)
    if document is None or document.pageCount() == 0:
        raise ValueError("PDFKit couldn't parse the composed PDF")

    first_page = document.pageAtIndex_(0)
    bounds = first_page.boundsForBox_(_PDF_DISPLAY_BOX_MEDIA_BOX)
    width, height = bounds.size.width, bounds.size.height

    print_info = NSPrintInfo.sharedPrintInfo().copy()
    print_info.setPaperSize_((width, height))
    print_info.setOrientation_(NSLandscapeOrientation if width > height else NSPortraitOrientation)

    operation = document.printOperationForPrintInfo_scalingMode_autoRotate_(
        print_info, _PDF_PRINT_PAGE_SCALE_NONE, True
    )
    if operation is None:
        raise RuntimeError("Couldn't create a print operation for the composed PDF")

    return bool(operation.runOperation())
