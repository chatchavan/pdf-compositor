# PDF Compositor

An app for composing a PDF print-out in 2-up (or 4-up) layout, or for editing
its page list in 1-up (one page per sheet, no combining). Optionally stamps
page numbers onto the output ("Page #" tab: start number, first numbered
item, `{n}`/`{total}` text, corner + mm offset per odd/even page, optional
white box to cover existing numbers).

## First time
```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
uv pip install pyinstaller
python main.py
```

## Run it


```bash
.venv/bin/python3 main.py
```

Pass a PDF to open it right away: `.venv/bin/python3 main.py file.pdf`, or for
the built app `open -a "PDF Compositor" file.pdf` (the macOS open-document
event; also works when the app is already running).

## Build a standalone .app

```bash
.venv/bin/python3 -m PyInstaller --noconfirm "PDF Compositor.spec"
```

Or double-click `Ω build app.command`, which also installs the app in
`/Applications` and adds it to the print dialog (below).

(`.venv/bin/pyinstaller` itself won't run: pip bakes the venv's absolute
path into that console-script shim at install time, so it breaks the
moment the project folder is renamed or moved -- as happened once
already, this repo used to live at `pdf-2up-zoom-print`. Running the
module via `.venv/bin/python3 -m PyInstaller` instead sidesteps that.)

The bundle is written to `dist/PDF Compositor.app`.

## Send a print-out to PDF Compositor

In any app's print dialog, open the **PDF** pop-up menu and choose **Open in
PDF Compositor**. It replaces the PDF that is currently open. Leave scaling
and pages-per-sheet at their defaults in the print dialog, since they would
be baked into the PDF.

The menu item is the symlink `~/Library/PDF Services/Open in PDF Compositor`;
delete it to remove the item. The app keeps a copy of each received PDF in
`~/Library/Application Support/PDF Compositor/Received` for 14 days.

## Test the built app without being disturbed

```bash
QUIET=1 "./Ω build app.command"             # build and install; Finder stays in the background
.venv/bin/python scripts/quiet_app_test.py  # opens PDFs like the print dialog does
```

The test app opens on the second screen (if there is one), never takes the
focus, uses a scratch folder instead of your settings, and quits by itself. It
is a temporary copy, so you can keep using PDF Compositor meanwhile.

See `PLAN.md` for the current work-package backlog.

## License

Copyright (C) 2026 Chat Wacharamanotham. Licensed under the [GNU AGPL-3.0](LICENSE), or (at your option) any later version. The app uses [PyMuPDF](https://github.com/pymupdf/PyMuPDF), which is also AGPL-3.0.
