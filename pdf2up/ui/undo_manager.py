"""Global undo/redo spanning both page-list edits and settings changes.

Granularity: one-shot changes (a combo/radio selection, a page-strip button,
a Reset) push exactly one snapshot each, captured *before* the change is
applied. Continuous controls (the zoom/gap sliders) should only push one
snapshot per full drag — callers are responsible for gating that (see
MainWindow's sliderPressed/sliderReleased wiring); this class only stores
whatever it's given.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from pdf2up.engine import CompositionSettings, PageItem


@dataclass
class Snapshot:
    page_items: list[PageItem]
    settings: CompositionSettings


def _capture(page_items: list[PageItem], settings: CompositionSettings) -> Snapshot:
    return Snapshot(
        page_items=[copy.copy(item) for item in page_items],
        settings=copy.deepcopy(settings),
    )


class UndoManager(QObject):
    changed = Signal()  # undo/redo availability changed (after push/undo/redo/clear)

    def __init__(self) -> None:
        super().__init__()
        self._undo_stack: list[Snapshot] = []
        self._redo_stack: list[Snapshot] = []

    def clear(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()
        self.changed.emit()

    def push(self, page_items: list[PageItem], settings: CompositionSettings) -> None:
        """Record `(page_items, settings)` as the state right before an
        upcoming change."""
        self._undo_stack.append(_capture(page_items, settings))
        self._redo_stack.clear()
        self.changed.emit()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self, current_page_items: list[PageItem], current_settings: CompositionSettings) -> Snapshot | None:
        if not self._undo_stack:
            return None
        self._redo_stack.append(_capture(current_page_items, current_settings))
        snapshot = self._undo_stack.pop()
        self.changed.emit()
        return snapshot

    def redo(self, current_page_items: list[PageItem], current_settings: CompositionSettings) -> Snapshot | None:
        if not self._redo_stack:
            return None
        self._undo_stack.append(_capture(current_page_items, current_settings))
        snapshot = self._redo_stack.pop()
        self.changed.emit()
        return snapshot
