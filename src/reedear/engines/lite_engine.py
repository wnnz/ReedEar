"""Engine 1: Fast Lite Transcriber (Basic Pitch ONNX + zero-download pYIN fallback)."""

from __future__ import annotations

from pathlib import Path

import librosa
import numpy as np

from reedear.audio.loader import to_mono
from reedear.engines.base import (
    BaseTranscriber,
    ProgressCallback,
    f0_contour_to_notes,
)
from reedear.engines.beat_tracker import estimate_beat_grid
from reedear.models.raw import (
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)
from reedear.theory.melody_skyline import extract_skyline_melody

_BP_SR = 22050
_BP_WIN_SAMPLES = 43844
_BP_HOP_SAMPLES = 30720
_BP_FFT_HOP = 256
_BP_MIDI_OFFSET = 21


def run_basic_pitch_onnx(
    onnx_path: Path,
    mono_22k: np.ndarray,
    source_stem: str = "main",
    note_thresh: float = 0.45,
    onset_thresh: float = 0.48,
) -> list[RawNoteEvent]:
    """Run Spotify Basic Pitch ONNX (nmp.onnx) sliding-window multipitch inference."""
    import onnxruntime as ort

    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    avail = ort.get_available_providers()
    active_providers = [p for p in providers if p in avail] or ["CPUExecutionProvider"]
    sess = ort.InferenceSession(str(onnx_path), providers=active_providers)
    in_name = sess.get_inputs()[0].name

    padded = np.pad(mono_22k, (0, _BP_WIN_SAMPLES), mode="constant")
    note_chunks: list[np.ndarray] = []
    onset_chunks: list[np.ndarray] = []

    for start in range(0, max(1, len(mono_22k)), _BP_HOP_SAMPLES):
        window = padded[start : start + _BP_WIN_SAMPLES].astype(np.float32)
        if len(window) < _BP_WIN_SAMPLES:
            window = np.pad(window, (0, _BP_WIN_SAMPLES - len(window)))
        inp = window.reshape(1, _BP_WIN_SAMPLES, 1)
        outs = sess.run(None, {in_name: inp})
        # Basic Pitch outputs: note_posteriors (1, T, 88), onset_posteriors (1, T, 88)
        eighty_eights = [o[0] for o in outs if o.ndim == 3 and o.shape[-1] == 88]
        if len(eighty_eights) >= 2:
            n_mat, o_mat = eighty_eights[0], eighty_eights[1]
        elif len(eighty_eights) == 1:
            n_mat = o_mat = eighty_eights[0]
        else:
            return []
        keep_frames = round((_BP_HOP_SAMPLES / _BP_WIN_SAMPLES) * n_mat.shape[0])
        note_chunks.append(n_mat[:keep_frames])
        onset_chunks.append(o_mat[:keep_frames])

    note_prob = np.concatenate(note_chunks, axis=0)
    onset_prob = np.concatenate(onset_chunks, axis=0)
    frame_sec = _BP_FFT_HOP / float(_BP_SR)
    return _decode_posterior_matrix(note_prob, onset_prob, frame_sec, note_thresh, onset_thresh, source_stem)


def _decode_posterior_matrix(
    note_prob: np.ndarray,
    onset_prob: np.ndarray,
    frame_sec: float,
    note_thresh: float,
    onset_thresh: float,
    source_stem: str,
) -> list[RawNoteEvent]:
    events: list[RawNoteEvent] = []
    n_frames, n_pitches = note_prob.shape
    for p_idx in range(n_pitches):
        midi_p = _BP_MIDI_OFFSET + p_idx
        active = False
        start_f = 0
        for f_idx in range(n_frames):
            nv = float(note_prob[f_idx, p_idx])
            ov = float(onset_prob[f_idx, p_idx])
            if not active and (ov >= onset_thresh or nv >= note_thresh + 0.12):
                active = True
                start_f = f_idx
            elif active and (nv < note_thresh * 0.72 or (ov >= onset_thresh + 0.15 and f_idx - start_f >= 4)):
                dur = (f_idx - start_f) * frame_sec
                if dur >= 0.055:
                    peak = float(np.max(note_prob[start_f:f_idx, p_idx]))
                    events.append(
                        RawNoteEvent(
                            pitch_midi=midi_p,
                            onset_sec=start_f * frame_sec,
                            offset_sec=f_idx * frame_sec,
                            velocity=min(124, max(45, int(peak * 115))),
                            confidence=peak,
                            source_stem=source_stem,
                        )
                    )
                active = ov >= onset_thresh + 0.15
                start_f = f_idx
        if active and (n_frames - start_f) * frame_sec >= 0.055:
            events.append(
                RawNoteEvent(
                    pitch_midi=midi_p,
                    onset_sec=start_f * frame_sec,
                    offset_sec=n_frames * frame_sec,
                    source_stem=source_stem,
                )
            )
    return events


def run_pyin_monophonic(mono_22k: np.ndarray, source_stem: str = "main") -> list[RawNoteEvent]:
    """Zero-weight harmonic-filtered pYIN monophonic pitch extraction."""
    harmonic = librosa.effects.harmonic(mono_22k, margin=2.0)
    f0, voiced_flag, voiced_prob = librosa.pyin(
        harmonic,
        fmin=float(librosa.note_to_hz("C2")),
        fmax=float(librosa.note_to_hz("D7")),
        sr=_BP_SR,
        hop_length=256,
    )
    times = librosa.times_like(f0, sr=_BP_SR, hop_length=256)
    probs = np.where(voiced_flag, voiced_prob, 0.0)
    return f0_contour_to_notes(times, f0, probs, source_stem=source_stem, voicing_thresh=0.20)


class LiteOnnxEngine(BaseTranscriber):
    """Engine 1: Fast lightweight ONNX / monophonic fallback engine."""

    engine_id = "lite_onnx"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.10, "Beat & tempo analysis")
        beat_grid = estimate_beat_grid(audio_stereo, sr, options)
        mono_22k = to_mono(audio_stereo, orig_sr=sr, target_sr=_BP_SR)

        onnx_file = self.models_dir / "nmp.onnx"
        notes: list[RawNoteEvent] = []
        if onnx_file.exists() and onnx_file.stat().st_size > 1024:
            if progress_cb:
                progress_cb(0.45, "Running Basic Pitch ONNX")
            poly = run_basic_pitch_onnx(onnx_file, mono_22k, source_stem="main")
            notes = extract_skyline_melody(poly, stem_label="main")

        if not notes:
            if progress_cb:
                progress_cb(0.55, "Running monophonic pitch tracker")
            notes = run_pyin_monophonic(mono_22k, source_stem="main")

        if progress_cb:
            progress_cb(0.95, "Finalizing melody events")
        return RawTranscriptionResult(
            notes=notes,
            beat_grid=beat_grid,
            stem_candidates={"main": notes},
        )
