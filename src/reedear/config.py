"""Application configuration persistence (zero Qt/Torch dependency)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

ThemeChoice = Literal["light", "dark", "auto"]
LocaleChoice = Literal["zh_CN", "en_US"]
EngineChoice = Literal[
    "bytedance_piano",
    "lite_onnx",
    "builtin_pyin",
    "rmvpe_solo",
    "vocal_pop",
    "anime_bgm",
    "cqt_skyline",
]
HarmonicaChoice = Literal[
    "chromatic_12",
    "chromatic_14",
    "chromatic_16",
    "tremolo_24",
    "diatonic_10",
]
MidiInstrumentChoice = Literal[
    "harmonica",
    "piano",
    "violin",
    "flute",
    "ocarina",
    "accordion",
    "acoustic_guitar",
    "music_box",
]
NotationChoice = Literal["movable_do", "fixed_c"]
MirrorChoice = Literal["hf_mirror", "huggingface"]
ComputeDeviceChoice = Literal["auto", "cpu"]


def default_app_home() -> Path:
    """Return user data directory (~/.reedear) for settings, models, and projects."""
    return Path.home() / ".reedear"


@dataclass
class AppConfig:
    """Persisted user preferences and workspace paths."""

    locale: LocaleChoice = "zh_CN"
    theme: ThemeChoice = "light"
    accent_hex: str = "#2563EB"
    default_engine: EngineChoice = "lite_onnx"
    default_harmonica: HarmonicaChoice = "chromatic_12"
    midi_instrument: MidiInstrumentChoice = "harmonica"
    notation_mode: NotationChoice = "movable_do"
    mirror: MirrorChoice = "hf_mirror"
    compute_device: ComputeDeviceChoice = "auto"
    auto_fold_octaves: bool = True
    extract_lyrics: bool = True
    soundfont_path: str = ""
    models_dir: str = ""
    projects_dir: str = ""
    last_project_path: str = ""
    recent_projects: list[str] = field(default_factory=list)

    def resolved_models_dir(self) -> Path:
        path = Path(self.models_dir) if self.models_dir else default_app_home() / "models"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def resolved_projects_dir(self) -> Path:
        path = Path(self.projects_dir) if self.projects_dir else default_app_home() / "projects"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def add_recent_project(self, file_path: str, max_items: int = 30) -> None:
        normalized = str(Path(file_path).resolve())
        self.last_project_path = normalized
        self.recent_projects = [
            normalized,
            *[p for p in self.recent_projects if p != normalized],
        ][:max_items]


class ConfigStore:
    """Loads and saves AppConfig atomically to JSON."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._path = config_path or (default_app_home() / "config.json")
        self.config = self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> AppConfig:
        if not self._path.exists():
            return AppConfig()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            valid_keys = AppConfig.__dataclass_fields__.keys()
            filtered = {k: v for k, v in raw.items() if k in valid_keys}
            return AppConfig(**filtered)
        except (OSError, json.JSONDecodeError, TypeError):
            return AppConfig()

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(asdict(self.config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self._path)


config_store = ConfigStore()
