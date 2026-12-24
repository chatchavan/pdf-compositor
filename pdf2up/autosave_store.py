"""Disaster-recovery cache for PDFs the user printed but never explicitly
saved via "Save 2-up/4-up PDF...". Not a user-facing feature -- just a
safety net, swept for anything older than two weeks on the next app start.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from pdf2up import quiet_test

APP_SUPPORT_DIRNAME = "PDF Compositor"
AUTOSAVE_SUBDIR = "Printed"
MAX_AGE_DAYS = 14.0


def app_support_dir() -> Path:
    return quiet_test.scratch_dir() or Path.home() / "Library" / "Application Support" / APP_SUPPORT_DIRNAME


def default_autosave_dir() -> Path:
    return app_support_dir() / AUTOSAVE_SUBDIR


def autosave_filename(source_stem: str, when: datetime | None = None) -> str:
    when = when if when is not None else datetime.now()
    return f"{source_stem}-{when.strftime('%Y-%m-%dT%H-%M-%S')}.pdf"


def cleanup_old_autosaves(directory: Path, max_age_days: float = MAX_AGE_DAYS, now: float | None = None) -> int:
    """Deletes files in `directory` older than `max_age_days`; returns the
    count removed. A missing directory is a no-op (nothing to clean yet)."""
    if not directory.is_dir():
        return 0
    cutoff = (now if now is not None else time.time()) - max_age_days * 86400
    removed = 0
    for entry in directory.iterdir():
        if not entry.is_file():
            continue
        try:
            if entry.stat().st_mtime < cutoff:
                entry.unlink()
                removed += 1
        except OSError:
            continue
    return removed
