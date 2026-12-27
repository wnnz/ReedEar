"""Interactive Digital Jianpu note editing, rhythmic split/merge, and CJK/LRC lyric filling."""

from __future__ import annotations

import re

from reedear.models.score import ScoreDocument, ScoreNote
from reedear.theory.harmonica_range import diagnose_and_mark_range
from reedear.theory.key_detector import key_to_pitch_class, refresh_score_pitches
from reedear.theory.quantizer import _decompose_ticks

_DEGREE_TO_SEMITONE: dict[int, int] = {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11}
_LRC_TAG_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LYRIC_TOKEN_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]|[A-Za-z0-9]+(?:'[A-Za-z]+)?")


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
                midi = max(21, min(108, tonic + oct_s * 12 + _DEGREE_TO_SEMITONE[degree]))
                note.midi_pitch = midi
                changed = True
    if changed:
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
            if dur in (9, 18, 36):
                d1 = (dur * 2) // 3
            else:
                d1 = dur // 2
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
            atoms = _decompose_ticks(note.start_tick, combined, measure.total_ticks)
            if not atoms:
                return False
            pitch = note.midi_pitch if note.midi_pitch is not None else nxt.midi_pitch
            lyric = note.lyric or nxt.lyric
            rebuilt: list[ScoreNote] = []
            for a_idx, (st, a_dur) in enumerate(atoms):
                rebuilt.append(
                    ScoreNote(
                        midi_pitch=pitch,
                        degree=note.degree,
                        start_tick=st,
                        duration_ticks=a_dur,
                        tied_from_prev=(note.tied_from_prev if a_idx == 0 else (pitch is not None)),
                        tied_to_next=(
                            nxt.tied_to_next if a_idx == len(atoms) - 1 else (pitch is not None)
                        ),
                        is_triplet=(a_dur == 4),
                        lyric=(lyric if a_idx == 0 else ""),
                        source_stem=note.source_stem,
                        note_id=(note.note_id if a_idx == 0 else ScoreNote(None, 0).note_id),
                    )
                )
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


def tokenize_lyrics_text(text: str) -> list[str]:
    """Split CJK characters (1 char/note) and Latin/hyphenated syllables into note tokens."""
    clean = _LRC_TAG_RE.sub(" ", text)
    tokens: list[str] = []
    for part in clean.replace("-", " ").splitlines():
        if re.match(r"^\s*\[(ti|ar|al|by|offset):", part, flags=re.IGNORECASE):
            continue
        tokens.extend(_LYRIC_TOKEN_RE.findall(part))
    return tokens


def parse_lrc_lines(text: str) -> list[tuple[float, list[str]]]:
    """Extract timestamped (seconds, tokens) lines from an LRC string if present."""
    timed: list[tuple[float, list[str]]] = []
    for line in text.splitlines():
        matches = list(_LRC_TAG_RE.finditer(line))
        if not matches:
            continue
        body = _LRC_TAG_RE.sub("", line).strip()
        toks = tokenize_lyrics_text(body)
        if not toks:
            continue
        for m in matches:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac_s = m.group(3) or "0"
            frac = int(frac_s) / (1000.0 if len(frac_s) == 3 else 100.0)
            timed.append((mins * 60.0 + secs + frac, toks))
    return sorted(timed, key=lambda x: x[0])


def fill_bulk_lyrics(
    doc: ScoreDocument,
    text_or_lrc: str,
    start_note_id: str | None = None,
) -> int:
    """Fill lyrics into singable notes (skipping rests & tied continuations) from text or LRC."""
    singable = [
        (m_idx, n)
        for m_idx, n in doc.all_notes()
        if not n.is_rest and not n.tied_from_prev
    ]
    if not singable:
        return 0

    lrc_lines = parse_lrc_lines(text_or_lrc)
    if lrc_lines and start_note_id is None:
        filled = 0
        cursor = 0
        for line_sec, toks in lrc_lines:
            while cursor < len(singable):
                m_i, cand = singable[cursor]
                if doc.tick_to_seconds(m_i, cand.start_tick) >= line_sec - 0.35:
                    break
                cursor += 1
            for tok in toks:
                if cursor >= len(singable):
                    break
                singable[cursor][1].lyric = tok
                cursor += 1
                filled += 1
        return filled

    tokens = tokenize_lyrics_text(text_or_lrc)
    if not tokens:
        return 0
    start_idx = 0
    if start_note_id:
        for i, (_, n) in enumerate(singable):
            if n.note_id == start_note_id:
                start_idx = i
                break
    filled = 0
    for offset, tok in enumerate(tokens):
        target_i = start_idx + offset
        if target_i >= len(singable):
            break
        singable[target_i][1].lyric = tok
        filled += 1
    return filled
