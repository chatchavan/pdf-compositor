## Goal
An app for composing a PDF print-out in 2-up (or 4-up) layout: drag in a PDF,
tune zoom/gap/offset/orientation/sheet-size, edit the page list
(hide/delete/insert-blank/reorder) with full undo/redo, and save the
composed output.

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

## Plan
See `PLAN.md` for the consolidated work-package backlog. All planned work
packages (WP0–WP13) are done as of this writing; treat new requests as new
entries to add there.

## Future work (not in v1, do not build yet)
- "Last used settings" auto-restore and named, savable/loadable settings profiles.
  Settings/profile data should already be structured as a serializable model so this
  can be added later without reworking the zoom/offset/gap/page-size state.
