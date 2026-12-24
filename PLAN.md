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
      page is skipped entirely during composition (the remaining visible
      pages re-pair around the gap; see the later correction below), but
      stays in the working list and is reversible (unlike deleting a
      blank, which removes its slot outright).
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

- [x] WP-A — Controls panel: "Open PDF…" button above the Profile row
      (in addition to, not replacing, click-to-open on the empty preview);
      Save button label follows 2-up/4-up mode; "Reset settings" also
      resets the Profile dropdown to "(none)".
- [x] WP-B — Per-page rotation in the engine: `PageItem.rotation`
      (0/90/180/270, clockwise); `_place_pane` passes PyMuPDF's `rotate=`
      (negated — verified empirically that positive values are actually
      counter-clockwise there); `page_size_pt`/`max_page_size_pt` return
      the rotated (dimension-swapped) bounding box, so fit-zoom and
      "insert blank = same size as the selected page" stay correct under
      rotation. `WorkingDocument.rotate_at()`.
- [x] WP-C — Page strip: right-click **Rotate Left/Right** context menu
      (whole multi-selection, source and blank pages alike); page-strip
      **Reset button removed** (global undo/redo covers it); **custom
      drag-and-drop reorder** replacing Qt's unreliable built-in
      IconMode/horizontal InternalMove (paints a blue insertion-line
      indicator, computes the drop index itself, includes debug logging);
      **bigger hidden-page eye icon**. That last one, and a general icon
      review, turned up a real bug in `pdf2up/ui/sf_symbols.py`:
      `NSImage.setSize_()` never actually affected the rendered bitmap
      size — every SF Symbol icon in the app was silently rendering at a
      fixed ~21x16px regardless of `point_size`. Fixed via
      `NSImageSymbolConfiguration`, verified point_size now genuinely
      controls the rendered size.
- [x] WP-D — Preview: **undo/redo moved** to the preview toolbar (removed
      from the page strip); **full-document composition** for preview and
      Save alike (`MainWindow._composed`, no longer capped at 4 source
      pages); **Prev/Next sheet navigation** with a small pixmap cache and
      background-deferred prefetch of the adjacent sheet
      (`QTimer.singleShot(0, ...)`) so navigation usually feels instant,
      falling back to a synchronous render behind a custom circular
      spinner (`preview_panel._Spinner`) when the cache misses; current
      sheet index stays put (clamped) across settings/page-count changes
      rather than resetting to sheet 1. **"Show print-safe margin"**
      checkbox in Position Offset draws a cyan, unfilled, 8mm-inset guide
      box directly into the QGraphicsScene as an overlay — preview-only,
      never written into the saved PDF. *(Corrected below: this is one box
      for the whole output sheet, not one per pane.)*
- [x] Two correctness fixes on top of WP-D/WP10:
      1. The margin guide is calculated on the whole *output* (composite)
         sheet, not per-pane — `engine.margin_guide_boxes()` (plural) is now
         `margin_guide_box()` (singular), one box regardless of 2up/4up.
      2. Hiding a page now actually *skips* it during composition instead of
         leaving an empty pane in its slot: `compose()` filters hidden items
         out before pairing, so hiding page 2 of a 3-page document in 2up
         mode pairs page 1 with page 3 on one sheet (not page 1 alone with
         page 3 orphaned onto a 2nd sheet). `max_page_size_pt()` (fit-zoom)
         likewise excludes hidden items. The page strip's own display is
         unchanged — hidden pages still show in place, greyed out.

- [x] WP-E — Print button (`pdf2up/ui/controls_panel.py`, beside "Save 2-up/
      4-up PDF…"); prints the full composed document (same `_composed`
      instance Save reuses) via `pdf2up/ui/native_print.py`, which drives
      PDFKit's native macOS print panel directly through PyObjC
      (`objc.loadBundle`, no pre-built pyobjc wheel for PDFKit exists) --
      the same mechanism Preview.app's own print command uses, so the
      panel shows real page thumbnails for free. Superseded an initial
      `QPrintDialog`/`QPrinter` implementation, whose preview area stayed
      blank on macOS since Qt never feeds it real page content.
