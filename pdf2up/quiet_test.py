"""Quiet test mode, for trying the real (built) app while someone is working
on this Mac. Set PDF_COMPOSITOR_QUIET_TEST to a scratch folder: the app then
never takes keyboard focus, opens on a secondary screen if there is one, and
keeps its settings and files in that folder instead of the user's own.
Run it through `scripts/quiet_app_test.py`."""

from __future__ import annotations

import json
import os
from pathlib import Path

ENV_VAR = "PDF_COMPOSITOR_QUIET_TEST"
STATE_FILE = "state.json"
SCREENSHOT_FILE = "window.png"


def scratch_dir() -> Path | None:
    """The test's folder, or None in normal use."""
    value = os.environ.get(ENV_VAR)
    return Path(value) if value else None


def make_app_unfocusable() -> None:
    """Call right after creating the QApplication: as an "accessory" the app
    has no Dock icon or menu bar and isn't activated by macOS."""
    import AppKit

    AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)


def prepare_window(window) -> None:
    """Call before `window.show()`."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
    primary = QGuiApplication.primaryScreen()
    screen = next((s for s in QGuiApplication.screens() if s is not primary), primary)
    area = screen.availableGeometry()
    window.resize(window.size().boundedTo(area.size()))
    window.move(area.topLeft())


def report(window, directory: Path) -> None:
    """What the test script checks: written after each opened PDF."""
    window.grab().save(str(directory / SCREENSHOT_FILE))
    state = {
        "pid": os.getpid(),
        "source": window.working.source_path if window.working else None,
        "screen": window.screen().name(),
        "active": window.isActiveWindow(),
    }
    partial = directory / (STATE_FILE + ".part")
    partial.write_text(json.dumps(state))
    partial.replace(directory / STATE_FILE)
