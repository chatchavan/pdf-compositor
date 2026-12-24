"""Try the built app without disturbing whoever is using this Mac.

    .venv/bin/python scripts/quiet_app_test.py [path to .app or a link to it]

Opens two temporary PDFs the way the print dialog does (app closed, then
already running), checks that each was received, and that the app never became
the frontmost one. Uses a scratch folder instead of the user's settings and
files, and stops only the process it started."""

from __future__ import annotations

import json
import os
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

DEFAULT_APP = Path.home() / "Library/PDF Services/Open in PDF Compositor"
TIMEOUT_S = 30


def frontmost_pid() -> int | None:
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    info = subprocess.run(["lsappinfo", "info", "-only", "pid", asn], capture_output=True, text=True).stdout
    match = re.search(r"\bpid\s*=\s*(\d+)", info)
    return int(match.group(1)) if match else None


class FrontWatcher(threading.Thread):
    """Every process that was frontmost while the test ran."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.pids: list[int | None] = []
        self.samples = 0
        self.done = threading.Event()

    def run(self) -> None:
        while not self.done.is_set():
            pid = frontmost_pid()
            self.samples += 1
            if not self.pids or self.pids[-1] != pid:
                self.pids.append(pid)
            time.sleep(0.03)


def running_instances(app: Path) -> list[str]:
    binary = str(app.resolve() / "Contents/MacOS")
    lines = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout.splitlines()
    return [line.split()[0] for line in lines if binary in line and str(os.getpid()) != line.split()[0]]


def open_quietly(app: Path, pdf: Path, scratch: Path) -> dict:
    """-g: stay in the background."""
    state_file = scratch / STATE_FILE
    state_file.unlink(missing_ok=True)
    subprocess.run(
        ["open", "-g", "-F", "--env", f"{ENV_VAR}={scratch}", "-a", str(app), str(pdf)], check=True, timeout=TIMEOUT_S
    )
    deadline = time.monotonic() + TIMEOUT_S
    while not state_file.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"the app didn't report opening {pdf.name}")
        time.sleep(0.1)
    return json.loads(state_file.read_text())


def main() -> int:
    app = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_APP
    if running := running_instances(app):
        # The PDFs would go to the user's own window.
        print(f"SKIPPED: PDF Compositor is already running (pid {', '.join(running)}).")
        return 2

    scratch = Path(tempfile.mkdtemp(prefix="pdf-compositor-test-")).resolve()
    watcher = FrontWatcher()
    watcher.start()
    pid = None
    try:
        for name in ("First.pdf", "Second.pdf"):
            pdf = scratch / name
            shutil.copyfile(ROOT / "test" / "test_input.pdf", pdf)
            state = open_quietly(app, pdf, scratch)
            assert pid in (None, state["pid"]), "a second instance was started"
            pid = state["pid"]
            assert state["source"] == str(scratch / "Received" / name), state
            assert not state["active"], state
            print(f"ok: {name} opened on screen {state['screen']}")
            time.sleep(1)  # a late focus grab would show up here
    finally:
        watcher.done.set()
        watcher.join()
        for leftover in [pid] if pid else running_instances(app):  # none were running before
            os.kill(int(leftover), signal.SIGTERM)
    assert None not in watcher.pids, "couldn't tell which app was frontmost"
    assert pid not in watcher.pids, "the app took the focus"
    print(f"ok: never frontmost ({watcher.samples} samples; frontmost: pid {watcher.pids})")
    print(f"screenshot: {scratch / SCREENSHOT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
