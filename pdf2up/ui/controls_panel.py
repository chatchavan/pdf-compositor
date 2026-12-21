from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pdf2up.engine import (
    CompositionSettings,
    CropMargins,
    Mode as ModeName,
    OffsetXY,
    Orientation as OrientationName,
    PageNumberSettings,
    SheetSizeName,
)
from pdf2up.ui.odd_even_editor import OddEvenEditor
from pdf2up.ui.page_order_picker import PageOrderPicker
from pdf2up.ui.page_numbers_tab import PageNumbersTab

GAP_STEPS_PER_CM = 10  # slider is in 0.1cm units
ZOOM_MIN_PCT = 10
ZOOM_MAX_PCT = 200
GAP_MAX_CM = 5.0  # the gap range is symmetric: negative pulls the panes toward the center
CROP_MAX_CM = 15.0
MARGIN_GUIDE_DEFAULT_MM = 8.0
MARGIN_GUIDE_MAX_MM = 50.0

MODE_LABELS: dict[ModeName, str] = {"1up": "1-up", "2up": "2-up", "4up": "4-up"}
MODE_BY_LABEL = {label: mode for mode, label in MODE_LABELS.items()}

PROFILE_PLACEHOLDER = "Profile"  # default item -- a no-op, equivalent to the old "(none)"
PROFILE_SAVE_ITEM = "Save…"
PROFILE_MANAGE_ITEM = "Manage…"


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
        self._layout = layout
        self.x_spin.valueChanged.connect(self.changed)
        self.y_spin.valueChanged.connect(self.changed)

    def set_label(self, label: str) -> None:
        self._layout.labelForField(self.x_spin).setText(f"{label} X")
        self._layout.labelForField(self.y_spin).setText(f"{label} Y")

    def value(self) -> OffsetXY:
        return OffsetXY(x_cm=self.x_spin.value(), y_cm=self.y_spin.value())

    def set_value(self, offset: OffsetXY) -> None:
        self.x_spin.setValue(offset.x_cm)
        self.y_spin.setValue(offset.y_cm)


class CropRow(QWidget):
    """Four trim margins (left/top/right/bottom) in a 2x2 grid."""

    changed = Signal()

    def __init__(self, label: str) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if label:
            layout.addWidget(QLabel(label), 0, 0, 1, 4)
        self.left_spin = self._make_spin()
        self.top_spin = self._make_spin()
        self.right_spin = self._make_spin()
        self.bottom_spin = self._make_spin()
        first = 1 if label else 0
        layout.addWidget(QLabel("Left"), first, 0)
        layout.addWidget(self.left_spin, first, 1)
        layout.addWidget(QLabel("Right"), first, 2)
        layout.addWidget(self.right_spin, first, 3)
        layout.addWidget(QLabel("Top"), first + 1, 0)
        layout.addWidget(self.top_spin, first + 1, 1)
        layout.addWidget(QLabel("Bottom"), first + 1, 2)
        layout.addWidget(self.bottom_spin, first + 1, 3)

    def _make_spin(self) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, CROP_MAX_CM)
        spin.setSingleStep(0.1)
        spin.setSuffix(" cm")
        spin.valueChanged.connect(self.changed)
        return spin

    def value(self) -> CropMargins:
        return CropMargins(
            left_cm=self.left_spin.value(),
            top_cm=self.top_spin.value(),
            right_cm=self.right_spin.value(),
            bottom_cm=self.bottom_spin.value(),
        )

    def set_value(self, crop: CropMargins) -> None:
        self.left_spin.setValue(crop.left_cm)
        self.top_spin.setValue(crop.top_cm)
        self.right_spin.setValue(crop.right_cm)
        self.bottom_spin.setValue(crop.bottom_cm)


