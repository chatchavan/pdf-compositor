"""Bottom page-strip: thumbnails + a small action-button column plus a
right-click rotate menu, driving the real `pdf2up.engine.WorkingDocument`.

Undo/redo is NOT owned here — MainWindow's UndoManager spans both page-list
edits and settings changes; this panel just emits `before_mutation` right
before each edit so MainWindow can snapshot the pre-change state, and
exposes `set_undo_redo_enabled` for MainWindow to report stack state back
(the buttons themselves now live in the preview toolbar, not here).

Drag-to-reorder is fully custom (not Qt's built-in InternalMove, which is
unreliable in IconMode/horizontal-flow lists and tends to just append to
the end instead of inserting at the drop point): `_ReorderableList` tracks
the drop position itself, paints a blue insertion-line indicator, and hands
the (dragged rows, drop index) back to the panel to reorder `working.items`
directly.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import PageItem, WorkingDocument
from pdf2up.rendering import pymupdf_pixmap_to_qpixmap
from pdf2up.ui.sf_symbols import sf_symbol_pixmap, themed_sf_symbol_icon

log = logging.getLogger(__name__)

OVERLAY_DIM_ALPHA = 130  # whiten the thumbnail a bit so the eye.slash overlay reads clearly
OVERLAY_SIZE_FRACTION = 0.85  # eye.slash overlay diameter, as a fraction of the thumbnail's shorter side
THUMBNAIL_DPI = 36
THUMB_SIZE = QSize(70, 96)
ICON_DEVICE_SCALE = 2  # render icons at 2x THUMB_SIZE for a crisp downscale (retina-style)
BUTTON_WIDTH = 60
ITEM_ID_ROLE = Qt.ItemDataRole.UserRole
DROP_INDICATOR_COLOR = QColor("#2979ff")


def _scale_for_display(pixmap: QPixmap) -> QPixmap:
    """Smooth-scale down to a size appropriate for THUMB_SIZE display (at
    ICON_DEVICE_SCALE for sharpness) *before* any overlay is drawn on top —
    otherwise fine detail like the eye.slash glyph gets lost when Qt's own
    icon scaling later shrinks a much-larger composited pixmap down to fit
    THUMB_SIZE. Deliberately does NOT set a devicePixelRatio on the result:
    QListWidget scales any higher-resolution pixmap down to iconSize just
    fine on its own, and keeping this a plain 1:1 pixel image means all the
    later pixel-arithmetic in _overlay_hidden (which centers the eye.slash
    glyph using plain width()/height()) stays in one consistent coordinate
    space instead of mixing logical and physical pixels."""
    target = THUMB_SIZE * ICON_DEVICE_SCALE
    return pixmap.scaled(target, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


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
    overlay_diameter = int(min(base.width(), base.height()) * OVERLAY_SIZE_FRACTION)
    overlay = sf_symbol_pixmap("eye.slash", point_size=max(1, overlay_diameter))
    if overlay is not None:
        x = (base.width() - overlay.width()) // 2
        y = (base.height() - overlay.height()) // 2
        painter.drawPixmap(x, y, overlay)
    painter.end()
    return result


class _ReorderableList(QListWidget):
    """Custom drag-to-reorder: tracks the insertion point itself (drawing a
    blue line) and reports (dragged rows, drop index) to the panel instead
    of relying on QListWidget's own InternalMove handling."""

    def __init__(self, panel: "PageStripPanel") -> None:
        super().__init__()
        self._panel = panel
        self._drop_index: int | None = None
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setAcceptDrops(True)

    def _index_for_x(self, x: int) -> int:
        for row in range(self.count()):
            rect = self.visualItemRect(self.item(row))
            if x < rect.center().x():
                return row
        return self.count()

    def _indicator_x(self, index: int) -> int:
        if self.count() == 0:
            return 4
        if index >= self.count():
            return self.visualItemRect(self.item(self.count() - 1)).right() + 4
        return self.visualItemRect(self.item(index)).left() - 4

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.source() is self:
            log.debug("page-strip drag: enter")
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.source() is not self:
            event.ignore()
            return
        x = int(event.position().x())
        self._drop_index = self._index_for_x(x)
        self.viewport().update()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        log.debug("page-strip drag: leave (no drop)")
        self._drop_index = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.source() is not self or self._drop_index is None:
            log.debug("page-strip drag: drop ignored (source=%s, drop_index=%s)", event.source(), self._drop_index)
            event.ignore()
            self._drop_index = None
            self.viewport().update()
            return
        dragged_rows = sorted(index.row() for index in self.selectedIndexes())
        drop_index = self._drop_index
        log.debug("page-strip drag: drop dragged_rows=%s drop_index=%s", dragged_rows, drop_index)
        self._drop_index = None
        self.viewport().update()
        event.acceptProposedAction()
        self._panel._reorder_via_drag(dragged_rows, drop_index)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        if self._drop_index is None:
            return
        painter = QPainter(self.viewport())
        pen = QPen(DROP_INDICATOR_COLOR)
        pen.setWidth(3)
        painter.setPen(pen)
        x = self._indicator_x(self._drop_index)
        painter.drawLine(x, 4, x, self.viewport().height() - 4)
        painter.end()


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
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.setIconSize(THUMB_SIZE)
        self.list_widget.setSpacing(8)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        outer.addWidget(self.list_widget, 1)

        button_col = QVBoxLayout()
        self.insert_btn = QPushButton("+")
        self.action_btn = QPushButton()
        for btn in (self.insert_btn, self.action_btn):
            btn.setFixedWidth(BUTTON_WIDTH)
        button_col.addWidget(self.insert_btn)
        button_col.addWidget(self.action_btn)
        button_col.addStretch(1)
        outer.addLayout(button_col)

        self.list_widget.itemSelectionChanged.connect(self._update_action_button)
        self.list_widget.customContextMenuRequested.connect(self._on_context_menu)
        self.insert_btn.clicked.connect(self._on_insert)
        self.action_btn.clicked.connect(self._on_action)

        app = QApplication.instance()
        if app is not None:
            app.paletteChanged.connect(self._on_palette_changed)

        self._update_action_button()

    def _on_palette_changed(self, *_args) -> None:
        self.refresh()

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
            pixmap = self._thumbnail_cache[item.source_index]
        else:
            pixmap = QPixmap(THUMB_SIZE)
            pixmap.fill(QColor("white"))
        if item.rotation:
            pixmap = pixmap.transformed(QTransform().rotate(item.rotation), Qt.TransformationMode.SmoothTransformation)
        return _scale_for_display(pixmap)

    def _selected_positions(self) -> list[int]:
        return sorted(index.row() for index in self.list_widget.selectedIndexes())

    def refresh(self) -> None:
        if self._working is None:
            return
        # Defensive: the widget's own selection can be stale relative to
        # working.items right up until this rebuild (e.g. right after an
        # external reset), so ignore any now out-of-range rows.
        valid_count = len(self._working.items)
        selected_ids = {
            id(self._working.items[row]) for row in self._selected_positions() if row < valid_count
        }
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

    def _reorder_via_drag(self, dragged_rows: list[int], drop_index: int) -> None:
        if self._working is None or not dragged_rows:
            return
        self.before_mutation.emit()
        items = self._working.items
        dragged_set = set(dragged_rows)
        dragged_items = [items[r] for r in dragged_rows]
        remaining = [it for i, it in enumerate(items) if i not in dragged_set]
        removed_before = sum(1 for r in dragged_rows if r < drop_index)
        insert_at = max(0, min(drop_index - removed_before, len(remaining)))
        log.debug(
            "page-strip reorder: dragged_rows=%s drop_index=%s -> insert_at=%s (remaining=%d)",
            dragged_rows,
            drop_index,
            insert_at,
            len(remaining),
        )
        self._working.items = remaining[:insert_at] + dragged_items + remaining[insert_at:]
        self.refresh()

    # ---- button / menu logic -----------------------------------------------------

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

    def _on_context_menu(self, pos) -> None:
        if self._working is None:
            return
        clicked_item = self.list_widget.itemAt(pos)
        if clicked_item is not None and clicked_item not in self.list_widget.selectedItems():
            self.list_widget.setCurrentItem(clicked_item)
        if not self._selected_positions():
            return
        menu = QMenu(self)
        rotate_left_action = menu.addAction("Rotate Left")
        rotate_right_action = menu.addAction("Rotate Right")
        chosen = menu.exec(self.list_widget.mapToGlobal(pos))
        if chosen is rotate_left_action:
            self._on_rotate(-90)
        elif chosen is rotate_right_action:
            self._on_rotate(90)

    def _on_rotate(self, delta_degrees: int) -> None:
        positions = self._selected_positions()
        if not positions or self._working is None:
            return
        self.before_mutation.emit()
        for pos in positions:
            self._working.rotate_at(pos, delta_degrees)
        self.refresh()
