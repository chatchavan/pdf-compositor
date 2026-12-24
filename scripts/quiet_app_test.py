"""Try the built app without disturbing whoever is using this Mac.

    .venv/bin/python scripts/quiet_app_test.py [path to .app]

Tests a temporary copy of the app that is marked as a background ("UI
element") app under its own bundle id: macOS then never makes it the
frontmost app by launching it, and it can't be confused with a copy the user
has open. Opens two temporary PDFs in it the way the print dialog does (app
closed, then already running) and checks that each was received. If the copy
does become frontmost it is stopped at once and the test fails. Uses a
scratch folder instead of the user's settings and files, and stops only the
process it started."""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pdf2up.quiet_test import ENV_VAR, SCREENSHOT_FILE, STATE_FILE  # noqa: E402

DEFAULT_APP = Path("/Applications/PDF Compositor.app")
TIMEOUT_S = 30
# Without this, Qt activates itself at launch, even a background app (QTBUG-32224).
QT_NO_ACTIVATE = "QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"


def make_test_copy(app: Path, scratch: Path) -> Path:
    copy = scratch / "PDF Compositor Quiet Test.app"
    subprocess.run(["cp", "-cR", str(app.resolve()), str(copy)], check=True)  # -c: APFS clone, no extra space
    plist_path = copy / "Contents/Info.plist"
    with plist_path.open("rb") as f:
        info = plistlib.load(f)
    info |= {"LSUIElement": True, "CFBundleIdentifier": "local.pdf-compositor.quiet-test"}
    del info["CFBundleDocumentTypes"]  # keep the copy out of "Open With"
    with plist_path.open("wb") as f:
        plistlib.dump(info, f)
    subprocess.run(["codesign", "--force", "--sign", "-", str(copy)], check=True, capture_output=True)
    return copy


def frontmost_pid() -> int | None:
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    info = subprocess.run(["lsappinfo", "info", "-only", "pid", asn], capture_output=True, text=True).stdout
    match = re.search(r"\bpid\s*=\s*(\d+)", info)
    return int(match.group(1)) if match else None


def pids_of(app: Path) -> list[int]:
    lines = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout.splitlines()
    binary = str(app / "Contents/MacOS")
    return [int(line.split()[0]) for line in lines if line.split(maxsplit=1)[1].startswith(binary)]


def stop(app: Path) -> None:
    for pid in pids_of(app):
        os.kill(pid, signal.SIGKILL)


class FrontWatcher(threading.Thread):
    """Records which processes were frontmost while the test ran, and stops
    the app under test as soon as it is one of them."""

    def __init__(self, app: Path) -> None:
        super().__init__(daemon=True)
        self._app = app
        self._start = time.monotonic()
        self.timeline: list[tuple[float, int | None]] = []
        self.samples = 0
        self.stolen = False
        self.done = threading.Event()

    def run(self) -> None:
        while not self.done.is_set():
            pid = frontmost_pid()
            self.samples += 1
            if not self.timeline or self.timeline[-1][1] != pid:
                self.timeline.append((round(time.monotonic() - self._start, 2), pid))
                if pid in pids_of(self._app):
                    self.stolen = True
                    stop(self._app)
            time.sleep(0.02)


def open_quietly(app: Path, pdf: Path, scratch: Path, watcher: FrontWatcher) -> dict:
    """-g: stay in the background."""
    state_file = scratch / STATE_FILE
    state_file.unlink(missing_ok=True)
    subprocess.run(
        ["open", "-g", "-F", "--env", f"{ENV_VAR}={scratch}", "--env", f"{QT_NO_ACTIVATE}=1", "-a", str(app), str(pdf)],
        check=True,
        capture_output=True,  # `open` notes that a running app keeps its environment
        timeout=TIMEOUT_S,
    )
    deadline = time.monotonic() + TIMEOUT_S
    while not state_file.exists():
        if watcher.stolen:
            raise AssertionError(f"the app took the focus: {watcher.timeline}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"the app didn't report opening {pdf.name}")
        time.sleep(0.1)
    return json.loads(state_file.read_text())


def main() -> int:
    app = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_APP
    # resolve(): /var is a link to /private/var, and process paths use the latter.
    scratch = Path(tempfile.mkdtemp(prefix="pdf-compositor-test-")).resolve()
    copy = make_test_copy(app, scratch)
    watcher = FrontWatcher(copy)
    watcher.start()
    pid = None
    try:
        for name in ("First.pdf", "Second.pdf"):
            pdf = scratch / name
            shutil.copyfile(ROOT / "test" / "test_input.pdf", pdf)
            state = open_quietly(copy, pdf, scratch, watcher)
            assert pid in (None, state["pid"]), "a second instance was started"
            pid = state["pid"]
            assert state["source"] == str(scratch / "Received" / name), state
            assert not state["active"], state
            print(f"ok: {name} opened on screen {state['screen']}")
            time.sleep(1)  # a late focus grab would show up here
    finally:
        watcher.done.set()
        watcher.join()
        stop(copy)
        shutil.rmtree(copy)
    assert not watcher.stolen, f"the app took the focus: {watcher.timeline}"
    assert None not in [p for _, p in watcher.timeline], "couldn't tell which app was frontmost"
    print(f"ok: never frontmost ({watcher.samples} samples; frontmost: {watcher.timeline})")
    print(f"screenshot: {scratch / SCREENSHOT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
