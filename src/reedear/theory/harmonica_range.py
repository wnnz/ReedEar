"""Harmonica range profiles, phrase-level octave folding, transposition, and demo score."""

from __future__ import annotations

from dataclasses import dataclass

from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.models.score import ScoreDocument, ScoreNote
from reedear.theory.key_detector import refresh_score_pitches
from reedear.theory.quantizer import quantize_to_score


@dataclass(frozen=True)
class HarmonicaSpec:
    """Playable MIDI range and chromatic capability of a harmonica preset."""

    preset_id: str
    min_midi: int
    max_midi: int
    is_chromatic: bool = True


HARMONICA_SPECS: dict[str, HarmonicaSpec] = {
    "chromatic_12": HarmonicaSpec("chromatic_12", min_midi=60, max_midi=98, is_chromatic=True),
    "chromatic_14": HarmonicaSpec("chromatic_14", min_midi=55, max_midi=98, is_chromatic=True),
    "chromatic_16": HarmonicaSpec("chromatic_16", min_midi=48, max_midi=98, is_chromatic=True),
    "tremolo_24": HarmonicaSpec("tremolo_24", min_midi=55, max_midi=93, is_chromatic=False),
    "diatonic_10": HarmonicaSpec("diatonic_10", min_midi=60, max_midi=96, is_chromatic=False),
}


@dataclass
class RangeDiagnosis:
    """Summary of out-of-range notes and optimal global shift suggestion."""

    low_count: int
    high_count: int
    total_pitched: int
    recommended_shift: int

    @property
    def is_clean(self) -> bool:
        return self.low_count == 0 and self.high_count == 0


def get_harmonica_spec(preset_id: str) -> HarmonicaSpec:
    return HARMONICA_SPECS.get(preset_id, HARMONICA_SPECS["chromatic_12"])


def diagnose_and_mark_range(doc: ScoreDocument, preset_id: str | None = None) -> RangeDiagnosis:
    """Mark out_of_range flags on ScoreNotes and compute optimal semitone shift."""
    spec = get_harmonica_spec(preset_id or doc.harmonica_preset)
    pitches: list[int] = []
    low_cnt = 0
    high_cnt = 0
    for _, note in doc.all_notes():
        if note.midi_pitch is None:
            note.out_of_range = False
            continue
        pitches.append(note.midi_pitch)
        if note.midi_pitch < spec.min_midi:
            low_cnt += 1
            note.out_of_range = True
        elif note.midi_pitch > spec.max_midi:
            high_cnt += 1
            note.out_of_range = True
        else:
            note.out_of_range = False

    if not pitches:
        return RangeDiagnosis(0, 0, 0, 0)

    # Search best shift (preferring +/-12 octave multiples first, then semitones)
    candidates = [0, 12, -12, 24, -24, *range(-11, 12)]
    best_shift = 0
    best_cost = 10**9
    for shift in candidates:
        violations = sum(
            1 for p in pitches if (p + shift) < spec.min_midi or (p + shift) > spec.max_midi
        )
        octave_pref = 0 if shift % 12 == 0 else (3 + abs(shift))
        cost = violations * 100 + octave_pref + abs(shift) // 12
        if cost < best_cost:
            best_cost = cost
            best_shift = shift
    return RangeDiagnosis(low_cnt, high_cnt, len(pitches), best_shift)


def transpose_score(doc: ScoreDocument, semitones: int) -> None:
    """Transpose all pitched notes in ScoreDocument by semitones and refresh Jianpu degrees."""
    if semitones == 0:
        return
    for _, note in doc.all_notes():
        if note.midi_pitch is not None:
            note.midi_pitch = max(21, min(108, note.midi_pitch + semitones))
    doc.transpose_semitones += semitones
    refresh_score_pitches(doc)
    diagnose_and_mark_range(doc)


def _fold_single_phrases(phrases: list[list[ScoreNote]], min_midi: int, max_midi: int) -> None:
    """Shift genuinely out-of-range phrases by +/-12, then fold isolated single-note outliers."""
    for phrase in phrases:
        p_vals = [n.midi_pitch for n in phrase if n.midi_pitch is not None]
        if not p_vals:
            continue
        low_ratio = sum(1 for p in p_vals if p < min_midi) / len(p_vals)
        high_ratio = sum(1 for p in p_vals if p > max_midi) / len(p_vals)
        if low_ratio >= 0.35 and max(p_vals) + 12 <= max_midi - 4:
            for n in phrase:
                if n.midi_pitch is not None:
                    n.midi_pitch += 12
        elif high_ratio >= 0.35 and min(p_vals) - 12 >= min_midi:
            for n in phrase:
                if n.midi_pitch is not None:
                    n.midi_pitch -= 12
        for n in phrase:
            while n.midi_pitch is not None and n.midi_pitch < min_midi and n.midi_pitch + 12 <= max_midi:
                n.midi_pitch += 12
            while n.midi_pitch is not None and n.midi_pitch > max_midi and n.midi_pitch - 12 >= min_midi:
                n.midi_pitch -= 12


