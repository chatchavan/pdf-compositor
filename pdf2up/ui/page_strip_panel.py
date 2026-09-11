"""Bottom page-strip: thumbnails + a 4-row/5-button action column, driving
the real `pdf2up.engine.WorkingDocument`.

Undo/redo is NOT owned here — MainWindow's UndoManager spans both page-list
edits and settings changes, so this panel just exposes `undo_btn`/`redo_btn`
as plain buttons (MainWindow wires their clicks) and emits `before_mutation`
right before each edit so MainWindow can snapshot the pre-change state.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import PageItem, WorkingDocument
from pdf2up.rendering import pymupdf_pixmap_to_qpixmap
from pdf2up.ui.sf_symbols import sf_symbol_pixmap, themed_sf_symbol_icon

OVERLAY_DIM_ALPHA = 130  # whiten the thumbnail a bit so the eye.slash overlay reads clearly
THUMBNAIL_DPI = 36
THUMB_SIZE = QSize(70, 96)
ITEM_ID_ROLE = Qt.ItemDataRole.UserRole


def _overlay_hidden(base: QPixmap) -> QPixmap:
    """Dim `base` slightly and draw the eye.slash symbol centered on top,
    preserving the original thumbnail (and its proportions) underneath."""
    result = QPixmap(base.size())
    result.setDevicePixelRatio(base.devicePixelRatio())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawPixmap(0, 0, base)
    painter.fillRect(result.rect(), QColor(255, 255, 255, OVERLAY_DIM_ALPHA))
    # Fixed dark tint (not theme-adaptive): this sits on a whitened page
    # thumbnail, not on app chrome, so it needs to stay legible against a
    # light background regardless of the app's light/dark mode.
    overlay_size = int(min(base.width(), base.height()) * 0.5)
    overlay = sf_symbol_pixmap("eye.slash", point_size=max(1, overlay_size // 2))
    if overlay is not None:
        x = (base.width() - overlay.width()) // 2
        y = (base.height() - overlay.height()) // 2
        painter.drawPixmap(x, y, overlay)
    painter.end()
    return result


class _ReorderableList(QListWidget):
    """QListWidget whose internal drag-reorder tells the panel to snapshot
    (for undo) before the drop, then resyncs the panel's item order after."""

    def __init__(self, panel: "PageStripPanel") -> None:
        super().__init__()
        self._panel = panel

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._panel.before_mutation.emit()
        super().dropEvent(event)
        self._panel._sync_order_from_widget()