class ControlsPanel(QWidget):
    changed = Signal()  # any setting changed -> live preview should update
    layout_changed = Signal()  # sheet size/orientation/mode changed -> zoom may need refitting
    open_clicked = Signal()
    save_clicked = Signal()
    print_clicked = Signal()
    profile_selected = Signal(str)  # user picked a saved profile from the dropdown
    profile_save_requested = Signal(str)  # "Save…" picked; payload is the currently active profile name ("" if none)
    profile_manage_requested = Signal()  # "Manage…" picked
    margin_guide_changed = Signal()  # shown/width changed; a view-only preview aid, not part of CompositionSettings/undo

    def __init__(self) -> None:
        super().__init__()
        self._current_profile_name = ""  # "" == showing the PROFILE_PLACEHOLDER
        layout = QVBoxLayout(self)

        self.open_button = QPushButton("Open PDF…")
        layout.addWidget(self.open_button)

        output_row = QHBoxLayout()
        output_row.addWidget(QLabel("Output"))
        self.sheet_combo = QComboBox()
        self.sheet_combo.addItems(["A4", "A3"])
        output_row.addWidget(self.sheet_combo)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems([MODE_LABELS["1up"], MODE_LABELS["2up"], MODE_LABELS["4up"]])
        self.mode_combo.setCurrentText(MODE_LABELS["2up"])  # the default (CompositionSettings.mode)
        output_row.addWidget(self.mode_combo)
        self.page_order_picker = PageOrderPicker()  # 4-up only
        output_row.addWidget(self.page_order_picker)
        output_row.addStretch(1)
        layout.addLayout(output_row)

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
        self.zoom_spin = QSpinBox()
        self.zoom_spin.setRange(ZOOM_MIN_PCT, ZOOM_MAX_PCT)
        self.zoom_spin.setSuffix("%")
        self.zoom_spin.setValue(100)
        self.zoom_spin.setKeyboardTracking(False)  # one change (and undo step) per committed entry, not per keystroke
        zoom_layout.addWidget(self.zoom_slider)
        zoom_layout.addWidget(self.zoom_spin)
        layout.addWidget(zoom_box)

        self.gap_box = QGroupBox("Gap between pages")
        gap_layout = QHBoxLayout(self.gap_box)
        self.gap_slider = QSlider(Qt.Orientation.Horizontal)
        self.gap_slider.setRange(-int(GAP_MAX_CM * GAP_STEPS_PER_CM), int(GAP_MAX_CM * GAP_STEPS_PER_CM))
        self.gap_slider.setToolTip("Negative values pull the pages toward the center (they may overlap)")
        self.gap_spin = QDoubleSpinBox()
        self.gap_spin.setRange(-GAP_MAX_CM, GAP_MAX_CM)
        self.gap_spin.setDecimals(1)
        self.gap_spin.setSingleStep(0.1)
        self.gap_spin.setSuffix(" cm")
        self.gap_spin.setKeyboardTracking(False)
        self.gap_spin.setToolTip(self.gap_slider.toolTip())
        gap_layout.addWidget(self.gap_slider)
        gap_layout.addWidget(self.gap_spin)
        layout.addWidget(self.gap_box)

        self.crop_editor = OddEvenEditor(
            CropRow, unified_label="", odd_label="Odd pages", even_label="Even pages"
        )
        self.offset_editor = OddEvenEditor(
            OffsetRow, unified_label="Offset", odd_label="Left pane (odd)", even_label="Right pane (even)"
        )

        offset_tab = QWidget()
        offset_tab_layout = QVBoxLayout(offset_tab)
        offset_tab_layout.addWidget(self.offset_editor)
        self.show_margin_checkbox = QCheckBox("Show print-safe margin")
        self.margin_mm_spin = QDoubleSpinBox()
        self.margin_mm_spin.setRange(0.0, MARGIN_GUIDE_MAX_MM)
        self.margin_mm_spin.setDecimals(1)
        self.margin_mm_spin.setSingleStep(0.5)
        self.margin_mm_spin.setSuffix(" mm")
        self.margin_mm_spin.setValue(MARGIN_GUIDE_DEFAULT_MM)
        margin_row = QHBoxLayout()
        margin_row.addWidget(self.show_margin_checkbox)
        margin_row.addWidget(self.margin_mm_spin)
        margin_row.addStretch(1)
        offset_tab_layout.addLayout(margin_row)

        crop_tab = QWidget()
        crop_tab_layout = QVBoxLayout(crop_tab)
        crop_tab_layout.addWidget(self.crop_editor)
        self.remove_background_checkbox = QCheckBox("Remove page background")
        self.remove_background_checkbox.setToolTip(
            "Make white page backgrounds transparent, so a page that overlaps its neighbor "
            "no longer hides it"
        )
        crop_tab_layout.addWidget(self.remove_background_checkbox)

        self.page_numbers_tab = PageNumbersTab()

        self.tabs = QTabWidget()
        self.tabs.addTab(crop_tab, "Crop")
        self.tabs.setTabToolTip(0, "Crop each page before composing")
        self.tabs.addTab(offset_tab, "Offset")
        self.tabs.setTabToolTip(1, "Position offset")
        self.tabs.addTab(self.page_numbers_tab, "Page #")
        self.tabs.setTabToolTip(2, "Page numbers on the composed output")
        layout.addWidget(self.tabs)

        self.reset_settings_button = QPushButton("Reset settings")
        layout.addWidget(self.reset_settings_button)

        save_row = QHBoxLayout()
        self.save_button = QPushButton("Save 2-up PDF…")
        self.print_button = QPushButton("Print…")
        save_row.addWidget(self.save_button, 1)
        save_row.addWidget(self.print_button)
        layout.addLayout(save_row)

        layout.addStretch(1)  # flexible gap -- pushes the Profile row to the bottom of the panel

        self.profile_combo = QComboBox()
        profile_row = QHBoxLayout()
        profile_row.addWidget(self.profile_combo)
        profile_row.addStretch(1)  # combo hugs the bottom-left, doesn't stretch full width
        layout.addLayout(profile_row)
        self._rebuild_profile_items([])

        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        self.gap_slider.valueChanged.connect(self._on_gap_changed)
        # The number fields drive the sliders, which stay the single source of
        # truth for settings() and emit `changed`.
        self.zoom_spin.valueChanged.connect(self.zoom_slider.setValue)
        self.gap_spin.valueChanged.connect(lambda cm: self.gap_slider.setValue(round(cm * GAP_STEPS_PER_CM)))
        self.sheet_combo.currentTextChanged.connect(self._emit_layout_changed)
        self.mode_combo.currentTextChanged.connect(self._emit_layout_changed)
        self.mode_combo.currentTextChanged.connect(self._update_mode_dependent_ui)
        self.landscape_radio.toggled.connect(self._emit_layout_changed)
        self.page_order_picker.changed.connect(self.changed)
        self.page_order_picker.changed.connect(self._update_mode_dependent_ui)
        self.crop_editor.changed.connect(self.changed)
        self.offset_editor.changed.connect(self.changed)
        self.remove_background_checkbox.toggled.connect(self.changed)
        self.page_numbers_tab.changed.connect(self.changed)
        self.reset_settings_button.clicked.connect(self._on_reset_settings)
        self.open_button.clicked.connect(self.open_clicked)
        self.save_button.clicked.connect(self.save_clicked)
        self.print_button.clicked.connect(self.print_clicked)
        self.profile_combo.activated.connect(self._on_profile_activated)
        self.show_margin_checkbox.toggled.connect(self.margin_guide_changed)
        self.margin_mm_spin.valueChanged.connect(self.margin_guide_changed)
        self._update_mode_dependent_ui()

    def _on_profile_activated(self, index: int) -> None:
        """`activated` (unlike `currentTextChanged`) only fires on real user
        interaction, so this never re-fires from `set_profile_names`
        refreshing the list programmatically."""
        text = self.profile_combo.itemText(index)
        if text == PROFILE_PLACEHOLDER:
            self._current_profile_name = ""
            return
        if text == PROFILE_SAVE_ITEM:
            self.profile_save_requested.emit(self._current_profile_name)
            self._show_current_profile()  # picking an action item doesn't change the active profile
            return
        if text == PROFILE_MANAGE_ITEM:
            self.profile_manage_requested.emit()
            self._show_current_profile()
            return
        self._current_profile_name = text
        self.profile_selected.emit(text)

    def _rebuild_profile_items(self, names: list[str]) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem(PROFILE_PLACEHOLDER)
        self.profile_combo.addItems(names)
        self.profile_combo.insertSeparator(self.profile_combo.count())
        self.profile_combo.addItem(PROFILE_SAVE_ITEM)
        self.profile_combo.addItem(PROFILE_MANAGE_ITEM)
        self.profile_combo.blockSignals(False)

    def _show_current_profile(self) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.setCurrentText(self._current_profile_name or PROFILE_PLACEHOLDER)
        self.profile_combo.blockSignals(False)

    def set_profile_names(self, names: list[str]) -> None:
        """Refreshes the dropdown's profile list (e.g. after a save/delete/
        reorder), keeping the currently-active profile shown if it's still
        among `names` -- otherwise falling back to the placeholder."""
        if self._current_profile_name and self._current_profile_name not in names:
            self._current_profile_name = ""
        self._rebuild_profile_items(names)
        self._show_current_profile()

    def set_current_profile_name(self, name: str) -> None:
        """Marks `name` as the active profile shown in the dropdown (used
        after Save… creates/overwrites a profile) -- must be one of the
        names already passed to `set_profile_names`."""
        self._current_profile_name = name
        self._show_current_profile()

    def _emit_layout_changed(self, *_args) -> None:
        self.changed.emit()
        self.layout_changed.emit()

    def _update_mode_dependent_ui(self, *_args) -> None:
        """Everything whose wording or availability depends on the mode: the
        Save button, the (1-up-irrelevant) gap, the (4-up-only) page order,
        and what odd/even means for the offset rows (alternating sheets in
        1-up, left/right pane in 2-up, and in 4-up whichever column or row
        the page order puts odd/even pages in)."""
        mode = MODE_BY_LABEL[self.mode_combo.currentText()]
        self.save_button.setText(f"Save {MODE_LABELS[mode]} PDF…")
        self.gap_box.setEnabled(mode != "1up")
        self.page_order_picker.setVisible(mode == "4up")
        order = self.page_order_picker.order()
        if mode == "1up":
            odd_label, even_label = "Odd pages", "Even pages"
        elif mode == "4up" and order.startswith("columns"):
            odd_label, even_label = "Top row (odd)", "Bottom row (even)"
        elif mode == "4up" and order == "rows_rtl":
            odd_label, even_label = "Right pane (odd)", "Left pane (even)"
        else:
            odd_label, even_label = "Left pane (odd)", "Right pane (even)"
        self.offset_editor.odd_row.set_label(odd_label)
        self.offset_editor.even_row.set_label(even_label)
        self.page_numbers_tab.set_odd_even_labels(odd_label, even_label)

    def mode(self) -> ModeName:
        return MODE_BY_LABEL[self.mode_combo.currentText()]

    def _sync_spins(self) -> None:
        """Mirror the sliders into their number fields without echoing back."""
        self.zoom_spin.blockSignals(True)
        self.zoom_spin.setValue(self.zoom_slider.value())
        self.zoom_spin.blockSignals(False)
        self.gap_spin.blockSignals(True)
        self.gap_spin.setValue(self.gap_slider.value() / GAP_STEPS_PER_CM)
        self.gap_spin.blockSignals(False)

    def _on_zoom_changed(self, _value: int) -> None:
        self._sync_spins()
        self.changed.emit()

    def _on_gap_changed(self, _value: int) -> None:
        self._sync_spins()
        self.changed.emit()

    def _on_reset_settings(self) -> None:
        """Resets zoom/gap/crop/offset/page-numbers/sheet-size/orientation/mode only —
        separate from the page strip's own Reset (which resets page edits).
        All the underlying widget signals are suppressed so this is a
        single atomic change for live-preview and undo purposes."""
        self.blockSignals(True)
        self.sheet_combo.setCurrentText("A4")
        self.mode_combo.setCurrentText(MODE_LABELS["2up"])
        self.page_order_picker.set_order("rows_ltr")
        self.landscape_radio.setChecked(True)
        self.zoom_slider.setValue(100)
        self.gap_slider.setValue(0)
        self._sync_spins()
        self.crop_editor.set_state("unified", CropMargins(), CropMargins(), CropMargins())
        self.offset_editor.set_state("unified", OffsetXY(), OffsetXY(), OffsetXY())
        self.page_numbers_tab.set_value(PageNumberSettings())
        self.remove_background_checkbox.setChecked(False)
        self.blockSignals(False)
        self._current_profile_name = ""
        self._show_current_profile()  # "activated" only fires on user interaction, so this is safe
        self._update_mode_dependent_ui()
        self.changed.emit()
        self.layout_changed.emit()

    def set_orientation(self, orientation: OrientationName) -> None:
        if orientation == "portrait":
            self.portrait_radio.setChecked(True)
        else:
            self.landscape_radio.setChecked(True)

    def set_zoom_percent(self, percent: int) -> None:
        self.zoom_slider.setValue(percent)  # QSlider clamps to its own range

    def apply_settings(self, settings: CompositionSettings) -> None:
        """Restore every widget from a CompositionSettings (used by undo/redo)
        without emitting `changed`/`layout_changed` — the caller is
        responsible for refreshing the preview/undo state once afterward."""
        self.blockSignals(True)
        self.sheet_combo.setCurrentText(settings.sheet_size)
        self.mode_combo.setCurrentText(MODE_LABELS[settings.mode])
        self.page_order_picker.blockSignals(True)
        self.page_order_picker.set_order(settings.four_up_order)
        self.page_order_picker.blockSignals(False)
        self.set_orientation(settings.orientation)
        self.zoom_slider.setValue(round(settings.zoom * 100))
        self.gap_slider.setValue(round(settings.gap_cm * GAP_STEPS_PER_CM))
        self._sync_spins()
        self.crop_editor.set_state(
            settings.crop_mode, settings.unified_crop, settings.odd_crop, settings.even_crop
        )
        self.offset_editor.set_state(
            settings.offset_mode, settings.unified_offset, settings.odd_offset, settings.even_offset
        )
        self.page_numbers_tab.set_value(settings.page_numbers)
        self.remove_background_checkbox.setChecked(settings.remove_background)
        self.blockSignals(False)
        self._update_mode_dependent_ui()

    def settings(self) -> CompositionSettings:
        sheet_size: SheetSizeName = self.sheet_combo.currentText()  # type: ignore[assignment]
        orientation: OrientationName = "portrait" if self.portrait_radio.isChecked() else "landscape"
        mode: ModeName = MODE_BY_LABEL[self.mode_combo.currentText()]
        return CompositionSettings(
            sheet_size=sheet_size,
            orientation=orientation,
            mode=mode,
            four_up_order=self.page_order_picker.order(),
            zoom=self.zoom_slider.value() / 100.0,
            gap_cm=self.gap_slider.value() / GAP_STEPS_PER_CM,
            offset_mode=self.offset_editor.mode(),  # type: ignore[arg-type]
            unified_offset=self.offset_editor.unified_row.value(),
            odd_offset=self.offset_editor.odd_row.value(),
            even_offset=self.offset_editor.even_row.value(),
            crop_mode=self.crop_editor.mode(),  # type: ignore[arg-type]
            unified_crop=self.crop_editor.unified_row.value(),
            odd_crop=self.crop_editor.odd_row.value(),
            even_crop=self.crop_editor.even_row.value(),
            page_numbers=self.page_numbers_tab.value(),
            remove_background=self.remove_background_checkbox.isChecked(),
        )
