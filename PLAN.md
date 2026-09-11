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

## In progress

- [ ] WP7 — **Mock UI redesign** (static/fresh mock, no backend wiring):
  - [ ] Output config: orientation toggle (portrait/landscape) next to sheet
        size; portrait = pages stacked top/bottom, landscape = side-by-side
        (current). Auto-detect from input aspect ratio (majority vote) sets
        the initial toggle, mirrored for portrait- vs landscape-majority
        input.
  - [ ] Preview panel: default zoom-to-fit; zoom in/out/fit buttons under the
        preview; panning must not reset when unrelated controls change.
  - [ ] Page strip (moved to bottom of the whole window, full width):
        thumbnail + page-number label under it (no label for blank pages, no
        numbered prefix — just the original page number), buttons in a
        4-row/5-button column to the right (`+` insert-blank-before, dynamic
        delete/hide button, undo | redo, Reset). Drag-and-drop reorder.
        Multi-select via Shift (range) / Ctrl (toggle).
  - [ ] Delete/hide button: shows `-` when selection is a blank page (hard
        delete); shows the `eye.slash` SF Symbol when selection is a visible
        content page (soft hide — greys out the row, overlays the eye.slash
        icon, keeps its slot in the sequence, reversible); shows a plain
        `eye` SF Symbol when selection is an already-hidden page (un-hide).
        Multi-select: action applies per-item to the whole selection; `+`
        applies only to the first selected page.
  - [ ] Icons via PyObjC/AppKit `NSImage.imageWithSystemSymbolName_` at
        runtime (eye / eye.slash / arrow.uturn.backward / arrow.uturn.forward)
        — confirmed license-clean (no font redistribution), see
        `pdf2up/ui/sf_symbols.py`.
  - [ ] Open button removed; drop-hint label centered in the preview pane,
        whole pane clickable to open a file *only* before a PDF is loaded;
        replacing the file afterwards is drag-and-drop only.
  - [ ] Second, separate "Reset" button in the settings panel that resets
        only zoom/gap/offset/sheet-size/orientation (distinct from the page
        list's Reset).

## Next (after WP7 is approved)

- [ ] WP8 — Wire orientation + auto-detect into `pdf2up/engine.py` (stacked
      vs. side-by-side layout) and the sheet-size/orientation combination.
- [ ] WP9 — Real zoom/pan for the preview (likely `QGraphicsView`), fit-to-page
      default, pan state preserved across unrelated control changes.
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
