"""Snapshot-based QUndoCommand and slot-detaching mutation dispatcher for JianpuScoreView."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtGui import QUndoCommand

from reedear.models.score import Measure, ScoreDocument
from reedear.theory import score_editor

if TYPE_CHECKING:
    from reedear.ui.canvas.score_view import JianpuScoreView

SelectionState = tuple[set[str], tuple[str, int] | None]


class DocMutationCommand(QUndoCommand):
    """Undoable structural mutation preserving exact Measure/title/credit & selection state."""

    def __init__(
        self,
        label: str,
        doc: ScoreDocument,
        mutator: Callable[[ScoreDocument], None],
        on_changed: Callable[[], None],
        get_sel: Callable[[], SelectionState] | None = None,
        set_sel: Callable[[SelectionState], None] | None = None,
    ) -> None:
        super().__init__(label)
        self._doc = doc
        self._on_changed = on_changed
        self._set_sel = set_sel
        self._old_sel: SelectionState | None = get_sel() if get_sel else None
        self._old_measures: list[Measure] = copy.deepcopy(doc.measures)
        self._old_title = doc.title
        self._old_credit = doc.credit

        mutator(doc)
        self._new_measures: list[Measure] = copy.deepcopy(doc.measures)
        self._new_title = doc.title
        self._new_credit = doc.credit
        self._new_sel: SelectionState | None = get_sel() if get_sel else None
        self._first_push = True

    def redo(self) -> None:
        if self._first_push:
            self._first_push = False
            self._on_changed()
            return
        self._doc.measures = copy.deepcopy(self._new_measures)
        self._doc.title = self._new_title
        self._doc.credit = self._new_credit
        if self._set_sel and self._new_sel is not None:
            self._set_sel(self._new_sel)
        self._on_changed()

    def undo(self) -> None:
        self._doc.measures = copy.deepcopy(self._old_measures)
        self._doc.title = self._old_title
        self._doc.credit = self._old_credit
        if self._set_sel and self._old_sel is not None:
            self._set_sel(self._old_sel)
        self._on_changed()


def resolve_active_slot_ids(view: JianpuScoreView, doc: ScoreDocument) -> set[str]:
    """Detach selected sustain '-' slot into a 1-beat ScoreNote if needed and return active IDs."""
    slot = view.selected_slot
    if slot is not None and slot[1] > 0 and len(view._selected_ids) == 1:
        new_id = score_editor.detach_sustain_slot(doc, slot[0], slot[1])
        view._selected_ids.clear()
        view._selected_ids.add(new_id)
        view._selected_slot = (new_id, 0)
    return set(view._selected_ids)


def push_view_mutation(
    view: JianpuScoreView,
    label: str,
    fn: Callable[[ScoreDocument], object],
) -> None:
    """Push a DocMutationCommand onto `view.undo_stack` with live selection snapshotting."""
    if view.document is None:
        return
    view.undo_stack.push(
        DocMutationCommand(
            label,
            view.document,
            lambda d: (fn(d), None)[1],
            view._on_edit_applied,
            lambda: (set(view._selected_ids), view._selected_slot),
            view._restore_sel,
        )
    )
