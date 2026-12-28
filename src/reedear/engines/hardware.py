"""Local GPU (CUDA / AMD ROCm / DirectML), ONNX Runtime session factory, and FFmpeg probe."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_PREFER_GPU: bool = True


def set_preferred_compute_device(mode: str) -> None:
    """Set global compute device policy ('auto' prefers GPU; 'cpu' forces CPU)."""
    global _PREFER_GPU
    _PREFER_GPU = str(mode).lower() != "cpu"


def prefer_gpu_enabled() -> bool:
    """Return True when GPU acceleration is enabled by user preference."""
    return _PREFER_GPU


@dataclass(frozen=True)
class HardwareStatus:
    """Detected local compute backend capabilities."""

    has_cuda: bool
    is_rocm: bool
    gpu_name: str
    vram_gb: float
    onnx_providers: tuple[str, ...]
    has_ffmpeg: bool

    def badge_text(self, locale: str = "zh_CN", prefer_gpu: bool | None = None) -> str:
        use_gpu = _PREFER_GPU if prefer_gpu is None else prefer_gpu
        ff = "FFmpeg✓" if self.has_ffmpeg else "FFmpeg-"
        dml = " · DirectML✓" if "DmlExecutionProvider" in self.onnx_providers else ""
        if not use_gpu:
            cpu_lbl = "CPU 本地推理" if locale.startswith("zh") else "CPU Local"
            return f"{cpu_lbl} · ONNX✓ · {ff}"
        if self.has_cuda and self.gpu_name:
            api = "ROCm GPU" if self.is_rocm else "CUDA GPU"
            return f"{api} · {self.gpu_name} ({self.vram_gb:.1f}GB){dml} · {ff}"
        if "CUDAExecutionProvider" in self.onnx_providers:
            return f"ONNX CUDA GPU · {ff}"
        if "DmlExecutionProvider" in self.onnx_providers:
            return f"DirectML GPU · {ff}"
        cpu_lbl = "CPU 本地推理" if locale.startswith("zh") else "CPU Local"
        return f"{cpu_lbl} · ONNX✓ · {ff}"


def resolve_torch_device(prefer_gpu: bool | None = None) -> str:
    """Return 'cuda' (covering NVIDIA CUDA and AMD ROCm HIP) when available & enabled, else 'cpu'."""
    use_gpu = _PREFER_GPU if prefer_gpu is None else prefer_gpu
    if not use_gpu:
        return "cpu"
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except (ImportError, OSError, RuntimeError):
        return "cpu"
    return "cpu"


def create_onnx_session(onnx_path: Path | str, prefer_gpu: bool | None = None) -> Any:
    """Create an ONNX Runtime InferenceSession prioritizing CUDA / ROCm / DirectML GPU providers."""
    import onnxruntime as ort

    use_gpu = _PREFER_GPU if prefer_gpu is None else prefer_gpu
    avail = ort.get_available_providers()
    if use_gpu:
        order = (
            "CUDAExecutionProvider",
            "ROCMExecutionProvider",
            "DmlExecutionProvider",
            "CPUExecutionProvider",
        )
        provs = [p for p in order if p in avail] or ["CPUExecutionProvider"]
    else:
        provs = ["CPUExecutionProvider"]

    opts = ort.SessionOptions()
    if "DmlExecutionProvider" in provs:
        # Required by DirectML ExecutionProvider for stable multi-branch & RNN graph execution
        opts.enable_mem_pattern = False
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL

    try:
        return ort.InferenceSession(str(onnx_path), sess_options=opts, providers=provs)
    except Exception:  # noqa: BLE001
        return ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])


def detect_hardware_status() -> HardwareStatus:
    """Probe PyTorch CUDA/ROCm device, ONNX Runtime GPU providers, and FFmpeg availability."""
    has_cuda = False
    is_rocm = False
    gpu_name = ""
    vram_gb = 0.0
    try:
        import torch

        if torch.cuda.is_available():
            has_cuda = True
            is_rocm = bool(getattr(torch.version, "hip", None))
            gpu_name = str(torch.cuda.get_device_name(0))
            props = torch.cuda.get_device_properties(0)
            vram_gb = float(getattr(props, "total_memory", 0)) / (1024.0**3)
    except (ImportError, OSError, RuntimeError):
        has_cuda = False

    providers: tuple[str, ...] = ("CPUExecutionProvider",)
    try:
        import onnxruntime as ort

        providers = tuple(ort.get_available_providers())
    except (ImportError, OSError, RuntimeError):
        providers = ("CPUExecutionProvider",)

    has_ffmpeg = shutil.which("ffmpeg") is not None
    return HardwareStatus(
        has_cuda=has_cuda,
        is_rocm=is_rocm,
        gpu_name=gpu_name,
        vram_gb=vram_gb,
        onnx_providers=providers,
        has_ffmpeg=has_ffmpeg,
    )