- [x] WP-F — Auto-save of printed-but-unsaved PDFs
      (`pdf2up/autosave_store.py`, unit-tested): a confirmed Print writes
      the composed doc to `~/Library/Application Support/PDF
      Compositor/Printed/` as `<source-stem>-<timestamp>.pdf`, skipped
      when the current settings+page-list exactly match the last
      explicit "Save…"; files older than 2 weeks are swept once at
      startup.
- [x] WP-G — Always-on composed-sheet outline in the preview
      (`engine.sheet_outline_box()`, `PreviewPanel.set_sheet_outline()`):
      a thin neutral-gray, cosmetic-width rect at the full output-sheet
      extent, independent of the opt-in cyan print-safe margin guide, so
      the physical page boundary can't be mistaken for the *content*
      zoom slider changing what actually prints.
- [x] WP-H — Profile dropdown redesign: moved to the bottom-left of the
      settings panel (a flexible layout stretch above it) and collapsed
      to a single combo -- "Profile" (no-op placeholder) / saved names /
      separator / "Save…" / "Manage…". Picking a profile keeps its name
      shown until another is picked; "Save…" prefills/can overwrite the
      active profile's name. `pdf2up/ui/manage_profiles_dialog.py`: new
      modal, drag-reorder (persisted via `SettingsStore.reorder_profiles`,
      unit-tested, cosmetic order only) plus Delete, both immediate.
- [x] WP-I — Annotations in the output: `engine.flatten_annotations()` runs
      when `WorkingDocument` opens a PDF (in-memory copy; source file
      untouched) and bakes annotations + form-field values into page
      content via `Document.bake()`, since `show_pdf_page()` copies content
      only. Text (sticky note), FileAttachment, Popup and no-Print-flag
      annotations are removed first; Hidden ones are skipped by `bake()`.
      Flattened rather than kept live, so they follow zoom/offset/rotation
      for free. Preview/thumbnails read the same flattened doc, so they
      match the output. Unit-tested with generated annotations. Note: white
      "whiteout" boxes only cover content -- the text underneath remains in
      the PDF (not a true redaction).

- [x] WP-J — Pre-composition page crop + tabbed Crop / Position offset
      controls. `CropMargins` (left/top/right/bottom, cm) and
      `CompositionSettings.crop_mode` / `unified_crop` / `odd_crop` /
      `even_crop` (same all-pages-or-odd/even model as the position offset;
      "odd/even" is the page's position among the *visible* items, so it
      re-pairs around hidden pages exactly like offset does). `compose()`
      trims each source page via `show_pdf_page(clip=...)` *before*
      zoom/rotation/centering; margins are in the source page's own frame
      (not the rotated view) and clamped so a page never shrinks below 1pt.
      `fit_zoom()` / `max_page_size_pt(settings)` use post-crop sizes, but
      the zoom is only refit on layout changes (not on every crop edit), so
      it never fights a manual zoom. UI: the offset code was folded into a
      reusable `OddEvenEditor` (radio pair + unified/odd/even rows) used by
      both a "Crop (before composing)" tab and a "Position offset" tab in a
      `QTabWidget`; the print-safe-margin checkbox stays in the offset tab.
      Settings saved before this existed still load (crop defaults to none).

- [x] WP-K — "1-up" mode (`Mode = "1up"`): one page per sheet on the same
      fixed A4/A3 sheet, scaled/cropped/offset like a 2-up pane (the pane is
      the whole sheet), so the page list can be edited (hide/delete/blank/
      reorder/rotate) without combining pages. Gap is ignored and its
      control disabled; odd/even crop/offset alternates between consecutive
      sheets and the offset rows are relabelled "Odd pages"/"Even pages"
      (2-up/4-up keep "Left pane (odd)"/"Right pane (even)"). Opening a file
      in 1-up keeps the input's orientation instead of mirroring it
      (`default_output_orientation(..., mode)`). The Save dialog now
      suggests `<source-stem>-<1up|2up|4up>.pdf` next to the source. Zoom
      refits on every mode change (as before). No "match page size" option:
      output pages are always the chosen sheet size.

