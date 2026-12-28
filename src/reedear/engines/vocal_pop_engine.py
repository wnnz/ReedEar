"""Engine 2: Vocal Pop Engine (Pure-ONNX UVR MDX-Net + RMVPE/FCPE Pitch + Whisper Lyrics)."""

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
from reedear.engines.hardware import create_onnx_session, resolve_torch_device
from reedear.engines.lite_engine import run_basic_pitch_onnx, run_pyin_monophonic
from reedear.engines.uvr_onnx import separate_uvr_mdx_onnx
from reedear.models.raw import (
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)
from reedear.theory.melody_skyline import extract_skyline_melody, merge_lead_and_accompaniment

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
            sess = create_onnx_session(rmvpe_onnx)
            in_name = sess.get_inputs()[0].name
            inp = {in_name: mono_16k.reshape(1, -1).astype(np.float32)}
            try:
                salience = sess.run(None, inp)[0][0]
            except Exception:  # noqa: BLE001
                sess = create_onnx_session(rmvpe_onnx, prefer_gpu=False)
                salience = sess.run(None, inp)[0][0]
            cents_bins = 1997.3794 + 20.0 * np.arange(360, dtype=np.float32)
            peak_idx = np.argmax(salience, axis=-1)
            peak_prob = np.max(salience, axis=-1)
            cents = cents_bins[peak_idx]
            f0_hz = 10.0 * (2.0 ** (cents / 1200.0))
            times = np.arange(len(f0_hz), dtype=np.float32) * 0.010
            return f0_contour_to_notes(
                times, f0_hz, peak_prob, source_stem=source_stem, voicing_thresh=0.26
            )
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.debug("RMVPE ONNX fallback triggered: %s", exc)

    try:
        import torch
        import torchfcpe  # type: ignore[import-not-found]

        device = resolve_torch_device()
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
    """Separate vocals & instrumental via pure-ONNX UVR MDX-Net, audio-separator, or mid-side."""
    mdx_path = models_dir / "UVR-MDX-NET-Inst_HQ_3.onnx"
    if mdx_path.exists() and mdx_path.stat().st_size > 1024:
        try:
            onnx_sep = separate_uvr_mdx_onnx(audio_stereo, sr, mdx_path)
            if onnx_sep is not None:
                return onnx_sep
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.debug("Direct ONNX UVR fallback: %s", exc)

    try:
        from audio_separator.separator import Separator  # type: ignore[import-not-found]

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

    mid = 0.5 * (audio_stereo[:, 0] + audio_stereo[:, 1])
    side = 0.5 * (audio_stereo[:, 0] - audio_stereo[:, 1])
    return (
        np.stack([mid, mid], axis=1).astype(np.float32),
        np.stack([side, -side], axis=1).astype(np.float32),
    )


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


def _extract_inst_melody(inst_st: np.ndarray, sr: int, models_dir: Path) -> list[RawNoteEvent]:
    inst_22k = to_mono(inst_st, orig_sr=sr, target_sr=22050)
    bp_onnx = models_dir / "nmp.onnx"
    if bp_onnx.exists() and bp_onnx.stat().st_size > 1024:
        poly = run_basic_pitch_onnx(bp_onnx, inst_22k, source_stem="instrumental")
        if poly:
            return extract_skyline_melody(poly, stem_label="instrumental")
    return run_pyin_monophonic(inst_22k, source_stem="instrumental")


class VocalPopEngine(BaseTranscriber):
    """Engine 2: Specialized for Mandarin/Anime Vocal Pop songs with pure-ONNX UVR support."""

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
            progress_cb(0.28, "Isolating lead vocals via UVR MDX-Net")
        voc_st, inst_st = _separate_vocals_and_inst(audio_stereo, sr, self.models_dir)

        voc_rms = float(np.sqrt(np.mean(voc_st**2)))
        inst_rms = max(1e-6, float(np.sqrt(np.mean(inst_st**2))))
        voc_notes: list[RawNoteEvent] = []
        if voc_rms >= inst_rms * 0.08:
            if progress_cb:
                progress_cb(0.62, "Extracting vocal melody pitch")
            voc_16k = to_mono(voc_st, orig_sr=sr, target_sr=16000)
            voc_notes = extract_pitch_with_rmvpe_or_fcpe(voc_16k, self.models_dir, "vocals") or []
            if not voc_notes:
                voc_notes = run_pyin_monophonic(to_mono(voc_st, orig_sr=sr, target_sr=22050), "vocals")
            if options.extract_lyrics and voc_notes:
                _align_whisper_lyrics(voc_16k, voc_notes)

        stems: dict[str, list[RawNoteEvent]] = {}
        merged = voc_notes
        total_dur = len(audio_stereo) / float(sr)
        if (not voc_notes or options.fill_instrumental_gaps) and np.max(np.abs(inst_st)) > 0.01:
            inst_notes = _extract_inst_melody(inst_st, sr, self.models_dir)
            if inst_notes:
                if voc_notes:
                    lead_pure = merge_lead_and_accompaniment(
                        voc_notes, inst_notes, min_gap_sec=2.0, total_duration_sec=total_dur, hold_split_sec=0.0
                    )
                    duet_blend = merge_lead_and_accompaniment(
                        voc_notes, inst_notes, min_gap_sec=0.45, total_duration_sec=total_dur, hold_split_sec=0.95
                    )
                    stems["lead_pure"] = lead_pure
                    stems["vocals"] = voc_notes
                    stems["instrumental"] = inst_notes
                    stems["duet_blend"] = duet_blend
                    merged = lead_pure
                else:
                    stems["instrumental"] = inst_notes
                    merged = inst_notes
        elif voc_notes:
            stems["vocals"] = voc_notes

        if progress_cb:
            progress_cb(0.96, "Finalizing Jianpu melody")
        return RawTranscriptionResult(notes=merged, beat_grid=beat_grid, stem_candidates=stems)
