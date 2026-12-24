import sys

from PySide6.QtCore import QEvent, QSettings
from PySide6.QtWidgets import QApplication

from pdf2up import quiet_test
from pdf2up.received_store import default_received_dir, keep_if_temporary
from pdf2up.settings_store import SettingsStore
from pdf2up.ui.main_window import MainWindow


def pdf_from_argv(argv: list[str]) -> str | None:
    """The PDF to open at startup: the first non-option argument after the
    program name (`python main.py file.pdf`, or the bundled executable run
    with a path). Qt has already removed its own options from `argv`."""
    for arg in argv[1:]:
        if not arg.startswith("-"):
            return arg
    return None


class CompositorApplication(QApplication):
    """Opens PDFs handed over by macOS (`open -a "PDF Compositor" file.pdf`,
    dropping on the Dock icon, "Open in PDF Compositor" in the print dialog's
    PDF menu): Qt delivers the open-document Apple Event as
    a QFileOpenEvent on the application. One that arrives before the window
    exists is kept until `window` is set."""

    def __init__(self, argv: list[str]) -> None:
        super().__init__(argv)
        self._window: MainWindow | None = None
        self._pending: str | None = None

    @property
    def window(self) -> MainWindow | None:
        return self._window

    @window.setter
    def window(self, window: MainWindow) -> None:
        self._window = window
        if self._pending:
            path, self._pending = self._pending, None
            window.open_file(path)

    def event(self, e: QEvent) -> bool:  # noqa: N802 - Qt override
        if e.type() == QEvent.Type.FileOpen and e.file():
            # Copied right away: a printed PDF is a temporary file.
            path = keep_if_temporary(e.file(), default_received_dir())
            if self._window is not None:
                self._window.open_file(path)
            else:
                self._pending = path
            return True
        return super().event(e)


def main() -> int:
    app = CompositorApplication(sys.argv)
    quiet_dir = quiet_test.scratch_dir()
    if quiet_dir is None:
        window = MainWindow()
    else:
        quiet_test.make_app_unfocusable()
        settings = QSettings(str(quiet_dir / "settings.ini"), QSettings.Format.IniFormat)
        window = MainWindow(SettingsStore(settings))
        quiet_test.prepare_window(window)
    window.show()
    path = pdf_from_argv(app.arguments())
    if path:
        window.open_file(path)
    app.window = window
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