- [x] WP-L — Page numbers stamped onto the composed output.
  - [x] WP-L1 — UI mock, iterated as an interactive Claude Design canvas
        (not in the repo) and approved: a third "Page #" tab; tabs renamed
        "Crop" / "Offset" / "Page #" (full names as tooltips) so three fit.
  - [x] WP-L2 — Engine: `PageNumberSettings` / `PageNumberPlacement` /
        `Corner` / `mirrored()` and `CompositionSettings.page_numbers`
        (disabled by default). Every visible item (blanks included) at
        visible position p >= `first_item` gets `n = start_number + (p -
        first_item)`; `template` is `str.format(n=, total=)` with `total` =
        last printed number, falling back to `str(n)` on a bad template.
        Placed relative to the item's rect *as drawn on the sheet*
        (post-crop/rotation/zoom/offset; blanks get the same rect via
        `_pane_rect`), x/y in mm on paper (not zoom-scaled), positive =
        inward from the corner, negative = outside the page, no clamping;
        text always upright; odd/even by visible-position parity. Stamped
        after all panes of a sheet, optionally on a white box (~1 mm pad).
        Font: MuPDF's Helvetica embedded under the unique resource name
        `pnumhelv` (plain `helv` can resolve to a `helv` resource inside
        the embedded source XObject and get substituted). Numbering covers
        all visible items even with `page_limit`, so previews match.
        `settings_from_dict` round-trips it; old saved dicts load defaults.
        Tests: `tests/test_page_numbers.py`.
  - [x] WP-L3 — `pdf2up/ui/page_numbers_tab.py` (`PageNumbersTab`, a
        frameless `QScrollArea` so the rows scroll instead of squashing in
        a short window): enable checkbox (greys out the rest), start
        number, start-at-item, template, size, white box, and the shared
        `OddEvenEditor` (moved to `pdf2up/ui/odd_even_editor.py` to avoid
        a circular import) of `PlacementRow`s = a 4-corner radio picker +
        X/Y mm. "Mirror from odd → even" shows only in odd/even mode and
        is a one-off copy (one undo entry). The template commits on
        `editingFinished`, not per keystroke. Part of `ControlsPanel
        .settings()`/`apply_settings()`/Reset settings, so undo, profiles,
        last-used restore, preview, Save, Print and the CLI all pick it up.
        Odd/even rows are relabelled in 1-up like the offset rows. Tests:
        `tests/test_page_numbers_ui.py` (headless, incl. a MainWindow
        preview/save/undo round trip).
- [x] WP-M — Negative gap + number fields for zoom/gap. The gap range is
      now -5…+5 cm; a negative gap widens each pane so the pages are pulled
      toward the center (and may overlap). `fit_zoom` treats a negative gap
      as 0 so auto-fit doesn't grow pages to fill the overlap. The zoom/gap
      value labels became spin boxes (keyboard tracking off: one undo step
      per committed entry) that drive the sliders, which stay the source of
      truth for `settings()`. Tests: `tests/test_controls_ui.py`, plus
      negative-gap cases in `tests/test_engine.py`.
