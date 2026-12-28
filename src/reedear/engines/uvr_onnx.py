"""Pure-ONNX Runtime inference for UVR MDX-Net (UVR-MDX-NET-Inst_HQ_3.onnx) with zero PyTorch."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import librosa
import numpy as np

from reedear.engines.hardware import create_onnx_session


def _infer_mdx_stft(
    sess: Any,
    in_name: str,
    stft_l: np.ndarray,
    stft_r: np.ndarray,
    dim_f: int,
    dim_t: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Slide overlapping STFT windows across MDX-Net ONNX session and blend complex masks."""
    n_bins, total_frames = stft_l.shape
    inst_l = np.zeros_like(stft_l)
    inst_r = np.zeros_like(stft_r)
    weight_sum = np.zeros(total_frames, dtype=np.float32)

    step = max(64, dim_t - 32)
    fade = np.ones(dim_t, dtype=np.float32)
    fade[:16] = np.linspace(0.1, 1.0, 16, dtype=np.float32)
    fade[-16:] = np.linspace(1.0, 0.1, 16, dtype=np.float32)

    for start_f in range(0, total_frames, step):
        end_f = min(total_frames, start_f + dim_t)
        valid_len = end_f - start_f
        chunk = np.zeros((1, 4, dim_f, dim_t), dtype=np.float32)
        chunk[0, 0, :, :valid_len] = stft_l.real[:dim_f, start_f:end_f]
        chunk[0, 1, :, :valid_len] = stft_l.imag[:dim_f, start_f:end_f]
        chunk[0, 2, :, :valid_len] = stft_r.real[:dim_f, start_f:end_f]
        chunk[0, 3, :, :valid_len] = stft_r.imag[:dim_f, start_f:end_f]

        pred = sess.run(None, {in_name: chunk})[0][0]
        w = fade[:valid_len]
        inst_l[:dim_f, start_f:end_f] += (pred[0, :, :valid_len] + 1j * pred[1, :, :valid_len]) * w
        inst_r[:dim_f, start_f:end_f] += (pred[2, :, :valid_len] + 1j * pred[3, :, :valid_len]) * w
        weight_sum[start_f:end_f] += w
        if end_f >= total_frames:
            break

    denom = np.maximum(weight_sum, 1e-6)[None, :]
    inst_l /= denom
    inst_r /= denom
    if n_bins > dim_f:
        inst_l[dim_f:, :] = 0.0
        inst_r[dim_f:, :] = 0.0
    return inst_l, inst_r


def separate_uvr_mdx_onnx(
    audio_stereo: np.ndarray,
    sr: int,
    onnx_path: Path,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Run UVR-MDX-NET-Inst_HQ_3.onnx directly via onnxruntime; return (vocals, instrumental)."""
    if not onnx_path.exists() or onnx_path.stat().st_size < 1024 or len(audio_stereo) < 2048:
        return None

    target_sr = 44100
    if sr != target_sr:
        left_in = librosa.resample(audio_stereo[:, 0], orig_sr=sr, target_sr=target_sr)
        right_in = librosa.resample(audio_stereo[:, 1], orig_sr=sr, target_sr=target_sr)
        mix = np.stack([left_in, right_in], axis=1).astype(np.float32)
    else:
        mix = audio_stereo.astype(np.float32, copy=False)

    sess = create_onnx_session(onnx_path)
    in_meta = sess.get_inputs()[0]
    dim_f = int(in_meta.shape[2]) if isinstance(in_meta.shape[2], int) else 3072
    dim_t = int(in_meta.shape[3]) if isinstance(in_meta.shape[3], int) else 256
    n_fft, hop = dim_f * 2, 1024
    window = np.hanning(n_fft + 1)[:-1].astype(np.float32)

    stft_l = librosa.stft(mix[:, 0], n_fft=n_fft, hop_length=hop, window=window, center=True)
    stft_r = librosa.stft(mix[:, 1], n_fft=n_fft, hop_length=hop, window=window, center=True)
    try:
        inst_l, inst_r = _infer_mdx_stft(sess, in_meta.name, stft_l, stft_r, dim_f, dim_t)
    except Exception:  # noqa: BLE001
        cpu_sess = create_onnx_session(onnx_path, prefer_gpu=False)
        inst_l, inst_r = _infer_mdx_stft(cpu_sess, in_meta.name, stft_l, stft_r, dim_f, dim_t)

    orig_len = len(mix)
    wav_il = librosa.istft(inst_l, hop_length=hop, window=window, center=True, length=orig_len)
    wav_ir = librosa.istft(inst_r, hop_length=hop, window=window, center=True, length=orig_len)
    inst_stereo = np.stack([wav_il, wav_ir], axis=1).astype(np.float32)
    voc_stereo = np.clip(mix - inst_stereo, -1.0, 1.0).astype(np.float32)

    if sr != target_sr:
        vl = librosa.resample(voc_stereo[:, 0], orig_sr=target_sr, target_sr=sr)
        vr = librosa.resample(voc_stereo[:, 1], orig_sr=target_sr, target_sr=sr)
        il = librosa.resample(inst_stereo[:, 0], orig_sr=target_sr, target_sr=sr)
        ir = librosa.resample(inst_stereo[:, 1], orig_sr=target_sr, target_sr=sr)
        return (
            np.stack([vl, vr], axis=1).astype(np.float32),
            np.stack([il, ir], axis=1).astype(np.float32),
        )
    return voc_stereo, inst_stereo
