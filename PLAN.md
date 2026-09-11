# PDF 2-up — Work Plan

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

## In progress / next

- [ ] WP10 — Real page-list behaviors on `WorkingDocument`: drag-to-reorder,
      multi-select semantics (as specified above), hide-vs-delete (hidden
      pages compose as an empty half, stay reversible; deleted blanks remove
      the slot).
- [ ] WP11 — Global undo/redo command stack covering page-list edits *and*
      settings changes (zoom, gap, offsets, sheet size, orientation),
      committed on release/completion, not per intermediate tick. Two Reset
      actions (page list vs. settings) both push undo entries.
- [ ] WP12 — Export polish: progress feedback for large documents, error
      handling for corrupt/encrypted input PDFs.
- [ ] WP13 — Package as a `.app` via PyInstaller.

## Backlog (explicitly deferred — see `CLAUDE.md` "Future work")

- [ ] Last-used-settings auto-restore + named, savable/loadable settings
      profiles. Keep settings as a serializable model so this drops in later.
- [ ] Multi-file / batch processing.
- [ ] A 4-up mode (four source pages per sheet, not just two).