def adapt_score_to_harmonica(doc: ScoreDocument, preset_id: str | None = None) -> None:
    """Fold out-of-range notes into playable harmonica range without false single-leak octave jumps."""
    spec = get_harmonica_spec(preset_id or doc.harmonica_preset)
    all_notes = [note for _, note in doc.all_notes()]
    pitched = [n.midi_pitch for n in all_notes if n.midi_pitch is not None]
    if not pitched:
        return

    median_p = sorted(pitched)[len(pitched) // 2]
    while median_p < spec.min_midi + 3:
        for n in all_notes:
            if n.midi_pitch is not None:
                n.midi_pitch += 12
        median_p += 12
    while median_p > spec.max_midi - 6:
        for n in all_notes:
            if n.midi_pitch is not None:
                n.midi_pitch -= 12
        median_p -= 12

    phrases: list[list[ScoreNote]] = []
    current: list[ScoreNote] = []
    for n in all_notes:
        if n.is_rest:
            if current:
                phrases.append(current)
                current = []
        else:
            current.append(n)
    if current:
        phrases.append(current)

    _fold_single_phrases(phrases, spec.min_midi, spec.max_midi)
    refresh_score_pitches(doc)
    diagnose_and_mark_range(doc, spec.preset_id)


def build_demo_score(title: str = "童年（示例曲谱）") -> ScoreDocument:
    """Create a 12-measure lyrical C-major demo score showcasing beams, dots, dashes & ties."""
    bpm = 78.0
    q = 60.0 / bpm
    # Tuples of (midi_pitch, start_quarters, dur_quarters)
    spec_notes: list[tuple[int, float, float]] = [
        # Bar 1: | 0  0  0 3̣  6̣ 7̣ |
        (52, 2.5, 0.5), (57, 3.0, 0.5), (59, 3.5, 0.5),
        # Bar 2: | 1  2 3  2  7̣ 5̣ |
        (60, 4.0, 1.0), (62, 5.0, 0.5), (64, 5.5, 0.5), (62, 6.0, 1.0), (59, 7.0, 0.5), (55, 7.5, 0.5),
        # Bar 3: | 6̣  -  6̣ 3̣  6̣ 7̣ | (2.5-beat tied note!)
        (57, 8.0, 2.5), (52, 10.5, 0.5), (57, 11.0, 0.5), (59, 11.5, 0.5),
        # Bar 4: | 1  2 3  2·  5̣_ | (dotted quarter + eighth!)
        (60, 12.0, 1.0), (62, 13.0, 0.5), (64, 13.5, 0.5), (62, 14.0, 1.5), (55, 15.5, 0.5),
        # Bar 5: | 5̣  -  5̣ 3̣  4̣ 5̣ | -> in middle octave | 3  -  5 3  4 5 |
        (64, 16.0, 2.0), (67, 18.0, 0.5), (64, 18.5, 0.5), (65, 19.0, 0.5), (67, 19.5, 0.5),
        # Bar 6: | 6  5 4 3 2  3 - | (16th notes double-beamed resolving to 2-beat sustain)
        (69, 20.0, 1.0), (67, 21.0, 0.25), (65, 21.25, 0.25), (64, 21.5, 0.25), (62, 21.75, 0.25), (64, 22.0, 2.0),
        # Bar 7: | 3  1̇ 7  6  6 7 |
        (64, 24.0, 1.0), (72, 25.0, 0.5), (71, 25.5, 0.5), (69, 26.0, 0.96), (69, 27.0, 0.5), (71, 27.5, 0.5),
        # Bar 8: | 1̇  7 6  5  - |
        (72, 28.0, 1.0), (71, 29.0, 0.5), (69, 29.5, 0.5), (67, 30.0, 2.0),
    ]
    raw = [
        RawNoteEvent(pitch_midi=p, onset_sec=st * q, offset_sec=(st + d) * q)
        for p, st, d in spec_notes
    ]
    doc = quantize_to_score(
        raw,
        BeatGrid(bpm=bpm, beats_per_bar=4, beat_unit=4, first_downbeat_sec=0.0),
        title=title,
        key_override="C",
        notation_mode="movable_do",
        harmonica_preset="diatonic_10",
    )
    diagnose_and_mark_range(doc)
    return doc
