"""Piecewise-linear Rubato beat-warping and pickup-bar (anacrusis) downbeat alignment."""

from __future__ import annotations

import math

import numpy as np

from reedear.models.raw import BeatGrid, RawNoteEvent


def _raw_sec_to_quarters_from_downbeat(sec: float, beat_grid: BeatGrid) -> float:
    """Map timestamp (seconds) to quarter-note offset relative to first_downbeat_sec."""
    bpm = max(30.0, min(260.0, beat_grid.bpm))
    default_q_sec = 60.0 / bpm
    beats = sorted(t for t in beat_grid.beat_times_sec if math.isfinite(t) and t >= 0.0)

    # Deduplicate near-identical timestamps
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

    # Align shift if user manually dragged first_downbeat_sec away from b_arr[anchor_idx]
    manual_delta_sec = beat_grid.first_downbeat_sec - float(b_arr[anchor_idx])
    shifted_sec = sec - manual_delta_sec

    if shifted_sec <= b_arr[0]:
        first_step_sec = max(0.12, float(b_arr[1] - b_arr[0]))
        return float(q_positions[0]) + ((shifted_sec - float(b_arr[0])) / first_step_sec) * step_q
    if shifted_sec >= b_arr[-1]:
        last_step_sec = max(0.12, float(b_arr[-1] - b_arr[-2]))
        return float(q_positions[-1]) + ((shifted_sec - float(b_arr[-1])) / last_step_sec) * step_q
    return float(np.interp(shifted_sec, b_arr, q_positions))


def compute_pickup_shift_quarters(
    notes: list[RawNoteEvent],
    beat_grid: BeatGrid,
) -> float:
    """Return whole-bar quarter shift (>= 0) so pickup notes before first_downbeat stay intact."""
    if not notes:
        return 0.0
    earliest_sec = min(n.onset_sec for n in notes)
    earliest_q = _raw_sec_to_quarters_from_downbeat(earliest_sec, beat_grid)
    if earliest_q >= -0.10:
        return 0.0
    bar_quarters = (
        beat_grid.beats_per_bar * 0.5
        if beat_grid.beat_unit == 8
        else float(beat_grid.beats_per_bar)
    )
    pickup_bars = math.ceil((-earliest_q - 0.08) / max(1.0, bar_quarters))
    return max(0, pickup_bars) * bar_quarters


def sec_to_warped_quarters(
    sec: float,
    beat_grid: BeatGrid,
    pickup_shift_quarters: float = 0.0,
) -> float:
    """Map timestamp (seconds) to non-negative quarter-note coordinate including pickup bar."""
    rel_q = _raw_sec_to_quarters_from_downbeat(sec, beat_grid) + pickup_shift_quarters
    return max(0.0, rel_q)
