"""Private copies of PDFs that macOS hands over from a temporary place, mostly
from the print dialog's PDF menu. The system may delete the original at any
time, so the app works on a copy. Swept like the printed-but-unsaved
autosaves (see `autosave_store`)."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from pdf2up.autosave_store import APP_SUPPORT_DIRNAME

log = logging.getLogger(__name__)

RECEIVED_SUBDIR = "Received"


def default_received_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / APP_SUPPORT_DIRNAME / RECEIVED_SUBDIR


def is_temporary(path: Path) -> bool:
    """Whether `path` is somewhere the system cleans up: /tmp, /var (per-user
    temp and print spool folders), or a temp/cache folder in the Library
    (sandboxed apps have their own inside their container)."""
    resolved = path.resolve()
    if any(resolved.is_relative_to(root) for root in ("/private/tmp", "/private/var")):
        return True
    library = (Path.home() / "Library").resolve()
    if not resolved.is_relative_to(library):
        return False
    folders = {part.lower() for part in resolved.relative_to(library).parts[:-1]}
    return bool(folders & {"tmp", "caches", "temporaryitems"})


def keep_if_temporary(path: str, directory: Path) -> str:
    """The path to open for a PDF handed over as `path`: a copy in
    `directory` if it is temporary, otherwise `path` itself (also when the
    copy fails, so the PDF can still be opened)."""
    source = Path(path)
    if not is_temporary(source) or source.resolve().is_relative_to(directory.resolve()):
        return path
    try:
        directory.mkdir(parents=True, exist_ok=True)
        stem = source.stem or "Printed document"
        target = directory / f"{stem}.pdf"
        n = 1
        while target.exists():
            target = directory / f"{stem}-{n}.pdf"
            n += 1
        shutil.copyfile(source, target)  # not copy2: its age counts from now
    except OSError:
        log.warning("Couldn't keep a copy of %s", path, exc_info=True)
        return path
    return str(target)
