from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QWidget

from pdf2up.rendering import pymupdf_pixmap_to_qpixmap


class PreviewPanel(QScrollArea):
    """Shows the composed 2-up sheets for the first few pages, side by side."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        container = QWidget()
        self._layout = QHBoxLayout(container)
        self.setWidget(container)

    def show_pixmaps(self, pixmaps) -> None:
        while self._layout.count():
            child = self._layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()
        for pix in pixmaps:
            label = QLabel()
            label.setPixmap(pymupdf_pixmap_to_qpixmap(pix))
            self._layout.addWidget(label)
