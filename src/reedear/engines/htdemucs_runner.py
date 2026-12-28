"""Native PyTorch GPU/CPU runners for HTDemucs 6-Stem and batched ByteDance Piano CRNN."""

from __future__ import annotations

import logging
import os
import warnings
from pathlib import Path
from typing import Any

os.environ.setdefault("MIOPEN_FIND_MODE", "FAST")
os.environ.setdefault("MIOPEN_LOG_LEVEL", "1")
os.environ.setdefault("MIOPEN_DEBUG_ENABLE_AI_IMMED_MODE_FALLBACK", "0")
warnings.filterwarnings("ignore", message=".*Efficient attention on Current AMD GPU.*")

import librosa
import numpy as np

from reedear.audio.loader import to_mono
from reedear.engines.hardware import resolve_torch_device
from reedear.models.raw import RawNoteEvent

logger = logging.getLogger(__name__)

DEMUCS_6S_FILENAME = "5c90dfd2-34c22ccb.th"
BYTEDANCE_CRNN_FILENAME = "CRNN_note_F1=0.9677_pedal_F1=0.9186.pth"
_DEMUCS_CACHE: dict[tuple[str, str], Any] = {}
_CRNN_CACHE: dict[tuple[str, str], Any] = {}


def upgrade_crnn_checkpoint_if_needed(ckpt_path: Path) -> None:
    """Convert legacy pre-PyTorch-1.6 CRNN pickle checkpoint to modern pure-tensor zipfile format."""
    if not ckpt_path.exists() or ckpt_path.stat().st_size < 10_000_000:
        return
    import torch

    try:
        torch.load(str(ckpt_path), map_location="cpu", weights_only=True)
    except Exception:  # noqa: BLE001
        raw_ckpt = torch.load(str(ckpt_path), map_location="cpu", weights_only=False)
        model_dict = raw_ckpt.get("model", {})
        clean_model = {
            sub_k: {tk: tv for tk, tv in sub_v.items() if isinstance(tv, torch.Tensor)}
            for sub_k, sub_v in model_dict.items()
            if isinstance(sub_v, dict)
        }
        if clean_model:
            tmp = ckpt_path.with_suffix(".upgraded.pth")
            torch.save({"model": clean_model}, str(tmp))
            tmp.replace(ckpt_path)


def _run_demucs_on_device(
    th_path: Path,
    mix: np.ndarray,
    device: str,
) -> tuple[Any, Any]:
    import torch
    from demucs.apply import apply_model  # type: ignore[import-not-found]
    from demucs.states import load_model  # type: ignore[import-not-found]

    key = (str(th_path), device)
    model = _DEMUCS_CACHE.get(key)
    if model is None:
        model = load_model(str(th_path))
        model.to(device)
        model.eval()
        _DEMUCS_CACHE[key] = model
    wav_t = torch.from_numpy(mix.T).unsqueeze(0).to(device)
    with torch.no_grad():
        out_t = apply_model(model, wav_t, shifts=0, split=True, overlap=0.25, progress=False)[0]
    return model, out_t.detach().cpu().numpy()


def separate_htdemucs_6s_native(
    audio_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
) -> dict[str, np.ndarray] | None:
    """Run local 5c90dfd2-34c22ccb.th on GPU (CUDA/ROCm) with automatic CPU fallback."""
    th_path = models_dir / DEMUCS_6S_FILENAME
    if not th_path.exists() or th_path.stat().st_size < 1_000_000 or len(audio_stereo) < 2048:
        return None
    try:
        target_sr = 44100
        if sr != target_sr:
            ch0 = librosa.resample(audio_stereo[:, 0], orig_sr=sr, target_sr=target_sr)
            ch1 = librosa.resample(audio_stereo[:, 1], orig_sr=sr, target_sr=target_sr)
            mix = np.stack([ch0, ch1], axis=1).astype(np.float32)
        else:
            mix = audio_stereo.astype(np.float32, copy=False)

        device = resolve_torch_device()
        try:
            model, out_np = _run_demucs_on_device(th_path, mix, device)
        except RuntimeError:
            if device == "cpu":
                raise
            logger.warning("GPU HTDemucs fallback to CPU triggered")
            model, out_np = _run_demucs_on_device(th_path, mix, "cpu")

        stems: dict[str, np.ndarray] = {}
        for idx, name in enumerate(model.sources):
            arr = out_np[idx].T.astype(np.float32)
            if sr != target_sr:
                r0 = librosa.resample(arr[:, 0], orig_sr=target_sr, target_sr=sr)
                r1 = librosa.resample(arr[:, 1], orig_sr=target_sr, target_sr=sr)
                arr = np.stack([r0, r1], axis=1).astype(np.float32)
            stems[str(name)] = arr
        return stems
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.debug("Native HTDemucs 6-Stem unavailable: %s", exc)
        return None


