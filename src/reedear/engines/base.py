"""Base transcription engine interface, VRAM lifecycle, and F0-to-note segmentation."""

from __future__ import annotations

import gc
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter

from reedear.models.raw import RawNoteEvent, RawTranscriptionResult, TranscribeOptions

ProgressCallback = Callable[[float, str], None]


def release_gpu_memory() -> None:
    """Force garbage collection and empty PyTorch CUDA cache when available."""
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except (ImportError, RuntimeError):
        return


def f0_contour_to_notes(
    times_sec: np.ndarray,
    f0_hz: np.ndarray,
    voicing_prob: np.ndarray | None = None,
    source_stem: str = "main",
    voicing_thresh: float = 0.25,
    min_note_sec: float = 0.055,
) -> list[RawNoteEvent]:
    """Segment a frame-level F0 (Hz) curve into stabilized MIDI RawNoteEvents."""
    if len(times_sec) < 2 or len(f0_hz) != len(times_sec):
        return []
    hop_sec = float(np.median(np.diff(times_sec)))
    probs = np.ones_like(f0_hz) if voicing_prob is None else np.asarray(voicing_prob)
    voiced = np.isfinite(f0_hz) & (f0_hz >= 55.0) & (f0_hz <= 2600.0) & (probs >= voicing_thresh)

    midi_float = np.zeros_like(f0_hz, dtype=np.float32)
    midi_float[voiced] = 69.0 + 12.0 * np.log2(f0_hz[voiced] / 440.0)
    # 5-frame median filter (~50ms) suppresses pitch spikes and locks gentle vibrato
    midi_rounded = np.rint(midi_float).astype(np.int32)
    midi_smooth = median_filter(midi_rounded, size=5)
    midi_smooth[~voiced] = 0

    notes: list[RawNoteEvent] = []
    cur_pitch = 0
    start_idx = 0
    for idx, pitch in enumerate(midi_smooth):
        if pitch != cur_pitch:
            if cur_pitch > 0:
                t0 = float(times_sec[start_idx])
                t1 = float(times_sec[idx - 1]) + hop_sec
                if t1 - t0 >= min_note_sec:
                    conf = float(np.mean(probs[start_idx:idx]))
                    notes.append(
                        RawNoteEvent(
                            pitch_midi=int(cur_pitch),
                            onset_sec=t0,
                            offset_sec=t1,
                            confidence=conf,
                            source_stem=source_stem,
                        )
                    )
            cur_pitch = int(pitch)
            start_idx = idx

    if cur_pitch > 0:
        t0 = float(times_sec[start_idx])
        t1 = float(times_sec[-1]) + hop_sec
        if t1 - t0 >= min_note_sec:
            conf = float(np.mean(probs[start_idx:]))
            notes.append(
                RawNoteEvent(
                    pitch_midi=int(cur_pitch),
                    onset_sec=t0,
                    offset_sec=t1,
                    confidence=conf,
                    source_stem=source_stem,
                )
            )
    return notes


class BaseTranscriber(ABC):
    """Abstract base class for all selectable local AI transcription engines."""

    engine_id: str = "base"

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        """Transcribe stereo float32 waveform into unquantized RawTranscriptionResult."""

    def unload(self) -> None:
        """Release cached model sessions and reclaim GPU VRAM."""
        release_gpu_memory()
