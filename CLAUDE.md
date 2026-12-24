## Goal
An app for composing a PDF print-out in 2-up (or 4-up) layout, or just editing
the page list in 1-up (one page per sheet): drag in a PDF,
tune zoom/gap/crop/offset/orientation/sheet-size, edit the page list
(hide/delete/insert-blank/reorder) with full undo/redo, optionally stamp
page numbers onto the composed output, save/load named settings profiles,
and save the composed output.

## Conventions
Build incrementally per spec and confirm each milestone; prefer modular refactors over monolithic rewrites.

## Stack
- PySide6 (native macOS GUI), PyMuPDF (PDF read/render/compose), packaged as a `.app` via PyInstaller (see README.md).
- Icons: real macOS SF Symbols fetched at runtime via PyObjC/AppKit
  (`pdf2up/ui/sf_symbols.py`), not embedded/redistributed — required because
  Apple's SF Pro/SF Symbols license does not permit bundling the font itself.
- `pdf2up/engine.py` is pure PDF-composition logic (no Qt); `pdf2up/ui/`
  wires it to the GUI. `pdf2up/ui/undo_manager.py` is a single undo/redo
  stack spanning both page-list edits and settings changes.
- Page numbers (`engine.PageNumberSettings`, UI in
  `pdf2up/ui/page_numbers_tab.py`) are placed relative to each page's rect
  *as drawn on the sheet*, in mm on paper (not zoom-scaled). The font is
  registered as `pnumhelv`, never `helv`: a plain `helv` can resolve to a
  font inside the embedded source page and get substituted.
- `pdf2up/settings_store.py` persists settings via `QSettings` (per-user
  prefs, not a repo file): last-used auto-restore plus named profiles.

- Preview: only the shown sheet is composed (`compose(sheet_index=…)`); Save
  and Print get the whole output from `MainWindow._full_document()`. Drags
  (page boxes, zoom/gap sliders) compose nothing until release: they move
  ready-made page images (`_begin_live`/`_update_live`, `_LiveSheetItem`).
  Anything new that is drawn on a sheet must be added to that live view too.
- `PDF Compositor.spec` is tracked and is the build's source of truth (document
  types, bundle id); don't regenerate it with PyInstaller command-line options.
- Print dialog hand-off: `Ω build app.command` symlinks the app into
  `~/Library/PDF Services`; `pdf2up/received_store.py` copies temporary PDFs.
- **Never take the user's focus when testing.** Use `QT_QPA_PLATFORM=offscreen`
  for everything that allows it; for the built app use only
  `scripts/quiet_app_test.py` (quiet mode in `pdf2up/quiet_test.py`), and
  build with `QUIET=1`. Never start the app with a plain `open` or `main.py`.

## Plan
See `PLAN.md` for the consolidated work-package backlog. All planned work
packages (WP0–WP13, WP-A–WP-S) plus the settings/profiles backlog item are done as of
this writing; treat new requests as new entries to add there.
