"""The "Page #" tab: settings for page numbers stamped onto the composed
output (see `engine.PageNumberSettings`)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import Corner, PageNumberPlacement, PageNumberSettings, mirrored
from pdf2up.ui.odd_even_editor import OddEvenEditor

PLACEMENT_MAX_MM = 100.0
CORNERS: tuple[Corner, ...] = ("top_left", "top_right", "bottom_left", "bottom_right")
CORNER_LABELS = {
    "top_left": "Top left",
    "top_right": "Top right",
    "bottom_left": "Bottom left",
    "bottom_right": "Bottom right",
}


class CornerPicker(QFrame):
    """A small page-shaped box with a radio button at each corner."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.Box)
        self.setFixedSize(44, 58)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.setRowStretch(1, 1)
        grid.setColumnStretch(1, 1)
        self._group = QButtonGroup(self)
        self._buttons: dict[Corner, QRadioButton] = {}
        for corner, (row, col) in zip(CORNERS, ((0, 0), (0, 2), (2, 0), (2, 2))):
            button = QRadioButton()
            button.setToolTip(CORNER_LABELS[corner])
            button.setAccessibleName(CORNER_LABELS[corner])
            self._group.addButton(button)
            self._buttons[corner] = button
            grid.addWidget(button, row, col)
        self._buttons["bottom_right"].setChecked(True)
        self._group.buttonToggled.connect(self._on_toggled)

    def _on_toggled(self, _button, checked: bool) -> None:
        if checked:  # one toggle-off + one toggle-on per click; report once
            self.changed.emit()

    def corner(self) -> Corner:
        return next(c for c, b in self._buttons.items() if b.isChecked())

    def set_corner(self, corner: Corner) -> None:
        self._buttons[corner].setChecked(True)


class PlacementRow(QWidget):
    """Label + corner picker + X/Y (mm, inward-positive) for one placement."""

    changed = Signal()

    def __init__(self, label: str) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        self.label.setMinimumWidth(100)
        self.corner_picker = CornerPicker()
        self.x_spin = self._make_spin()
        self.y_spin = self._make_spin()
        xy = QFormLayout()
        xy.setVerticalSpacing(2)
        xy.addRow("X", self.x_spin)
        xy.addRow("Y", self.y_spin)
        layout.addWidget(self.label)
        layout.addWidget(self.corner_picker)
        layout.addLayout(xy)
        layout.addStretch(1)
        self.corner_picker.changed.connect(self.changed)

    def _make_spin(self) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(-PLACEMENT_MAX_MM, PLACEMENT_MAX_MM)
        spin.setDecimals(1)
        spin.setSingleStep(0.5)
        spin.setSuffix(" mm")
        spin.valueChanged.connect(self.changed)
        return spin

    def set_label(self, label: str) -> None:
        self.label.setText(label)

    def value(self) -> PageNumberPlacement:
        return PageNumberPlacement(
            corner=self.corner_picker.corner(), x_mm=self.x_spin.value(), y_mm=self.y_spin.value()
        )

    def set_value(self, placement: PageNumberPlacement) -> None:
        self.corner_picker.set_corner(placement.corner)
        self.x_spin.setValue(placement.x_mm)
        self.y_spin.setValue(placement.y_mm)