class PageStripPanel(QWidget):
    changed = Signal()  # page list content changed -> preview should update
    before_mutation = Signal()  # about to mutate working.items -> caller should snapshot for undo

    def __init__(self) -> None:
        super().__init__()
        self._working: WorkingDocument | None = None
        self._thumbnail_cache: dict[int, QPixmap] = {}  # source_index -> rendered thumbnail

        outer = QHBoxLayout(self)

        self.list_widget = _ReorderableList(self)
        self.list_widget.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_widget.setFlow(QListWidget.Flow.LeftToRight)
        self.list_widget.setWrapping(False)
        self.list_widget.setMovement(QListWidget.Movement.Snap)
        self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.setIconSize(THUMB_SIZE)
        self.list_widget.setSpacing(8)
        outer.addWidget(self.list_widget, 1)

        button_col = QVBoxLayout()
        self.insert_btn = QPushButton("+")
        self.action_btn = QPushButton()
        undo_redo_row = QHBoxLayout()
        self.undo_btn = QPushButton()
        self.redo_btn = QPushButton()
        undo_redo_row.addWidget(self.undo_btn)
        undo_redo_row.addWidget(self.redo_btn)
        self.reset_btn = QPushButton("Reset")

        # Cap every button's width at whatever "Reset" naturally needs —
        # the widest label in this column — instead of a large fixed guess.
        target_width = self.reset_btn.sizeHint().width()
        for btn in (self.insert_btn, self.action_btn, self.reset_btn):
            btn.setFixedWidth(target_width)
        half_width = (target_width - undo_redo_row.spacing()) // 2
        self.undo_btn.setFixedWidth(half_width)
        self.redo_btn.setFixedWidth(half_width)

        self._set_undo_redo_icons()

        button_col.addWidget(self.insert_btn)
        button_col.addWidget(self.action_btn)
        button_col.addLayout(undo_redo_row)
        button_col.addWidget(self.reset_btn)
        button_col.addStretch(1)
        outer.addLayout(button_col)

        self.list_widget.itemSelectionChanged.connect(self._update_action_button)
        self.insert_btn.clicked.connect(self._on_insert)
        self.action_btn.clicked.connect(self._on_action)
        self.reset_btn.clicked.connect(self._on_reset)
        # NOTE: undo_btn/redo_btn are intentionally not connected here —
        # MainWindow wires them to its UndoManager.

        app = QApplication.instance()
        if app is not None:
            app.paletteChanged.connect(self._on_palette_changed)

        self._update_action_button()

    def _set_undo_redo_icons(self) -> None:
        undo_icon = themed_sf_symbol_icon("arrow.uturn.backward")
        redo_icon = themed_sf_symbol_icon("arrow.uturn.forward")
        self.undo_btn.setIcon(undo_icon) if undo_icon is not None else self.undo_btn.setText("Undo")
        self.redo_btn.setIcon(redo_icon) if redo_icon is not None else self.redo_btn.setText("Redo")

    def _on_palette_changed(self, *_args) -> None:
        self._set_undo_redo_icons()
        self.refresh()

    def set_undo_redo_enabled(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_btn.setEnabled(can_undo)
        self.redo_btn.setEnabled(can_redo)

    # ---- data plumbing --------------------------------------------------

    def set_working(self, working: WorkingDocument) -> None:
        self._working = working
        self._thumbnail_cache = {
            i: pymupdf_pixmap_to_qpixmap(working.source_page_by_index(i).get_pixmap(dpi=THUMBNAIL_DPI))
            for i in range(working.source_page_count)
        }
        self.refresh()

    def _thumbnail_for(self, item: PageItem) -> QPixmap:
        if item.kind == "source" and item.source_index in self._thumbnail_cache:
            return self._thumbnail_cache[item.source_index]
        blank = QPixmap(THUMB_SIZE)
        blank.fill(QColor("white"))
        return blank

    def _selected_positions(self) -> list[int]:
        return sorted(index.row() for index in self.list_widget.selectedIndexes())

    def refresh(self) -> None:
        if self._working is None:
            return
        selected_ids = {id(self._working.items[row]) for row in self._selected_positions()}
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for item in self._working.items:
            list_item = QListWidgetItem()
            base_pix = self._thumbnail_for(item)
            if item.kind == "source":
                list_item.setText("" if item.hidden else str(item.source_index + 1))
            else:
                list_item.setText("")
            if item.hidden:
                list_item.setIcon(QIcon(_overlay_hidden(base_pix)))
                list_item.setBackground(QColor("#c9c9c9"))
            else:
                list_item.setIcon(QIcon(base_pix))
            list_item.setData(ITEM_ID_ROLE, id(item))
            self.list_widget.addItem(list_item)
        self.list_widget.blockSignals(False)
        for row in range(self.list_widget.count()):
            list_item = self.list_widget.item(row)
            if list_item.data(ITEM_ID_ROLE) in selected_ids:
                list_item.setSelected(True)
        self._update_action_button()
        self.changed.emit()

    def _sync_order_from_widget(self) -> None:
        assert self._working is not None
        by_id = {id(item): item for item in self._working.items}
        new_order = [by_id[self.list_widget.item(row).data(ITEM_ID_ROLE)] for row in range(self.list_widget.count())]
        self._working.items = new_order
        self.refresh()

    # ---- button logic -----------------------------------------------------

    def _update_action_button(self) -> None:
        positions = self._selected_positions()
        self.action_btn.setIcon(QIcon())
        self.action_btn.setText("")
        if not positions or self._working is None:
            self.action_btn.setEnabled(False)
            return
        self.action_btn.setEnabled(True)
        anchor = self._working.items[positions[-1]]  # most recently added to the selection
        if anchor.kind == "blank":
            self.action_btn.setText("−")  # "-"
            return
        if anchor.hidden:
            icon = themed_sf_symbol_icon("eye")
            self.action_btn.setIcon(icon) if icon is not None else self.action_btn.setText("Unhide")
            return
        icon = themed_sf_symbol_icon("eye.slash")
        self.action_btn.setIcon(icon) if icon is not None else self.action_btn.setText("Hide")

    def _on_insert(self) -> None:
        positions = self._selected_positions()
        if not positions or self._working is None:
            return
        self.before_mutation.emit()
        self._working.insert_blank_before(positions[0])
        self.refresh()

    def _on_action(self) -> None:
        positions = self._selected_positions()
        if not positions or self._working is None:
            return
        self.before_mutation.emit()
        for pos in sorted(positions, reverse=True):
            item = self._working.items[pos]
            if item.kind == "blank":
                self._working.delete_at(pos)
            else:
                item.hidden = not item.hidden
        self.refresh()

    def _on_reset(self) -> None:
        if self._working is None:
            return
        self.before_mutation.emit()
        self._working.reset()
        self.refresh()
