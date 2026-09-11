# PDF Compositor

An app for composing a PDF print-out in 2-up (or 4-up) layout.

## First time
```bash
cd /Users/chat/local_git/pdf-2up-zoom-print
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## Run it


```bash
cd /Users/chat/local_git/pdf-2up-zoom-print && source .venv/bin/activate && python main.py
```

## Build a standalone .app

```bash
source .venv/bin/activate
pip install pyinstaller  # first time only
pyinstaller --windowed --name "PDF Compositor" --noconfirm main.py
```

The bundle is written to `dist/PDF Compositor.app`.

See `PLAN.md` for the current work-package backlog.
