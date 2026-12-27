"""Engine registry and unified media-to-ScoreDocument pipeline dispatcher."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from reedear.audio.loader import SUPPORTED_MIDI_EXTS, load_audio_file
from reedear.engines.anime_bgm_engine import AnimeBgmEngine
from reedear.engines.base import BaseTranscriber, ProgressCallback
from reedear.engines.chunking import CancelToken, run_chunked_transcription
from reedear.engines.lite_engine import LiteOnnxEngine
from reedear.engines.midi_importer import import_midi_file
from reedear.engines.vocal_pop_engine import VocalPopEngine
from reedear.models.raw import RawTranscriptionResult, TranscribeOptions

ENGINE_CLASSES: dict[str, type[BaseTranscriber]] = {
    "lite_onnx": LiteOnnxEngine,
    "vocal_pop": VocalPopEngine,
    "anime_bgm": AnimeBgmEngine,
}


def create_engine(engine_id: str, models_dir: Path) -> BaseTranscriber:
    """Instantiate one of the 3 selectable local AI transcription engines."""
    cls = ENGINE_CLASSES.get(engine_id, LiteOnnxEngine)
    return cls(models_dir=models_dir)


def transcribe_media_file(
    media_path: str | Path,
    options: TranscribeOptions,
    models_dir: Path,
    progress_cb: ProgressCallback | None = None,
    cancel_token: CancelToken | None = None,
) -> tuple[RawTranscriptionResult, np.ndarray | None, int]:
    """Dispatch MIDI (zero-AI) or audio/video file through chunked cancelable engine runner."""
    tok = cancel_token or CancelToken()
    tok.check()
    path = Path(media_path)
    if path.suffix.lower() in SUPPORTED_MIDI_EXTS:
        if progress_cb:
            progress_cb(0.30, "Parsing MIDI tracks")
        res = import_midi_file(path, options)
        tok.check()
        if progress_cb:
            progress_cb(1.0, "MIDI import complete")
        return res, None, 44100

    if progress_cb:
        progress_cb(0.04, "Decoding audio stream")
    audio_stereo, sr = load_audio_file(path, target_sr=44100)
    tok.check()
    engine = create_engine(options.engine_id, models_dir)
    try:
        res = run_chunked_transcription(
            engine,
            audio_stereo,
            sr,
            options,
            progress_cb=progress_cb,
            cancel_token=tok,
        )
        if not res.detected_title:
            res.detected_title = path.stem
        return res, audio_stereo, sr
    finally:
        engine.unload()
