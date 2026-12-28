"""Key detection, mid-song modulation detection, and Movable-Do / Fixed-C conversion."""

from __future__ import annotations

import numpy as np

from reedear.models.raw import RawNoteEvent
from reedear.models.score import ScoreDocument

KEY_NAMES: tuple[str, ...] = (
    "C",
    "#C",
    "D",
    "bE",
    "E",
    "F",
    "#F",
    "G",
    "bA",
    "A",
    "bB",
    "B",
)

_KEY_TO_PC: dict[str, int] = {
    "C": 0,
    "#C": 1,
    "Db": 1,
    "bD": 1,
    "D": 2,
    "#D": 3,
    "Eb": 3,
    "bE": 3,
    "E": 4,
    "F": 5,
    "#F": 6,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "#G": 8,
    "Ab": 8,
    "bA": 8,
    "A": 9,
    "#A": 10,
    "Bb": 10,
    "bB": 10,
    "B": 11,
}

# Krumhansl-Kessler major & minor pitch-class weights
_MAJOR_PROFILE = np.array(
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
)
_MINOR_PROFILE = np.array(
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
)

# Relative semitone (0..11 from tonic) -> (degree 1..7, accidental)
_SHARP_MAP: tuple[tuple[int, str], ...] = (
    (1, ""),
    (1, "#"),
    (2, ""),
    (2, "#"),
    (3, ""),
    (4, ""),
    (4, "#"),
    (5, ""),
    (5, "#"),
    (6, ""),
    (6, "#"),
    (7, ""),
)
_FLAT_MAP: tuple[tuple[int, str], ...] = (
    (1, ""),
    (2, "b"),
    (2, ""),
    (3, "b"),
    (3, ""),
    (4, ""),
    (5, "b"),
    (5, ""),
    (6, "b"),
    (6, ""),
    (7, "b"),
    (7, ""),
)
_FLAT_KEYS = {"F", "bB", "bE", "bA"}


def key_to_pitch_class(key_name: str) -> int:
    """Map Jianpu key string (e.g. 'C', 'bE', '#F') to pitch class 0..11."""
    return _KEY_TO_PC.get(key_name.strip(), 0)


def pitch_class_to_key(pc: int) -> str:
    """Map pitch class 0..11 to canonical Jianpu key label."""
    return KEY_NAMES[pc % 12]


def _estimate_pc_from_histogram(hist: np.ndarray) -> tuple[int, float]:
    if float(hist.sum()) <= 1e-9:
        return 0, 0.0
    norm_hist = hist - hist.mean()
    denom = float(np.linalg.norm(norm_hist))
    if denom <= 1e-9:
        return int(np.argmax(hist)), 0.5
    best_pc = 0
    best_corr = -2.0
    for pc in range(12):
        maj = np.roll(_MAJOR_PROFILE, pc)
        maj_c = float(np.dot(norm_hist, maj - maj.mean()) / (denom * np.linalg.norm(maj - maj.mean())))
        if maj_c > best_corr:
            best_corr = maj_c
            best_pc = pc
        # Natural minor maps to its relative major tonic (pc + 3) in Chinese Jianpu
        min_p = np.roll(_MINOR_PROFILE, pc)
        min_c = float(
            np.dot(norm_hist, min_p - min_p.mean()) / (denom * np.linalg.norm(min_p - min_p.mean()))
        )
        if min_c > best_corr + 0.03:
            best_corr = min_c
            best_pc = (pc + 3) % 12
    return best_pc, best_corr


def detect_global_key(notes: list[RawNoteEvent]) -> str:
    """Estimate primary Jianpu tonic key ('C'..'B') weighted by note durations."""
    hist = np.zeros(12, dtype=np.float64)
    for note in notes:
        if 0 <= note.pitch_midi <= 127:
            hist[note.pitch_midi % 12] += max(0.05, note.duration_sec)
    pc, _ = _estimate_pc_from_histogram(hist)
    return pitch_class_to_key(pc)


def _key_correlation(hist: np.ndarray, key_name: str) -> float:
    """Compute best Krumhansl-Kessler correlation (major or relative natural minor) for key_name."""
    if float(hist.sum()) <= 1e-9:
        return 0.0
    norm_hist = hist - hist.mean()
    denom = float(np.linalg.norm(norm_hist))
    if denom <= 1e-9:
        return 0.5
    pc = key_to_pitch_class(key_name)
    maj = np.roll(_MAJOR_PROFILE, pc)
    maj_c = float(np.dot(norm_hist, maj - maj.mean()) / (denom * np.linalg.norm(maj - maj.mean())))
    rel_min = np.roll(_MINOR_PROFILE, (pc - 3) % 12)
    min_c = float(
        np.dot(norm_hist, rel_min - rel_min.mean())
        / (denom * np.linalg.norm(rel_min - rel_min.mean()))
    )
    return max(maj_c, min_c)


def detect_section_modulations(
    notes: list[RawNoteEvent],
    bar_duration_sec: float,
    total_bars: int,
    base_key: str,
    window_bars: int = 8,
) -> dict[int, str]:
    """Detect confident mid-song key modulations without misclassifying IV/V chord lingers."""
    if total_bars < window_bars * 2 or bar_duration_sec <= 0.1:
        return {}
    changes: dict[int, str] = {}
    active_key = base_key
    for bar_idx in range(window_bars, total_bars - 3, 4):
        t0 = bar_idx * bar_duration_sec
        t1 = min(total_bars, bar_idx + window_bars) * bar_duration_sec
        hist = np.zeros(12, dtype=np.float64)
        count = 0
        for n in notes:
            if t0 <= n.onset_sec < t1:
                hist[n.pitch_midi % 12] += max(0.05, n.duration_sec)
                count += 1
        if count < 12:
            continue
        pc, corr = _estimate_pc_from_histogram(hist)
        cand_key = pitch_class_to_key(pc)
        active_corr = _key_correlation(hist, active_key)
        if cand_key != active_key and corr >= 0.74 and (corr - active_corr) >= 0.10:
            changes[bar_idx] = cand_key
            active_key = cand_key
    return changes


def midi_to_jianpu(
    midi_pitch: int,
    key_name: str = "C",
    notation_mode: str = "movable_do",
) -> tuple[int, str, int]:
    """Convert MIDI pitch to (degree 1..7, accidental, octave_shift)."""
    effective_key = "C" if notation_mode == "fixed_c" else key_name
    pc = key_to_pitch_class(effective_key)
    tonic_midi = 60 + pc if pc <= 6 else 60 + pc - 12
    rel = midi_pitch - tonic_midi
    octave_shift = rel // 12
    semitone = rel % 12
    table = _FLAT_MAP if effective_key in _FLAT_KEYS else _SHARP_MAP
    degree, accidental = table[semitone]
    octave_shift = max(-3, min(3, octave_shift))
    return degree, accidental, octave_shift


def refresh_score_pitches(doc: ScoreDocument) -> None:
    """Recompute all note degrees/accidentals/octave dots after key or mode change."""
    active_key = doc.key_signature
    for measure in doc.measures:
        if measure.key_change:
            active_key = measure.key_change
        for note in measure.notes:
            if note.midi_pitch is None:
                note.degree = 0
                note.accidental = ""
                note.octave_shift = 0
            else:
                deg, acc, oct_shift = midi_to_jianpu(
                    note.midi_pitch, active_key, doc.notation_mode
                )
                note.degree = deg
                note.accidental = acc
                note.octave_shift = oct_shift
