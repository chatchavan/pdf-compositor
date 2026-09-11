from pdf2up.engine import CompositionSettings, PageItem
from pdf2up.ui.undo_manager import UndoManager


def make_items(*kinds: str) -> list[PageItem]:
    return [PageItem(kind=k, source_index=i if k == "source" else None) for i, k in enumerate(kinds)]


def test_push_then_undo_restores_previous_state():
    mgr = UndoManager()
    before_items = make_items("source", "source")
    before_settings = CompositionSettings(zoom=1.0)

    mgr.push(before_items, before_settings)

    after_items = make_items("source")  # simulate a page having been deleted
    after_settings = CompositionSettings(zoom=0.6)

    assert mgr.can_undo
    snap = mgr.undo(after_items, after_settings)
    assert snap is not None
    assert len(snap.page_items) == 2
    assert snap.settings.zoom == 1.0


def test_undo_then_redo_restores_the_change():
    mgr = UndoManager()
    before_items = make_items("source", "source")
    before_settings = CompositionSettings(zoom=1.0)
    mgr.push(before_items, before_settings)

    after_items = make_items("source")
    after_settings = CompositionSettings(zoom=0.6)

    undone = mgr.undo(after_items, after_settings)
    assert undone.settings.zoom == 1.0

    assert mgr.can_redo
    redone = mgr.redo(before_items, before_settings)
    assert redone is not None
    assert redone.settings.zoom == 0.6
    assert len(redone.page_items) == 1


def test_new_push_clears_redo_stack():
    mgr = UndoManager()
    items = make_items("source")
    settings = CompositionSettings()
    mgr.push(items, settings)
    mgr.undo(items, settings)
    assert mgr.can_redo

    mgr.push(items, settings)
    assert not mgr.can_redo


def test_undo_on_empty_stack_returns_none():
    mgr = UndoManager()
    assert mgr.undo(make_items("source"), CompositionSettings()) is None
    assert mgr.redo(make_items("source"), CompositionSettings()) is None


def test_snapshots_are_independent_copies():
    """Mutating the live items/settings after push() must not corrupt the
    stored snapshot (guards against accidental shallow-reference bugs,
    especially around CompositionSettings' nested OffsetXY)."""
    mgr = UndoManager()
    items = make_items("source")
    settings = CompositionSettings()
    mgr.push(items, settings)

    items[0].hidden = True
    settings.unified_offset.x_cm = 5.0

    snap = mgr.undo(items, settings)
    assert snap.page_items[0].hidden is False
    assert snap.settings.unified_offset.x_cm == 0.0


def test_clear_resets_both_stacks():
    mgr = UndoManager()
    items = make_items("source")
    settings = CompositionSettings()
    mgr.push(items, settings)
    mgr.undo(items, settings)
    assert mgr.can_redo

    mgr.clear()
    assert not mgr.can_undo
    assert not mgr.can_redo
