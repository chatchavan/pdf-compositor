#!/bin/bash
cd "$(dirname "$0")"

.venv/bin/python3 -m PyInstaller --windowed --name "PDF Compositor" --noconfirm main.py

open ./dist