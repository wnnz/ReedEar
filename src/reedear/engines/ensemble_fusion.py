"""Ensemble stem de-masking and multi-voice candidate builder (pure lead, per-instrument, sub-melody, blend)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from reedear.audio.loader import to_mono
from reedear.engines.htdemucs_runner import separate_htdemucs_6s_native
from reedear.engines.lite_engine import run_basic_pitch_onnx, run_pyin_monophonic
from reedear.engines.vocal_pop_engine import extract_pitch_with_rmvpe_or_fcpe
from reedear.models.raw import RawNoteEvent
from reedear.theory.melody_skyline import (
    extract_skyline_melody,
    extract_sub_melody,
    merge_lead_and_accompaniment,
)


def separate_if_available(
    audio_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> dict[str, np.ndarray] | None:
    """Run native HTDemucs 6-Stem when 5c90dfd2-34c22ccb.th is present locally."""
    return separate_htdemucs_6s_native(audio_stereo, sr, models_dir)


def build_demasked_piano_track(
    audio_stereo: np.ndarray,
    stems: dict[str, np.ndarray],
    sr: int,
) -> np.ndarray:
    """Keep bit-exact audio in solo-piano bars and switch to isolated piano+guitar when strings/drums enter."""
    piano_st = stems.get("piano")
    if piano_st is None:
        return audio_stereo
    guitar_st = stems.get("guitar")
    harm = (
        np.clip(piano_st + guitar_st, -1.0, 1.0).astype(np.float32)
        if guitar_st is not None
        else piano_st
    )
    other_sum = np.zeros_like(piano_st)
    for k in ("other", "vocals", "drums", "bass"):
        if (st := stems.get(k)) is not None and len(st) == len(other_sum):
            other_sum = other_sum + st

    win = max(512, sr // 2)
    out = np.empty_like(audio_stereo, dtype=np.float32)
    for i0 in range(0, len(audio_stereo), win):
        i1 = min(len(audio_stereo), i0 + win)
        interfere_rms = float(np.sqrt(np.mean(other_sum[i0:i1] ** 2)))
        piano_rms = float(np.sqrt(np.mean(harm[i0:i1] ** 2))) + 1e-6
        if interfere_rms >= 0.008 and (interfere_rms / piano_rms) >= 0.14:
            out[i0:i1] = harm[i0:i1]
        else:
            out[i0:i1] = audio_stereo[i0:i1]
    return out


def extract_polyphonic_other_lead(
    other_stem: np.ndarray,
    piano_stem: np.ndarray,
    sr: int,
    models_dir: Path,
    min_ratio: float = 0.45,
    stem_label: str = "violin",
) -> list[RawNoteEvent]:
    """Extract Violin/Flute/Strings/Guitar top melody via polyphonic Basic Pitch Skyline."""
    if float(np.sqrt(np.mean(other_stem**2))) < 0.010:
        return []
    bp_onnx = models_dir / "nmp.onnx"
    raw_melody: list[RawNoteEvent] = []
    if bp_onnx.exists() and bp_onnx.stat().st_size > 1024:
        mono_22k = to_mono(other_stem, orig_sr=sr, target_sr=22050)
        poly = run_basic_pitch_onnx(
            bp_onnx, mono_22k, source_stem=stem_label, note_thresh=0.37, onset_thresh=0.50
        )
        if poly:
            raw_melody = extract_skyline_melody(poly, stem_label=stem_label, pure_lead=True)

    if not raw_melody:
        v_16k = to_mono(other_stem, orig_sr=sr, target_sr=16000)
        raw_melody = extract_pitch_with_rmvpe_or_fcpe(v_16k, models_dir, source_stem=stem_label) or []
    if not raw_melody:
        raw_melody = run_pyin_monophonic(to_mono(other_stem, orig_sr=sr, target_sr=22050), stem_label)

    n_total = len(piano_stem)
    kept: list[RawNoteEvent] = []
    for note in raw_melody:
        if note.duration_sec < 0.085:
            continue
        s0 = max(0, int(note.onset_sec * sr))
        s1 = min(n_total, max(s0 + 512, int(note.offset_sec * sr)))
        o_rms = float(np.sqrt(np.mean(other_stem[s0:s1] ** 2)))
        p_rms = float(np.sqrt(np.mean(piano_stem[s0:s1] ** 2)))
        if o_rms >= 0.015 and (min_ratio <= 0.0 or o_rms >= p_rms * min_ratio):
            kept.append(note)
    return kept


def _phrase_primary_and_secondary(
    piano_pure: list[RawNoteEvent],
    violin_pure: list[RawNoteEvent],
    other_stem: np.ndarray | None,
    piano_stem: np.ndarray,
    sr: int,
    piano_first: bool,
) -> tuple[list[RawNoteEvent], list[RawNoteEvent]]:
    if piano_first or other_stem is None or not violin_pure:
        return list(piano_pure), list(violin_pure)
    total_dur = len(piano_stem) / float(sr)
    n_samples = len(piano_stem)
    lead_pool: list[RawNoteEvent] = []
    sec_pool: list[RawNoteEvent] = []
    for w_start in np.arange(0.0, total_dur + 0.01, 4.0):
        w_end = w_start + 4.0
        p_win = [n for n in piano_pure if w_start <= n.onset_sec < w_end]
        v_win = [n for n in violin_pure if w_start <= n.onset_sec < w_end]
        s0, s1 = int(w_start * sr), min(n_samples, int(w_end * sr))
        o_rms = float(np.sqrt(np.mean(other_stem[s0:s1] ** 2))) if s1 > s0 else 0.0
        p_rms = float(np.sqrt(np.mean(piano_stem[s0:s1] ** 2))) + 1e-6
        if (o_rms >= p_rms * 1.55 and len(v_win) >= max(1, len(p_win) - 1)) or not p_win:
            lead_pool.extend(v_win)
            sec_pool.extend(p_win)
        else:
            lead_pool.extend(p_win)
            sec_pool.extend(v_win)
    return lead_pool, sec_pool


def build_ensemble_voice_candidates(
    poly_piano: list[RawNoteEvent],
    violin_notes: list[RawNoteEvent],
    other_stem: np.ndarray | None,
    piano_stem: np.ndarray,
    sr: int,
    piano_first: bool = False,
    guitar_notes: list[RawNoteEvent] | None = None,
) -> tuple[list[RawNoteEvent], dict[str, list[RawNoteEvent]]]:
    """Build distinct user-selectable voices: `lead_pure` (default, non-mixed), `piano`, `violin`, `sub_melody`, `duet_blend`."""
    total_dur = len(piano_stem) / float(sr)
    piano_pure = extract_skyline_melody(poly_piano, stem_label="piano", pure_lead=True)
    piano_full = extract_skyline_melody(poly_piano, stem_label="piano_full", pure_lead=False)
    piano_sub = extract_sub_melody(poly_piano, piano_pure, stem_label="sub_melody")

    primary, secondary = _phrase_primary_and_secondary(
        piano_pure, violin_notes, other_stem, piano_stem, sr, piano_first
    )
    # Default `lead_pure`: ONLY fills full-bar silences (>= 1.8s), ZERO inner ostinato or hold-splitting mix!
    lead_pure = (
        merge_lead_and_accompaniment(
            primary, secondary, min_gap_sec=1.8, total_duration_sec=total_dur, hold_split_sec=0.0
        )
        if secondary
        else list(primary)
    )
    # Optional `duet_blend`: weaves both instruments + inner transitions for rich solo arrangement
    blend_primary = piano_full if (piano_first or not violin_notes) else primary
    blend_secondary = violin_notes if (piano_first and violin_notes) else (secondary or piano_sub)
    duet_blend = (
        merge_lead_and_accompaniment(
            blend_primary, blend_secondary, min_gap_sec=0.35, total_duration_sec=total_dur, hold_split_sec=0.95
        )
        if blend_secondary
        else list(piano_full)
    )

    candidates: dict[str, list[RawNoteEvent]] = {}
    if lead_pure:
        candidates["lead_pure"] = lead_pure
    if piano_pure:
        candidates["piano"] = piano_pure
    if violin_notes:
        candidates["violin"] = violin_notes
    if guitar_notes:
        candidates["guitar"] = guitar_notes
    if piano_full and len(piano_full) > len(piano_pure) + 3:
        candidates["piano_full"] = piano_full
    if piano_sub:
        candidates["sub_melody"] = piano_sub
    if duet_blend and (violin_notes or len(duet_blend) != len(lead_pure)):
        candidates["duet_blend"] = duet_blend

    default_notes = lead_pure or piano_pure or violin_notes or piano_full
    return default_notes, candidates
