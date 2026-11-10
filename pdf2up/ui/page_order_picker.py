"""The 4-up page-order picker: four segmented icon buttons, styled after the
macOS print dialog's "Layout Direction" icons (Z, mirrored Z, И, N).

The icons are drawn with QPainter rather than taken from SF Symbols, which
has no glyph for these paths. Each one is a path through the four cells of a
2x2 grid, ending in an arrowhead, tinted with the current palette's text
color so it follows light/dark mode."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QToolButton, QWidget

from pdf2up.engine import FOUR_UP_ORDERS, FourUpOrder
from pdf2up.ui.sf_symbols import current_icon_color

ORDER_LABELS: dict[FourUpOrder, str] = {
    "rows_ltr": "Left to right, then down",
    "rows_rtl": "Right to left, then down",
    "columns_ltr": "Top to bottom, then right",
    "columns_rtl": "Top to bottom, then left",
}

ICON_SIZE = 20  # logical px

# The path's corner points in a unit square: L/R columns, T/B rows. Each
# order visits the four cells in its fill order.
_L, _R, _T, _B = 0.0, 1.0, 0.0, 1.0
_ORDER_POINTS: dict[FourUpOrder, tuple[tuple[float, float], ...]] = {
    "rows_ltr": ((_L, _T), (_R, _T), (_L, _B), (_R, _B)),
    "rows_rtl": ((_R, _T), (_L, _T), (_R, _B), (_L, _B)),
    "columns_ltr": ((_L, _T), (_L, _B), (_R, _T), (_R, _B)),
    "columns_rtl": ((_R, _T), (_R, _B), (_L, _T), (_L, _B)),
}


def order_pixmap(order: FourUpOrder, size: int = ICON_SIZE, color: QColor | None = None, dpr: float = 2.0) -> QPixmap:
    """A `size`x`size` (logical) icon of `order`'s path with an arrowhead
    at the last point, rendered at `dpr` for Retina sharpness."""
    pixmap = QPixmap(round(size * dpr), round(size * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)

    inset = size * 0.2
    span = size - 2 * inset
    pts = [QPointF(inset + x * span, inset + y * span) for x, y in _ORDER_POINTS[order]]

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color or current_icon_color(), size * 0.09)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    # Stop the last stroke short of the tip so the line doesn't poke
    # through the arrowhead.
    tip, prev = pts[-1], pts[-2]
    dx, dy = tip.x() - prev.x(), tip.y() - prev.y()
    length = (dx * dx + dy * dy) ** 0.5
    ux, uy = dx / length, dy / length
    head = size * 0.26
    path = QPainterPath(pts[0])
    for p in pts[1:-1]:
        path.lineTo(p)
    path.lineTo(QPointF(tip.x() - ux * head * 0.6, tip.y() - uy * head * 0.6))
    painter.drawPath(path)

    # Filled arrowhead pointing along the last segment.
    px, py = -uy, ux  # perpendicular
    base = QPointF(tip.x() - ux * head, tip.y() - uy * head)
    arrow = QPainterPath(tip)
    arrow.lineTo(QPointF(base.x() + px * head * 0.5, base.y() + py * head * 0.5))
    arrow.lineTo(QPointF(base.x() - px * head * 0.5, base.y() - py * head * 0.5))
    arrow.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(pen.color())
    painter.drawPath(arrow)
    painter.end()
    return pixmap


class PageOrderPicker(QWidget):
    """Four exclusive icon buttons, one per `FourUpOrder`."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._group = QButtonGroup(self)
        self.buttons: dict[FourUpOrder, QToolButton] = {}
        for order in FOUR_UP_ORDERS:
            button = QToolButton()
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIcon(QIcon(order_pixmap(order)))
            button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
            button.setToolTip(f"Page order: {ORDER_LABELS[order]}")
            button.setAccessibleName(ORDER_LABELS[order])
            self._group.addButton(button)
            self.buttons[order] = button
            layout.addWidget(button)
        self.buttons["rows_ltr"].setChecked(True)
        self._group.buttonToggled.connect(self._on_toggled)

    def _on_toggled(self, _button, checked: bool) -> None:
        if checked:  # one toggle-off + one toggle-on per click; report once
            self.changed.emit()

    def order(self) -> FourUpOrder:
        return next(o for o, b in self.buttons.items() if b.isChecked())

    def set_order(self, order: FourUpOrder) -> None:
        self.buttons.get(order, self.buttons["rows_ltr"]).setChecked(True)
