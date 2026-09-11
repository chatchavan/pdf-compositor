"""Center pane: drop target before a file is loaded, then a (mock) static
preview image with zoom in/out/fit controls.

This mock does NOT recompute the 2-up composition when sliders change — it
just displays whatever `set_preview_pixmap` was last given, and lets the
user zoom/pan that image without it jumping back to fit-page. Wiring live
recomposition (and fixing pan-reset properly) is WP9.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

MIN_ZOOM = 0.1
MAX_ZOOM = 4.0
ZOOM_STEP = 1.25


class PreviewPanel(QWidget):
    open_requested = Signal()
    file_dropped = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self._base_pixmap: QPixmap | None = None
        self._zoom = 1.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.drop_hint = QLabel("Drop a PDF here, or click to open…")
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hint.setStyleSheet("color: #888; font-size: 16px;")
        layout.addWidget(self.drop_hint, 1)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setWidget(self.image_label)
        self.scroll_area.setVisible(False)
        layout.addWidget(self.scroll_area, 1)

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

    # ---- open / drop ------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self.scroll_area.isVisible():
            self.open_requested.emit()
        super().mousePressEvent(event)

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

    # ---- preview content / zoom --------------------------------------

    def set_preview_pixmap(self, pixmap: QPixmap) -> None:
        self._base_pixmap = pixmap
        self.drop_hint.setVisible(False)
        self.scroll_area.setVisible(True)
        self.toolbar_widget.setVisible(True)
        self._zoom_to_fit()

    def clear(self) -> None:
        self._base_pixmap = None
        self.drop_hint.setVisible(True)
        self.scroll_area.setVisible(False)
        self.toolbar_widget.setVisible(False)

    def _apply_zoom(self, zoom: float) -> None:
        if self._base_pixmap is None:
            return
        self._zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        scaled = self._base_pixmap.scaled(
            self._base_pixmap.size() * self._zoom,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setPixmap(scaled)
        self.image_label.resize(scaled.size())
        self.zoom_label.setText(f"{round(self._zoom * 100)}%")

    def _zoom_to_fit(self) -> None:
        if self._base_pixmap is None:
            return
        viewport = self.scroll_area.viewport().size()
        pw, ph = self._base_pixmap.width(), self._base_pixmap.height()
        if pw == 0 or ph == 0 or viewport.width() == 0 or viewport.height() == 0:
            return
        fit = min(viewport.width() / pw, viewport.height() / ph)
        self._apply_zoom(fit)
