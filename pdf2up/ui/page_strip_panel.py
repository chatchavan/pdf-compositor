"""Bottom page-strip mock: thumbnails + a 4-row/5-button action column.

This is a self-contained visual mock with its own tiny undo/redo stack — it
does not touch `pdf2up.engine.WorkingDocument`. Wiring these interactions to
the real engine (so delete/hide/reorder actually affect composition) is WP10.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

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

from pdf2up.ui.sf_symbols import sf_symbol_pixmap, themed_sf_symbol_icon

OVERLAY_DIM_ALPHA = 130  # whiten the thumbnail a bit so the eye.slash overlay reads clearly

THUMB_SIZE = QSize(70, 96)
ITEM_ID_ROLE = Qt.ItemDataRole.UserRole


@dataclass
class MockPageItem:
    kind: str  # "content" | "blank"
    number: int | None  # original source page number (content items only)
    pixmap: QPixmap | None  # rendered thumbnail; None for blank items
    hidden: bool = False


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
    """QListWidget whose internal drag-reorder snapshots the panel's undo
    stack before the drop, then resyncs the panel's item order after."""

    def __init__(self, panel: "PageStripPanel") -> None:
        super().__init__()
        self._panel = panel

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._panel._snapshot()
        super().dropEvent(event)
        self._panel._sync_order_from_widget()


class PageStripPanel(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.items: list[MockPageItem] = []
        self._original_items: list[MockPageItem] = []
        self._undo_stack: list[list[MockPageItem]] = []
        self._redo_stack: list[list[MockPageItem]] = []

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
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn.clicked.connect(self.redo)
        self.reset_btn.clicked.connect(self.reset)

        app = QApplication.instance()
        if app is not None:
            app.paletteChanged.connect(self._on_palette_changed)

        self._update_action_button()
        self._update_undo_redo_enabled()

    def _set_undo_redo_icons(self) -> None:
        undo_icon = themed_sf_symbol_icon("arrow.uturn.backward")
        redo_icon = themed_sf_symbol_icon("arrow.uturn.forward")
        self.undo_btn.setIcon(undo_icon) if undo_icon is not None else self.undo_btn.setText("Undo")
        self.redo_btn.setIcon(redo_icon) if redo_icon is not None else self.redo_btn.setText("Redo")

    def _on_palette_changed(self, *_args) -> None:
        self._set_undo_redo_icons()
        self._refresh()

    # ---- data plumbing --------------------------------------------------

    def set_items(self, items: list[MockPageItem]) -> None:
        self.items = items
        self._original_items = [copy.copy(i) for i in items]
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._update_undo_redo_enabled()
        self._refresh()

    def _snapshot(self) -> None:
        self._undo_stack.append([copy.copy(i) for i in self.items])
        self._redo_stack.clear()
        self._update_undo_redo_enabled()

    def _selected_positions(self) -> list[int]:
        return sorted(index.row() for index in self.list_widget.selectedIndexes())

    def _refresh(self) -> None:
        selected_ids = {id(self.items[row]) for row in self._selected_positions()}
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for item in self.items:
            list_item = QListWidgetItem()
            if item.kind == "content" and item.pixmap is not None:
                base_pix = item.pixmap
                list_item.setText("" if item.hidden else str(item.number))
            else:
                base_pix = QPixmap(THUMB_SIZE)
                base_pix.fill(QColor("white"))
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
        by_id = {id(item): item for item in self.items}
        new_order = [by_id[self.list_widget.item(row).data(ITEM_ID_ROLE)] for row in range(self.list_widget.count())]
        self.items = new_order
        self._refresh()

    # ---- button logic -----------------------------------------------------

    def _update_action_button(self) -> None:
        positions = self._selected_positions()
        self.action_btn.setIcon(QIcon())
        self.action_btn.setText("")
        if not positions:
            self.action_btn.setEnabled(False)
            return
        self.action_btn.setEnabled(True)
        anchor = self.items[positions[-1]]  # most recently added to the selection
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
        if not positions:
            return
        self._snapshot()
        self.items.insert(positions[0], MockPageItem(kind="blank", number=None, pixmap=None))
        self._refresh()

    def _on_action(self) -> None:
        positions = self._selected_positions()
        if not positions:
            return
        self._snapshot()
        for pos in sorted(positions, reverse=True):
            item = self.items[pos]
            if item.kind == "blank":
                del self.items[pos]
            else:
                item.hidden = not item.hidden
        self._refresh()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append([copy.copy(i) for i in self.items])
        self.items = self._undo_stack.pop()
        self._update_undo_redo_enabled()
        self._refresh()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append([copy.copy(i) for i in self.items])
        self.items = self._redo_stack.pop()
        self._update_undo_redo_enabled()
        self._refresh()

    def reset(self) -> None:
        self._snapshot()
        self.items = [copy.copy(i) for i in self._original_items]
        self._refresh()

    def _update_undo_redo_enabled(self) -> None:
        self.undo_btn.setEnabled(bool(self._undo_stack))
        self.redo_btn.setEnabled(bool(self._redo_stack))
