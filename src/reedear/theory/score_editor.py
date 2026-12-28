"""Interactive Digital Jianpu note editing, sustain-slot detachment, and rhythmic split/merge."""

from __future__ import annotations

from reedear.models.score import ScoreDocument, ScoreNote
from reedear.theory.harmonica_range import diagnose_and_mark_range
from reedear.theory.key_detector import key_to_pitch_class, refresh_score_pitches
from reedear.theory.lyric_filler import fill_bulk_lyrics, parse_lrc_lines, tokenize_lyrics_text
from reedear.theory.quantizer import _decompose_ticks

__all__ = [
    "active_key_for_measure",
    "detach_sustain_slot",
    "fill_bulk_lyrics",
    "merge_with_next_note",
    "normalize_rest_atoms",
    "parse_lrc_lines",
    "set_notes_degree",
    "set_notes_to_rest",
    "shift_notes_pitch",
    "split_note_in_half",
    "toggle_tie_to_next",
    "tokenize_lyrics_text",
]

_DEGREE_TO_SEMITONE: dict[int, int] = {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11}


def active_key_for_measure(doc: ScoreDocument, measure_idx: int) -> str:
    """Return effective Jianpu tonic key at measure_idx accounting for key_change."""
    if doc.notation_mode == "fixed_c":
        return "C"
    key = doc.key_signature
    for idx in range(min(len(doc.measures), measure_idx + 1)):
        if doc.measures[idx].key_change:
            key = doc.measures[idx].key_change or key
    return key


def _tonic_midi_for_key(key_name: str) -> int:
    pc = key_to_pitch_class(key_name)
    return 60 + pc if pc <= 6 else 60 + pc - 12


def _clear_mismatched_ties(doc: ScoreDocument) -> None:
    """Break ties where adjacent notes no longer share the same pitched MIDI value."""
    flat = [n for _, n in doc.all_notes()]
    for i, cur in enumerate(flat):
        if i == 0:
            cur.tied_from_prev = False
        if i + 1 < len(flat):
            nxt = flat[i + 1]
            if cur.is_rest or nxt.is_rest or cur.midi_pitch != nxt.midi_pitch:
                cur.tied_to_next = False
                nxt.tied_from_prev = False
            elif cur.tied_to_next != nxt.tied_from_prev:
                cur.tied_to_next = nxt.tied_from_prev = False
        else:
            cur.tied_to_next = False


def normalize_rest_atoms(doc: ScoreDocument) -> None:
    """Split any multi-beat rest (> 12 ticks) into <= 12-tick individually selectable '0' rests."""
    for measure in doc.measures:
        rebuilt: list[ScoreNote] = []
        for note in measure.notes:
            if note.is_rest and note.duration_ticks > 12:
                atoms = _decompose_ticks(
                    note.start_tick, note.duration_ticks, measure.total_ticks, max_atom=12
                )
                for a_i, (st, dur) in enumerate(atoms):
                    rebuilt.append(
                        ScoreNote(
                            midi_pitch=None,
                            degree=0,
                            start_tick=st,
                            duration_ticks=dur,
                            note_id=(note.note_id if a_i == 0 else ScoreNote(None, 0).note_id),
                        )
                    )
            else:
                rebuilt.append(note)
        measure.notes = rebuilt


def detach_sustain_slot(doc: ScoreDocument, note_id: str, slot_index: int) -> str:
    """Isolate the clicked 12-tick sustain '-' beat slot into an independent ScoreNote."""
    if slot_index <= 0:
        return note_id
    split_offset = slot_index * 12
    for measure in doc.measures:
        for idx, note in enumerate(measure.notes):
            if note.note_id != note_id:
                continue
            if split_offset <= 0 or split_offset >= note.duration_ticks:
                return note_id
            rem_ticks = note.duration_ticks - split_offset
            slot_dur = min(12, rem_ticks)
            tail_dur = rem_ticks - slot_dur
            was_tie_out = note.tied_to_next
            note.duration_ticks = split_offset
            note.tied_to_next = False
            detached = ScoreNote(
                midi_pitch=note.midi_pitch,
                degree=note.degree,
                accidental=note.accidental,
                octave_shift=note.octave_shift,
                start_tick=note.start_tick + split_offset,
                duration_ticks=slot_dur,
                tied_from_prev=False,
                tied_to_next=(was_tie_out if tail_dur == 0 else False),
                source_stem=note.source_stem,
            )
            inserted = [detached]
            if tail_dur > 0:
                inserted.append(
                    ScoreNote(
                        midi_pitch=note.midi_pitch,
                        degree=note.degree,
                        accidental=note.accidental,
                        octave_shift=note.octave_shift,
                        start_tick=note.start_tick + split_offset + slot_dur,
                        duration_ticks=tail_dur,
                        tied_from_prev=False,
                        tied_to_next=was_tie_out,
                        source_stem=note.source_stem,
                    )
                )
            measure.notes[idx + 1 : idx + 1] = inserted
            refresh_score_pitches(doc)
            diagnose_and_mark_range(doc)
            return detached.note_id
    return note_id


def shift_notes_pitch(doc: ScoreDocument, note_ids: set[str], delta_semitones: int) -> bool:
    """Shift selected notes by +/- semitones or octaves and break mismatched ties."""
    changed = False
    for _, note in doc.all_notes():
        if note.note_id in note_ids:
            base = 60 if note.midi_pitch is None else note.midi_pitch
            note.midi_pitch = max(21, min(108, base + delta_semitones))
            changed = True
    if changed:
        _clear_mismatched_ties(doc)
        refresh_score_pitches(doc)
        diagnose_and_mark_range(doc)
    return changed


