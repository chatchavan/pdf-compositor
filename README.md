# PDF Compositor

An app for composing a PDF print-out in 2-up (or 4-up) layout, or for editing
its page list in 1-up (one page per sheet, no combining).

## First time
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pyinstaller
python main.py
```

## Run it


```bash
.venv/bin/python3 main.py 
```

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