def _run_batched_crnn(
    ckpt_path: Path,
    mono_p: np.ndarray,
    device: str,
    batch_size: int,
) -> list[dict[str, Any]]:
    from piano_transcription_inference import PianoTranscription  # type: ignore[import-not-found]
    from piano_transcription_inference.pytorch_utils import forward  # type: ignore[import-not-found]
    from piano_transcription_inference.utilities import (  # type: ignore[import-not-found]
        RegressionPostProcessor,
    )

    key = (str(ckpt_path), device)
    transcriptor = _CRNN_CACHE.get(key)
    if transcriptor is None:
        transcriptor = PianoTranscription(device=device, checkpoint_path=str(ckpt_path))
        if hasattr(transcriptor.model, "module"):
            transcriptor.model = transcriptor.model.module
        transcriptor.model.to(device)
        transcriptor.model.eval()
        _CRNN_CACHE[key] = transcriptor

    audio = mono_p[None, :]
    audio_len = audio.shape[1]
    seg_len = transcriptor.segment_samples
    pad_len = int(np.ceil(audio_len / seg_len)) * seg_len - audio_len
    padded = np.concatenate((audio, np.zeros((1, pad_len), dtype=np.float32)), axis=1)
    segments = transcriptor.enframe(padded, seg_len)
    out_dict = forward(transcriptor.model, segments, batch_size=batch_size)
    for k in out_dict:
        out_dict[k] = transcriptor.deframe(out_dict[k])[0:audio_len]

    post = RegressionPostProcessor(
        transcriptor.frames_per_second,
        classes_num=transcriptor.classes_num,
        onset_threshold=transcriptor.onset_threshold,
        offset_threshold=transcriptor.offset_threshod,
        frame_threshold=transcriptor.frame_threshold,
        pedal_offset_threshold=transcriptor.pedal_offset_threshold,
    )
    est_notes, _ = post.output_dict_to_midi_events(out_dict)
    return list(est_notes)


def transcribe_piano_bytedance_crnn(
    piano_stereo: np.ndarray,
    sr: int,
    models_dir: Path,
    source_stem: str = "piano",
) -> list[RawNoteEvent]:
    """Transcribe polyphonic piano audio via batched GPU/CPU ByteDance High-Resolution CRNN."""
    candidates = [
        models_dir / BYTEDANCE_CRNN_FILENAME,
        Path.home() / "piano_transcription_inference_data" / "note_F1=0.9677_pedal_F1=0.9186.pth",
    ]
    ckpt_path = next((p for p in candidates if p.exists() and p.stat().st_size > 100_000_000), None)
    if ckpt_path is None or len(piano_stereo) < 1024:
        return []

    try:
        from piano_transcription_inference import sample_rate  # type: ignore[import-not-found]

        upgrade_crnn_checkpoint_if_needed(ckpt_path)
        mono_p = to_mono(piano_stereo, orig_sr=sr, target_sr=int(sample_rate)).astype(np.float32)
        device = resolve_torch_device()
        b_size = 6 if device == "cuda" else 2
        try:
            est_events = _run_batched_crnn(ckpt_path, mono_p, device, batch_size=b_size)
        except RuntimeError:
            if device == "cpu":
                raise
            logger.warning("GPU ByteDance CRNN fallback to CPU triggered")
            est_events = _run_batched_crnn(ckpt_path, mono_p, "cpu", batch_size=2)

        return [
            RawNoteEvent(
                pitch_midi=int(ev["midi_note"]),
                onset_sec=float(ev["onset_time"]),
                offset_sec=float(ev["offset_time"]),
                velocity=int(ev.get("velocity", 84)),
                confidence=min(1.0, int(ev.get("velocity", 84)) / 110.0),
                source_stem=source_stem,
            )
            for ev in est_events
        ]
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.debug("ByteDance Piano CRNN failed or unavailable: %s", exc)
        return []
