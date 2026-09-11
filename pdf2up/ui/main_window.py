from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMainWindow, QMessageBox, QVBoxLayout, QWidget

from pdf2up.engine import WorkingDocument, compose, default_output_orientation
from pdf2up.rendering import pymupdf_pixmap_to_qpixmap
from pdf2up.ui.controls_panel import ControlsPanel
from pdf2up.ui.page_strip_panel import MockPageItem, PageStripPanel
from pdf2up.ui.preview_panel import PreviewPanel

PREVIEW_PAGE_LIMIT = 4  # first 4 source pages -> up to 2 composed sheets
THUMBNAIL_DPI = 36


class MainWindow(QMainWindow):
    """Note: the page strip (bottom) is currently a self-contained visual
    mock (see page_strip_panel.py) — its delete/hide/reorder/undo actions do
    not yet affect the real WorkingDocument or the preview. Wiring that up
    is WP10.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PDF 2-up")
        self.resize(1280, 860)

        self.working: WorkingDocument | None = None

        central = QWidget()
        root = QVBoxLayout(central)

        top = QHBoxLayout()
        self.preview = PreviewPanel()
        top.addWidget(self.preview, 1)

        self.controls = ControlsPanel()
        self.controls.setMinimumWidth(280)
        top.addWidget(self.controls, 0)
        root.addLayout(top, 1)

        self.page_strip = PageStripPanel()
        self.page_strip.setFixedHeight(170)
        root.addWidget(self.page_strip, 0)

        self.setCentralWidget(central)

        self.preview.open_requested.connect(self._open_dialog)
        self.preview.file_dropped.connect(self._load)
        self.controls.changed.connect(self._update_preview_live)
        self.controls.save_clicked.connect(self._save_dialog)

    def _open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", "", "PDF files (*.pdf)")
        if path:
            self._load(path)

    def _load(self, path: str) -> None:
        if self.working is not None:
            self.working.close()
        self.working = WorkingDocument(path)

        source_orientation = self.working.detect_source_orientation()
        self.controls.blockSignals(True)  # avoid a redundant live-preview render before load_pixmap below
        self.controls.set_orientation(default_output_orientation(source_orientation))
        self.controls.blockSignals(False)

        mock_items = []
        for i, item in enumerate(self.working.items):
            pix = pymupdf_pixmap_to_qpixmap(self.working.source_page(item).get_pixmap(dpi=THUMBNAIL_DPI))
            mock_items.append(MockPageItem(kind="content", number=i + 1, pixmap=pix))
        self.page_strip.set_items(mock_items)

        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=PREVIEW_PAGE_LIMIT)
        preview_pixmap = pymupdf_pixmap_to_qpixmap(out[0].get_pixmap(dpi=120))
        out.close()
        self.preview.load_pixmap(preview_pixmap)

    def _update_preview_live(self) -> None:
        """A control changed (zoom/gap/offset/sheet-size/orientation) —
        recompute and swap the preview image without resetting the user's
        current zoom/pan in the preview pane."""
        if self.working is None:
            return
        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=PREVIEW_PAGE_LIMIT)
        preview_pixmap = pymupdf_pixmap_to_qpixmap(out[0].get_pixmap(dpi=120))
        out.close()
        self.preview.update_pixmap(preview_pixmap)

    def _save_dialog(self) -> None:
        if self.working is None:
            QMessageBox.information(self, "No PDF loaded", "Open a PDF first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save 2-up PDF", "", "PDF files (*.pdf)")
        if not path:
            return
        self.save_to(path)

    def save_to(self, path: str) -> None:
        assert self.working is not None
        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=None)
        out.save(path)
        out.close()
