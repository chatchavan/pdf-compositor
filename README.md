# PDF 2-up

An app for composing a PDF print-out in 2-up (or 4-up) layout.

## Run it

```bash
cd /Users/chat/local_git/pdf-2up-zoom-print
python3 -m venv .venv          # first time only
source .venv/bin/activate
pip install -r requirements.txt  # first time only
python main.py
```

## Build a standalone .app

```bash
source .venv/bin/activate
pip install pyinstaller  # first time only
pyinstaller --windowed --name "PDF 2-up" --noconfirm main.py
```

The bundle is written to `dist/PDF 2-up.app`.

See `PLAN.md` for the current work-package backlog.
