"""Engine registry, dynamic real-name model selector builder, and media pipeline dispatcher."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from reedear.audio.loader import SUPPORTED_MIDI_EXTS, load_audio_file, to_mono
from reedear.engines.anime_bgm_engine import (
    AnimeBgmEngine,
    BytedancePianoEngine,
    _cqt_polyphonic_fallback,
)
from reedear.engines.base import BaseTranscriber, ProgressCallback
from reedear.engines.beat_tracker import estimate_beat_grid
from reedear.engines.chunking import CancelToken, run_chunked_transcription
from reedear.engines.lite_engine import LiteOnnxEngine, run_pyin_monophonic
from reedear.engines.midi_importer import import_midi_file
from reedear.engines.model_manager import ModelManager
from reedear.engines.vocal_pop_engine import VocalPopEngine, extract_pitch_with_rmvpe_or_fcpe
from reedear.models.raw import RawTranscriptionResult, TranscribeOptions
from reedear.theory.melody_skyline import extract_skyline_melody


class BuiltinPyinEngine(BaseTranscriber):
    """Built-in zero-weight monophonic pYIN pitch tracker."""

    engine_id = "builtin_pyin"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.15, "Beat & tempo analysis")
        grid = estimate_beat_grid(audio_stereo, sr, options)
        if progress_cb:
            progress_cb(0.55, "Running pYIN monophonic pitch tracker")
        notes = run_pyin_monophonic(to_mono(audio_stereo, orig_sr=sr, target_sr=22050), "main")
        return RawTranscriptionResult(notes=notes, beat_grid=grid, stem_candidates={"main": notes})


class CqtSkylineEngine(BaseTranscriber):
    """Built-in zero-weight CQT multi-peak + Viterbi Skyline melody extractor."""

    engine_id = "cqt_skyline"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.15, "Beat & tempo analysis")
        grid = estimate_beat_grid(audio_stereo, sr, options)
        if progress_cb:
            progress_cb(0.55, "Running CQT polyphonic Skyline extractor")
        poly = _cqt_polyphonic_fallback(to_mono(audio_stereo, orig_sr=sr, target_sr=22050), 22050, "piano")
        melody = extract_skyline_melody(poly, stem_label="piano")
        return RawTranscriptionResult(notes=melody, beat_grid=grid, stem_candidates={"piano": melody})


class RmvpeSoloEngine(BaseTranscriber):
    """Direct RMVPE ONNX pitch extractor for clean vocal, violin, or harmonica recordings."""

    engine_id = "rmvpe_solo"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.12, "Beat & tempo analysis")
        grid = estimate_beat_grid(audio_stereo, sr, options)
        if progress_cb:
            progress_cb(0.55, "Running RMVPE ONNX pitch model")
        mono_16k = to_mono(audio_stereo, orig_sr=sr, target_sr=16000)
        notes = extract_pitch_with_rmvpe_or_fcpe(mono_16k, self.models_dir, source_stem="rmvpe")
        if not notes:
            notes = run_pyin_monophonic(to_mono(audio_stereo, orig_sr=sr, target_sr=22050), "rmvpe")
        return RawTranscriptionResult(notes=notes, beat_grid=grid, stem_candidates={"rmvpe": notes})


ENGINE_CLASSES: dict[str, type[BaseTranscriber]] = {
    "bytedance_piano": BytedancePianoEngine,
    "anime_bgm": AnimeBgmEngine,
    "lite_onnx": LiteOnnxEngine,
    "builtin_pyin": BuiltinPyinEngine,
    "cqt_skyline": CqtSkylineEngine,
    "vocal_pop": VocalPopEngine,
    "rmvpe_solo": RmvpeSoloEngine,
}


def build_engine_selector_options(models_dir: Path) -> list[tuple[str, str]]:
    """List built-in and actually-downloaded models using authentic names + suitability hints."""
    mgr = ModelManager(models_dir)
    has_crnn = mgr.is_ready("bytedance_piano")
    has_bp = mgr.is_ready("basic_pitch_onnx")
    has_rmvpe = mgr.is_ready("rmvpe_onnx")
    has_uvr = mgr.is_ready("uvr_mdx_vocals")
    has_demucs = mgr.is_ready("demucs_6s_info")

    options: list[tuple[str, str]] = []
    if has_crnn:
        options.append(("bytedance_piano", "studio.engine.bytedance_piano"))
    if has_demucs:
        options.append(("anime_bgm", "studio.engine.htdemucs"))
    if has_bp:
        options.append(("lite_onnx", "studio.engine.basic_pitch"))
        options.append(("builtin_pyin", "studio.engine.builtin_pyin"))
    else:
        options.append(("lite_onnx", "studio.engine.builtin_pyin"))

    if has_rmvpe:
        options.append(("rmvpe_solo", "studio.engine.rmvpe"))

    if has_uvr and has_rmvpe:
        options.append(("vocal_pop", "studio.engine.uvr_rmvpe"))
    elif has_uvr:
        options.append(("vocal_pop", "studio.engine.uvr_pyin"))

    options.append(("cqt_skyline", "studio.engine.cqt_skyline"))
    return options


def create_engine(engine_id: str, models_dir: Path) -> BaseTranscriber:
    """Instantiate one of the selectable local transcription models."""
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
