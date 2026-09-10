from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import WorkingDocument, compose
from pdf2up.rendering import render_doc_pixmaps
from pdf2up.ui.controls_panel import ControlsPanel
from pdf2up.ui.page_list_panel import PageListPanel
from pdf2up.ui.preview_panel import PreviewPanel

PREVIEW_PAGE_LIMIT = 4  # first 4 source pages -> up to 2 composed sheets


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PDF 2-up")
        self.resize(1200, 800)
        self.setAcceptDrops(True)

        self.working: WorkingDocument | None = None

        central = QWidget()
        root = QHBoxLayout(central)

        self.page_list = PageListPanel()
        self.page_list.setMinimumWidth(220)
        root.addWidget(self.page_list, 0)

        center = QVBoxLayout()
        self.drop_label = QLabel("Drop a PDF here, or click Open…")
        self.drop_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.open_button = QPushButton("Open PDF…")
        center.addWidget(self.drop_label)
        center.addWidget(self.open_button)
        self.preview = PreviewPanel()
        center.addWidget(self.preview, 1)
        root.addLayout(center, 1)

        self.controls = ControlsPanel()
        self.controls.setMinimumWidth(280)
        root.addWidget(self.controls, 0)

        self.setCentralWidget(central)

        self.open_button.clicked.connect(self._open_dialog)
        self.controls.changed.connect(self._update_preview)
        self.controls.save_clicked.connect(self._save_dialog)
        self.page_list.changed.connect(self._update_preview)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and any(
            url.toLocalFile().lower().endswith(".pdf") for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                self._load(path)
                break

    def _open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", "", "PDF files (*.pdf)")
        if path:
            self._load(path)

    def _load(self, path: str) -> None:
        if self.working is not None:
            self.working.close()
        self.working = WorkingDocument(path)
        self.drop_label.setText(Path(path).name)
        self.page_list.set_working(self.working)
        self._update_preview()

    def _update_preview(self) -> None:
        if self.working is None:
            return
        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=PREVIEW_PAGE_LIMIT)
        pixmaps = render_doc_pixmaps(out, dpi=100)
        self.preview.show_pixmaps(pixmaps)
        out.close()

    def _save_dialog(self) -> None:
        if self.working is None:
            QMessageBox.information(self, "No PDF loaded", "Open a PDF first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save 2-up PDF", "", "PDF files (*.pdf)")
        if not path:
            return
        self.save_to(path)

    def save_to(self, path: str) -> None:
        """Compose the full document (not just the preview) and write it out."""
        assert self.working is not None
        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=None)
        out.save(path)
        out.close()
