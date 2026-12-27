"""Engine 3: Anime BGM Engine (HTDemucs 6-Stem Violin+Piano + Piano Polyphonic Skyline)."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

from reedear.audio.loader import load_audio_file, to_mono
from reedear.engines.base import BaseTranscriber, ProgressCallback
from reedear.engines.beat_tracker import estimate_beat_grid
from reedear.engines.lite_engine import run_basic_pitch_onnx, run_pyin_monophonic
from reedear.engines.vocal_pop_engine import extract_pitch_with_rmvpe_or_fcpe
from reedear.models.raw import (
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)
from reedear.theory.melody_skyline import (
    extract_skyline_melody,
    merge_lead_and_accompaniment,
)

logger = logging.getLogger(__name__)


def _transcribe_polyphonic_piano(
    piano_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> list[RawNoteEvent]:
    """Transcribe polyphonic piano stem via ByteDance CRNN, Basic Pitch ONNX, or CQT peaks."""
    # 1. Try ByteDance High-Resolution Piano Transcription when installed
    try:
        import torch
        from piano_transcription_inference import PianoTranscription, sample_rate  # type: ignore[import-not-found]

        mono_p = to_mono(piano_stereo, orig_sr=sr, target_sr=sample_rate)
        device = "cuda" if torch.cuda.is_available() else "cpu"
        transcriptor = PianoTranscription(device=device, checkpoint_path=None)
        with tempfile.TemporaryDirectory() as tmp:
            mid_out = Path(tmp) / "piano.mid"
            res = transcriptor.transcribe(mono_p, str(mid_out))
            est_events = res.get("est_note_events", [])
            if est_events:
                return [
                    RawNoteEvent(
                        pitch_midi=int(ev["midi_note"]),
                        onset_sec=float(ev["onset_time"]),
                        offset_sec=float(ev["offset_time"]),
                        velocity=int(ev.get("velocity", 88)),
                        source_stem="piano",
                    )
                    for ev in est_events
                ]
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.debug("Optional piano_transcription_inference unavailable: %s", exc)

    # 2. Try Basic Pitch ONNX multipitch
    mono_22k = to_mono(piano_stereo, orig_sr=sr, target_sr=22050)
    bp_onnx = models_dir / "nmp.onnx"
    if bp_onnx.exists() and bp_onnx.stat().st_size > 1024:
        poly = run_basic_pitch_onnx(bp_onnx, mono_22k, source_stem="piano")
        if poly:
            return poly

    # 3. Built-in zero-weight CQT multi-peak harmonic piano transcriber fallback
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
    # Suppress 1st octave harmonic bleed (+12 semitones) so right-hand chords stay clean
    cleaned = cqt.copy()
    cleaned[12:, :] = np.maximum(0.0, cleaned[12:, :] - 0.45 * cqt[:-12, :])
    norm = cleaned / float(np.max(cleaned))
    frame_sec = hop / float(sr)

    events: list[RawNoteEvent] = []
    for b_idx in range(72):
        midi_p = 36 + b_idx
        active = False
        st_f = 0
        for f_idx in range(norm.shape[1]):
            val = float(norm[b_idx, f_idx])
            if not active and val >= 0.30:
                active = True
                st_f = f_idx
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
                RawNoteEvent(
                    pitch_midi=midi_p,
                    onset_sec=st_f * frame_sec,
                    offset_sec=norm.shape[1] * frame_sec,
                    source_stem=source_stem,
                )
            )
    return events


def _separate_violin_and_piano(
    audio_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> tuple[np.ndarray | None, np.ndarray]:
    """Run htdemucs_6s via audio-separator to split Violin/Other and Piano stems."""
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
                return other_st, (piano_st if piano_st is not None else audio_stereo)
    except (ImportError, OSError, RuntimeError, ValueError):
        return None, audio_stereo
    return None, audio_stereo


class AnimeBgmEngine(BaseTranscriber):
    """Engine 3: Specialized for Anime Violin+Piano ensembles and Piano Solo BGM."""

    engine_id = "anime_bgm"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.10, "Tracking tempo & waltz/common meter")
        beat_grid = estimate_beat_grid(audio_stereo, sr, options)

        other_stem = None
        piano_stem = audio_stereo
        if not options.prefer_piano_solo:
            if progress_cb:
                progress_cb(0.28, "Separating Violin/Lead & Piano stems")
            other_stem, piano_stem = _separate_violin_and_piano(audio_stereo, sr, self.models_dir)

        if progress_cb:
            progress_cb(0.58, "Transcribing Piano polyphony & Skyline melody")
        poly_piano = _transcribe_polyphonic_piano(piano_stem, sr, self.models_dir)
        piano_melody = extract_skyline_melody(poly_piano, stem_label="piano")
        stems: dict[str, list[RawNoteEvent]] = {"piano": piano_melody}

        violin_notes: list[RawNoteEvent] = []
        if other_stem is not None and float(np.max(np.abs(other_stem))) > 0.025:
            if progress_cb:
                progress_cb(0.78, "Extracting Violin/Lead melody contour")
            v_16k = to_mono(other_stem, orig_sr=sr, target_sr=16000)
            v_res = extract_pitch_with_rmvpe_or_fcpe(v_16k, self.models_dir, source_stem="violin")
            if v_res:
                violin_notes = v_res
            else:
                v_22k = to_mono(other_stem, orig_sr=sr, target_sr=22050)
                violin_notes = run_pyin_monophonic(v_22k, source_stem="violin")
            if violin_notes:
                stems["violin"] = violin_notes

        if violin_notes:
            merged = merge_lead_and_accompaniment(
                violin_notes,
                piano_melody,
                min_gap_sec=1.6,
                total_duration_sec=len(audio_stereo) / float(sr),
            )
        else:
            merged = piano_melody

        if progress_cb:
            progress_cb(0.96, "Finalizing anime BGM melody")
        return RawTranscriptionResult(notes=merged, beat_grid=beat_grid, stem_candidates=stems)
