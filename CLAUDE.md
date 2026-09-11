## Goal
An app for composing PDF print out in 2up layout.

## Conventions
Build incrementally per spec and confirm each milestone; prefer modular refactors over monolithic rewrites.

## Stack
- PySide6 (native macOS GUI), PyMuPDF (PDF read/render/compose), packaged as a `.app` via PyInstaller.
- Icons: real macOS SF Symbols fetched at runtime via PyObjC/AppKit
  (`pdf2up/ui/sf_symbols.py`), not embedded/redistributed — required because
  Apple's SF Pro/SF Symbols license does not permit bundling the font itself.

## Plan
See `PLAN.md` for the consolidated work-package backlog.

## Future work (not in v1, do not build yet)
- "Last used settings" auto-restore and named, savable/loadable settings profiles.
  Settings/profile data should already be structured as a serializable model so this
  can be added later without reworking the zoom/offset/gap/page-size state.
- Multi-file / batch processing (v1 is single-file only).
