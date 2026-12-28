"""Engine 1: Spotify Basic Pitch ONNX (contour-fused vibrato-proof) + Skyline & pYIN fallback."""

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
from reedear.engines.hardware import create_onnx_session
from reedear.models.raw import (
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)
from reedear.theory.melody_skyline import extract_skyline_melody, extract_sub_melody

_BP_SR = 22050
_BP_WIN_SAMPLES = 43844
_BP_FFT_HOP = 256
_BP_WIN_FRAMES = 172
_BP_OVERLAP_HALF = 15
_BP_KEEP_FRAMES = _BP_WIN_FRAMES - 2 * _BP_OVERLAP_HALF  # 142 exact frames
_BP_HOP_SAMPLES = _BP_KEEP_FRAMES * _BP_FFT_HOP          # 36352 exact samples (zero drift)
_BP_PRE_PAD = _BP_OVERLAP_HALF * _BP_FFT_HOP             # 3840 samples
_BP_MIDI_OFFSET = 21


def _temporal_close_5(mat: np.ndarray) -> np.ndarray:
    """Pure-NumPy 5-frame (~58ms) morphological closing along time to bridge 6Hz vibrato dips."""
    if len(mat) < 5:
        return mat
    pad_hi = np.pad(mat, ((2, 2), (0, 0)), mode="edge")
    dilated = np.maximum.reduce([pad_hi[k : k + len(mat)] for k in range(5)])
    pad_lo = np.pad(dilated, ((2, 2), (0, 0)), mode="edge")
    return np.minimum.reduce([pad_lo[k : k + len(mat)] for k in range(5)])


def _extract_bp_posteriors(
    outs: list[np.ndarray],
    out_names: list[str],
) -> tuple[np.ndarray, np.ndarray] | None:
    """Extract contour-fused note posteriors (172, 88) and attack onset posteriors (172, 88)."""
    by_name: dict[str, np.ndarray] = {}
    eighty_eights: list[np.ndarray] = []
    contour_264: np.ndarray | None = None
    for name, arr in zip(out_names, outs, strict=False):
        if arr.ndim != 3:
            continue
        mat = arr[0]
        if mat.shape[-1] == 88:
            by_name[name] = mat
            eighty_eights.append(mat)
        elif mat.shape[-1] == 264:
            contour_264 = mat

    note_mat = next((m for k, m in by_name.items() if k.endswith(":1") or "note" in k.lower()), None)
    onset_mat = next((m for k, m in by_name.items() if k.endswith(":2") or "onset" in k.lower()), None)
    if note_mat is None or onset_mat is None:
        if len(eighty_eights) >= 2:
            m0, m1 = eighty_eights[0], eighty_eights[1]
            note_mat, onset_mat = (m0, m1) if float(np.mean(m0)) >= float(np.mean(m1)) else (m1, m0)
        elif len(eighty_eights) == 1:
            note_mat = onset_mat = eighty_eights[0]
        else:
            return None

    if contour_264 is not None and contour_264.shape[0] == note_mat.shape[0]:
        # Pool 3 sub-semitone bins per MIDI note so +/-45 cent bowed/vocal vibrato stays continuous
        pooled_c = contour_264.reshape(note_mat.shape[0], 88, 3).max(axis=2)
        note_mat = np.maximum(note_mat, 0.76 * pooled_c)
    return note_mat, onset_mat


def run_basic_pitch_onnx(
    onnx_path: Path,
    mono_22k: np.ndarray,
    source_stem: str = "main",
    note_thresh: float = 0.34,
    onset_thresh: float = 0.50,
) -> list[RawNoteEvent]:
    """Run Spotify Basic Pitch ONNX (nmp.onnx) with contour-fused vibrato bridging."""
    if len(mono_22k) < 1024:
        return []
    sess = create_onnx_session(onnx_path)
    in_name = sess.get_inputs()[0].name
    out_names = [o.name for o in sess.get_outputs()]

    n_orig_frames = int(np.ceil(len(mono_22k) / float(_BP_FFT_HOP)))
    padded = np.pad(mono_22k, (_BP_PRE_PAD, _BP_WIN_SAMPLES), mode="constant")
    note_chunks: list[np.ndarray] = []
    onset_chunks: list[np.ndarray] = []

    for start in range(0, len(mono_22k), _BP_HOP_SAMPLES):
        window = padded[start : start + _BP_WIN_SAMPLES].astype(np.float32)
        if len(window) < _BP_WIN_SAMPLES:
            window = np.pad(window, (0, _BP_WIN_SAMPLES - len(window)))
        inp = {in_name: window.reshape(1, _BP_WIN_SAMPLES, 1)}
        try:
            outs = sess.run(None, inp)
        except Exception:  # noqa: BLE001
            sess = create_onnx_session(onnx_path, prefer_gpu=False)
            outs = sess.run(None, inp)
        picked = _extract_bp_posteriors(outs, out_names)
        if picked is None:
            return []
        n_mat, o_mat = picked
        s0, s1 = _BP_OVERLAP_HALF, _BP_OVERLAP_HALF + _BP_KEEP_FRAMES
        note_chunks.append(n_mat[s0:s1])
        onset_chunks.append(o_mat[s0:s1])

    note_prob = _temporal_close_5(np.concatenate(note_chunks, axis=0)[:n_orig_frames])
    onset_prob = np.concatenate(onset_chunks, axis=0)[:n_orig_frames]
    frame_sec = _BP_FFT_HOP / float(_BP_SR)
    return _decode_posterior_matrix(
        note_prob, onset_prob, frame_sec, note_thresh, onset_thresh, source_stem
    )


