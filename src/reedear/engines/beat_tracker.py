"""Beat and downbeat tracker (Beat This! neural tracker with librosa onset fallback)."""

from __future__ import annotations

import librosa
import numpy as np

from reedear.audio.loader import to_mono
from reedear.models.raw import BeatGrid, TranscribeOptions


def parse_time_signature(ts_str: str) -> tuple[int, int]:
    """Parse '4/4', '3/4', or '6/8' into (beats_per_bar, beat_unit)."""
    parts = ts_str.strip().split("/")
    if len(parts) == 2:
        try:
            num, den = int(parts[0]), int(parts[1])
            if num in (2, 3, 4, 6) and den in (4, 8):
                return num, den
        except ValueError:
            pass
    return 4, 4


def _try_beat_this(mono_22k: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray] | None:
    """Use CPJKU Beat This! neural tracker when installed in environment."""
    try:
        from beat_this.inference import Audio2Beats  # type: ignore[import-not-found]

        tracker = Audio2Beats(device="cuda" if _has_cuda() else "cpu", dbn=False)
        beats, downbeats = tracker(mono_22k, sr)
        if len(beats) >= 2:
            return np.asarray(beats, dtype=np.float64), np.asarray(downbeats, dtype=np.float64)
    except (ImportError, OSError, RuntimeError, ValueError):
        return None
    return None


def _has_cuda() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except (ImportError, RuntimeError):
        return False


def _estimate_librosa_beats(mono: np.ndarray, start_bpm: float) -> tuple[float, np.ndarray, float]:
    onset_env = librosa.onset.onset_strength(y=mono, sr=22050, hop_length=256)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env, sr=22050, hop_length=256, start_bpm=start_bpm
    )
    bpm_arr = np.atleast_1d(tempo)
    bpm = float(bpm_arr[0]) if len(bpm_arr) > 0 and float(bpm_arr[0]) > 25.0 else 96.0
    beat_times = librosa.frames_to_time(beat_frames, sr=22050, hop_length=256)
    if len(beat_times) >= 8:
        ibis = np.diff(beat_times)
        lo, hi = np.percentile(ibis, [15, 85])
        core = ibis[(ibis >= lo) & (ibis <= hi)]
        if len(core) >= 4 and float(np.mean(core)) > 0.18:
            bpm = float(60.0 / np.mean(core))
    if len(beat_times) > 0:
        first_db = float(beat_times[0])
    else:
        active = np.where(onset_env > float(np.max(onset_env)) * 0.22)[0]
        first_db = float(librosa.frames_to_time(active[0], sr=22050, hop_length=256)) if len(active) else 0.0
    return bpm, beat_times, first_db


def estimate_beat_grid(
    audio_stereo: np.ndarray,
    sr: int,
    options: TranscribeOptions,
) -> BeatGrid:
    """Estimate BPM, beat timestamps, and first downbeat offset from audio."""
    beats_per_bar, beat_unit = parse_time_signature(options.time_signature)
    mono = to_mono(audio_stereo, orig_sr=sr, target_sr=22050)
    if len(mono) < 2048:
        return BeatGrid(
            bpm=options.bpm_hint or 96.0,
            beats_per_bar=beats_per_bar,
            beat_unit=beat_unit,
            first_downbeat_sec=options.first_downbeat_hint or 0.0,
        )

    neural = _try_beat_this(mono, 22050)
    if neural is not None:
        beat_times, downbeats = neural
        diffs = np.diff(beat_times)
        bpm = float(60.0 / np.median(diffs)) if len(diffs) > 0 else 96.0
        first_db = float(downbeats[0]) if len(downbeats) > 0 else float(beat_times[0])
    else:
        bpm, beat_times, first_db = _estimate_librosa_beats(mono, options.bpm_hint or 100.0)

    if options.bpm_hint and options.bpm_hint > 25.0:
        bpm = float(options.bpm_hint)
    bt_list = [float(t) for t in beat_times]
    if options.first_downbeat_hint is not None:
        first_db = max(0.0, float(options.first_downbeat_hint))
    else:
        # Back-step first downbeat using actual local beat spacing and prepend grid beats
        step_sec = float(bt_list[1] - bt_list[0]) if len(bt_list) >= 2 else (60.0 / max(30.0, bpm))
        step_sec = max(0.18, step_sec)
        while first_db >= step_sec:
            first_db -= step_sec
            if bt_list and first_db < bt_list[0] - 0.08:
                bt_list.insert(0, first_db)

    return BeatGrid(
        bpm=round(bpm, 1),
        beats_per_bar=beats_per_bar,
        beat_unit=beat_unit,
        first_downbeat_sec=round(max(0.0, first_db), 3),
        beat_times_sec=[round(max(0.0, t), 4) for t in bt_list],
    )
