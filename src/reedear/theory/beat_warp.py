"""Piecewise-linear Rubato beat-warping, downbeat phase lock, and pickup-bar alignment."""

from __future__ import annotations

import math

import numpy as np

from reedear.models.raw import BeatGrid, RawNoteEvent


def _bar_quarters(beat_grid: BeatGrid) -> float:
    return (
        beat_grid.beats_per_bar * 0.5
        if beat_grid.beat_unit == 8
        else float(beat_grid.beats_per_bar)
    )


def _raw_sec_to_quarters_from_downbeat(sec: float, beat_grid: BeatGrid) -> float:
    """Map timestamp (seconds) to quarter-note offset relative to first_downbeat_sec."""
    bpm = max(30.0, min(260.0, beat_grid.bpm))
    default_q_sec = 60.0 / bpm
    beats = sorted(t for t in beat_grid.beat_times_sec if math.isfinite(t) and t >= 0.0)

    unique_beats: list[float] = []
    for bt in beats:
        if not unique_beats or (bt - unique_beats[-1]) >= 0.08:
            unique_beats.append(bt)

    if len(unique_beats) < 3:
        return (sec - beat_grid.first_downbeat_sec) / default_q_sec

    step_q = 0.5 if beat_grid.beat_unit == 8 else 1.0
    b_arr = np.asarray(unique_beats, dtype=np.float64)
    anchor_idx = int(np.argmin(np.abs(b_arr - beat_grid.first_downbeat_sec)))
    q_positions = (np.arange(len(unique_beats), dtype=np.float64) - anchor_idx) * step_q

    manual_delta_sec = beat_grid.first_downbeat_sec - float(b_arr[anchor_idx])
    shifted_sec = sec - manual_delta_sec

    if shifted_sec <= b_arr[0]:
        first_step_sec = max(0.12, float(b_arr[1] - b_arr[0]))
        return float(q_positions[0]) + ((shifted_sec - float(b_arr[0])) / first_step_sec) * step_q
    if shifted_sec >= b_arr[-1]:
        last_step_sec = max(0.12, float(b_arr[-1] - b_arr[-2]))
        return float(q_positions[-1]) + ((shifted_sec - float(b_arr[-1])) / last_step_sec) * step_q
    return float(np.interp(shifted_sec, b_arr, q_positions))


def estimate_optimal_phase_quarters(
    notes: list[RawNoteEvent],
    beat_grid: BeatGrid,
) -> float:
    """Find half-beat/downbeat phase shift in [0, bar_q) minimizing cross-beat & cross-bar ties."""
    if len(notes) < 16 or len(beat_grid.beat_times_sec) < 8:
        return 0.0
    bar_q = max(1.0, _bar_quarters(beat_grid))
    raw_spans = [
        (
            _raw_sec_to_quarters_from_downbeat(n.onset_sec, beat_grid),
            _raw_sec_to_quarters_from_downbeat(n.offset_sec, beat_grid),
        )
        for n in notes
    ]
    n_steps = max(1, round(bar_q))
    best_phase = 0.0
    best_score = -1e12
    for s_idx in range(n_steps):
        cand_p = float(s_idx)
        score = 2.0 if s_idx == 0 else 0.0
        for q0, q1 in raw_spans:
            dur = max(0.1, q1 - q0)
            snapped0 = round((q0 + cand_p) * 2.0) * 0.5
            snapped1 = max(snapped0 + 0.5, round((q1 + cand_p) * 2.0) * 0.5)
            in_bar = snapped0 % bar_q
            if abs(in_bar) < 0.05 or abs(in_bar - bar_q) < 0.05:
                score += 1.6 * min(3.0, dur)
            elif bar_q == 4.0 and abs(in_bar - 2.0) < 0.05:
                score += 0.6 * min(2.5, dur)
            if math.floor(snapped0 / bar_q + 1e-6) != math.floor((snapped1 - 0.05) / bar_q + 1e-6):
                score -= 1.8
        if score > best_score:
            best_score = score
            best_phase = cand_p
    return best_phase


def compute_pickup_shift_quarters(
    notes: list[RawNoteEvent],
    beat_grid: BeatGrid,
) -> float:
    """Return whole-bar + optimal downbeat phase shift (>= 0) keeping pickup notes intact."""
    if not notes:
        return 0.0
    phase_q = estimate_optimal_phase_quarters(notes, beat_grid)
    earliest_sec = min(n.onset_sec for n in notes)
    earliest_q = _raw_sec_to_quarters_from_downbeat(earliest_sec, beat_grid) + phase_q
    if earliest_q >= -0.10:
        return phase_q
    bar_q = _bar_quarters(beat_grid)
    pickup_bars = math.ceil((-earliest_q - 0.08) / max(1.0, bar_q))
    return max(0, pickup_bars) * bar_q + phase_q


def sec_to_warped_quarters(
    sec: float,
    beat_grid: BeatGrid,
    pickup_shift_quarters: float = 0.0,
) -> float:
    """Map timestamp (seconds) to non-negative quarter-note coordinate including pickup bar."""
    rel_q = _raw_sec_to_quarters_from_downbeat(sec, beat_grid) + pickup_shift_quarters
    return max(0.0, rel_q)


def fit_score_timeline(
    snapped_events: list[tuple[int, int, RawNoteEvent]],
    beat_grid: BeatGrid,
    fallback_bpm: float,
    pickup_q: float,
) -> tuple[float, float]:
    """Fit exact (bpm, first_downbeat_sec) via robust regression from score ticks to audio seconds."""
    default_db = beat_grid.first_downbeat_sec - pickup_q * (60.0 / fallback_bpm)
    if len(snapped_events) < 16 or len(beat_grid.beat_times_sec) < 12:
        return round(fallback_bpm, 1), round(max(0.0, default_db), 3)

    qs = np.array([t0 / 12.0 for t0, _, _ in snapped_events], dtype=np.float64)
    ts = np.array([raw.onset_sec for _, _, raw in snapped_events], dtype=np.float64)
    if float(qs[-1] - qs[0]) < 8.0:
        return round(fallback_bpm, 1), round(default_db, 3)

    # Pass 1 ordinary least squares, then Pass 2 outlier-trimmed fit (eliminates rubato outliers)
    slope, intercept = np.polyfit(qs, ts, 1)
    resid = np.abs(ts - (slope * qs + intercept))
    cutoff = max(0.12, float(np.percentile(resid, 80)))
    mask = resid <= cutoff
    if int(np.sum(mask)) >= 10:
        slope, intercept = np.polyfit(qs[mask], ts[mask], 1)

    if slope <= 0.18 or slope >= 2.2:
        return round(fallback_bpm, 1), round(default_db, 3)
    fitted_bpm = max(30.0, min(260.0, 60.0 / float(slope)))
    return round(fitted_bpm, 2), round(float(intercept), 3)
