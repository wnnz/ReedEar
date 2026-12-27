"""Ergonomic keyboard shortcut & note-cursor navigation handler for JianpuScoreView."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

if TYPE_CHECKING:
    from reedear.ui.canvas.score_view import JianpuScoreView

_DIGIT_KEYS: dict[int, int] = {
    Qt.Key.Key_1: 1,
    Qt.Key.Key_2: 2,
    Qt.Key.Key_3: 3,
    Qt.Key.Key_4: 4,
    Qt.Key.Key_5: 5,
    Qt.Key.Key_6: 6,
    Qt.Key.Key_7: 7,
}


def step_note_selection(view: JianpuScoreView, step: int, extend: bool = False) -> None:
    """Move cursor to previous/next ScoreNote across measures with auto-scroll & audition."""
    doc = view.document
    if doc is None:
        return
    flat = doc.all_notes()
    if not flat:
        return
    cur_ids = view.selected_note_ids
    anchor_idx = 0
    if cur_ids:
        indices = [i for i, (_, n) in enumerate(flat) if n.note_id in cur_ids]
        if indices:
            anchor_idx = indices[-1] if step > 0 else indices[0]
            target_idx = max(0, min(len(flat) - 1, anchor_idx + step))
        else:
            target_idx = 0
    else:
        target_idx = 0

    target_note = flat[target_idx][1]
    new_ids = (set(cur_ids) | {target_note.note_id}) if extend else {target_note.note_id}
    view.select_note_ids(new_ids, audition=not extend, ensure_visible=True)


def _handle_edit_key(view: JianpuScoreView, key: int, shift: bool) -> bool:
    if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
        delta = (12 if shift else 1) * (1 if key == Qt.Key.Key_Up else -1)
        view.shift_selected_pitch(delta)
        return True
    if key in _DIGIT_KEYS:
        view.set_selected_degree(_DIGIT_KEYS[key])
        return True
    if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_0):
        view.set_selected_rest()
        return True
    if key in (Qt.Key.Key_S, Qt.Key.Key_BracketLeft):
        view.split_selected_note()
        return True
    if key in (Qt.Key.Key_M, Qt.Key.Key_BracketRight):
        view.merge_selected_note()
        return True
    if key == Qt.Key.Key_T:
        view.toggle_selected_tie()
        return True
    if key == Qt.Key.Key_L:
        view.ab_loop_toggle_requested.emit()
        return True
    return False


def handle_canvas_key_press(view: JianpuScoreView, event: QKeyEvent) -> bool:
    """Dispatch canvas keyboard shortcuts; return True if consumed."""
    key = event.key()
    mods = event.modifiers()
    ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
    shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

    if ctrl:
        if key == Qt.Key.Key_Z:
            view.undo_stack.undo()
            return True
        if key == Qt.Key.Key_Y:
            view.undo_stack.redo()
            return True
        if key == Qt.Key.Key_A and view.document is not None:
            view.select_note_ids({n.note_id for _, n in view.document.all_notes()}, audition=False)
            return True
        return False

    if key == Qt.Key.Key_Space:
        view.play_toggle_requested.emit()
        return True
    if key == Qt.Key.Key_Escape:
        view.select_note_ids(set(), audition=False)
        return True
    if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
        step_note_selection(view, -1 if key == Qt.Key.Key_Left else 1, extend=shift)
        return True
    return _handle_edit_key(view, key, shift)