def set_notes_degree(doc: ScoreDocument, note_ids: set[str], degree: int) -> bool:
    """Set selected notes directly to Jianpu scale degree 1..7 in their local octave."""
    if degree not in _DEGREE_TO_SEMITONE or not note_ids:
        return False
    changed = False
    last_oct = 0
    for m_idx, measure in enumerate(doc.measures):
        tonic = _tonic_midi_for_key(active_key_for_measure(doc, m_idx))
        for note in measure.notes:
            if not note.is_rest:
                last_oct = note.octave_shift
            if note.note_id in note_ids:
                oct_s = last_oct if note.is_rest else note.octave_shift
                note.midi_pitch = max(21, min(108, tonic + oct_s * 12 + _DEGREE_TO_SEMITONE[degree]))
                note.tied_from_prev = False
                note.tied_to_next = False
                changed = True
    if changed:
        _clear_mismatched_ties(doc)
        refresh_score_pitches(doc)
        diagnose_and_mark_range(doc)
    return changed


def set_notes_to_rest(doc: ScoreDocument, note_ids: set[str]) -> bool:
    """Convert selected notes into individually selectable <= 12-tick '0' rests."""
    changed = False
    for _, note in doc.all_notes():
        if note.note_id in note_ids:
            note.midi_pitch = None
            note.tied_from_prev = False
            note.tied_to_next = False
            note.lyric = ""
            changed = True
    if changed:
        normalize_rest_atoms(doc)
        _clear_mismatched_ties(doc)
        refresh_score_pitches(doc)
        diagnose_and_mark_range(doc)
    return changed


def split_note_in_half(doc: ScoreDocument, note_id: str) -> tuple[str, str] | None:
    """Split a note (>= 4 ticks) into two beat-balanced Jianpu rhythmic atoms."""
    for measure in doc.measures:
        for idx, note in enumerate(measure.notes):
            if note.note_id != note_id:
                continue
            dur = note.duration_ticks
            if dur < 4:
                return None
            d1 = (dur * 2) // 3 if dur in (9, 18, 36) else dur // 2
            d2 = dur - d1
            was_tie_out = note.tied_to_next
            note.duration_ticks = d1
            note.tied_to_next = False
            second = ScoreNote(
                midi_pitch=note.midi_pitch,
                degree=note.degree,
                accidental=note.accidental,
                octave_shift=note.octave_shift,
                start_tick=note.start_tick + d1,
                duration_ticks=d2,
                tied_from_prev=False,
                tied_to_next=was_tie_out,
                is_triplet=(d2 == 4),
                source_stem=note.source_stem,
            )
            note.is_triplet = d1 == 4
            measure.notes.insert(idx + 1, second)
            refresh_score_pitches(doc)
            diagnose_and_mark_range(doc)
            return note.note_id, second.note_id
    return None


def merge_with_next_note(doc: ScoreDocument, note_id: str) -> bool:
    """Merge note_id with its immediate neighbor in the same measure while conserving ticks."""
    for measure in doc.measures:
        for idx, note in enumerate(measure.notes):
            if note.note_id != note_id or idx + 1 >= len(measure.notes):
                continue
            nxt = measure.notes[idx + 1]
            combined = note.duration_ticks + nxt.duration_ticks
            pitch = note.midi_pitch if note.midi_pitch is not None else nxt.midi_pitch
            max_a = 12 if pitch is None else 48
            atoms = _decompose_ticks(note.start_tick, combined, measure.total_ticks, max_atom=max_a)
            if not atoms:
                return False
            lyric = note.lyric or nxt.lyric
            rebuilt = [
                ScoreNote(
                    midi_pitch=pitch,
                    degree=note.degree,
                    start_tick=st,
                    duration_ticks=a_dur,
                    tied_from_prev=(note.tied_from_prev if a_i == 0 else (pitch is not None)),
                    tied_to_next=(nxt.tied_to_next if a_i == len(atoms) - 1 else (pitch is not None)),
                    is_triplet=(a_dur == 4),
                    lyric=(lyric if a_i == 0 else ""),
                    source_stem=note.source_stem,
                    note_id=(note.note_id if a_i == 0 else ScoreNote(None, 0).note_id),
                )
                for a_i, (st, a_dur) in enumerate(atoms)
            ]
            measure.notes[idx : idx + 2] = rebuilt
            refresh_score_pitches(doc)
            diagnose_and_mark_range(doc)
            return True
    return False


def toggle_tie_to_next(doc: ScoreDocument, note_id: str) -> bool:
    """Toggle slur/tie from note_id to the next note in the score (including across barlines)."""
    flat = doc.all_notes()
    for idx, (_, note) in enumerate(flat):
        if note.note_id != note_id or note.is_rest or idx + 1 >= len(flat):
            continue
        _, nxt = flat[idx + 1]
        if note.tied_to_next:
            note.tied_to_next = False
            nxt.tied_from_prev = False
        else:
            nxt.midi_pitch = note.midi_pitch
            note.tied_to_next = True
            nxt.tied_from_prev = True
            nxt.lyric = ""
        refresh_score_pitches(doc)
        diagnose_and_mark_range(doc)
        return True
    return False
