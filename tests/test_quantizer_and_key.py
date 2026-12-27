"""Unit tests for 12-tick rhythm quantization, vocal scoop cleaning, key detection, and modes."""

from __future__ import annotations

from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.theory.key_detector import (
    detect_global_key,
    midi_to_jianpu,
    refresh_score_pitches,
)
from reedear.theory.quantizer import clean_raw_notes, quantize_to_score


def test_mandarin_vocal_scoop_cleaned() -> None:
    # 70ms onset scoop from E4 (64) sliding into long G4 (67) should merge into G4
    notes = [
        RawNoteEvent(pitch_midi=64, onset_sec=0.00, offset_sec=0.07),
        RawNoteEvent(pitch_midi=67, onset_sec=0.08, offset_sec=0.80),
    ]
    cleaned = clean_raw_notes(notes)
    assert len(cleaned) == 1
    assert cleaned[0].pitch_midi == 67
    assert cleaned[0].onset_sec == 0.0


def test_measure_ticks_conservation_across_meters() -> None:
    raw = [
        RawNoteEvent(pitch_midi=60, onset_sec=0.0, offset_sec=1.25),  # 2.5 beats at 120 BPM
        RawNoteEvent(pitch_midi=64, onset_sec=1.25, offset_sec=1.50),
        RawNoteEvent(pitch_midi=67, onset_sec=1.50, offset_sec=2.50),  # crosses barline!
    ]
    for beats, unit, expected_bar_ticks in ((4, 4, 48), (3, 4, 36), (6, 8, 36)):
        grid = BeatGrid(bpm=120.0, beats_per_bar=beats, beat_unit=unit, first_downbeat_sec=0.0)
        doc = quantize_to_score(raw, grid, key_override="C")
        assert doc.bar_ticks == expected_bar_ticks
        assert len(doc.measures) >= 2
        for measure in doc.measures:
            total = sum(n.duration_ticks for n in measure.notes)
            assert total == expected_bar_ticks

    # Verify 2.5-beat note (30 ticks in 4/4 at 120 BPM) splits into 24 (6 -) + 6 (tied 6_)
    doc_44 = quantize_to_score(raw, BeatGrid(bpm=120.0, beats_per_bar=4, beat_unit=4), key_override="C")
    m0 = doc_44.measures[0].notes
    assert m0[0].duration_ticks == 24
    assert m0[0].tied_to_next is True
    assert m0[1].duration_ticks == 6
    assert m0[1].tied_from_prev is True


def test_key_detection_and_movable_fixed_c_switch() -> None:
    # G major scale notes: G4 A4 B4 C5 D5 E5 F#5 G5
    g_major_pitches = [67, 69, 71, 72, 74, 76, 78, 79]
    notes = [
        RawNoteEvent(pitch_midi=p, onset_sec=i * 0.5, offset_sec=(i + 1) * 0.5)
        for i, p in enumerate(g_major_pitches)
    ]
    detected = detect_global_key(notes)
    assert detected == "G"

    doc = quantize_to_score(notes, BeatGrid(bpm=120.0), key_override="G", notation_mode="movable_do")
    first_note = doc.measures[0].notes[0]
    assert first_note.midi_pitch == 67
    assert (first_note.degree, first_note.accidental) == (1, "")

    # Switch to Fixed-C (1=C): G4 (67) must become '5' without mutating midi_pitch!
    doc.notation_mode = "fixed_c"
    refresh_score_pitches(doc)
    assert first_note.midi_pitch == 67
    assert (first_note.degree, first_note.accidental, first_note.octave_shift) == (5, "", 0)

    # Verify F#5 (78) in 1=G movable-do is '7', while in 1=C fixed-do is '#4' (+1 octave)
    assert midi_to_jianpu(78, "G", "movable_do")[:2] == (7, "")
    assert midi_to_jianpu(78, "G", "fixed_c") == (4, "#", 1)