def _trace_onset_peaks(
    remaining: np.ndarray,
    note_prob: np.ndarray,
    onset_prob: np.ndarray,
    frame_sec: float,
    note_thresh: float,
    onset_thresh: float,
    source_stem: str,
) -> list[RawNoteEvent]:
    n_frames, n_pitches = note_prob.shape
    peaks: list[tuple[float, int, int]] = []
    for f_idx in range(1, n_frames - 1):
        for p_idx in range(n_pitches):
            ov = float(onset_prob[f_idx, p_idx])
            if (
                ov >= onset_thresh
                and ov >= onset_prob[f_idx - 1, p_idx]
                and ov >= onset_prob[f_idx + 1, p_idx]
            ):
                peaks.append((ov, f_idx, p_idx))
    peaks.sort(reverse=True)

    events: list[RawNoteEvent] = []
    sustain_floor = max(0.24, note_thresh - 0.08)
    for _, f_idx, p_idx in peaks:
        nxt_f = min(n_frames - 1, f_idx + 1)
        if remaining[nxt_f, p_idx] < note_thresh and remaining[f_idx, p_idx] < note_thresh:
            continue
        i, k = f_idx + 1, 0
        while i < n_frames - 1 and k < 11:
            k = 0 if remaining[i, p_idx] >= sustain_floor else (k + 1)
            re_ov = float(onset_prob[i, p_idx])
            if (
                i > f_idx + 8
                and re_ov >= 0.66
                and re_ov >= onset_prob[i - 1, p_idx]
                and re_ov >= onset_prob[i + 1, p_idx]
                and (re_ov - float(np.min(onset_prob[max(0, i - 3) : i, p_idx]))) >= 0.28
            ):
                k = 0
                break
            i += 1
        end_f = i - k
        if end_f - f_idx >= 6:
            amp = float(np.max(note_prob[f_idx:end_f, p_idx]))
            remaining[max(0, f_idx - 1) : min(n_frames, end_f + 1), p_idx] = 0.0
            events.append(
                RawNoteEvent(
                    pitch_midi=_BP_MIDI_OFFSET + p_idx,
                    onset_sec=f_idx * frame_sec,
                    offset_sec=end_f * frame_sec,
                    velocity=min(126, max(45, int(amp * 125))),
                    confidence=amp,
                    source_stem=source_stem,
                )
            )
    return events


def _decode_posterior_matrix(
    note_prob: np.ndarray,
    onset_prob: np.ndarray,
    frame_sec: float,
    note_thresh: float,
    onset_thresh: float,
    source_stem: str,
) -> list[RawNoteEvent]:
    remaining = note_prob.copy()
    events = _trace_onset_peaks(
        remaining, note_prob, onset_prob, frame_sec, note_thresh, onset_thresh, source_stem
    )
    n_frames, n_pitches = remaining.shape
    legato_thresh = max(0.50, note_thresh + 0.16)
    sustain_floor = max(0.26, note_thresh - 0.06)
    for p_idx in range(n_pitches):
        f_idx = 0
        while f_idx < n_frames - 8:
            if remaining[f_idx, p_idx] >= legato_thresh:
                i, k = f_idx + 1, 0
                while i < n_frames and k < 8:
                    k = 0 if remaining[i, p_idx] >= sustain_floor else (k + 1)
                    i += 1
                end_f = i - k
                if end_f - f_idx >= 9:
                    amp = float(np.max(note_prob[f_idx:end_f, p_idx]))
                    remaining[f_idx:end_f, p_idx] = 0.0
                    events.append(
                        RawNoteEvent(
                            pitch_midi=_BP_MIDI_OFFSET + p_idx,
                            onset_sec=f_idx * frame_sec,
                            offset_sec=end_f * frame_sec,
                            velocity=min(124, max(45, int(amp * 122))),
                            confidence=amp,
                            source_stem=source_stem,
                        )
                    )
                f_idx = max(f_idx + 1, end_f)
            else:
                f_idx += 1
    return sorted(events, key=lambda e: (e.onset_sec, -e.pitch_midi))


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
    """Engine 1: Fast lightweight Basic Pitch ONNX / monophonic fallback engine."""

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
        stems: dict[str, list[RawNoteEvent]] = {}
        if onnx_file.exists() and onnx_file.stat().st_size > 1024:
            if progress_cb:
                progress_cb(0.45, "Running Basic Pitch ONNX")
            poly = run_basic_pitch_onnx(onnx_file, mono_22k, source_stem="main")
            pure = extract_skyline_melody(poly, stem_label="lead_pure", pure_lead=True)
            full = extract_skyline_melody(poly, stem_label="piano_full", pure_lead=False)
            sub = extract_sub_melody(poly, pure, stem_label="sub_melody")
            notes = pure or full
            if pure:
                stems["lead_pure"] = pure
            if full and len(full) > len(pure) + 3:
                stems["piano_full"] = full
            if sub:
                stems["sub_melody"] = sub

        if not notes:
            if progress_cb:
                progress_cb(0.55, "Running monophonic pitch tracker")
            notes = run_pyin_monophonic(mono_22k, source_stem="main")
            stems = {"lead_pure": notes}

        if progress_cb:
            progress_cb(0.95, "Finalizing melody events")
        return RawTranscriptionResult(
            notes=notes,
            beat_grid=beat_grid,
            stem_candidates=stems or {"lead_pure": notes},
        )
