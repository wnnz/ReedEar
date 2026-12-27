"""Snapshot-based QUndoCommand for structural Jianpu edits (split, merge, degree, bulk lyrics, header)."""

from __future__ import annotations

import copy
from collections.abc import Callable

from PySide6.QtGui import QUndoCommand

from reedear.models.score import Measure, ScoreDocument


class DocMutationCommand(QUndoCommand):
    """Undoable structural mutation preserving exact Measure/title/credit state before & after."""

    def __init__(
        self,
        label: str,
        doc: ScoreDocument,
        mutator: Callable[[ScoreDocument], None],
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__(label)
        self._doc = doc
        self._on_changed = on_changed
        self._old_measures: list[Measure] = copy.deepcopy(doc.measures)
        self._old_title = doc.title
        self._old_credit = doc.credit

        mutator(doc)
        self._new_measures: list[Measure] = copy.deepcopy(doc.measures)
        self._new_title = doc.title
        self._new_credit = doc.credit
        self._first_push = True

    def redo(self) -> None:
        if self._first_push:
            self._first_push = False
            self._on_changed()
            return
        self._doc.measures = copy.deepcopy(self._new_measures)
        self._doc.title = self._new_title
        self._doc.credit = self._new_credit
        self._on_changed()

    def undo(self) -> None:
        self._doc.measures = copy.deepcopy(self._old_measures)
        self._doc.title = self._old_title
        self._doc.credit = self._old_credit
        self._on_changed()
