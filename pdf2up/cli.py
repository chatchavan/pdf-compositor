"""Command line for other tools (used by assignment_processor's 2-up printing).

    .venv/bin/python -m pdf2up.cli profiles
        -> {"profiles": ["name", ...]}
    .venv/bin/python -m pdf2up.cli compose --profile NAME IN.pdf OUT.pdf
        -> {"output": "OUT.pdf", "sheets": N, "pages": M}

Profiles are the named profiles saved in the app (same QSettings store). Errors are printed as
{"error": "..."} with exit code 1. No GUI is started.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import WorkingDocument, compose
from .settings_store import SettingsStore


def _emit(obj) -> None:
    json.dump(obj, sys.stdout)
    sys.stdout.write("\n")


def cmd_profiles(_a) -> dict:
    return {"profiles": SettingsStore().list_profile_names()}


def cmd_compose(a) -> dict:
    settings = SettingsStore().load_profile(a.profile)
    if settings is None:
        raise ValueError(f'no saved profile named "{a.profile}" (open PDF Compositor and save one)')
    with WorkingDocument(a.input) as working:
        out = compose(working, settings)
        pages = working.page_count
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    tmp = a.output + ".tmp"
    out.save(tmp, garbage=3, deflate=True)
    sheets = out.page_count
    out.close()
    Path(tmp).replace(a.output)
    return {"output": a.output, "sheets": sheets, "pages": pages, "mode": settings.mode}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pdf2up.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("profiles", help="list the saved profile names")
    s.set_defaults(func=cmd_profiles)
    s = sub.add_parser("compose", help="compose a PDF with a saved profile")
    s.add_argument("--profile", required=True)
    s.add_argument("input")
    s.add_argument("output")
    s.set_defaults(func=cmd_compose)
    a = ap.parse_args(argv)
    try:
        _emit(a.func(a))
        return 0
    except Exception as e:  # reported as JSON for the calling app
        _emit({"error": f"{type(e).__name__}: {e}"})
        return 1


if __name__ == "__main__":
    sys.exit(main())
