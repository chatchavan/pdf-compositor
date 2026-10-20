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
.venv/bin/python3 -m PyInstaller --windowed --name "PDF Compositor" --noconfirm main.py
```

(`.venv/bin/pyinstaller` itself won't run: pip bakes the venv's absolute
path into that console-script shim at install time, so it breaks the
moment the project folder is renamed or moved -- as happened once
already, this repo used to live at `pdf-2up-zoom-print`. Running the
module via `.venv/bin/python3 -m PyInstaller` instead sidesteps that.)

The bundle is written to `dist/PDF Compositor.app`.

See `PLAN.md` for the current work-package backlog.
