from PySide6.QtWidgets import QLabel, QMainWindow, QVBoxLayout, QWidget


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PDF 2-up")
        self.resize(1000, 700)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(QLabel("PDF 2-up — drop a PDF to begin"))
        self.setCentralWidget(central)
