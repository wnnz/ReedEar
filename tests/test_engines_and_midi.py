"""End-to-end tests for MIDI import, audio transcription engines, synth, and project I/O."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
import symusic

from reedear.audio.synth import export_score_to_midi, synthesize_score_audio
from reedear.engines.registry import transcribe_media_file
from reedear.models.project import load_project_file, save_project_file
from reedear.models.raw import TranscribeOptions
from reedear.theory.quantizer import quantize_to_score


def test_multi_track_midi_import_picks_melody_track(tmp_path: Path) -> None:
    score = symusic.Score(480)
    score.tempos.append(symusic.Tempo(time=0, qpm=120.0))

    # Track 1: Low bass chord accompaniment
    bass = symusic.Track(name="Bass Chords", program=0, is_drum=False)
    for step in range(4):
        bass.notes.append(symusic.Note(time=step * 480, duration=450, pitch=40, velocity=70))
        bass.notes.append(symusic.Note(time=step * 480, duration=450, pitch=47, velocity=70))
    score.tracks.append(bass)

    # Track 2: Monophonic upper-register melody (C5 D5 E5 G5)
    lead = symusic.Track(name="Violin Lead", program=40, is_drum=False)
    for step, pitch in enumerate((72, 74, 76, 79)):
        lead.notes.append(symusic.Note(time=step * 480, duration=460, pitch=pitch, velocity=100))
    score.tracks.append(lead)

    mid_file = tmp_path / "anime_sample.mid"
    score.dump_midi(str(mid_file))

    res, audio, _ = transcribe_media_file(mid_file, TranscribeOptions(), tmp_path / "models")
    assert audio is None
    assert len(res.stem_candidates) == 2
    assert [n.pitch_midi for n in res.notes] == [72, 74, 76, 79]


def test_three_engines_transcribe_synthetic_melody_and_roundtrip_project(tmp_path: Path) -> None:
    sr = 44100
    # Generate 2.0s clean synthetic audio playing C4 (261.63Hz) -> E4 (329.63Hz) -> G4 (392.0Hz) -> C5 (523.25Hz)
    freqs = (261.63, 329.63, 392.00, 523.25)
    chunks: list[np.ndarray] = []
    for f in freqs:
        t = np.arange(int(0.5 * sr), dtype=np.float32) / sr
        tone = (0.45 * np.sin(2 * np.pi * f * t) + 0.15 * np.sin(4 * np.pi * f * t)).astype(np.float32)
        env = np.ones_like(tone)
        env[:400] = np.linspace(0.0, 1.0, 400)
        env[-400:] = np.linspace(1.0, 0.0, 400)
        chunks.append(tone * env)
    mono = np.concatenate(chunks)
    stereo = np.stack([mono, mono], axis=1)

    wav_path = tmp_path / "test_melody.wav"
    sf.write(str(wav_path), stereo, sr)
    models_dir = tmp_path / "models"

    for engine_id in ("lite_onnx", "vocal_pop", "anime_bgm"):
        opts = TranscribeOptions(
            engine_id=engine_id,
            bpm_hint=120.0,
            first_downbeat_hint=0.0,
            extract_lyrics=False,
            fill_instrumental_gaps=False,
        )
        res, loaded_audio, out_sr = transcribe_media_file(wav_path, opts, models_dir)
        assert loaded_audio is not None
        assert out_sr == 44100
        detected_pitches = {n.pitch_midi for n in res.notes}
        # Should recover C4(60), E4(64), G4(67), C5(72)
        assert len(detected_pitches & {60, 64, 67, 72}) >= 3, (
            f"Engine {engine_id} recovered unexpected pitches: {detected_pitches}"
        )

    # Quantize, synthesize Free-Reed preview audio, save/load .reedear.json, and export MIDI
    doc = quantize_to_score(res.notes, res.beat_grid, title="Synthetic Song")
    synth_buf = synthesize_score_audio(doc, sr=44100)
    assert synth_buf.shape[1] == 2
    assert float(np.max(np.abs(synth_buf))) > 0.05

    proj_path = save_project_file(tmp_path / "song.reedear.json", doc, res.notes, res.stem_candidates)
    loaded_doc, loaded_raw, _ = load_project_file(proj_path)
    assert loaded_doc.title == "Synthetic Song"
    assert len(loaded_doc.measures) == len(doc.measures)
    assert len(loaded_raw) == len(res.notes)

    out_mid = export_score_to_midi(loaded_doc, tmp_path / "exported.mid")
    assert out_mid.exists() and out_mid.stat().st_size > 40