- [x] WP-N — Remembered dialog folders + drop onto a loaded preview. The
      Open and Save dialogs each start in the folder they last used
      (`SettingsStore.last_dir`/`save_last_dir`, QSettings keys
      `last_dir/open` and `last_dir/save`; a folder that no longer exists
      is ignored). Save keeps suggesting `<source stem>-<mode>.pdf`, in the
      last save folder (or the source's folder the first time). Dropping a
      PDF already worked on the empty preview but was refused once a file
      was loaded: `QGraphicsView` accepts drops itself and hands them to
      its empty scene, so its drops are now turned off and they reach
      `PreviewPanel`. Tests: `tests/test_main_window_files.py` (drops are
      sent to the window's `QWindow` so Qt picks the target), plus
      `tests/test_settings_store.py`.
- [x] WP-O — 4-up page order. `CompositionSettings.four_up_order`
      (`rows_ltr` = Z, the old fixed order and the default; `rows_rtl`;
      `columns_ltr` = И; `columns_rtl` = N) picks which grid cell each of the
      four positions fills; `pane_boxes()` returns the cells in that order, so
      compose, preview and page numbers follow it. UI: `PageOrderPicker`
      (`pdf2up/ui/page_order_picker.py`), four exclusive icon buttons on the
      Output row, shown only in 4-up. The icons are drawn with QPainter in
      the style of the macOS print dialog's Layout Direction icons (SF
      Symbols has no such glyph) and tinted with the palette text color. The
      odd/even offset and page-number rows are relabelled per order
      (left/right pane, right/left pane, or top/bottom row). Part of
      settings, undo, profiles and Reset settings; old saved settings
      without the field default to `rows_ltr`. Tests: `tests/test_engine.py`,
      `tests/test_controls_ui.py`, `tests/test_settings_store.py`.

- [x] WP-P — Remove page background. `CompositionSettings.remove_background`
      (Crop tab checkbox). Each page is drawn as a transparency-group form
      XObject blended with *Multiply* (`engine._multiply_blend`), so white
      stops hiding the page it overlaps. Multiply rather than deleting the
      page's white rectangle, so it also works for scans and for pages whose
      white fill is drawn with its own graphics state. Part of settings,
      undo, profiles and Reset settings. Tests: `tests/test_direct_manipulation.py`.
- [x] WP-Q — Direct manipulation in the preview. A dashed blue box per page
      on the shown sheet (`PreviewPanel.set_page_boxes`, `_PageBoxItem`);
      dragging its body edits the offset, dragging one of the 8 handles
      crops (`engine.drag_page_box`, pure and tested for all rotations: the
      dragged edge follows the pointer, the opposite edges stay put, so the
      offset is corrected too). Odd/even vs. unified settings are respected.
      Release is one undo step (how the drag is drawn: see WP-R). Option/Alt-drag
      pans instead (boxes cover most of the view). Blank pages can only move.
- [x] WP-R — Fast live dragging. A drag of a page box, crop handle or the
      zoom/gap slider no longer composes anything: `_LiveSheetItem` covers
      the sheet with one ready-made image per page (uncropped, so crop
      handles just change the clip) plus one per page number, and only moves
      them (~3 ms per step; was 15–440 ms). Release composes the sheet once.
      The preview composes only the shown sheet (`compose(sheet_index=…)`),
      so its cost no longer grows with the document; the whole output is
      composed on demand by `MainWindow._full_document()` for Save/Print.
      Page images and the adjacent sheets are prepared when idle. Tests:
      `tests/test_live_preview.py` (live view vs. composed sheet).
- [x] WP-S — "Open in PDF Compositor" in the print dialog's PDF menu. The
      build script links the app into `~/Library/PDF Services` (a symlink to
      the .app, like Apple's "Send in Mail"; scripts and Automator plug-ins
      there are reported broken since Big Sur). The spec, now tracked,
      declares the PDF document type (rank Alternate) and a bundle id. A PDF
      handed over from a temp folder is copied to `~/Library/Application
      Support/PDF Compositor/Received` (`pdf2up/received_store.py`), removed
      after 14 days; Save then suggests Documents. An incoming PDF replaces
      the open one without asking (user's choice). Tests:
      `tests/test_received_store.py`; the click in a real print dialog has to
      be checked by hand.
- [x] WP-T — Quiet testing of the built app: `scripts/quiet_app_test.py` and
      `pdf2up/quiet_test.py` (env `PDF_COMPOSITOR_QUIET_TEST=<scratch folder>`:
      accessory app, unfocusable window on a secondary screen, own settings
      and files). It runs a temporary copy of the app marked `LSUIElement`,
      with `QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM=1`: without that
      variable Qt activates itself at launch, even then. Checks opening a PDF
      cold and warm, and that the app was never frontmost (if it is, it is
      stopped at once and the test fails). `QUIET=1` stops the build script from opening Finder.

All planned work packages (WP0–WP13, WP-A–WP-K) and the settings/profiles
backlog item are done, plus WP-L (page numbers), WP-M (negative gap,
zoom/gap fields) WP-N (dialog folders, drop onto a loaded preview), WP-O (4-up page
order), WP-P (remove page background), WP-Q (direct manipulation), WP-R (fast
live dragging), WP-S (print dialog PDF menu) and WP-T (quiet
testing). New requests should be added here as they come in.
