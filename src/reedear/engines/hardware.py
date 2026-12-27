"""Local GPU/CUDA, ONNX Runtime ExecutionProvider, and FFmpeg hardware capability probe."""

from __future__ import annotations

import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class HardwareStatus:
    """Detected local compute backend capabilities."""

    has_cuda: bool
    gpu_name: str
    vram_gb: float
    onnx_providers: tuple[str, ...]
    has_ffmpeg: bool

    def badge_text(self, locale: str = "zh_CN") -> str:
        ff = "FFmpeg✓" if self.has_ffmpeg else "FFmpeg-"
        if self.has_cuda and self.gpu_name:
            return f"CUDA · {self.gpu_name} ({self.vram_gb:.1f}GB) · {ff}"
        if "CUDAExecutionProvider" in self.onnx_providers:
            return f"ONNX CUDA · {ff}"
        if "DmlExecutionProvider" in self.onnx_providers:
            return f"DirectML GPU · {ff}"
        cpu_lbl = "CPU 本地推理" if locale.startswith("zh") else "CPU Local"
        return f"{cpu_lbl} · ONNX✓ · {ff}"


def detect_hardware_status() -> HardwareStatus:
    """Probe PyTorch CUDA device, ONNX Runtime providers, and FFmpeg availability."""
    has_cuda = False
    gpu_name = ""
    vram_gb = 0.0
    try:
        import torch

        if torch.cuda.is_available():
            has_cuda = True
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
        gpu_name=gpu_name,
        vram_gb=vram_gb,
        onnx_providers=providers,
        has_ffmpeg=has_ffmpeg,
    )
