"""QUndoCommand implementations for interactive Jianpu note editing and stem switching."""

from __future__ import annotations

import copy
from collections.abc import Callable

from PySide6.QtGui import QUndoCommand

from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.models.score import Measure, ScoreDocument
from reedear.theory.harmonica_range import diagnose_and_mark_range
from reedear.theory.key_detector import refresh_score_pitches
from reedear.theory.quantizer import quantize_to_score
from reedear.theory.score_editor import _clear_mismatched_ties


class ShiftNotesPitchCommand(QUndoCommand):
    """Shift pitch of selected note_ids by +/- semitones or +/- octave."""

    def __init__(
        self,
        doc: ScoreDocument,
        note_ids: set[str],
        delta_semitones: int,
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__(f"Shift Pitch {delta_semitones:+d}")
        self._doc = doc
        self._ids = set(note_ids)
        self._delta = delta_semitones
        self._on_changed = on_changed
        self._before: dict[str, int | None] = {}
        for _, n in doc.all_notes():
            if n.note_id in self._ids:
                self._before[n.note_id] = n.midi_pitch

    def redo(self) -> None:
        for _, n in self._doc.all_notes():
            if n.note_id in self._before:
                old = self._before[n.note_id]
                base = 60 if old is None else old
                n.midi_pitch = max(21, min(108, base + self._delta))
        _clear_mismatched_ties(self._doc)
        refresh_score_pitches(self._doc)
        diagnose_and_mark_range(self._doc)
        self._on_changed()

    def undo(self) -> None:
        for _, n in self._doc.all_notes():
            if n.note_id in self._before:
                n.midi_pitch = self._before[n.note_id]
        refresh_score_pitches(self._doc)
        diagnose_and_mark_range(self._doc)
        self._on_changed()


class SetNotesRestCommand(QUndoCommand):
    """Convert selected note_ids into rests '0'."""

    def __init__(
        self,
        doc: ScoreDocument,
        note_ids: set[str],
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__("Set Rest")
        self._doc = doc
        self._on_changed = on_changed
        self._before: dict[str, tuple[int | None, bool, bool]] = {}
        for _, n in doc.all_notes():
            if n.note_id in note_ids:
                self._before[n.note_id] = (n.midi_pitch, n.tied_to_next, n.tied_from_prev)

    def redo(self) -> None:
        for _, n in self._doc.all_notes():
            if n.note_id in self._before:
                n.midi_pitch = None
                n.tied_to_next = False
                n.tied_from_prev = False
        _clear_mismatched_ties(self._doc)
        refresh_score_pitches(self._doc)
        diagnose_and_mark_range(self._doc)
        self._on_changed()

    def undo(self) -> None:
        for _, n in self._doc.all_notes():
            if n.note_id in self._before:
                pitch, t_next, t_prev = self._before[n.note_id]
                n.midi_pitch = pitch
                n.tied_to_next = t_next
                n.tied_from_prev = t_prev
        refresh_score_pitches(self._doc)
        diagnose_and_mark_range(self._doc)
        self._on_changed()


class EditNoteLyricCommand(QUndoCommand):
    """Update syllable lyric on a single note."""

    def __init__(
        self,
        doc: ScoreDocument,
        note_id: str,
        new_lyric: str,
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__("Edit Lyric")
        self._doc = doc
        self._note_id = note_id
        self._new = new_lyric.strip()
        self._old = ""
        self._on_changed = on_changed
        for _, n in doc.all_notes():
            if n.note_id == note_id:
                self._old = n.lyric
                break

    def redo(self) -> None:
        for _, n in self._doc.all_notes():
            if n.note_id == self._note_id:
                n.lyric = self._new
        self._on_changed()

    def undo(self) -> None:
        for _, n in self._doc.all_notes():
            if n.note_id == self._note_id:
                n.lyric = self._old
        self._on_changed()


class SwitchMeasuresStemCommand(QUndoCommand):
    """Replace selected measure indices using re-quantized notes from another stem candidate."""

    def __init__(
        self,
        doc: ScoreDocument,
        measure_indices: set[int],
        stem_notes: list[RawNoteEvent],
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__("Switch Stem")
        self._doc = doc
        self._m_indices = sorted(i for i in measure_indices if 0 <= i < len(doc.measures))
        self._on_changed = on_changed
        self._old_measures: dict[int, Measure] = {
            i: copy.deepcopy(doc.measures[i]) for i in self._m_indices
        }
        grid = BeatGrid(
            bpm=doc.bpm,
            beats_per_bar=doc.beats_per_bar,
            beat_unit=doc.beat_unit,
            first_downbeat_sec=doc.first_downbeat_sec,
        )
        alt_doc = quantize_to_score(
            stem_notes,
            grid,
            title=doc.title,
            key_override=doc.key_signature,
            notation_mode=doc.notation_mode,
            harmonica_preset=doc.harmonica_preset,
        )
        self._new_measures: dict[int, Measure] = {}
        for i in self._m_indices:
            if i < len(alt_doc.measures):
                m_copy = copy.deepcopy(alt_doc.measures[i])
                m_copy.number = i + 1
                self._new_measures[i] = m_copy

    def redo(self) -> None:
        for i, m in self._new_measures.items():
            self._doc.measures[i] = copy.deepcopy(m)
        refresh_score_pitches(self._doc)
        diagnose_and_mark_range(self._doc)
        self._on_changed()

    def undo(self) -> None:
        for i, m in self._old_measures.items():
            self._doc.measures[i] = copy.deepcopy(m)
        refresh_score_pitches(self._doc)
        diagnose_and_mark_range(self._doc)
        self._on_changed()
