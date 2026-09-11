"""Center pane: drop target before a file is loaded, then a zoomable/
pannable preview of the composed output (first sheet).

Uses QGraphicsView/QGraphicsScene so that updating the displayed image
(`update_pixmap`, called whenever a control changes) never touches the
view's zoom transform or scrollbar position — only `load_pixmap` (a fresh
file) resets the view to fit-to-page. This is what keeps panning/zooming
stable across unrelated slider changes.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MIN_ZOOM = 0.05
MAX_ZOOM = 8.0
ZOOM_STEP = 1.25


class _ClickableLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.clicked.emit()
        super().mousePressEvent(event)


class PreviewPanel(QWidget):
    open_requested = Signal()
    file_dropped = Signal(str)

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
        self.view = QGraphicsView(self.scene)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setVisible(False)
        layout.addWidget(self.view, 1)

        toolbar = QHBoxLayout()
        self.zoom_out_btn = QPushButton("−")
        self.zoom_fit_btn = QPushButton("Fit")
        self.zoom_in_btn = QPushButton("+")
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(45)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for btn in (self.zoom_out_btn, self.zoom_fit_btn, self.zoom_in_btn):
            btn.setFixedWidth(48)
        toolbar.addStretch(1)
        toolbar.addWidget(self.zoom_out_btn)
        toolbar.addWidget(self.zoom_fit_btn)
        toolbar.addWidget(self.zoom_in_btn)
        toolbar.addWidget(self.zoom_label)
        toolbar.addStretch(1)
        self.toolbar_widget = QWidget()
        self.toolbar_widget.setLayout(toolbar)
        self.toolbar_widget.setVisible(False)
        layout.addWidget(self.toolbar_widget)

        self.zoom_out_btn.clicked.connect(lambda: self._apply_zoom(self._zoom / ZOOM_STEP))
        self.zoom_in_btn.clicked.connect(lambda: self._apply_zoom(self._zoom * ZOOM_STEP))
        self.zoom_fit_btn.clicked.connect(self._zoom_to_fit)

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
        self.drop_hint.setVisible(True)
        self.view.setVisible(False)
        self.toolbar_widget.setVisible(False)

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
