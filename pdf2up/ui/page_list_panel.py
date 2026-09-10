from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import WorkingDocument
from pdf2up.rendering import pymupdf_pixmap_to_qpixmap, render_page_pixmap

THUMBNAIL_DPI = 36


class PageListPanel(QWidget):
    """Shows the working page sequence and lets the user delete a page or
    insert a blank page before/after it. Edits are immediate and
    non-destructive to the source file; `reset()` restores the original order.
    """

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._working: WorkingDocument | None = None

        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(50, 70))
        layout.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        self.delete_btn = QPushButton("Delete")
        self.insert_before_btn = QPushButton("Insert blank before")
        self.insert_after_btn = QPushButton("Insert blank after")
        btn_row.addWidget(self.delete_btn)
        layout.addLayout(btn_row)
        layout.addWidget(self.insert_before_btn)
        layout.addWidget(self.insert_after_btn)

        self.reset_btn = QPushButton("Reset to original")
        layout.addWidget(self.reset_btn)

        self.delete_btn.clicked.connect(self._on_delete)
        self.insert_before_btn.clicked.connect(self._on_insert_before)
        self.insert_after_btn.clicked.connect(self._on_insert_after)
        self.reset_btn.clicked.connect(self._on_reset)

    def set_working(self, working: WorkingDocument) -> None:
        self._working = working
        self.refresh()

    def refresh(self) -> None:
        selected = self.list_widget.currentRow()
        self.list_widget.clear()
        if self._working is None:
            return
        for i, item in enumerate(self._working.items):
            label = f"{i + 1}. " + (
                "Blank page" if item.kind == "blank" else f"Page {item.source_index + 1}"
            )
            list_item = QListWidgetItem(label)
            pix = render_page_pixmap(self._working, item, dpi=THUMBNAIL_DPI)
            list_item.setIcon(QIcon(pymupdf_pixmap_to_qpixmap(pix)))
            self.list_widget.addItem(list_item)
        if 0 <= selected < self.list_widget.count():
            self.list_widget.setCurrentRow(selected)

    def _selected_position(self) -> int | None:
        row = self.list_widget.currentRow()
        return row if row >= 0 else None

    def _on_delete(self) -> None:
        pos = self._selected_position()
        if pos is None or self._working is None:
            return
        self._working.delete_at(pos)
        self.refresh()
        self.changed.emit()

    def _on_insert_before(self) -> None:
        pos = self._selected_position()
        if pos is None or self._working is None:
            return
        self._working.insert_blank_before(pos)
        self.refresh()
        self.changed.emit()

    def _on_insert_after(self) -> None:
        pos = self._selected_position()
        if pos is None or self._working is None:
            return
        self._working.insert_blank_after(pos)
        self.refresh()
        self.changed.emit()

    def _on_reset(self) -> None:
        if self._working is None:
            return
        self._working.reset()
        self.refresh()
        self.changed.emit()
