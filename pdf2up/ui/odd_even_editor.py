"""A "Same for all pages" / "Different for odd/even" switch shared by the
crop, offset and page-number settings."""

from typing import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QRadioButton, QVBoxLayout, QWidget


class OddEvenEditor(QWidget):
    """A "Same for all pages" / "Different for odd/even" radio pair plus the
    one-or-two value rows it switches between. `row_factory(label)` builds
    each row, which must expose `changed`, `value()` and `set_value()`."""

    changed = Signal()

    def __init__(
        self,
        row_factory: Callable[[str], QWidget],
        unified_label: str,
        odd_label: str,
        even_label: str,
    ) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        mode_row = QHBoxLayout()
        self.unified_radio = QRadioButton("Same for all pages")
        self.unified_radio.setChecked(True)
        self.odd_even_radio = QRadioButton("Different for odd/even")
        mode_row.addWidget(self.unified_radio)
        mode_row.addWidget(self.odd_even_radio)
        layout.addLayout(mode_row)

        self.unified_row = row_factory(unified_label)
        self.odd_row = row_factory(odd_label)
        self.even_row = row_factory(even_label)
        layout.addWidget(self.unified_row)
        layout.addWidget(self.odd_row)
        layout.addWidget(self.even_row)
        layout.addStretch(1)
        self._update_row_visibility()

        self.unified_radio.toggled.connect(self._on_mode_toggled)
        for row in (self.unified_row, self.odd_row, self.even_row):
            row.changed.connect(self.changed)

    def _update_row_visibility(self) -> None:
        unified = self.unified_radio.isChecked()
        self.unified_row.setVisible(unified)
        self.odd_row.setVisible(not unified)
        self.even_row.setVisible(not unified)

    def _on_mode_toggled(self, _checked: bool) -> None:
        self._update_row_visibility()
        self.changed.emit()

    def mode(self) -> str:
        return "unified" if self.unified_radio.isChecked() else "odd_even"

    def set_state(self, mode: str, unified, odd, even) -> None:
        """Restore every widget without emitting `changed` of its own."""
        self.blockSignals(True)
        self.unified_radio.setChecked(mode == "unified")
        self.odd_even_radio.setChecked(mode != "unified")
        self._update_row_visibility()
        self.unified_row.set_value(unified)
        self.odd_row.set_value(odd)
        self.even_row.set_value(even)
        self.blockSignals(False)
