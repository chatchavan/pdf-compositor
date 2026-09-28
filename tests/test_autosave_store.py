import time
from datetime import datetime
from pathlib import Path

from pdf2up.autosave_store import autosave_filename, cleanup_old_autosaves


def test_autosave_filename_uses_stem_and_timestamp() -> None:
    name = autosave_filename("MySource", when=datetime(2026, 9, 28, 14, 32, 1))
    assert name == "MySource-2026-09-28T14-32-01.pdf"


def test_cleanup_missing_directory_is_noop(tmp_path: Path) -> None:
    assert cleanup_old_autosaves(tmp_path / "does-not-exist") == 0


def test_cleanup_removes_only_stale_files(tmp_path: Path) -> None:
    now = time.time()
    fresh = tmp_path / "fresh.pdf"
    stale = tmp_path / "stale.pdf"
    fresh.write_bytes(b"x")
    stale.write_bytes(b"x")

    fourteen_days = 14 * 86400
    import os

    os.utime(fresh, (now - 1, now - 1))
    os.utime(stale, (now - fourteen_days - 3600, now - fourteen_days - 3600))

    removed = cleanup_old_autosaves(tmp_path, max_age_days=14.0, now=now)

    assert removed == 1
    assert fresh.exists()
    assert not stale.exists()


def test_cleanup_ignores_subdirectories(tmp_path: Path) -> None:
    (tmp_path / "subdir").mkdir()
    assert cleanup_old_autosaves(tmp_path, max_age_days=0.0) == 0
