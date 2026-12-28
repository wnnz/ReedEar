"""Local model weight registry, HTTP Range resumable downloader, SHA256 verifier, and importer."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from reedear.config import MirrorChoice
from reedear.engines.chunking import CancelToken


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
    sha256: str = ""
    fallback_urls: tuple[str, ...] = ()
    desc_key: str = ""
    companion_files: tuple[tuple[str, str], ...] = ()


MODEL_CATALOG: tuple[ModelWeightSpec, ...] = (
    ModelWeightSpec(
        weight_id="basic_pitch_onnx",
        engine_id="lite_onnx",
        display_name="Basic Pitch ONNX (nmp.onnx)",
        filename="nmp.onnx",
        hf_repo="daserge/basic-pitch-onnx",
        hf_path="nmp.onnx",
        approx_size_label="225 KB",
        fallback_urls=(
            "https://raw.githubusercontent.com/spotify/basic-pitch/main/basic_pitch/saved_models/icassp_2022/nmp.onnx",
        ),
        desc_key="models.spec.basic_pitch.desc",
    ),
    ModelWeightSpec(
        weight_id="rmvpe_onnx",
        engine_id="vocal_pop",
        display_name="RMVPE (rmvpe.onnx)",
        filename="rmvpe.onnx",
        hf_repo="Scicom-intl/rmvpe-onnx",
        hf_path="rmvpe.onnx",
        approx_size_label="178 MB",
        fallback_urls=(
            "https://hf-mirror.com/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.onnx",
            "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.onnx",
        ),
        desc_key="models.spec.rmvpe.desc",
    ),
    ModelWeightSpec(
        weight_id="uvr_mdx_vocals",
        engine_id="vocal_pop",
        display_name="UVR MDX-Net Inst HQ 3 (UVR-MDX-NET-Inst_HQ_3.onnx)",
        filename="UVR-MDX-NET-Inst_HQ_3.onnx",
        hf_repo="Politrees/UVR_resources",
        hf_path="models/MDXNet/UVR-MDX-NET-Inst_HQ_3.onnx",
        approx_size_label="64 MB",
        desc_key="models.spec.uvr.desc",
    ),
    ModelWeightSpec(
        weight_id="bytedance_piano",
        engine_id="bytedance_piano",
        display_name="ByteDance Piano CRNN (note_F1=0.9677)",
        filename="CRNN_note_F1=0.9677_pedal_F1=0.9186.pth",
        hf_repo="asigalov61/bytedance_piano_transcription",
        hf_path="CRNN_note_F1=0.9677_pedal_F1=0.9186.pth",
        approx_size_label="164 MB",
        fallback_urls=(
            "https://zenodo.org/records/4034264/files/CRNN_note_F1%3D0.9677_pedal_F1%3D0.9186.pth?download=1",
        ),
        desc_key="models.spec.bytedance_piano.desc",
    ),
    ModelWeightSpec(
        weight_id="demucs_6s_info",
        engine_id="anime_bgm",
        display_name="HTDemucs 6-Stem (5c90dfd2-34c22ccb.th)",
        filename="5c90dfd2-34c22ccb.th",
        hf_repo="Politrees/UVR_resources",
        hf_path="models/Demucs/Demucs_v4/5c90dfd2-34c22ccb.th",
        approx_size_label="52.4 MB",
        fallback_urls=(
            "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/5c90dfd2-34c22ccb.th",
        ),
        desc_key="models.spec.demucs.desc",
        companion_files=(("htdemucs_6s.yaml", "models: ['5c90dfd2']\n"),),
    ),
)


def compute_file_sha256(file_path: Path) -> str:
    """Compute hex SHA256 digest of a file in 128KB chunks."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(131072):
            digest.update(chunk)
    return digest.hexdigest().lower()


