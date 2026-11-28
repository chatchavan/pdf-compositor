"""Headless tests for opening/saving files from the main window: remembered
dialog folders and drag-and-drop onto the preview."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QFileDialog

from pdf2up.settings_store import SettingsStore
from pdf2up.ui.main_window import MainWindow

SAMPLE = Path(__file__).resolve().parent.parent / "test" / "test_input.pdf"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(app, tmp_path):
    store = SettingsStore(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    w = MainWindow(settings_store=store)
    w.resize(1200, 800)
    w.show()
    app.processEvents()
    yield w
    w.close()


def _drop_on_preview(app, win, path: Path) -> None:
    """Send the drag/drop to the top-level QWindow, so Qt itself picks the
    drop target under the cursor (as a real drag from Finder would)."""
    view = win.preview.view if win.preview.view.isVisible() else win.preview.drop_hint
    target = view.mapTo(win, view.rect().center())
    pos = QPointF(target)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    actions = Qt.DropAction.CopyAction
    buttons, mods = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(target, actions, mime, buttons, mods)
    app.sendEvent(win.windowHandle(), enter)
    app.sendEvent(win.windowHandle(), QDropEvent(pos, actions, mime, buttons, mods))
    app.processEvents()


def test_drop_pdf_on_empty_and_loaded_preview(app, win):
    _drop_on_preview(app, win, SAMPLE)
    assert win.working is not None
    first = win.working
    _drop_on_preview(app, win, SAMPLE)  # now over the loaded QGraphicsView
    assert win.working is not first


def test_open_and_save_dialogs_remember_their_folders(win, tmp_path, monkeypatch):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    seen = {}

    def fake_open(_parent, _title, start, _filter):
        seen["open"] = start
        return str(SAMPLE), ""

    def fake_save(_parent, _title, suggested, _filter):
        seen["save"] = suggested
        return str(out_dir / "x.pdf"), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake_open)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)

    win._open_dialog()
    win._save_dialog()
    assert seen == {"open": "", "save": str(SAMPLE.parent / f"{SAMPLE.stem}-2up.pdf")}

    win._open_dialog()
    win._save_dialog()
    assert seen["open"] == str(SAMPLE.parent)
    assert seen["save"] == str(out_dir / f"{SAMPLE.stem}-2up.pdf")
    assert (out_dir / "x.pdf").exists()


def test_cmd_p_opens_print_dialog(app, win, monkeypatch):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest

    calls = []
    monkeypatch.setattr("pdf2up.ui.main_window.print_pdf_bytes", lambda data: calls.append(data) or False)
    win._load(SAMPLE)
    app.processEvents()
    win.page_strip.setFocus()  # shortcut must work regardless of the focused child
    app.processEvents()
    QTest.keySequence(win.windowHandle(), QKeySequence(QKeySequence.StandardKey.Print))
    app.processEvents()
    assert len(calls) == 1 and calls[0][:5] == b"%PDF-"
