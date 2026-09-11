"""Fetch macOS SF Symbols at runtime via PyObjC/AppKit.

This calls the OS's own symbol renderer (`NSImage.imageWithSystemSymbolName_`)
instead of embedding/redistributing any Apple font file, which Apple's SF
Pro / SF Symbols license does not permit. Nothing is bundled with the app;
the glyph is rendered by the system that's already running it.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtGui import QIcon, QPixmap

try:
    from AppKit import NSBitmapImageRep, NSImage, NSPNGFileType
    from Foundation import NSMakeSize

    _SF_SYMBOLS_AVAILABLE = True
except ImportError:  # pragma: no cover - non-macOS fallback
    _SF_SYMBOLS_AVAILABLE = False


def sf_symbols_available() -> bool:
    return _SF_SYMBOLS_AVAILABLE


@lru_cache(maxsize=32)
def sf_symbol_pixmap(name: str, point_size: int = 20) -> QPixmap | None:
    """Return a QPixmap for an SF Symbol name (e.g. "eye.slash"), or None
    if unavailable (non-macOS, or the symbol name doesn't exist)."""
    if not _SF_SYMBOLS_AVAILABLE:
        return None

    image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
    if image is None:
        return None

    image.setSize_(NSMakeSize(point_size * 2, point_size * 2))  # @2x for crisp icons
    tiff = image.TIFFRepresentation()
    rep = NSBitmapImageRep.imageRepWithData_(tiff)
    png_data = rep.representationUsingType_properties_(NSPNGFileType, None)

    pixmap = QPixmap()
    pixmap.loadFromData(bytes(png_data))
    return pixmap


def sf_symbol_icon(name: str, point_size: int = 20) -> QIcon | None:
    pixmap = sf_symbol_pixmap(name, point_size)
    return QIcon(pixmap) if pixmap is not None else None
