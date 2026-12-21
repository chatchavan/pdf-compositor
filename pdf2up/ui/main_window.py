import copy
import logging
from pathlib import Path

import pymupdf
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QVBoxLayout,
    QWidget,
)

from pdf2up.autosave_store import autosave_filename, cleanup_old_autosaves, default_autosave_dir
from pdf2up.engine import (
    CompositionSettings,
    PageItem,
    PageBox,
    WorkingDocument,
    compose,
    default_output_orientation,
    drag_page_box,
    fit_zoom,
    margin_guide_box,
    pane_boxes,
    sheet_outline_box,
    sheet_page_boxes,
)
from pdf2up.rendering import pymupdf_pixmap_to_qpixmap
from pdf2up.settings_store import SettingsStore
from pdf2up.ui.controls_panel import MODE_LABELS, ControlsPanel
from pdf2up.ui.manage_profiles_dialog import ManageProfilesDialog
from pdf2up.ui.native_print import print_pdf_bytes
from pdf2up.ui.page_strip_panel import PageStripPanel
from pdf2up.ui.preview_panel import PreviewPanel
from pdf2up.ui.undo_manager import UndoManager

log = logging.getLogger(__name__)

PREVIEW_RENDER_DPI = 120
LARGE_DOC_PAGE_THRESHOLD = 20  # show a busy dialog for Save above this many pages