class ModelManager:
    """Manages local model directory, download mirrors, Range resume, and SHA256 checks."""

    def __init__(self, models_dir: Path, mirror: MirrorChoice = "hf_mirror") -> None:
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.mirror: MirrorChoice = mirror

    def weight_path(self, weight_id: str) -> Path:
        return self.models_dir / self.get_spec(weight_id).filename

    def get_spec(self, weight_id: str) -> ModelWeightSpec:
        for spec in MODEL_CATALOG:
            if spec.weight_id == weight_id:
                return spec
        raise KeyError(f"Unknown model weight id: {weight_id}")

    def _write_companions(self, spec: ModelWeightSpec) -> None:
        for rel_name, content in spec.companion_files:
            comp_path = self.models_dir / rel_name
            if not comp_path.exists() or comp_path.stat().st_size == 0:
                comp_path.write_text(content, encoding="utf-8")

    def is_ready(self, weight_id: str) -> bool:
        spec = self.get_spec(weight_id)
        path = self.models_dir / spec.filename
        if not path.exists() or path.stat().st_size < 128:
            return False
        if spec.sha256 and compute_file_sha256(path) != spec.sha256.lower():
            return False
        self._write_companions(spec)
        return True

    def formatted_local_size(self, weight_id: str) -> str:
        path = self.weight_path(weight_id)
        if not path.exists():
            return self.get_spec(weight_id).approx_size_label
        size_bytes = path.stat().st_size
        if size_bytes < 1024:
            return f"{size_bytes} B"
        mb = size_bytes / (1024.0 * 1024.0)
        return f"{size_bytes / 1024.0:.1f} KB" if mb < 1.0 else f"{mb:.1f} MB"

    def build_download_url(self, spec: ModelWeightSpec, mirror: MirrorChoice | None = None) -> str:
        active = mirror or self.mirror
        host = "https://hf-mirror.com" if active == "hf_mirror" else "https://huggingface.co"
        return f"{host}/{spec.hf_repo}/resolve/main/{spec.hf_path}"

    def _candidate_urls(self, spec: ModelWeightSpec) -> list[str]:
        mirrors: list[MirrorChoice] = (
            ["hf_mirror", "huggingface"]
            if self.mirror == "hf_mirror"
            else ["huggingface", "hf_mirror"]
        )
        urls = [self.build_download_url(spec, m) for m in mirrors]
        for extra in spec.fallback_urls:
            if extra not in urls:
                urls.append(extra)
        return urls

    def _stream_single_endpoint(
        self,
        url: str,
        part: Path,
        spec: ModelWeightSpec,
        progress_cb: Callable[[float, str], None] | None,
        tok: CancelToken,
    ) -> None:
        existing = part.stat().st_size if part.exists() else 0
        headers = {"User-Agent": "ReedEar/0.1"}
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"
        with (
            httpx.Client(follow_redirects=True, timeout=60.0) as client,
            client.stream("GET", url, headers=headers) as resp,
        ):
            if resp.status_code == 416 and existing > 0:
                return
            if 400 <= resp.status_code < 500:
                part.unlink(missing_ok=True)
            resp.raise_for_status()
            resumed = resp.status_code == 206 and existing > 0
            mode = "ab" if resumed else "wb"
            received = existing if resumed else 0
            content_len = int(resp.headers.get("Content-Length", "0"))
            total = (existing + content_len) if (resumed and content_len > 0) else content_len
            with part.open(mode) as fh:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    tok.check()
                    fh.write(chunk)
                    received += len(chunk)
                    if progress_cb and total > 0:
                        progress_cb(
                            min(0.99, received / total),
                            f"{spec.display_name} ({received // 1024} KB)",
                        )

    def download_weight(
        self,
        weight_id: str,
        progress_cb: Callable[[float, str], None] | None = None,
        cancel_token: CancelToken | None = None,
    ) -> Path:
        """Stream weight with HTTP Range resume, mirror/fallback URLs, and SHA256 check."""
        tok = cancel_token or CancelToken()
        spec = self.get_spec(weight_id)
        target = self.weight_path(weight_id)
        part = target.with_suffix(target.suffix + ".part")
        last_err: Exception | None = None

        for url in self._candidate_urls(spec):
            tok.check()
            try:
                self._stream_single_endpoint(url, part, spec, progress_cb, tok)
                if spec.sha256 and compute_file_sha256(part) != spec.sha256.lower():
                    part.unlink(missing_ok=True)
                    raise ValueError(f"SHA256 mismatch for {spec.filename}")
                part.replace(target)
                self._write_companions(spec)
                if progress_cb:
                    progress_cb(1.0, spec.display_name)
                return target
            except (httpx.HTTPError, OSError, ValueError) as exc:
                last_err = exc
        raise RuntimeError(f"Failed to download {spec.display_name}: {last_err}")

    def import_local_file(self, weight_id: str, source_file: str | Path) -> Path:
        src = Path(source_file)
        if not src.exists():
            raise FileNotFoundError(f"Source file does not exist: {src}")
        spec = self.get_spec(weight_id)
        if spec.sha256 and compute_file_sha256(src) != spec.sha256.lower():
            raise ValueError(f"SHA256 checksum mismatch for {src.name}")
        dst = self.weight_path(weight_id)
        shutil.copy2(src, dst)
        self._write_companions(spec)
        return dst
