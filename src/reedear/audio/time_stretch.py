"""Pitch-preserving stereo phase-vocoder time-stretcher and woodblock metronome generator."""

from __future__ import annotations

import librosa
import numpy as np


def stretch_stereo_pitch_preserving(
    audio_stereo: np.ndarray,
    speed: float,
) -> np.ndarray:
    """Time-stretch (N, 2) stereo float32 audio by `speed` while preserving exact pitch."""
    rate = max(0.25, min(2.0, float(speed)))
    if len(audio_stereo) < 1024 or abs(rate - 1.0) < 0.02:
        return audio_stereo

    arr = np.asarray(audio_stereo, dtype=np.float32)
    if arr.ndim == 1:
        arr = np.stack([arr, arr], axis=1)

    # Check if left and right channels are identical (e.g. mono synth/demo) to halve FFT work
    if np.allclose(arr[:, 0], arr[:, 1], atol=1e-5):
        stft_mono = librosa.stft(arr[:, 0], n_fft=2048, hop_length=512)
        warped_mono = librosa.phase_vocoder(stft_mono, rate=rate)
        y_mono = librosa.istft(warped_mono, hop_length=512, dtype=np.float32)
        return np.stack([y_mono, y_mono], axis=1)

    channels_first = np.ascontiguousarray(arr.T, dtype=np.float32)
    stft_st = librosa.stft(channels_first, n_fft=2048, hop_length=512)
    warped_st = librosa.phase_vocoder(stft_st, rate=rate)
    y_st = librosa.istft(warped_st, hop_length=512, dtype=np.float32)
    return np.ascontiguousarray(y_st.T, dtype=np.float32)


def render_metronome_track(
    total_samples: int,
    sr: int = 44100,
    bpm: float = 96.0,
    beats_per_bar: int = 4,
    beat_unit: int = 4,
    first_downbeat_sec: float = 0.0,
) -> np.ndarray:
    """Synthesize a crisp stereo woodblock metronome click track aligned to the score grid."""
    if total_samples <= 0:
        return np.zeros((1, 2), dtype=np.float32)

    quarter_sec = 60.0 / max(25.0, min(280.0, bpm))
    beat_sec = quarter_sec * (0.5 if beat_unit == 8 else 1.0)
    bpb = max(1, beats_per_bar)

    click_dur = int(0.032 * sr)
    t = np.arange(click_dur, dtype=np.float32) / float(sr)
    down_wave = (
        0.52 * np.sin(2.0 * np.pi * 1320.0 * t) + 0.24 * np.sin(2.0 * np.pi * 2640.0 * t)
    ) * np.exp(-t * 95.0)
    up_wave = (0.36 * np.sin(2.0 * np.pi * 880.0 * t)) * np.exp(-t * 115.0)

    mono = np.zeros(total_samples, dtype=np.float32)
    cur_sec = float(first_downbeat_sec)
    beat_idx = 0
    max_sec = total_samples / float(sr)

    while cur_sec < max_sec:
        if cur_sec >= 0.0:
            s0 = int(cur_sec * sr)
            s1 = min(total_samples, s0 + click_dur)
            if s1 > s0:
                clip = down_wave if (beat_idx % bpb == 0) else up_wave
                mono[s0:s1] += clip[: s1 - s0].astype(np.float32)
        cur_sec += beat_sec
        beat_idx += 1

    return np.stack([mono, mono], axis=1)
