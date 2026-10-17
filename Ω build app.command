#!/bin/bash
set -e  # don't install if the build fails
cd "$(dirname "$0")"

.venv/bin/python3 -m PyInstaller --windowed --name "PDF Compositor" --noconfirm main.py

# Replace (not merge into) the installed copy, so no stale files linger.
rm -rf "/Applications/PDF Compositor.app"
ditto "dist/PDF Compositor.app" "/Applications/PDF Compositor.app"

open ./dist
