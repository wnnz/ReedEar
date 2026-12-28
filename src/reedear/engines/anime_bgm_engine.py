"""Engine 3 & Piano Specialist: HTDemucs 6-Stem + ByteDance Piano CRNN + Multi-Voice Candidates."""

from __future__ import annotations

import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

from reedear.audio.loader import load_audio_file, to_mono
from reedear.engines.base import BaseTranscriber, ProgressCallback
from reedear.engines.beat_tracker import estimate_beat_grid
from reedear.engines.ensemble_fusion import (
    build_demasked_piano_track,
    build_ensemble_voice_candidates,
    extract_polyphonic_other_lead,
    separate_if_available,
)
from reedear.engines.htdemucs_runner import transcribe_piano_bytedance_crnn
from reedear.engines.lite_engine import run_basic_pitch_onnx
from reedear.models.raw import (
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)


def _transcribe_polyphonic_piano(
    piano_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> list[RawNoteEvent]:
    """Transcribe polyphonic piano stem via ByteDance CRNN, Basic Pitch ONNX, or CQT peaks."""
    crnn_notes = transcribe_piano_bytedance_crnn(piano_stereo, sr, models_dir, source_stem="piano")
    if crnn_notes:
        return crnn_notes

    mono_22k = to_mono(piano_stereo, orig_sr=sr, target_sr=22050)
    bp_onnx = models_dir / "nmp.onnx"
    if bp_onnx.exists() and bp_onnx.stat().st_size > 1024:
        poly = run_basic_pitch_onnx(bp_onnx, mono_22k, source_stem="piano")
        if poly:
            return poly

    return _cqt_polyphonic_fallback(mono_22k, sr=22050, source_stem="piano")


def _cqt_polyphonic_fallback(
    mono_22k: np.ndarray,
    sr: int = 22050,
    source_stem: str = "piano",
) -> list[RawNoteEvent]:
    """Extract prominent harmonic note events from CQT spectrogram without external weights."""
    hop = 512
    cqt = np.abs(
        librosa.cqt(
            mono_22k,
            sr=sr,
            hop_length=hop,
            fmin=float(librosa.note_to_hz("C2")),
            n_bins=72,
            bins_per_octave=12,
        )
    )
    if cqt.size == 0 or float(np.max(cqt)) <= 1e-7:
        return []
    cleaned = cqt.copy()
    cleaned[12:, :] = np.maximum(0.0, cleaned[12:, :] - 0.45 * cqt[:-12, :])
    norm = cleaned / float(np.max(cleaned))
    frame_sec = hop / float(sr)

    events: list[RawNoteEvent] = []
    for b_idx in range(72):
        midi_p = 36 + b_idx
        active, st_f = False, 0
        for f_idx in range(norm.shape[1]):
            val = float(norm[b_idx, f_idx])
            if not active and val >= 0.30:
                active, st_f = True, f_idx
            elif active and val < 0.17:
                if (f_idx - st_f) * frame_sec >= 0.06:
                    peak = float(np.max(norm[b_idx, st_f:f_idx]))
                    events.append(
                        RawNoteEvent(
                            pitch_midi=midi_p,
                            onset_sec=st_f * frame_sec,
                            offset_sec=f_idx * frame_sec,
                            velocity=min(124, max(45, int(peak * 115))),
                            confidence=peak,
                            source_stem=source_stem,
                        )
                    )
                active = False
        if active and (norm.shape[1] - st_f) * frame_sec >= 0.06:
            events.append(
                RawNoteEvent(midi_p, st_f * frame_sec, norm.shape[1] * frame_sec, source_stem=source_stem)
            )
    return events


def _separate_ensemble_stems(
    audio_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> tuple[np.ndarray | None, np.ndarray, np.ndarray | None]:
    """Run native HTDemucs 6-Stem (or audio-separator fallback) returning (other, piano, guitar)."""
    native_stems = separate_if_available(audio_stereo, sr, models_dir)
    if native_stems is not None:
        other_st = native_stems.get("other")
        guitar_st = native_stems.get("guitar")
        demasked_piano = build_demasked_piano_track(audio_stereo, native_stems, sr)
        return other_st, demasked_piano, guitar_st

    try:
        from audio_separator.separator import Separator  # type: ignore[import-not-found]

        with tempfile.TemporaryDirectory() as tmp:
            in_wav = Path(tmp) / "bgm.wav"
            sf.write(str(in_wav), audio_stereo, sr)
            sep = Separator(model_file_dir=str(models_dir), output_dir=tmp, output_format="WAV")
            sep.load_model(model_filename="htdemucs_6s.yaml")
            out_files = sep.separate(str(in_wav))
            other_st, piano_st = None, None
            for f in out_files:
                fp = Path(f) if Path(f).is_absolute() else Path(tmp) / f
                low = fp.name.lower()
                if "(other)" in low or "_other" in low:
                    other_st, _ = load_audio_file(fp, target_sr=sr)
                elif "(piano)" in low or "_piano" in low:
                    piano_st, _ = load_audio_file(fp, target_sr=sr)
            if other_st is not None or piano_st is not None:
                return other_st, (piano_st if piano_st is not None else audio_stereo), None
    except (ImportError, OSError, RuntimeError, ValueError):
        return None, audio_stereo, None
    return None, audio_stereo, None


class BytedancePianoEngine(BaseTranscriber):
    """ByteDance High-Resolution Piano CRNN exposing separate Pure Main, Piano, Strings, Sub-Melody, & Blend."""

    engine_id = "bytedance_piano"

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

        other_stem: np.ndarray | None = None
        guitar_stem: np.ndarray | None = None
        piano_track = audio_stereo
        if not options.prefer_piano_solo:
            if progress_cb:
                progress_cb(0.30, "De-masking ensemble stems")
            other_stem, piano_track, guitar_stem = _separate_ensemble_stems(
                audio_stereo, sr, self.models_dir
            )

        if progress_cb:
            progress_cb(0.58, "Running ByteDance High-Res Piano CRNN")
        poly_piano = _transcribe_polyphonic_piano(piano_track, sr, self.models_dir)
        violin_notes = (
            extract_polyphonic_other_lead(other_stem, piano_track, sr, self.models_dir, min_ratio=0.35)
            if other_stem is not None
            else []
        )
        guitar_notes = (
            extract_polyphonic_other_lead(
                guitar_stem, piano_track, sr, self.models_dir, min_ratio=0.0, stem_label="guitar"
            )
            if guitar_stem is not None
            else []
        )
        default_notes, stems = build_ensemble_voice_candidates(
            poly_piano, violin_notes, other_stem, piano_track, sr, piano_first=True, guitar_notes=guitar_notes
        )
        return RawTranscriptionResult(notes=default_notes, beat_grid=beat_grid, stem_candidates=stems)


class AnimeBgmEngine(BaseTranscriber):
    """Engine 3: HTDemucs 6-Stem separation exposing Pure Lead, Piano, Violin/Winds, Guitar, Sub-Melody, & Blend."""

    engine_id = "anime_bgm"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.10, "Tracking tempo & meter")
        beat_grid = estimate_beat_grid(audio_stereo, sr, options)

        other_stem, piano_stem, guitar_stem = None, audio_stereo, None
        if not options.prefer_piano_solo:
            if progress_cb:
                progress_cb(0.28, "Running HTDemucs 6-Stem separation")
            other_stem, piano_stem, guitar_stem = _separate_ensemble_stems(
                audio_stereo, sr, self.models_dir
            )

        if progress_cb:
            progress_cb(0.60, "Transcribing Piano polyphony")
        poly_piano = _transcribe_polyphonic_piano(piano_stem, sr, self.models_dir)

        violin_notes: list[RawNoteEvent] = []
        if other_stem is not None:
            if progress_cb:
                progress_cb(0.80, "Extracting Strings / Winds melody")
            violin_notes = extract_polyphonic_other_lead(
                other_stem, piano_stem, sr, self.models_dir, min_ratio=0.30
            )
        guitar_notes = (
            extract_polyphonic_other_lead(
                guitar_stem, piano_stem, sr, self.models_dir, min_ratio=0.0, stem_label="guitar"
            )
            if guitar_stem is not None
            else []
        )
        default_notes, stems = build_ensemble_voice_candidates(
            poly_piano, violin_notes, other_stem, piano_stem, sr, piano_first=False, guitar_notes=guitar_notes
        )
        if progress_cb:
            progress_cb(0.96, "Finalizing melody tracks")
        return RawTranscriptionResult(notes=default_notes, beat_grid=beat_grid, stem_candidates=stems)
