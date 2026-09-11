"""Fetch macOS SF Symbols at runtime via PyObjC/AppKit.

This calls the OS's own symbol renderer (`NSImage.imageWithSystemSymbolName_`)
instead of embedding/redistributing any Apple font file, which Apple's SF
Pro / SF Symbols license does not permit. Nothing is bundled with the app;
the glyph is rendered by the system that's already running it.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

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


def tint_pixmap(pixmap: QPixmap, color: QColor) -> QPixmap:
    """Recolor a monochrome, alpha-masked icon (the SF Symbol PNGs are pure
    black with an anti-aliased alpha channel) to `color`, keeping its shape.
    Same technique AppKit/UIKit use for "template" images."""
    if pixmap.isNull():
        return pixmap
    tinted = QPixmap(pixmap.size())
    tinted.setDevicePixelRatio(pixmap.devicePixelRatio())
    tinted.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tinted)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), color)
    painter.end()
    return tinted


def current_icon_color() -> QColor:
    """The color template icons should render in for the current app
    palette (adapts automatically for light/dark mode)."""
    app = QApplication.instance()
    if app is not None:
        return app.palette().color(QPalette.ColorRole.WindowText)
    return QColor(Qt.GlobalColor.black)


def themed_sf_symbol_pixmap(name: str, point_size: int = 20, color: QColor | None = None) -> QPixmap | None:
    pixmap = sf_symbol_pixmap(name, point_size)
    if pixmap is None:
        return None
    return tint_pixmap(pixmap, color or current_icon_color())


def themed_sf_symbol_icon(name: str, point_size: int = 20, color: QColor | None = None) -> QIcon | None:
    pixmap = themed_sf_symbol_pixmap(name, point_size, color)
    return QIcon(pixmap) if pixmap is not None else None