class MainWindow(QMainWindow):
    def __init__(self, settings_store: SettingsStore | None = None) -> None:
        super().__init__()
        self.setWindowTitle("PDF Compositor")
        self.resize(1280, 860)

        self.working: WorkingDocument | None = None
        self.undo_manager = UndoManager()
        self.settings_store = settings_store if settings_store is not None else SettingsStore()
        self._last_settings: CompositionSettings = CompositionSettings()
        self._slider_dragging = False
        self._suspend_undo = False  # true while applying a snapshot or auto-refitting zoom

        self._composed: pymupdf.Document | None = None  # the full composed output, kept in sync live
        self._current_sheet_index = 0
        self._pixmap_cache: dict[int, QPixmap] = {}  # sheet index -> rendered pixmap (prefetch cache)
        # (settings, page items) as of the last explicit "Save ... PDF..." --
        # a Print that matches this exactly is skipped by the printed-but-
        # unsaved autosave, since an explicit save already covers it.
        self._last_saved_state: tuple[CompositionSettings, list[PageItem]] | None = None
        # While a page box is being dragged: the settings and boxes as they were at the press.
        self._box_drag: tuple[CompositionSettings, list[PageBox], PageBox, str] | None = None

        try:
            removed = cleanup_old_autosaves(default_autosave_dir())
            if removed:
                log.info("Removed %d stale printed-but-unsaved autosave(s)", removed)
        except OSError:
            log.warning("Couldn't clean up printed-but-unsaved autosaves", exc_info=True)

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
        self.preview.box_drag_started.connect(self._on_box_drag_started)
        self.preview.box_dragged.connect(self._on_box_dragged)
        self.preview.box_drag_finished.connect(self._on_box_drag_finished)

        self.controls.changed.connect(self._on_controls_changed)
        self.controls.layout_changed.connect(self._refit_zoom)
        self.controls.open_clicked.connect(self._open_dialog)
        self.controls.save_clicked.connect(self._save_dialog)
        self.controls.print_clicked.connect(self._print_dialog)
        # Cmd+P: window-wide, so it works whichever child widget has focus.
        print_action = QAction("Print…", self)
        print_action.setShortcut(QKeySequence.StandardKey.Print)
        print_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        print_action.triggered.connect(self._print_dialog)
        self.addAction(print_action)
        self.controls.print_button.setToolTip(f"Print… ({print_action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})")
        self.controls.zoom_slider.sliderPressed.connect(self._on_slider_pressed)
        self.controls.zoom_slider.sliderReleased.connect(self._on_slider_released)
        self.controls.gap_slider.sliderPressed.connect(self._on_slider_pressed)
        self.controls.gap_slider.sliderReleased.connect(self._on_slider_released)

        self.page_strip.changed.connect(self._update_preview_live)
        self.page_strip.before_mutation.connect(self._push_undo_snapshot)
        self.preview.undo_btn.clicked.connect(self._on_undo)
        self.preview.redo_btn.clicked.connect(self._on_redo)
        self.preview.prev_btn.clicked.connect(self._on_prev_sheet)
        self.preview.next_btn.clicked.connect(self._on_next_sheet)

        self.controls.profile_selected.connect(self._on_profile_selected)
        self.controls.profile_save_requested.connect(self._on_save_profile_requested)
        self.controls.profile_manage_requested.connect(self._on_manage_profiles_clicked)
        self.controls.margin_guide_changed.connect(self._update_margin_guides)

        self.undo_manager.changed.connect(self._update_undo_redo_buttons)
        self._update_undo_redo_buttons()

        # Restore last-used settings (if any) before any file is loaded --
        # loading a file will still auto-detect orientation and refit zoom
        # for that file's own pages on top of this baseline.
        restored = self.settings_store.load_last_used()
        if restored is not None:
            self.controls.apply_settings(restored)
            self._last_settings = copy.deepcopy(restored)
        self.controls.set_profile_names(self.settings_store.list_profile_names())

    # ---- file loading ------------------------------------------------

    def _open_dialog(self) -> None:
        start_dir = self.settings_store.last_dir("open")
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", start_dir, "PDF files (*.pdf)")
        if path:
            self.settings_store.save_last_dir("open", str(Path(path).parent))
            self._load(path)

    def open_file(self, path: str) -> None:
        """Loads a PDF handed over from outside (command line, macOS open-
        document event) and brings the window to the front."""
        self._load(path)
        self.raise_()
        self.activateWindow()

    def _load(self, path: str) -> None:
        try:
            new_working = WorkingDocument(path)
        except Exception as exc:  # pymupdf raises plain Exception/RuntimeError for bad/encrypted PDFs
            QMessageBox.critical(self, "Couldn't open PDF", f"{path}\n\n{exc}")
            return

        if self.working is not None:
            self.working.close()
        self.working = new_working
        self.undo_manager.clear()

        self._suspend_undo = True
        source_orientation = self.working.detect_source_orientation()
        self.controls.blockSignals(True)
        self.controls.set_orientation(default_output_orientation(source_orientation, self.controls.mode()))
        self.controls.blockSignals(False)
        self._refit_zoom()
        self._suspend_undo = False

        self._last_settings = copy.deepcopy(self.controls.settings())
        self._persist_last_used()
        self.page_strip.set_working(self.working)
        self._current_sheet_index = 0
        self._recompose(reset_view=True)

    # ---- live preview: full-document composition + sheet navigation ------

    def _update_preview_live(self) -> None:
        """A setting or the page list changed -- recompose the whole
        document and redisplay the current sheet, preserving pan/zoom."""
        self._recompose(reset_view=False)

    def _recompose(self, reset_view: bool, current_sheet_only: bool = False) -> None:
        """`current_sheet_only` composes just the sheets up to the current
        one: enough for a live preview while dragging a page box, and much
        cheaper on a long document. The full recompose follows on release."""
        if self.working is None:
            return
        settings = self.controls.settings()
        page_limit = None
        if current_sheet_only:
            page_limit = (self._current_sheet_index + 1) * len(pane_boxes(settings))
        new_composed = compose(self.working, settings, page_limit=page_limit)
        if self._composed is not None:
            self._composed.close()
        self._composed = new_composed
        self._pixmap_cache.clear()

        total = self._composed.page_count
        if reset_view:
            self._current_sheet_index = 0
        else:
            self._current_sheet_index = max(0, min(self._current_sheet_index, total - 1))

        self._show_current_sheet(reset_view=reset_view)
        self._update_nav_buttons()

    def _show_current_sheet(self, reset_view: bool) -> None:
        if self._composed is None or self._composed.page_count == 0:
            return
        index = self._current_sheet_index
        pixmap = self._pixmap_cache.get(index)
        if pixmap is None:
            self.preview.show_spinner()
            QApplication.processEvents()
            pixmap = self._render_sheet_pixmap(index)
            self._pixmap_cache[index] = pixmap
            self.preview.hide_spinner()

        if reset_view:
            self.preview.load_pixmap(pixmap)
        else:
            self.preview.update_pixmap(pixmap)

        self._update_margin_guides()
        self._update_sheet_outline()
        self._update_page_boxes()
        self._schedule_prefetch(index)

    def _render_sheet_pixmap(self, index: int) -> QPixmap:
        assert self._composed is not None
        return pymupdf_pixmap_to_qpixmap(self._composed[index].get_pixmap(dpi=PREVIEW_RENDER_DPI))

    def _schedule_prefetch(self, index: int) -> None:
        """Buffer-compose the adjacent sheets in the background (deferred
        to the next event-loop iteration so it doesn't delay showing the
        current one) so Prev/Next usually feels instant; a rapid burst of
        navigation that outpaces this just falls back to the synchronous
        spinner path in _show_current_sheet."""
        if self._composed is None:
            return
        for neighbor in (index - 1, index + 1):
            if 0 <= neighbor < self._composed.page_count and neighbor not in self._pixmap_cache:
                QTimer.singleShot(0, lambda n=neighbor: self._prefetch(n))

    def _prefetch(self, index: int) -> None:
        if self._composed is None or index in self._pixmap_cache:
            return
        if not (0 <= index < self._composed.page_count):
            return
        self._pixmap_cache[index] = self._render_sheet_pixmap(index)

    def _on_prev_sheet(self) -> None:
        if self._current_sheet_index > 0:
            self._current_sheet_index -= 1
            self._show_current_sheet(reset_view=False)
            self._update_nav_buttons()

    def _on_next_sheet(self) -> None:
        if self._composed is not None and self._current_sheet_index < self._composed.page_count - 1:
            self._current_sheet_index += 1
            self._show_current_sheet(reset_view=False)
            self._update_nav_buttons()

    def _update_nav_buttons(self) -> None:
        total = self._composed.page_count if self._composed is not None else 0
        self.preview.prev_btn.setEnabled(self._current_sheet_index > 0)
        self.preview.next_btn.setEnabled(self._current_sheet_index < total - 1)

    # ---- print-safe-margin guide overlay --------------------------------

    def _update_margin_guides(self) -> None:
        if not self.controls.show_margin_checkbox.isChecked() or self.working is None:
            self.preview.set_margin_guides([])
            return
        settings = self.controls.settings()
        scale = PREVIEW_RENDER_DPI / 72.0
        x0, y0, x1, y1 = margin_guide_box(settings, self.controls.margin_mm_spin.value())
        rect = QRectF(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
        self.preview.set_margin_guides([rect])

    # ---- always-on composed-sheet outline -------------------------------

    def _update_sheet_outline(self) -> None:
        if self.working is None:
            self.preview.set_sheet_outline(None)
            return
        settings = self.controls.settings()
        scale = PREVIEW_RENDER_DPI / 72.0
        x0, y0, x1, y1 = sheet_outline_box(settings)
        rect = QRectF(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
        self.preview.set_sheet_outline(rect)

    # ---- draggable page boxes (move = offset, handles = crop) ----------------

    def _current_page_boxes(self) -> list[PageBox]:
        if self.working is None:
            return []
        return sheet_page_boxes(self.working, self.controls.settings(), self._current_sheet_index)

    def _update_page_boxes(self) -> None:
        scale = PREVIEW_RENDER_DPI / 72.0
        self.preview.set_page_boxes(
            [
                (QRectF(b.rect.x0 * scale, b.rect.y0 * scale, b.rect.width * scale, b.rect.height * scale), b.can_crop)
                for b in self._current_page_boxes()
            ]
        )

    def _on_box_drag_started(self, index: int, handle: str) -> None:
        boxes = self._current_page_boxes()
        if self.working is None or index >= len(boxes):
            return
        self._box_drag = (copy.deepcopy(self.controls.settings()), boxes, boxes[index], handle)

    def _on_box_dragged(self, dx_px: float, dy_px: float) -> None:
        if self._box_drag is None or self.working is None:
            return
        base, _boxes, box, handle = self._box_drag
        scale = PREVIEW_RENDER_DPI / 72.0
        new_settings = drag_page_box(self.working, base, box, handle, dx_px / scale, dy_px / scale)  # type: ignore[arg-type]
        if new_settings == self.controls.settings():
            return
        self.controls.apply_settings(new_settings)  # no signals: composed and committed here
        self._recompose(reset_view=False, current_sheet_only=True)

    def _on_box_drag_finished(self) -> None:
        if self._box_drag is None:
            return
        self._box_drag = None
        self._recompose(reset_view=False)
        self._maybe_commit_settings_change()  # one undo step for the whole drag

    def _refit_zoom(self) -> None:
        """A control that changes pane geometry (sheet size/orientation/
        mode) fired -- pick a zoom that keeps every page within its pane,
        folding this into the settings baseline rather than pushing a
        separate undo entry for it."""
        if self.working is None:
            return
        settings = self.controls.settings()
        zoom = fit_zoom(self.working, settings)
        was_suspended = self._suspend_undo
        self._suspend_undo = True
        self.controls.set_zoom_percent(round(zoom * 100))
        self._suspend_undo = was_suspended
        if not was_suspended:
            self._last_settings = copy.deepcopy(self.controls.settings())
            self._persist_last_used()

    # ---- settings changes / undo commit --------------------------------

    def _on_controls_changed(self) -> None:
        self._update_preview_live()
        if self._slider_dragging:
            return
        self._maybe_commit_settings_change()

    def _on_slider_pressed(self) -> None:
        self._slider_dragging = True

    def _on_slider_released(self) -> None:
        self._slider_dragging = False
        self._maybe_commit_settings_change()

    def _maybe_commit_settings_change(self) -> None:
        if self._suspend_undo:
            return
        new_settings = self.controls.settings()
        if new_settings == self._last_settings:
            return
        if self.working is not None:
            self.undo_manager.push(self.working.items, self._last_settings)
        self._last_settings = copy.deepcopy(new_settings)
        self._persist_last_used()

    # ---- undo/redo -------------------------------------------------------

    def _push_undo_snapshot(self) -> None:
        if self.working is None or self._suspend_undo:
            return
        self.undo_manager.push(self.working.items, self.controls.settings())

    def _on_undo(self) -> None:
        if self.working is None:
            return
        snapshot = self.undo_manager.undo(self.working.items, self.controls.settings())
        if snapshot is not None:
            self._apply_snapshot(snapshot)

    def _on_redo(self) -> None:
        if self.working is None:
            return
        snapshot = self.undo_manager.redo(self.working.items, self.controls.settings())
        if snapshot is not None:
            self._apply_snapshot(snapshot)

    def _apply_snapshot(self, snapshot) -> None:
        assert self.working is not None
        self._suspend_undo = True
        self.working.items = snapshot.page_items
        self.controls.apply_settings(snapshot.settings)
        self._last_settings = copy.deepcopy(snapshot.settings)
        self._suspend_undo = False
        self._persist_last_used()
        self.page_strip.refresh()
        self._update_preview_live()

    def _update_undo_redo_buttons(self) -> None:
        self.preview.set_undo_redo_enabled(self.undo_manager.can_undo, self.undo_manager.can_redo)

    # ---- settings persistence / profiles --------------------------------

    def _persist_last_used(self) -> None:
        self.settings_store.save_last_used(self._last_settings)

    def _on_profile_selected(self, name: str) -> None:
        settings = self.settings_store.load_profile(name)
        if settings is None:
            return
        if self.working is not None:
            self.undo_manager.push(self.working.items, self._last_settings)
        self._suspend_undo = True
        self.controls.apply_settings(settings)
        self._suspend_undo = False
        self._last_settings = copy.deepcopy(settings)
        self._persist_last_used()
        self._update_preview_live()

    def _on_save_profile_requested(self, current_profile_name: str) -> None:
        name, ok = QInputDialog.getText(self, "Save Profile", "Profile name:", text=current_profile_name)
        name = name.strip()
        if not ok or not name:
            return
        self.settings_store.save_profile(name, self.controls.settings())
        self.controls.set_profile_names(self.settings_store.list_profile_names())
        self.controls.set_current_profile_name(name)

    def _on_manage_profiles_clicked(self) -> None:
        # Reorder/delete inside the dialog are immediate/persisted as they
        # happen; refresh the dropdown once it closes either way.
        ManageProfilesDialog(self.settings_store, self).exec()
        self.controls.set_profile_names(self.settings_store.list_profile_names())

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._maybe_commit_settings_change()
        self._persist_last_used()
        super().closeEvent(event)

    # ---- save --------------------------------------------------------

    def _save_dialog(self) -> None:
        if self.working is None:
            QMessageBox.information(self, "No PDF loaded", "Open a PDF first.")
            return
        mode = self.controls.mode()
        source = Path(self.working.source_path)
        save_dir = Path(self.settings_store.last_dir("save") or source.parent)
        suggested = str(save_dir / f"{source.stem}-{mode}.pdf")
        path, _ = QFileDialog.getSaveFileName(self, f"Save {MODE_LABELS[mode]} PDF", suggested, "PDF files (*.pdf)")
        if not path:
            return
        self.settings_store.save_last_dir("save", str(Path(path).parent))
        self.save_to(path)

    def save_to(self, path: str) -> None:
        assert self.working is not None
        # _composed already holds the full, up-to-date document (kept in
        # sync by _recompose on every settings/page-list change) -- reuse
        # it instead of composing again, so Save always matches exactly
        # what the preview is showing.
        if self._composed is None:
            self._recompose(reset_view=False)
        assert self._composed is not None

        # save() is synchronous and blocks the event loop -- a real
        # determinate/cancelable progress bar would need it split into a
        # background thread. For now, at least show a busy indicator for
        # larger documents so the app doesn't look frozen.
        progress = None
        if self.working.page_count > LARGE_DOC_PAGE_THRESHOLD:
            progress = QProgressDialog("Saving PDF…", None, 0, 0, self)
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(0)
            progress.setCancelButton(None)
            progress.show()
            QApplication.processEvents()

        try:
            self._composed.save(path)
            self._last_saved_state = (copy.deepcopy(self.controls.settings()), copy.deepcopy(self.working.items))
        except Exception as exc:
            QMessageBox.critical(self, "Couldn't save PDF", f"{path}\n\n{exc}")
        finally:
            if progress is not None:
                progress.close()

    # ---- print ---------------------------------------------------------

    def _print_dialog(self) -> None:
        if self.working is None:
            QMessageBox.information(self, "No PDF loaded", "Open a PDF first.")
            return
        if self._composed is None:
            self._recompose(reset_view=False)
        assert self._composed is not None

        try:
            printed = print_pdf_bytes(self._composed.tobytes())
        except Exception as exc:
            QMessageBox.critical(self, "Couldn't print", str(exc))
            return

        if printed:
            self._maybe_autosave_printed()

    def _maybe_autosave_printed(self) -> None:
        """Best-effort disaster-recovery copy: a Print that was never
        followed by an explicit Save is otherwise gone once the working
        document changes or the app quits."""
        if self.working is None or self._composed is None:
            return
        current_state = (self.controls.settings(), self.working.items)
        if self._last_saved_state is not None and current_state == self._last_saved_state:
            return
        try:
            directory = default_autosave_dir()
            directory.mkdir(parents=True, exist_ok=True)
            filename = autosave_filename(Path(self.working.source_path).stem)
            target = directory / filename
            n = 1
            while target.exists():  # same-second collision -- disambiguate rather than overwrite
                target = directory / f"{target.with_suffix('').name}-{n}{target.suffix}"
                n += 1
            self._composed.save(str(target))
        except OSError:
            log.warning("Couldn't autosave the printed-but-unsaved PDF", exc_info=True)
