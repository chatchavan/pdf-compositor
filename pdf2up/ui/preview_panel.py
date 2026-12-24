"""Center pane: drop target before a file is loaded, then a zoomable/
pannable preview of the composed output (first sheet).

Uses QGraphicsView/QGraphicsScene so that updating the displayed image
(`update_pixmap`, called whenever a control changes) never touches the
view's zoom transform or scrollbar position — only `load_pixmap` (a fresh
file) resets the view to fit-to-page. This is what keeps panning/zooming
stable across unrelated slider changes.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2up.ui.sf_symbols import themed_sf_symbol_icon

MIN_ZOOM = 0.05
MAX_ZOOM = 8.0
ZOOM_STEP = 1.25
BUTTON_GAP_PX = 48  # "around the width of a button", between nav and zoom controls
LARGE_GAP_PX = 100  # between zoom controls and undo/redo
MARGIN_GUIDE_COLOR = QColor("#00bcd4")  # cyan
SHEET_OUTLINE_COLOR = QColor("#888888")  # neutral gray, distinct from the margin guide
PAGE_BOX_COLOR = QColor("#2979ff")  # blue dashed box around each page (drag to move, handles to crop)
HANDLE_SIZE_PX = 9  # on-screen size of a crop handle, whatever the preview zoom

# handle id -> (x fraction, y fraction) along the box, and its cursor
_HANDLES: dict[str, tuple[float, float, Qt.CursorShape]] = {
    "nw": (0.0, 0.0, Qt.CursorShape.SizeFDiagCursor),
    "n": (0.5, 0.0, Qt.CursorShape.SizeVerCursor),
    "ne": (1.0, 0.0, Qt.CursorShape.SizeBDiagCursor),
    "w": (0.0, 0.5, Qt.CursorShape.SizeHorCursor),
    "e": (1.0, 0.5, Qt.CursorShape.SizeHorCursor),
    "sw": (0.0, 1.0, Qt.CursorShape.SizeBDiagCursor),
    "s": (0.5, 1.0, Qt.CursorShape.SizeVerCursor),
    "se": (1.0, 1.0, Qt.CursorShape.SizeFDiagCursor),
}


@dataclass
class LiveLayer:
    """One ready-made image on the sheet during a live drag, in the pixel
    space of the sheet's pixmap: `pixmap` is stretched over `target`, and
    only what lies inside `clip` is shown."""

    pixmap: QPixmap
    target: QRectF
    clip: QRectF
    multiply: bool = False


class _LiveSheetItem(QGraphicsItem):
    """Stands in for the composed sheet while something is dragged: white
    paper with the page images on it. Moving them is only a repaint."""

    def __init__(self) -> None:
        super().__init__()
        self._sheet = QRectF()
        self._layers: list[LiveLayer] = []
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setZValue(1)  # above the composed pixmap, below all guides and boxes

    def set_content(self, sheet: QRectF, layers: list[LiveLayer]) -> None:
        self.prepareGeometryChange()
        self._sheet = sheet
        self._layers = layers
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802 - Qt override
        return self._sheet

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self._sheet, Qt.GlobalColor.white)
        for layer in self._layers:
            painter.save()
            painter.setClipRect(layer.clip.intersected(self._sheet), Qt.ClipOperation.IntersectClip)
            if layer.multiply:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.drawPixmap(layer.target, layer.pixmap, QRectF(layer.pixmap.rect()))
            painter.restore()


class _BoxHandle(QGraphicsRectItem):
    """A small square on the box's edge/corner; forwards its mouse events
    to the owning `_PageBoxItem`."""

    def __init__(self, box: "_PageBoxItem", handle_id: str) -> None:
        half = HANDLE_SIZE_PX / 2
        super().__init__(QRectF(-half, -half, HANDLE_SIZE_PX, HANDLE_SIZE_PX), box)
        self._box = box
        self.handle_id = handle_id
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)  # constant on-screen size
        self.setBrush(QBrush(Qt.GlobalColor.white))
        self.setPen(QPen(PAGE_BOX_COLOR, 1))
        self.setCursor(_HANDLES[handle_id][2])
        self.setZValue(1)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            self._box.begin_drag(self.handle_id, event.scenePos())
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._box.drag_to(event.scenePos())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._box.end_drag()


class _PageBoxItem(QGraphicsRectItem):
    """The dashed box around one page on the sheet. Dragging its body moves
    the page ("move"); dragging one of its eight handles crops it. The item
    only reports pointer travel in scene pixels since the press -- what that
    means for the settings is the main window's business -- and is then
    re-laid-out from the new settings, so it never moves itself."""

    def __init__(self, panel: "PreviewPanel", index: int) -> None:
        super().__init__()
        self._panel = panel
        self.index = index
        self._press: QPointF | None = None
        self._handle_id = "move"
        pen = QPen(PAGE_BOX_COLOR, 1.5, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setZValue(8)
        self.handles = {hid: _BoxHandle(self, hid) for hid in _HANDLES}

    def set_geometry(self, rect: QRectF, can_crop: bool) -> None:
        self.setRect(rect)
        for hid, handle in self.handles.items():
            fx, fy, _ = _HANDLES[hid]
            handle.setPos(rect.left() + fx * rect.width(), rect.top() + fy * rect.height())
            handle.setVisible(can_crop)

    @property
    def dragging(self) -> bool:
        return self._press is not None

    def begin_drag(self, handle_id: str, scene_pos: QPointF) -> None:
        self._press = scene_pos
        self._handle_id = handle_id
        self._panel.box_drag_started.emit(self.index, handle_id)

    def drag_to(self, scene_pos: QPointF) -> None:
        if self._press is not None:
            delta = scene_pos - self._press
            self._panel.box_dragged.emit(delta.x(), delta.y())

    def end_drag(self) -> None:
        if self._press is not None:
            self._press = None
            self._panel.box_drag_finished.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        # Option/Alt-drag pans the view instead (the boxes cover most of it).
        if event.button() == Qt.MouseButton.LeftButton and not (
            event.modifiers() & Qt.KeyboardModifier.AltModifier
        ):
            self.begin_drag("move", event.scenePos())
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.drag_to(event.scenePos())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self.end_drag()


class _ClickableLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.clicked.emit()
        super().mousePressEvent(event)


class _Spinner(QWidget):
    """A small circular indefinite progress indicator, shown briefly over
    the preview when navigating to a sheet that hasn't been prefetched."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self.setFixedSize(32, 32)
        self.hide()

    def start(self) -> None:
        self.raise_()
        self.show()
        self._timer.start(30)

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _advance(self) -> None:
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(120, 120, 120))
        pen.setWidth(3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        rect = self.rect().adjusted(4, 4, -4, -4)
        painter.translate(rect.center())
        painter.rotate(self._angle)
        painter.translate(-rect.center())
        painter.drawArc(rect, 0, 270 * 16)
        painter.end()


class PreviewPanel(QWidget):
    open_requested = Signal()
    file_dropped = Signal(str)
    # Direct manipulation of the page boxes: (box index, handle id | "move"),
    # then the pointer's travel since the press in scene pixels, then done.
    box_drag_started = Signal(int, str)
    box_dragged = Signal(float, float)
    box_drag_finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self._loaded = False
        self._zoom = 1.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.drop_hint = _ClickableLabel("Drop a PDF here, or click to open…")
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hint.setStyleSheet("color: #888; font-size: 16px;")
        self.drop_hint.clicked.connect(self.open_requested)
        layout.addWidget(self.drop_hint, 1)

        self.scene = QGraphicsScene(self)
        self.pixmap_item = QGraphicsPixmapItem()
        self.scene.addItem(self.pixmap_item)
        self._live_item = _LiveSheetItem()
        self._live_item.setVisible(False)
        self.scene.addItem(self._live_item)
        self.view = QGraphicsView(self.scene)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        # QGraphicsView accepts drops by default and hands them to the (empty)
        # scene, which rejects them -- so a PDF dropped onto an already-loaded
        # preview would be refused. Opt out so drops reach this panel instead.
        self.view.setAcceptDrops(False)
        self.view.viewport().setAcceptDrops(False)
        self.view.setVisible(False)
        layout.addWidget(self.view, 1)

        self._margin_guide_items: list[QGraphicsRectItem] = []
        self._sheet_outline_item: QGraphicsRectItem | None = None
        self._page_box_items: list[_PageBoxItem] = []
        self._spinner = _Spinner(self.view.viewport())

        toolbar = QHBoxLayout()
        self.prev_btn = QPushButton("◀︎")
        self.next_btn = QPushButton("▶︎")
        self.zoom_out_btn = QPushButton("−")
        self.zoom_fit_btn = QPushButton("Fit")
        self.zoom_in_btn = QPushButton("+")
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(45)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.undo_btn = QPushButton()
        self.redo_btn = QPushButton()
        for btn in (
            self.prev_btn,
            self.next_btn,
            self.zoom_out_btn,
            self.zoom_fit_btn,
            self.zoom_in_btn,
            self.undo_btn,
            self.redo_btn,
        ):
            btn.setFixedWidth(48)
        self.prev_btn.setEnabled(False)  # enabled once multi-sheet navigation is wired up
        self.next_btn.setEnabled(False)
        self._set_undo_redo_icons()

        toolbar.addStretch(1)
        toolbar.addWidget(self.prev_btn)
        toolbar.addWidget(self.next_btn)
        toolbar.addSpacing(BUTTON_GAP_PX)
        toolbar.addWidget(self.zoom_out_btn)
        toolbar.addWidget(self.zoom_fit_btn)
        toolbar.addWidget(self.zoom_in_btn)
        toolbar.addWidget(self.zoom_label)
        toolbar.addSpacing(LARGE_GAP_PX)
        toolbar.addWidget(self.undo_btn)
        toolbar.addWidget(self.redo_btn)
        toolbar.addStretch(1)
        self.toolbar_widget = QWidget()
        self.toolbar_widget.setLayout(toolbar)
        self.toolbar_widget.setVisible(False)
        layout.addWidget(self.toolbar_widget)

        self.zoom_out_btn.clicked.connect(lambda: self._apply_zoom(self._zoom / ZOOM_STEP))
        self.zoom_in_btn.clicked.connect(lambda: self._apply_zoom(self._zoom * ZOOM_STEP))
        self.zoom_fit_btn.clicked.connect(self._zoom_to_fit)

        app = QApplication.instance()
        if app is not None:
            app.paletteChanged.connect(self._set_undo_redo_icons)

    def _set_undo_redo_icons(self, *_args) -> None:
        undo_icon = themed_sf_symbol_icon("arrow.uturn.backward")
        redo_icon = themed_sf_symbol_icon("arrow.uturn.forward")
        self.undo_btn.setIcon(undo_icon) if undo_icon is not None else self.undo_btn.setText("Undo")
        self.redo_btn.setIcon(redo_icon) if redo_icon is not None else self.redo_btn.setText("Redo")

    def set_undo_redo_enabled(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_btn.setEnabled(can_undo)
        self.redo_btn.setEnabled(can_redo)

    # ---- drop ------------------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() and any(
            url.toLocalFile().lower().endswith(".pdf") for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                self.file_dropped.emit(path)
                break

    # ---- content -----------------------------------------------------

    def load_pixmap(self, pixmap: QPixmap) -> None:
        """A fresh file was opened (or replaced): show it and reset to
        fit-to-page. Use `update_pixmap` instead for a live recompute that
        should preserve the current zoom/pan."""
        self._loaded = True
        self._set_pixmap(pixmap)
        self.drop_hint.setVisible(False)
        self.view.setVisible(True)
        self.toolbar_widget.setVisible(True)
        self._zoom_to_fit()

    def update_pixmap(self, pixmap: QPixmap) -> None:
        """The composition changed (a slider moved, etc.) — swap the image
        without touching the view's zoom/scroll position."""
        if not self._loaded:
            self.load_pixmap(pixmap)
            return
        self._set_pixmap(pixmap)

    def _set_pixmap(self, pixmap: QPixmap) -> None:
        self.pixmap_item.setPixmap(pixmap)
        self.scene.setSceneRect(QRectF(pixmap.rect()))

    def clear(self) -> None:
        self._loaded = False
        self.pixmap_item.setPixmap(QPixmap())
        self.set_live_layers(None)
        self.set_margin_guides([])
        self.set_sheet_outline(None)
        self.set_page_boxes([])
        self.drop_hint.setVisible(True)
        self.view.setVisible(False)
        self.toolbar_widget.setVisible(False)

    def set_live_layers(self, layers: list[LiveLayer] | None) -> None:
        """Cover the composed sheet with movable page images during a drag;
        `None` shows the composed sheet again."""
        self._live_item.setVisible(layers is not None)
        self._live_item.set_content(QRectF(self.pixmap_item.pixmap().rect()), layers or [])

    # ---- always-on composed-sheet outline -------------------------------

    def set_sheet_outline(self, rect: QRectF | None) -> None:
        """Draws a thin, always-on neutral outline at `rect` (the full
        composed-sheet extent, in the same pixel space as the current
        pixmap) so the physical page boundary stays legible regardless of
        the preview's own zoom/pan -- distinct from the opt-in print-safe
        margin guide. `None` hides it (no document loaded)."""
        if self._sheet_outline_item is not None:
            self.scene.removeItem(self._sheet_outline_item)
            self._sheet_outline_item = None
        if rect is None:
            return
        pen = QPen(SHEET_OUTLINE_COLOR)
        pen.setWidth(1)
        pen.setCosmetic(True)  # constant on-screen width regardless of zoom
        item = self.scene.addRect(rect, pen)
        item.setZValue(5)  # above the pixmap, below the margin guide (10)
        self._sheet_outline_item = item

    # ---- print-safe-margin guide overlay ------------------------------

    def set_margin_guides(self, rects: list[QRectF]) -> None:
        """Draw cyan, unfilled guide boxes at `rects` (in the same pixel
        coordinate space as the current pixmap) on top of the preview.
        This is purely a view aid -- never part of the composed PDF."""
        for item in self._margin_guide_items:
            self.scene.removeItem(item)
        self._margin_guide_items = []
        pen = QPen(MARGIN_GUIDE_COLOR)
        pen.setWidth(2)
        pen.setCosmetic(True)  # constant on-screen width regardless of zoom
        for rect in rects:
            item = self.scene.addRect(rect, pen)
            item.setZValue(10)
            self._margin_guide_items.append(item)

    # ---- draggable page boxes ---------------------------------------------

    def set_page_boxes(self, boxes: list[tuple[QRectF, bool]]) -> None:
        """One dashed, draggable box per page, as (rect in pixmap pixels,
        croppable). Existing items are reused so that a box being dragged
        survives the updates its own drag triggers."""
        while len(self._page_box_items) > len(boxes):
            self.scene.removeItem(self._page_box_items.pop())
        for i, (rect, can_crop) in enumerate(boxes):
            if i == len(self._page_box_items):
                item = _PageBoxItem(self, i)
                self.scene.addItem(item)
                self._page_box_items.append(item)
            self._page_box_items[i].set_geometry(rect, can_crop)

    # ---- busy indicator ------------------------------------------------

    def show_spinner(self) -> None:
        self._spinner.start()

    def hide_spinner(self) -> None:
        self._spinner.stop()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._center_spinner()

    def _center_spinner(self) -> None:
        vp = self.view.viewport()
        x = (vp.width() - self._spinner.width()) // 2
        y = (vp.height() - self._spinner.height()) // 2
        self._spinner.move(max(0, x), max(0, y))

    # ---- zoom --------------------------------------------------------

    def _apply_zoom(self, zoom: float) -> None:
        if self.pixmap_item.pixmap().isNull():
            return
        self._zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        transform = QTransform()
        transform.scale(self._zoom, self._zoom)
        self.view.setTransform(transform)
        self.zoom_label.setText(f"{round(self._zoom * 100)}%")

    def _zoom_to_fit(self) -> None:
        if self.pixmap_item.pixmap().isNull():
            return
        self.view.fitInView(self.pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom = self.view.transform().m11()
        self.zoom_label.setText(f"{round(self._zoom * 100)}%")
