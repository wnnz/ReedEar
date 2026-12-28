"""Audio and video file decoding, resampling, and waveform envelope extraction."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

SUPPORTED_AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".mp4", ".mkv", ".webm"}
SUPPORTED_MIDI_EXTS = {".mid", ".midi"}


def _decode_via_ffmpeg(path: Path, target_sr: int) -> np.ndarray | None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ac",
        "2",
        "-ar",
        str(target_sr),
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        return None
    pcm = np.frombuffer(proc.stdout, dtype=np.float32)
    frames = len(pcm) // 2
    if frames == 0:
        return None
    return pcm[: frames * 2].reshape(frames, 2).copy()


def load_audio_file(path: str | Path, target_sr: int = 44100) -> tuple[np.ndarray, int]:
    """Decode audio or video file to stereo float32 array of shape (N, 2) at target_sr."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    if file_path.suffix.lower() in {".wav", ".flac", ".ogg"}:
        try:
            data, sr = sf.read(str(file_path), dtype="float32", always_2d=True)
            if data.shape[1] == 1:
                data = np.repeat(data, 2, axis=1)
            elif data.shape[1] > 2:
                data = data[:, :2]
            if sr != target_sr:
                left = librosa.resample(data[:, 0], orig_sr=sr, target_sr=target_sr)
                right = librosa.resample(data[:, 1], orig_sr=sr, target_sr=target_sr)
                data = np.stack([left, right], axis=1).astype(np.float32)
            return data, target_sr
        except (OSError, RuntimeError, ValueError):
            decoded = None

    decoded = _decode_via_ffmpeg(file_path, target_sr)
    if decoded is not None:
        return decoded, target_sr

    y, _ = librosa.load(str(file_path), sr=target_sr, mono=False)
    if y.ndim == 1:
        stereo = np.stack([y, y], axis=1)
    else:
        stereo = y[:2, :].T
    return np.ascontiguousarray(stereo, dtype=np.float32), target_sr


def to_mono(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Downmix (N, C) or (N,) audio to 1-D mono float32 resampled to target_sr."""
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    mono = np.asarray(mono, dtype=np.float32)
    if orig_sr != target_sr:
        mono = librosa.resample(mono, orig_sr=orig_sr, target_sr=target_sr).astype(np.float32)
    return mono


def compute_waveform_envelope(
    audio: np.ndarray,
    sr: int,
    max_points: int = 1600,
) -> tuple[np.ndarray, np.ndarray]:
    """Downsample audio peak envelope to (times_sec, peak_amp) for smooth 60fps UI display."""
    mono = np.abs(audio.mean(axis=1) if audio.ndim == 2 else audio)
    total = len(mono)
    if total == 0:
        return np.zeros(1, dtype=np.float32), np.zeros(1, dtype=np.float32)
    step = max(1, total // max_points)
    trimmed = (total // step) * step
    if trimmed == 0:
        peaks = mono
        times = np.arange(len(peaks), dtype=np.float32) / float(sr)
        return times, peaks.astype(np.float32)
    peaks = mono[:trimmed].reshape(-1, step).max(axis=1)
    times = (np.arange(len(peaks), dtype=np.float32) * step) / float(sr)
    return times, peaks.astype(np.float32)
