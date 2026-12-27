"""Local model weight registry, mirror-aware downloader (HuggingFace / hf-mirror), and importer."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from reedear.config import MirrorChoice


@dataclass(frozen=True)
class ModelWeightSpec:
    """Metadata for an optional downloadable ONNX or PyTorch checkpoint."""

    weight_id: str
    engine_id: str
    display_name: str
    filename: str
    hf_repo: str
    hf_path: str
    approx_size_label: str


MODEL_CATALOG: tuple[ModelWeightSpec, ...] = (
    ModelWeightSpec(
        weight_id="basic_pitch_onnx",
        engine_id="lite_onnx",
        display_name="Basic Pitch ONNX (nmp.onnx)",
        filename="nmp.onnx",
        hf_repo="Scicom-intl/basic-pitch-onnx",
        hf_path="nmp.onnx",
        approx_size_label="1.8 MB",
    ),
    ModelWeightSpec(
        weight_id="rmvpe_onnx",
        engine_id="vocal_pop",
        display_name="RMVPE Vocal Pitch (rmvpe.onnx)",
        filename="rmvpe.onnx",
        hf_repo="Scicom-intl/rmvpe-onnx",
        hf_path="rmvpe.onnx",
        approx_size_label="186 MB",
    ),
    ModelWeightSpec(
        weight_id="uvr_mdx_vocals",
        engine_id="vocal_pop",
        display_name="UVR MDX-Net Vocal Separator",
        filename="UVR-MDX-NET-Inst_HQ_3.onnx",
        hf_repo="Politrees/UVR_resources",
        hf_path="models/MDXNet/UVR-MDX-NET-Inst_HQ_3.onnx",
        approx_size_label="64 MB",
    ),
    ModelWeightSpec(
        weight_id="demucs_6s_info",
        engine_id="anime_bgm",
        display_name="HTDemucs 6-Stem (Violin/Other + Piano)",
        filename="htdemucs_6s.yaml",
        hf_repo="Politrees/UVR_resources",
        hf_path="models/Demucs/v4/htdemucs_6s.yaml",
        approx_size_label="Auto via audio-separator",
    ),
)


class ModelManager:
    """Manages local model directory, download mirrors, and weight presence checks."""

    def __init__(self, models_dir: Path, mirror: MirrorChoice = "hf_mirror") -> None:
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.mirror: MirrorChoice = mirror

    def weight_path(self, weight_id: str) -> Path:
        spec = self.get_spec(weight_id)
        return self.models_dir / spec.filename

    def get_spec(self, weight_id: str) -> ModelWeightSpec:
        for spec in MODEL_CATALOG:
            if spec.weight_id == weight_id:
                return spec
        raise KeyError(f"Unknown model weight id: {weight_id}")

    def is_ready(self, weight_id: str) -> bool:
        path = self.weight_path(weight_id)
        return path.exists() and path.stat().st_size > 128

    def formatted_local_size(self, weight_id: str) -> str:
        path = self.weight_path(weight_id)
        if not path.exists():
            return self.get_spec(weight_id).approx_size_label
        mb = path.stat().st_size / (1024.0 * 1024.0)
        if mb < 1.0:
            return f"{path.stat().st_size / 1024.0:.1f} KB"
        return f"{mb:.1f} MB"

    def build_download_url(self, spec: ModelWeightSpec, mirror: MirrorChoice | None = None) -> str:
        active = mirror or self.mirror
        host = "https://hf-mirror.com" if active == "hf_mirror" else "https://huggingface.co"
        return f"{host}/{spec.hf_repo}/resolve/main/{spec.hf_path}"

    def download_weight(
        self,
        weight_id: str,
        progress_cb: Callable[[float, str], None] | None = None,
    ) -> Path:
        """Stream weight file with automatic fallback from primary endpoint to backup."""
        spec = self.get_spec(weight_id)
        target = self.weight_path(weight_id)
        part = target.with_suffix(target.suffix + ".part")
        mirrors: list[MirrorChoice] = (
            ["hf_mirror", "huggingface"]
            if self.mirror == "hf_mirror"
            else ["huggingface", "hf_mirror"]
        )
        last_err: Exception | None = None

        for endpoint in mirrors:
            url = self.build_download_url(spec, endpoint)
            try:
                with (
                    httpx.Client(follow_redirects=True, timeout=60.0) as client,
                    client.stream("GET", url) as resp,
                ):
                    resp.raise_for_status()
                    total = int(resp.headers.get("Content-Length", "0"))
                    received = 0
                    with part.open("wb") as fh:
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            fh.write(chunk)
                            received += len(chunk)
                            if progress_cb and total > 0:
                                progress_cb(
                                    min(0.99, received / total),
                                    f"{spec.display_name} ({received // 1024} KB)",
                                )
                part.replace(target)
                if progress_cb:
                    progress_cb(1.0, spec.display_name)
                return target
            except (httpx.HTTPError, OSError, ValueError) as exc:
                last_err = exc
                if part.exists():
                    part.unlink(missing_ok=True)
        raise RuntimeError(f"Failed to download {spec.display_name}: {last_err}")

    def import_local_file(self, weight_id: str, source_file: str | Path) -> Path:
        src = Path(source_file)
        if not src.exists():
            raise FileNotFoundError(f"Source file does not exist: {src}")
        dst = self.weight_path(weight_id)
        shutil.copy2(src, dst)
        return dst
