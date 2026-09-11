from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import CompositionSettings, OffsetXY, Orientation as OrientationName, SheetSizeName

GAP_STEPS_PER_CM = 10  # slider is in 0.1cm units
ZOOM_MIN_PCT = 10
ZOOM_MAX_PCT = 200
GAP_MAX_CM = 5.0


class OffsetRow(QWidget):
    changed = Signal()

    def __init__(self, label: str) -> None:
        super().__init__()
        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.x_spin = QDoubleSpinBox()
        self.x_spin.setRange(-10.0, 10.0)
        self.x_spin.setSingleStep(0.1)
        self.x_spin.setSuffix(" cm")
        self.y_spin = QDoubleSpinBox()
        self.y_spin.setRange(-10.0, 10.0)
        self.y_spin.setSingleStep(0.1)
        self.y_spin.setSuffix(" cm")
        layout.addRow(f"{label} X", self.x_spin)
        layout.addRow(f"{label} Y", self.y_spin)
        self.x_spin.valueChanged.connect(self.changed)
        self.y_spin.valueChanged.connect(self.changed)

    def value(self) -> OffsetXY:
        return OffsetXY(x_cm=self.x_spin.value(), y_cm=self.y_spin.value())


class ControlsPanel(QWidget):
    changed = Signal()
    save_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)

        sheet_row = QFormLayout()
        self.sheet_combo = QComboBox()
        self.sheet_combo.addItems(["A4", "A3"])
        sheet_row.addRow("Sheet size", self.sheet_combo)
        layout.addLayout(sheet_row)

        orientation_box = QGroupBox("Output orientation")
        orientation_row = QHBoxLayout(orientation_box)
        self.landscape_radio = QRadioButton("Landscape")
        self.landscape_radio.setChecked(True)
        self.portrait_radio = QRadioButton("Portrait")
        orientation_row.addWidget(self.landscape_radio)
        orientation_row.addWidget(self.portrait_radio)
        layout.addWidget(orientation_box)

        zoom_box = QGroupBox("Zoom (before composing)")
        zoom_layout = QHBoxLayout(zoom_box)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(ZOOM_MIN_PCT, ZOOM_MAX_PCT)
        self.zoom_slider.setValue(100)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(45)
        zoom_layout.addWidget(self.zoom_slider)
        zoom_layout.addWidget(self.zoom_label)
        layout.addWidget(zoom_box)

        gap_box = QGroupBox("Gap between the two pages")
        gap_layout = QHBoxLayout(gap_box)
        self.gap_slider = QSlider(Qt.Orientation.Horizontal)
        self.gap_slider.setRange(0, int(GAP_MAX_CM * GAP_STEPS_PER_CM))
        self.gap_label = QLabel("0.0 cm")
        self.gap_label.setMinimumWidth(45)
        gap_layout.addWidget(self.gap_slider)
        gap_layout.addWidget(self.gap_label)
        layout.addWidget(gap_box)

        offset_box = QGroupBox("Position offset")
        offset_layout = QVBoxLayout(offset_box)
        mode_row = QHBoxLayout()
        self.unified_radio = QRadioButton("Same for all pages")
        self.unified_radio.setChecked(True)
        self.odd_even_radio = QRadioButton("Different for odd/even")
        mode_row.addWidget(self.unified_radio)
        mode_row.addWidget(self.odd_even_radio)
        offset_layout.addLayout(mode_row)

        self.unified_offset = OffsetRow("Offset")
        self.odd_offset = OffsetRow("Left pane (odd)")
        self.even_offset = OffsetRow("Right pane (even)")
        self.odd_offset.setVisible(False)
        self.even_offset.setVisible(False)

        offset_layout.addWidget(self.unified_offset)
        offset_layout.addWidget(self.odd_offset)
        offset_layout.addWidget(self.even_offset)
        layout.addWidget(offset_box)

        self.reset_settings_button = QPushButton("Reset settings")
        layout.addWidget(self.reset_settings_button)

        self.save_button = QPushButton("Save 2-up PDF…")
        layout.addWidget(self.save_button)
        layout.addStretch(1)

        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        self.gap_slider.valueChanged.connect(self._on_gap_changed)
        self.sheet_combo.currentTextChanged.connect(lambda _: self.changed.emit())
        self.landscape_radio.toggled.connect(lambda _: self.changed.emit())
        self.unified_radio.toggled.connect(self._on_mode_toggled)
        self.unified_offset.changed.connect(self.changed)
        self.odd_offset.changed.connect(self.changed)
        self.even_offset.changed.connect(self.changed)
        self.reset_settings_button.clicked.connect(self._on_reset_settings)
        self.save_button.clicked.connect(self.save_clicked)

    def _on_zoom_changed(self, value: int) -> None:
        self.zoom_label.setText(f"{value}%")
        self.changed.emit()

    def _on_gap_changed(self, value: int) -> None:
        cm = value / GAP_STEPS_PER_CM
        self.gap_label.setText(f"{cm:.1f} cm")
        self.changed.emit()

    def _on_mode_toggled(self, unified_checked: bool) -> None:
        self.unified_offset.setVisible(unified_checked)
        self.odd_offset.setVisible(not unified_checked)
        self.even_offset.setVisible(not unified_checked)
        self.changed.emit()

    def _on_reset_settings(self) -> None:
        """Resets zoom/gap/offset/sheet-size/orientation only — separate
        from the page strip's own Reset (which resets page edits)."""
        self.sheet_combo.setCurrentText("A4")
        self.landscape_radio.setChecked(True)
        self.zoom_slider.setValue(100)
        self.gap_slider.setValue(0)
        self.unified_radio.setChecked(True)
        for offset_row in (self.unified_offset, self.odd_offset, self.even_offset):
            offset_row.x_spin.setValue(0.0)
            offset_row.y_spin.setValue(0.0)
        self.changed.emit()

    def set_orientation(self, orientation: OrientationName) -> None:
        if orientation == "portrait":
            self.portrait_radio.setChecked(True)
        else:
            self.landscape_radio.setChecked(True)

    def settings(self) -> CompositionSettings:
        sheet_size: SheetSizeName = self.sheet_combo.currentText()  # type: ignore[assignment]
        orientation: OrientationName = "portrait" if self.portrait_radio.isChecked() else "landscape"
        return CompositionSettings(
            sheet_size=sheet_size,
            orientation=orientation,
            zoom=self.zoom_slider.value() / 100.0,
            gap_cm=self.gap_slider.value() / GAP_STEPS_PER_CM,
            offset_mode="unified" if self.unified_radio.isChecked() else "odd_even",
            unified_offset=self.unified_offset.value(),
            odd_offset=self.odd_offset.value(),
            even_offset=self.even_offset.value(),
        )
