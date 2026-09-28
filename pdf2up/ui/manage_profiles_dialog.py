"""Modal opened from the Profile dropdown's "Manage…" item: reorder
(cosmetic display order only) or delete saved profiles. Both actions are
immediate and persisted right away -- there's no separate Apply/Cancel,
closing the dialog just returns to the controls panel.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2up.settings_store import SettingsStore


class ManageProfilesDialog(QDialog):
    def __init__(self, settings_store: SettingsStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manage Profiles")
        self.resize(320, 360)
        self._settings_store = settings_store

        layout = QVBoxLayout(self)

        self.list_widget = QListWidget()
        self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_widget.addItems(self._settings_store.list_profile_names())
        layout.addWidget(self.list_widget, 1)

        button_row = QHBoxLayout()
        self.delete_button = QPushButton("Delete")
        button_row.addWidget(self.delete_button)
        button_row.addStretch(1)
        self.done_button = QPushButton("Done")
        self.done_button.setDefault(True)
        button_row.addWidget(self.done_button)
        layout.addLayout(button_row)

        self.list_widget.model().rowsMoved.connect(self._persist_order)
        self.delete_button.clicked.connect(self._on_delete_clicked)
        self.done_button.clicked.connect(self.accept)

    def _persist_order(self, *_args) -> None:
        names = [self.list_widget.item(i).text() for i in range(self.list_widget.count())]
        self._settings_store.reorder_profiles(names)

    def _on_delete_clicked(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        self._settings_store.delete_profile(item.text())
        self.list_widget.takeItem(self.list_widget.row(item))
