import copy

from PySide6.QtCore import Qt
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

from pdf2up.engine import CompositionSettings, WorkingDocument, compose, default_output_orientation, fit_zoom
from pdf2up.rendering import pymupdf_pixmap_to_qpixmap
from pdf2up.settings_store import SettingsStore
from pdf2up.ui.controls_panel import ControlsPanel
from pdf2up.ui.page_strip_panel import PageStripPanel
from pdf2up.ui.preview_panel import PreviewPanel
from pdf2up.ui.undo_manager import UndoManager

PREVIEW_PAGE_LIMIT = 4  # first 4 source pages -> up to 2 composed sheets (or 1, in 4-up mode)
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

        self.controls.changed.connect(self._on_controls_changed)
        self.controls.layout_changed.connect(self._refit_zoom)
        self.controls.open_clicked.connect(self._open_dialog)
        self.controls.save_clicked.connect(self._save_dialog)
        self.controls.zoom_slider.sliderPressed.connect(self._on_slider_pressed)
        self.controls.zoom_slider.sliderReleased.connect(self._on_slider_released)
        self.controls.gap_slider.sliderPressed.connect(self._on_slider_pressed)
        self.controls.gap_slider.sliderReleased.connect(self._on_slider_released)

        self.page_strip.changed.connect(self._update_preview_live)
        self.page_strip.before_mutation.connect(self._push_undo_snapshot)
        self.page_strip.undo_btn.clicked.connect(self._on_undo)
        self.page_strip.redo_btn.clicked.connect(self._on_redo)

        self.controls.profile_selected.connect(self._on_profile_selected)
        self.controls.save_profile_button.clicked.connect(self._on_save_profile_clicked)
        self.controls.delete_profile_button.clicked.connect(self._on_delete_profile_clicked)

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
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", "", "PDF files (*.pdf)")
        if path:
            self._load(path)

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
        self.controls.set_orientation(default_output_orientation(source_orientation))
        self.controls.blockSignals(False)
        self._refit_zoom()
        self._suspend_undo = False

        self._last_settings = copy.deepcopy(self.controls.settings())
        self._persist_last_used()
        self.page_strip.set_working(self.working)

        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=PREVIEW_PAGE_LIMIT)
        preview_pixmap = pymupdf_pixmap_to_qpixmap(out[0].get_pixmap(dpi=120))
        out.close()
        self.preview.load_pixmap(preview_pixmap)

    # ---- live preview --------------------------------------------------

    def _update_preview_live(self) -> None:
        if self.working is None:
            return
        settings = self.controls.settings()
        out = compose(self.working, settings, page_limit=PREVIEW_PAGE_LIMIT)
        preview_pixmap = pymupdf_pixmap_to_qpixmap(out[0].get_pixmap(dpi=120))
        out.close()
        self.preview.update_pixmap(preview_pixmap)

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
        self.page_strip.set_undo_redo_enabled(self.undo_manager.can_undo, self.undo_manager.can_redo)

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

    def _on_save_profile_clicked(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Profile", "Profile name:")
        name = name.strip()
        if not ok or not name:
            return
        self.settings_store.save_profile(name, self.controls.settings())
        self.controls.set_profile_names(self.settings_store.list_profile_names())
        self.controls.profile_combo.setCurrentText(name)

    def _on_delete_profile_clicked(self) -> None:
        name = self.controls.profile_combo.currentText()
        if name == "(none)":
            return
        self.settings_store.delete_profile(name)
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
        path, _ = QFileDialog.getSaveFileName(self, "Save 2-up PDF", "", "PDF files (*.pdf)")
        if not path:
            return
        self.save_to(path)

    def save_to(self, path: str) -> None:
        assert self.working is not None
        settings = self.controls.settings()

        # compose()/save() are synchronous and block the event loop -- a
        # real determinate/cancelable progress bar would need composition
        # split into a background thread. For now, at least show a busy
        # indicator for larger documents so the app doesn't look frozen.
        progress = None
        if self.working.page_count > LARGE_DOC_PAGE_THRESHOLD:
            progress = QProgressDialog("Composing PDF…", None, 0, 0, self)
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(0)
            progress.setCancelButton(None)
            progress.show()
            QApplication.processEvents()

        try:
            out = compose(self.working, settings, page_limit=None)
            out.save(path)
            out.close()
        except Exception as exc:
            QMessageBox.critical(self, "Couldn't save PDF", f"{path}\n\n{exc}")
        finally:
            if progress is not None:
                progress.close()
