"""Engine 2: Vocal Pop Engine (Vocal Isolation + RMVPE/FCPE Pitch + Whisper Lyrics)."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from reedear.audio.loader import load_audio_file, to_mono
from reedear.engines.base import (
    BaseTranscriber,
    ProgressCallback,
    f0_contour_to_notes,
)
from reedear.engines.beat_tracker import estimate_beat_grid
from reedear.engines.lite_engine import run_pyin_monophonic
from reedear.models.raw import (
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)
from reedear.theory.melody_skyline import merge_lead_and_accompaniment

logger = logging.getLogger(__name__)


def extract_pitch_with_rmvpe_or_fcpe(
    mono_16k: np.ndarray,
    models_dir: Path,
    source_stem: str = "vocals",
) -> list[RawNoteEvent] | None:
    """Run RMVPE ONNX or torchfcpe on 16kHz audio; return None if neither is available."""
    rmvpe_onnx = models_dir / "rmvpe.onnx"
    if rmvpe_onnx.exists() and rmvpe_onnx.stat().st_size > 1024:
        try:
            import onnxruntime as ort

            avail = ort.get_available_providers()
            provs = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in avail]
            sess = ort.InferenceSession(str(rmvpe_onnx), providers=provs or ["CPUExecutionProvider"])
            in_name = sess.get_inputs()[0].name
            salience = sess.run(None, {in_name: mono_16k.reshape(1, -1).astype(np.float32)})[0][0]
            cents_bins = 1997.3794 + 20.0 * np.arange(360, dtype=np.float32)
            peak_idx = np.argmax(salience, axis=-1)
            peak_prob = np.max(salience, axis=-1)
            cents = cents_bins[peak_idx]
            f0_hz = 10.0 * (2.0 ** (cents / 1200.0))
            times = np.arange(len(f0_hz), dtype=np.float32) * 0.010
            return f0_contour_to_notes(times, f0_hz, peak_prob, source_stem=source_stem, voicing_thresh=0.32)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.debug("RMVPE ONNX fallback triggered: %s", exc)

    try:
        import torch
        import torchfcpe  # type: ignore[import-not-found]

        device = "cuda" if torch.cuda.is_available() else "cpu"
        model = torchfcpe.spawn_bundled_infer_model(device=device)
        wav_t = torch.from_numpy(mono_16k).float().unsqueeze(0).unsqueeze(-1).to(device)
        f0 = model.infer(wav_t, sr=16000, decoder_mode="local_argmax", threshold=0.006)
        f0_np = f0.squeeze().detach().cpu().numpy()
        times = np.arange(len(f0_np), dtype=np.float32) * 0.010
        probs = np.where(f0_np > 45.0, 0.9, 0.0)
        return f0_contour_to_notes(times, f0_np, probs, source_stem=source_stem)
    except (ImportError, OSError, RuntimeError, ValueError):
        return None


def _separate_vocals_and_inst(
    audio_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> tuple[np.ndarray, np.ndarray]:
    """Separate vocals & instrumental via audio-separator or mid-side bandpass fallback."""
    try:
        from audio_separator.separator import Separator  # type: ignore[import-not-found]

        mdx_path = models_dir / "UVR-MDX-NET-Inst_HQ_3.onnx"
        model_name = mdx_path.name if mdx_path.exists() else "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
        with tempfile.TemporaryDirectory() as tmp:
            in_wav = Path(tmp) / "mix.wav"
            sf.write(str(in_wav), audio_stereo, sr)
            sep = Separator(model_file_dir=str(models_dir), output_dir=tmp, output_format="WAV")
            sep.load_model(model_filename=model_name)
            out_files = sep.separate(str(in_wav))
            voc_audio, inst_audio = None, None
            for f in out_files:
                fp = Path(f) if Path(f).is_absolute() else Path(tmp) / f
                if "vocal" in fp.name.lower():
                    voc_audio, _ = load_audio_file(fp, target_sr=sr)
                elif "inst" in fp.name.lower():
                    inst_audio, _ = load_audio_file(fp, target_sr=sr)
            if voc_audio is not None and inst_audio is not None:
                return voc_audio, inst_audio
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.debug("Vocal separator fallback to mid-side: %s", exc)

    # Lightweight mid-side center-channel vocal emphasis fallback
    mid = 0.5 * (audio_stereo[:, 0] + audio_stereo[:, 1])
    side = 0.5 * (audio_stereo[:, 0] - audio_stereo[:, 1])
    voc = np.stack([mid, mid], axis=1).astype(np.float32)
    inst = np.stack([side, -side], axis=1).astype(np.float32)
    return voc, inst


def _align_whisper_lyrics(vocals_16k: np.ndarray, notes: list[RawNoteEvent]) -> None:
    """Attach Chinese character/word lyrics to notes via faster-whisper when installed."""
    if not notes:
        return
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        model = WhisperModel("small", compute_type="int8")
        segments, _ = model.transcribe(vocals_16k, word_timestamps=True)
        for seg in segments:
            for w in getattr(seg, "words", []) or []:
                token = w.word.strip()
                if not token:
                    continue
                mid_t = 0.5 * (w.start + w.end)
                best = min(notes, key=lambda n: abs(0.5 * (n.onset_sec + n.offset_sec) - mid_t))
                if abs(0.5 * (best.onset_sec + best.offset_sec) - mid_t) <= 0.45 and not best.lyric:
                    best.lyric = token[:4]
    except (ImportError, OSError, RuntimeError, ValueError):
        return


class VocalPopEngine(BaseTranscriber):
    """Engine 2: Specialized for Mandarin/Anime Vocal Pop songs."""

    engine_id = "vocal_pop"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.10, "Tracking song tempo & downbeat")
        beat_grid = estimate_beat_grid(audio_stereo, sr, options)

        if progress_cb:
            progress_cb(0.28, "Isolating lead vocals from accompaniment")
        voc_st, inst_st = _separate_vocals_and_inst(audio_stereo, sr, self.models_dir)

        if progress_cb:
            progress_cb(0.60, "Extracting vocal melody pitch")
        voc_16k = to_mono(voc_st, orig_sr=sr, target_sr=16000)
        voc_notes = extract_pitch_with_rmvpe_or_fcpe(voc_16k, self.models_dir, source_stem="vocals")
        if not voc_notes:
            voc_22k = to_mono(voc_st, orig_sr=sr, target_sr=22050)
            voc_notes = run_pyin_monophonic(voc_22k, source_stem="vocals")

        if options.extract_lyrics:
            if progress_cb:
                progress_cb(0.78, "Aligning vocal lyrics")
            _align_whisper_lyrics(voc_16k, voc_notes)

        stems: dict[str, list[RawNoteEvent]] = {"vocals": voc_notes}
        merged = voc_notes
        if options.fill_instrumental_gaps and np.max(np.abs(inst_st)) > 0.01:
            inst_22k = to_mono(inst_st, orig_sr=sr, target_sr=22050)
            inst_notes = run_pyin_monophonic(inst_22k, source_stem="instrumental")
            if inst_notes:
                stems["instrumental"] = inst_notes
                merged = merge_lead_and_accompaniment(
                    voc_notes, inst_notes, min_gap_sec=2.2, total_duration_sec=len(audio_stereo) / sr
                )

        if progress_cb:
            progress_cb(0.96, "Finalizing vocal Jianpu draft")
        return RawTranscriptionResult(notes=merged, beat_grid=beat_grid, stem_candidates=stems)
