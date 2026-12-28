"""Pluggable transcription engines, beat tracker, MIDI importer, and model manager."""

from reedear.engines.anime_bgm_engine import AnimeBgmEngine
from reedear.engines.base import BaseTranscriber, ProgressCallback, f0_contour_to_notes
from reedear.engines.beat_tracker import estimate_beat_grid, parse_time_signature
from reedear.engines.lite_engine import LiteOnnxEngine
from reedear.engines.midi_importer import import_midi_file
from reedear.engines.model_manager import MODEL_CATALOG, ModelManager, ModelWeightSpec
from reedear.engines.registry import ENGINE_CLASSES, create_engine, transcribe_media_file
from reedear.engines.vocal_pop_engine import VocalPopEngine

__all__ = [
    "ENGINE_CLASSES",
    "MODEL_CATALOG",
    "AnimeBgmEngine",
    "BaseTranscriber",
    "LiteOnnxEngine",
    "ModelManager",
    "ModelWeightSpec",
    "ProgressCallback",
    "VocalPopEngine",
    "create_engine",
    "estimate_beat_grid",
    "f0_contour_to_notes",
    "import_midi_file",
    "parse_time_signature",
    "transcribe_media_file",
]
