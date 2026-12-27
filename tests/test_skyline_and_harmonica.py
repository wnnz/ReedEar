"""Unit tests for Viterbi Skyline piano extraction, stem handoff, and harmonica range adaptation."""

from __future__ import annotations

from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.theory.harmonica_range import (
    adapt_score_to_harmonica,
    diagnose_and_mark_range,
)
from reedear.theory.melody_skyline import (
    extract_skyline_melody,
    merge_lead_and_accompaniment,
)
from reedear.theory.quantizer import quantize_to_score


def test_skyline_extracts_right_hand_and_suppresses_high_ornament() -> None:
    # Simultaneous left-hand accompaniment (C3=48, G3=55) + right-hand melody (E5=76 -> F5=77 -> G5=79)
    # Plus a sudden weak, brief wind-chime ornament at E7 (100) right after G5
    poly = [
        RawNoteEvent(48, 0.0, 0.5, velocity=65),
        RawNoteEvent(64, 0.0, 0.5, velocity=72),  # Octave double below E5
        RawNoteEvent(76, 0.0, 0.5, velocity=98),  # Main melody E5
        RawNoteEvent(53, 0.5, 1.0, velocity=65),
        RawNoteEvent(77, 0.5, 1.0, velocity=96),  # Main melody F5
        RawNoteEvent(55, 1.0, 1.8, velocity=65),
        RawNoteEvent(79, 1.0, 1.8, velocity=100),  # Main melody G5
        # Brief quiet wind-chime chord cluster (G5=79 sustained/repeated vs weak E7=100 sparkle)
        RawNoteEvent(79, 1.8, 2.3, velocity=92),
        RawNoteEvent(100, 1.8, 1.90, velocity=52),
    ]
    melody = extract_skyline_melody(poly, stem_label="piano")
    pitches = [n.pitch_midi for n in melody]
    assert pitches[:3] == [76, 77, 79]
    assert 100 not in pitches


def test_violin_piano_intro_handoff() -> None:
    piano_intro = [
        RawNoteEvent(72, 0.0, 0.8, source_stem="piano"),
        RawNoteEvent(74, 0.8, 1.6, source_stem="piano"),
        RawNoteEvent(60, 3.0, 3.8, source_stem="piano"),  # Accompaniment under violin
    ]
    violin_lead = [
        RawNoteEvent(76, 2.5, 3.5, source_stem="violin"),
        RawNoteEvent(79, 3.5, 4.5, source_stem="violin"),
    ]
    merged = merge_lead_and_accompaniment(violin_lead, piano_intro, min_gap_sec=1.8)
    stems = [n.source_stem for n in merged]
    assert stems == ["piano", "piano", "violin", "violin"]


def test_male_vocal_auto_folds_into_12_hole_chromatic_range() -> None:
    # Low male vocal melody in C3..A3 (MIDI 48..57), below 12-hole chromatic C4 (60)
    low_vocal = [
        RawNoteEvent(48, 0.0, 0.5),
        RawNoteEvent(50, 0.5, 1.0),
        RawNoteEvent(52, 1.0, 1.5),
        RawNoteEvent(55, 1.5, 2.0),
    ]
    doc = quantize_to_score(
        low_vocal,
        BeatGrid(bpm=120.0),
        key_override="C",
        harmonica_preset="chromatic_12",
    )
    diag_before = diagnose_and_mark_range(doc, "chromatic_12")
    assert diag_before.low_count == 4
    assert diag_before.recommended_shift == 12

    adapt_score_to_harmonica(doc, "chromatic_12")
    diag_after = diagnose_and_mark_range(doc, "chromatic_12")
    assert diag_after.is_clean
    adapted_pitches = [n.midi_pitch for _, n in doc.all_notes() if n.midi_pitch is not None]
    assert adapted_pitches == [60, 62, 64, 67]