class PageNumbersTab(QScrollArea):
    """Scrolls (frameless) rather than squashing its rows when the window
    is too short for the whole tab."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.setWidget(content)
        layout = QVBoxLayout(content)

        self.enabled_checkbox = QCheckBox("Add page numbers")
        layout.addWidget(self.enabled_checkbox)

        self._body = QWidget()
        body = QVBoxLayout(self._body)
        body.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._body)

        grid = QGridLayout()
        self.start_spin = QSpinBox()
        self.start_spin.setRange(-9999, 99999)
        self.first_item_spin = QSpinBox()
        self.first_item_spin.setRange(1, 99999)
        self.template_edit = QLineEdit()
        self.template_edit.setPlaceholderText("{n}")
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(4.0, 48.0)
        self.size_spin.setDecimals(1)
        self.size_spin.setSingleStep(0.5)
        self.size_spin.setSuffix(" pt")
        grid.addWidget(QLabel("Start number"), 0, 0)
        grid.addWidget(self.start_spin, 0, 1)
        grid.addWidget(QLabel("Start at item #"), 0, 2)
        grid.addWidget(self.first_item_spin, 0, 3)
        grid.addWidget(QLabel("Text"), 1, 0)
        grid.addWidget(self.template_edit, 1, 1)
        grid.addWidget(QLabel("Size"), 1, 2)
        grid.addWidget(self.size_spin, 1, 3)
        body.addLayout(grid)

        hint = QLabel("{n} = page number, {total} = last number. Font: Helvetica.")
        hint.setStyleSheet("color: gray; font-size: 11px;")
        body.addWidget(hint)

        self.white_box_checkbox = QCheckBox("White box behind the number")
        self.white_box_checkbox.setToolTip("Covers page numbers already printed in the source PDF")
        body.addWidget(self.white_box_checkbox)

        self.placement_editor = OddEvenEditor(
            PlacementRow, unified_label="All pages", odd_label="Left pane (odd)", even_label="Right pane (even)"
        )
        body.addWidget(self.placement_editor)

        self.mirror_button = QPushButton("Mirror from odd → even")
        mirror_row = QHBoxLayout()
        mirror_row.addWidget(self.mirror_button)
        mirror_row.addStretch(1)
        body.addLayout(mirror_row)

        note = QLabel(
            "X/Y are measured inward from the corner of the page as drawn on the sheet "
            "(after crop, zoom and offset). Negative = outside the page."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: gray; font-size: 11px;")
        body.addWidget(note)
        layout.addStretch(1)

        self.enabled_checkbox.toggled.connect(self._on_enabled_toggled)
        self.start_spin.valueChanged.connect(self.changed)
        self.first_item_spin.valueChanged.connect(self.changed)
        # editingFinished, not textChanged: one preview update / undo entry per edit, not per keystroke
        self.template_edit.editingFinished.connect(self._on_template_edited)
        self.size_spin.valueChanged.connect(self.changed)
        self.white_box_checkbox.toggled.connect(self.changed)
        self.placement_editor.changed.connect(self._on_placement_changed)
        self.mirror_button.clicked.connect(self._on_mirror)

        self.set_value(PageNumberSettings())

    def _on_enabled_toggled(self, _checked: bool) -> None:
        self._update_enabled_ui()
        self.changed.emit()

    def _on_template_edited(self) -> None:
        if self.template_edit.text() != self._last_template:
            self._last_template = self.template_edit.text()
            self.changed.emit()

    def _on_placement_changed(self) -> None:
        self._update_enabled_ui()
        self.changed.emit()

    def _on_mirror(self) -> None:
        even_row = self.placement_editor.even_row
        even_row.blockSignals(True)  # set_value would otherwise emit once per field (3 undo entries)
        even_row.set_value(mirrored(self.placement_editor.odd_row.value()))
        even_row.blockSignals(False)
        self.changed.emit()

    def _update_enabled_ui(self) -> None:
        self._body.setEnabled(self.enabled_checkbox.isChecked())
        self.mirror_button.setVisible(self.placement_editor.mode() == "odd_even")

    def set_odd_even_labels(self, odd_label: str, even_label: str) -> None:
        self.placement_editor.odd_row.set_label(odd_label)
        self.placement_editor.even_row.set_label(even_label)

    def value(self) -> PageNumberSettings:
        return PageNumberSettings(
            enabled=self.enabled_checkbox.isChecked(),
            start_number=self.start_spin.value(),
            first_item=self.first_item_spin.value(),
            template=self.template_edit.text() or "{n}",
            font_size_pt=self.size_spin.value(),
            white_box=self.white_box_checkbox.isChecked(),
            placement_mode=self.placement_editor.mode(),  # type: ignore[arg-type]
            unified=self.placement_editor.unified_row.value(),
            odd=self.placement_editor.odd_row.value(),
            even=self.placement_editor.even_row.value(),
        )

    def set_value(self, pn: PageNumberSettings) -> None:
        """Restore every widget without emitting `changed`."""
        self.blockSignals(True)
        self.enabled_checkbox.setChecked(pn.enabled)
        self.start_spin.setValue(pn.start_number)
        self.first_item_spin.setValue(pn.first_item)
        self.template_edit.setText(pn.template)
        self._last_template = pn.template
        self.size_spin.setValue(pn.font_size_pt)
        self.white_box_checkbox.setChecked(pn.white_box)
        self.placement_editor.set_state(pn.placement_mode, pn.unified, pn.odd, pn.even)
        self._update_enabled_ui()
        self.blockSignals(False)
