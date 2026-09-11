# PDF Compositor — Work Plan

Consolidated backlog. Update checkboxes as work lands; keep this file as the
single source of truth for "what's next" across sessions.

## Done

- [x] WP0 — Scaffold: PySide6 app shell, venv, repo structure.
- [x] WP1 — Composition engine (`pdf2up/engine.py`): zoom/offset/gap, A4/A3
      sheets, non-destructive working page list (delete/insert-blank/reset),
      unit-tested against `test/` samples.
- [x] WP2/WP3 — First functional UI pass: drag-and-drop load, live 2-up
      preview from sliders, basic page delete/insert-blank/reset, Save
      (full document). Headless smoke-tested.
- [x] WP7 — **Mock UI redesign** (static/fresh mock, no backend wiring):
      output-orientation toggle in the controls panel; preview pane rebuilt
      with zoom in/out/fit-to-page; page strip moved to a full-width bottom
      panel (thumbnail + page-number label, 4-row/5-button column: `+`,
      dynamic delete/hide, undo | redo, Reset) with drag-to-reorder and
      Shift/Ctrl multi-select, its own local undo/redo stack; dynamic
      delete/hide button (`-` for blank, `eye.slash`/`eye` SF Symbol for
      content, fetched live via PyObjC/AppKit — no font redistribution, see
      `pdf2up/ui/sf_symbols.py`); Open button removed in favor of a
      click-or-drop drop-hint in the preview pane; second "Reset settings"
      button in the controls panel. Follow-up fixes: button column width
      capped at Reset's own size, hidden thumbnails overlay (not replace)
      the original page image, and all custom icons are tinted to the
      current Qt palette so they stay visible in dark mode.
- [x] WP8 — Orientation wired into `pdf2up/engine.py`: `CompositionSettings
      .orientation`, `sheet_size_pt(..., orientation)`, `compose()` stacks
      panes top/bottom for portrait vs. side-by-side for landscape,
      `detect_source_orientation`/`default_output_orientation` (majority
      vote, mirrored) called from `MainWindow._load`. Unit-tested; the
      preview panel still doesn't recompute live off this yet (WP9).
- [x] WP9 — Preview pane rebuilt on `QGraphicsView`/`QGraphicsScene`
      (`pdf2up/ui/preview_panel.py`): fit-to-page default, zoom in/out/fit
      buttons, click-and-drag panning (`ScrollHandDrag`). Live recompute is
      wired from `ControlsPanel.changed` (`MainWindow._update_preview_live`)
      via `update_pixmap()`, which swaps the displayed image without
      touching the view's transform/scrollbars — only a fresh file load
      (`load_pixmap()`) resets to fit. Verified with a smoke-test assertion
      that zoom level and scrollbar position are bit-identical before/after
      a slider change, plus before/after screenshots.

- [x] README.md added (just the run command; not otherwise maintained).
- [x] Default zoom now fits instead of overlapping: `engine.fit_zoom()` +
      `pane_size_pt()`/`pane_boxes()` compute the largest zoom that keeps
      every current page within its pane; `MainWindow._refit_zoom()` applies
      it on load and whenever sheet size/orientation/mode changes (folded
      into the same settings baseline rather than a separate undo step).
- [x] 4-up mode: `CompositionSettings.mode` ("2up"/"4up"); `pane_boxes()`
      returns a 2x2 grid for 4-up (sheet orientation only changes the
      sheet's own physical dimensions there, not the grid shape). Controls
      panel's "Sheet size" row is now "Output": paper-size dropdown + a
      2-up/4-up dropdown beside it.
- [x] WP10 — Page strip now drives the real `WorkingDocument` directly
      (`pdf2up/ui/page_strip_panel.py` no longer has its own mock model):
      `+`/hide/unhide/delete/drag-reorder/Reset all mutate `working.items`;
      thumbnails are cached per source-page-index so reordering doesn't
      re-render. Added `PageItem.hidden` to the engine — a hidden source
      page composes as an empty pane but stays in the sequence and is
      reversible (unlike deleting a blank, which removes its slot).
- [x] WP11 — Global undo/redo (`pdf2up/ui/undo_manager.py`, unit-tested)
      spans both page-list edits and settings changes in one stack. One-shot
      controls (combos/radios/page-strip buttons) push one entry each,
      captured *before* the change. The zoom/gap sliders only push one entry
      per full drag (`sliderPressed`/`sliderReleased` gate the push, not
      every intermediate tick). Both Reset buttons (page list, settings)
      push their own entry. Verified end-to-end in a headless smoke test
      (single-entry-per-drag, undo restoring a whole slider drag or a
      sheet-size+refit-zoom change in one step, etc.).
- [x] WP12 — Export polish: `_load`/`save_to` catch and report failures
      (corrupt/encrypted/unwritable files) via `QMessageBox.critical` instead
      of crashing; `save_to` shows a busy `QProgressDialog` for documents
      over 20 pages. Note: composition is still synchronous, so this is a
      busy indicator, not a cancelable/determinate progress bar — that would
      need composition moved to a background thread, not done here.

- [x] WP13 — Packaged as a `.app` via PyInstaller (`pyinstaller --windowed
      --name "PDF Compositor" --noconfirm main.py`, documented in README.md).
      Verified: the build completes cleanly, the bundle contains the
      compiled PyMuPDF (`libmupdf.dylib`, `_mupdf.so`) and PyObjC
      (`_AppKit`/`_Foundation`/`_objc`) extensions, and the built binary
      launches and stays running with no errors on stdout/stderr. Not
      verified: interactive UI behavior inside the packaged app (this
      sandbox has no real display to click through it) or code-signing/
      notarization for distribution outside this Mac.

- [x] Last-used settings auto-restore + named, savable/loadable profiles
      (`pdf2up/settings_store.py`, unit-tested): `SettingsStore` persists a
      JSON-encoded `CompositionSettings` via `QSettings` (per-user prefs,
      not a repo file). A new "Profile" row in the controls panel holds a
      dropdown of saved profiles plus Save…/Delete buttons. The last-used
      settings are restored on startup (before any file is loaded) and
      re-persisted on every settled settings change and on quit; loading a
      file still runs its own orientation-detect/fit-zoom on top of that
      baseline, same as before. Loading a profile pushes its own undo
      entry, consistent with every other settings change. Verified with an
      11-test unit suite (using a temp-file-backed `QSettings` so tests
      never touch real user prefs) plus a headless UI smoke test covering
      restore-across-sessions, save/load/delete via the dropdown, and undo
      of a profile load.

All planned work packages (WP0–WP13) and the settings/profiles backlog item
are now done. New requests should be added here as they come in.
