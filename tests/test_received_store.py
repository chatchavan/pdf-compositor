import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import subprocess
import sys
from pathlib import Path

import pytest

import pdf2up.received_store as rs

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "test" / "test_input.pdf"


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/tmp/a.pdf", True),
        ("/private/var/folders/x/T/a.pdf", True),
        ("/var/spool/cups/a.pdf", True),
        (str(Path.home() / "Library/Containers/com.apple.Safari/Data/tmp/a.pdf"), True),
        (str(Path.home() / "Library/Caches/x/a.pdf"), True),
        (str(Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/a.pdf"), False),
        (str(Path.home() / "Documents/tmp/a.pdf"), False),
        (str(SAMPLE), False),
    ],
)
def test_is_temporary(path, expected):
    assert rs.is_temporary(Path(path)) is expected


def test_temporary_pdf_is_copied_without_overwriting(tmp_path):
    source = tmp_path / "My Report.pdf"  # pytest's tmp_path is under /private/var
    source.write_bytes(b"one")
    store = tmp_path / "store"
    first = rs.keep_if_temporary(str(source), store)
    source.write_bytes(b"two")
    second = rs.keep_if_temporary(str(source), store)
    source.unlink()
    assert (Path(first).name, Path(first).read_bytes()) == ("My Report.pdf", b"one")
    assert (Path(second).name, Path(second).read_bytes()) == ("My Report-1.pdf", b"two")
    assert rs.keep_if_temporary(first, store) == first  # already ours


def test_other_files_and_failed_copies_are_opened_in_place(tmp_path):
    assert rs.keep_if_temporary(str(SAMPLE), tmp_path / "store") == str(SAMPLE)
    missing = str(tmp_path / "missing.pdf")
    assert rs.keep_if_temporary(missing, tmp_path / "store") == missing


_OPEN_EVENT_SCRIPT = """
import sys
from pathlib import Path
from PySide6.QtCore import QSettings, QUrl
from PySide6.QtGui import QFileOpenEvent
from PySide6.QtWidgets import QFileDialog
import pdf2up.app as app_module, pdf2up.ui.main_window as mw
from pdf2up.settings_store import SettingsStore

tmp, source = Path(sys.argv[1]), Path(sys.argv[2])
app_module.default_received_dir = mw.default_received_dir = lambda: tmp / "store"
mw.default_autosave_dir = lambda: tmp / "printed"
app = app_module.CompositorApplication([])
app.sendEvent(app, QFileOpenEvent(QUrl.fromLocalFile(str(source))))  # before the window exists
source.unlink()
win = mw.MainWindow(SettingsStore(QSettings(str(tmp / "s.ini"), QSettings.Format.IniFormat)))
app.window = win
assert win.working.source_path == str(tmp / "store" / source.name), win.working.source_path
seen = []
QFileDialog.getSaveFileName = lambda _p, _t, suggested, _f: (seen.append(suggested), ("", ""))[1]
win._save_dialog()
assert seen == [str(Path.home() / "Documents" / f"{source.stem}-2up.pdf")], seen
print("ok")
"""


def test_open_event_works_on_a_copy_and_save_suggests_documents(tmp_path):
    """In its own process: it needs its own QApplication subclass."""
    source = tmp_path / "Web page.pdf"
    source.write_bytes(SAMPLE.read_bytes())
    result = subprocess.run(
        [sys.executable, "-c", _OPEN_EVENT_SCRIPT, str(tmp_path), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.stdout.strip() == "ok", result.stderr
