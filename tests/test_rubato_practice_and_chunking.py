"""Tests for Rubato beat-warped quantization, pickup bars, pitch-locked time-stretch, AB loop, and chunking."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest

from reedear.audio.player import DualTrackPlayer
from reedear.audio.time_stretch import render_metronome_track, stretch_stereo_pitch_preserving
from reedear.engines.base import BaseTranscriber, ProgressCallback
from reedear.engines.chunking import (
    CancelToken,
    TranscriptionCancelledError,
    run_chunked_transcription,
)
from reedear.engines.model_manager import ModelManager, ModelWeightSpec
from reedear.models.raw import BeatGrid, RawNoteEvent, RawTranscriptionResult, TranscribeOptions
from reedear.theory.quantizer import quantize_to_score


def test_rubato_beat_warp_keeps_ritardando_notes_on_exact_beats() -> None:
    # Non-uniform beat timestamps simulating dramatic ritardando (0.45s -> 0.55s -> 0.70s -> 0.90s/beat)
    beats = [0.0, 0.45, 0.95, 1.55, 2.25, 3.05, 3.95, 4.95, 6.05]
    raw = [
        RawNoteEvent(60 + i, beats[i], beats[i + 1] - 0.02)
        for i in range(8)
    ]
    grid = BeatGrid(bpm=96.0, beats_per_bar=4, beat_unit=4, first_downbeat_sec=0.0, beat_times_sec=beats)
    doc = quantize_to_score(raw, grid, key_override="C")
    assert len(doc.measures) == 2
    for m in doc.measures:
        assert [n.start_tick for n in m.notes] == [0, 12, 24, 36]
        assert all(n.duration_ticks == 12 for n in m.notes)


def test_pickup_bar_anacrusis_preserved_before_first_downbeat() -> None:
    # First strong downbeat is at t = 2.0s (BPM 120 -> 0.5s/quarter), with two pickup eighths at 1.5s & 1.75s
    raw = [
        RawNoteEvent(55, 1.50, 1.74),
        RawNoteEvent(59, 1.75, 1.98),
        RawNoteEvent(60, 2.00, 3.95),
    ]
    grid = BeatGrid(bpm=120.0, beats_per_bar=4, beat_unit=4, first_downbeat_sec=2.0)
    doc = quantize_to_score(raw, grid, key_override="C")
    assert len(doc.measures) == 2
    pitched_bar1 = [n for n in doc.measures[0].notes if not n.is_rest]
    assert [n.start_tick for n in pitched_bar1] == [36, 42]
    assert doc.measures[1].notes[0].midi_pitch == 60
    assert doc.measures[1].notes[0].start_tick == 0


def test_pitch_preserving_time_stretch_maintains_440hz_at_half_speed() -> None:
    sr = 44100
    t = np.arange(sr, dtype=np.float32) / float(sr)
    sine_440 = (0.5 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    stereo = np.stack([sine_440, sine_440], axis=1)

    slowed = stretch_stereo_pitch_preserving(stereo, speed=0.5)
    assert len(slowed) > int(sr * 1.85)

    # Check dominant FFT frequency remains 440 Hz (+/- 3 Hz), NOT 220 Hz!
    spec = np.abs(np.fft.rfft(slowed[:, 0]))
    freqs = np.fft.rfftfreq(len(slowed[:, 0]), d=1.0 / sr)
    peak_hz = float(freqs[int(np.argmax(spec))])
    assert abs(peak_hz - 440.0) <= 3.5


def test_metronome_track_and_ab_loop_player_bounds() -> None:
    sr = 44100
    metro = render_metronome_track(sr * 4, sr=sr, bpm=120.0, beats_per_bar=4, beat_unit=4, first_downbeat_sec=0.0)
    assert metro.shape == (sr * 4, 2)
    # Downbeat at sample 0 must be louder than upbeat at 0.5s
    assert float(np.max(np.abs(metro[:1500]))) > float(np.max(np.abs(metro[22050 : 22050 + 1500])))

    player = DualTrackPlayer(sr=sr)
    player.set_tracks(None, metro)
    player.set_ab_loop((1.0, 2.0))
    assert player.ab_loop == (1.0, 2.0)
    assert 1.0 <= player.current_time_sec <= 2.0
    player.speed = 0.75
    assert player.speed == 0.75
    player.close()


class _DummyLongEngine(BaseTranscriber):
    engine_id = "dummy"

    def transcribe(
        self,
        audio_stereo: np.ndarray,
        sr: int,
        options: TranscribeOptions,
        progress_cb: ProgressCallback | None = None,
    ) -> RawTranscriptionResult:
        if progress_cb:
            progress_cb(0.5, "chunk")
        dur = len(audio_stereo) / float(sr)
        notes = [RawNoteEvent(60, min(2.5, dur * 0.4), min(3.5, dur * 0.6))]
        return RawTranscriptionResult(notes=notes, beat_grid=BeatGrid(bpm=100.0))


def test_chunked_transcription_stitching_and_cancellation(tmp_path: Path) -> None:
    sr = 8000
    long_audio = np.zeros((sr * 25, 2), dtype=np.float32)
    eng = _DummyLongEngine(tmp_path)
    res = run_chunked_transcription(
        eng, long_audio, sr, TranscribeOptions(), chunk_sec=10.0, overlap_sec=2.0, threshold_sec=12.0
    )
    assert len(res.notes) == 3

    tok = CancelToken()
    tok.cancel()
    with pytest.raises(TranscriptionCancelledError):
        run_chunked_transcription(eng, long_audio, sr, TranscribeOptions(), cancel_token=tok)


def test_model_manager_sha256_verification(tmp_path: Path) -> None:
    payload = b"dummy-onnx-weights" * 32
    expected = hashlib.sha256(payload).hexdigest()
    src = tmp_path / "source.onnx"
    src.write_bytes(payload)

    mgr = ModelManager(tmp_path / "models")
    spec = ModelWeightSpec(
        weight_id="checked",
        engine_id="lite_onnx",
        display_name="Checked",
        filename="checked.onnx",
        hf_repo="x/y",
        hf_path="checked.onnx",
        approx_size_label="1 KB",
        sha256=expected,
    )
    mgr.get_spec = lambda _wid: spec  # type: ignore[method-assign]
    imported = mgr.import_local_file("checked", src)
    assert imported.exists()
    assert mgr.is_ready("checked") is True

    # Corrupt file and verify is_ready detects SHA256 mismatch
    imported.write_bytes(b"corrupted" * 32)
    assert mgr.is_ready("checked") is False
